"""Safe one-way migration of legacy ``MORV NUDGE`` data into ``NAJASNI``.

Earlier releases kept ``config/settings.json`` and ``data/messages.json``
next to the Python project (development) or next to the executable
(PyInstaller).  The rebranded application stores user data in
``%APPDATA%\\NAJASNI`` instead.

Migration rules
---------------
* Only two files are ever copied: ``config/settings.json`` and
  ``data/messages.json``.  Files are copied byte-for-byte, so every custom
  message, category switch, per-message flag, ``sound_id``, timing value,
  window preference and startup preference is preserved exactly.
* Valid data that already exists in the new home is **never overwritten**.
  Migration is evaluated per file, so a half-migrated home simply receives
  the remaining file.
* A copy is written to a temporary ``*.migrating`` file, verified byte-for-
  byte and re-parsed, and only then atomically renamed into place.  An
  interrupted run can therefore never leave a truncated target; leftovers
  are cleaned up on the next attempt and migration is idempotent.
* An invalid/corrupt file in the new home is preserved as
  ``*.corrupt.json`` before a valid legacy file is moved into place.  An
  invalid legacy file is simply skipped.
* The legacy directory is never deleted or modified.
* Migration never touches the Windows startup registry entry.  A saved
  ``start_with_windows`` preference is carried over in ``settings.json``
  unchanged; it is up to the running application (and the user) to act on it.
"""

from __future__ import annotations

import json
import logging
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterable, Optional

from spidy.utils import paths

logger = logging.getLogger(__name__)

SETTINGS_RELATIVE = Path("config") / "settings.json"
MESSAGES_RELATIVE = Path("data") / "messages.json"
MIGRATING_SUFFIX = ".migrating"

Validator = Callable[[bytes], bool]


# ------------------------------------------------------------- validation
def _decode_json(data: bytes) -> tuple[bool, Any]:
    try:
        text = data.decode("utf-8-sig")
        return True, json.loads(text)
    except (UnicodeError, json.JSONDecodeError, ValueError):
        return False, None


def is_valid_settings_bytes(data: bytes) -> bool:
    """True when ``data`` is a UTF-8 JSON object (a settings file)."""
    ok, payload = _decode_json(data)
    return ok and isinstance(payload, dict)


def is_valid_messages_bytes(data: bytes) -> bool:
    """True when ``data`` is a JSON list or an object with a ``messages`` list."""
    ok, payload = _decode_json(data)
    if not ok:
        return False
    if isinstance(payload, list):
        return True
    return isinstance(payload, dict) and isinstance(payload.get("messages"), list)


@dataclass(frozen=True)
class _FileSpec:
    kind: str
    relative: Path
    validator: Validator


_FILE_SPECS: tuple[_FileSpec, ...] = (
    _FileSpec("settings", SETTINGS_RELATIVE, is_valid_settings_bytes),
    _FileSpec("messages", MESSAGES_RELATIVE, is_valid_messages_bytes),
)


# ---------------------------------------------------------------- report
@dataclass(frozen=True)
class FileMigration:
    """Outcome for a single file (actions: migrated, kept_new, no_source, invalid_source, failed)."""

    kind: str
    source: Optional[Path]
    target: Path
    action: str
    detail: str = ""

    @property
    def migrated(self) -> bool:
        return self.action == "migrated"


@dataclass
class MigrationReport:
    target_home: Path
    files: list[FileMigration] = field(default_factory=list)

    @property
    def migrated(self) -> list[FileMigration]:
        return [item for item in self.files if item.migrated]

    @property
    def any_migrated(self) -> bool:
        return bool(self.migrated)

    def for_kind(self, kind: str) -> Optional[FileMigration]:
        for item in self.files:
            if item.kind == kind:
                return item
        return None

    def summary(self) -> str:
        if not self.files:
            return "nothing to migrate"
        parts = []
        for item in self.files:
            label = item.kind
            if item.migrated and item.source is not None:
                parts.append(f"{label}: migrated from {item.source}")
            elif item.action == "kept_new":
                parts.append(f"{label}: kept existing new data")
            elif item.action == "invalid_source":
                parts.append(f"{label}: legacy file was invalid and skipped")
            elif item.action == "failed":
                parts.append(f"{label}: migration failed ({item.detail})")
            else:
                parts.append(f"{label}: no legacy file found")
        return "; ".join(parts)


# ------------------------------------------------------- legacy locations
def legacy_home_candidates() -> list[Path]:
    """Ordered list of directories that may hold legacy ``MORV NUDGE`` data."""
    candidates: list[Path] = []

    legacy_env = os.environ.get(paths.LEGACY_HOME_ENV_VAR, "").strip()
    if legacy_env:
        candidates.append(Path(legacy_env).expanduser())

    if paths.is_frozen():
        # A legacy portable/one-dir copy may live beside the new executable
        # (in-place upgrade) or in a well-known folder below LOCALAPPDATA.
        exe_dir = Path(sys.executable).resolve().parent
        candidates.append(exe_dir)
        candidates.append(exe_dir / paths.LEGACY_APP_SLUG)
        local = paths.local_appdata()
        for base in (local / "Programs", local):
            for legacy_id in paths.LEGACY_APP_IDS:
                candidates.append(base / legacy_id)
    else:
        # Phase 2 development layout: <project>/config and <project>/data.
        candidates.append(paths.bundle_dir())

    roaming = paths.roaming_appdata()
    local = paths.local_appdata()
    for legacy_id in paths.LEGACY_APP_IDS:
        candidates.append(roaming / legacy_id)
        candidates.append(local / legacy_id)
        candidates.append(local / "Programs" / legacy_id)

    result: list[Path] = []
    seen: set[str] = set()
    current = _safe_resolve(paths.app_data_dir())
    for candidate in candidates:
        resolved = _safe_resolve(candidate)
        key = str(resolved).casefold()
        if key in seen or key == str(current).casefold():
            continue
        seen.add(key)
        result.append(resolved)
    return result


# ------------------------------------------------------------- internals
def _safe_resolve(path: str | Path) -> Path:
    try:
        return Path(path).expanduser().resolve()
    except OSError:  # pragma: no cover - pathological paths only
        return Path(path).expanduser().absolute()


def _read_file(path: Path) -> tuple[Optional[bytes], str]:
    if not path.exists():
        return None, "missing"
    if not path.is_file():
        return None, "not a regular file"
    try:
        return path.read_bytes(), ""
    except OSError as exc:
        return None, f"unreadable ({exc})"


def _read_valid(path: Path, validator: Validator) -> tuple[Optional[bytes], str]:
    data, error = _read_file(path)
    if data is None:
        return None, error
    if not validator(data):
        return None, "invalid content"
    return data, ""


def _remove_leftover_temp(target: Path) -> None:
    temp = target.with_name(target.name + MIGRATING_SUFFIX)
    try:
        if temp.exists():
            temp.unlink()
    except OSError:
        pass


def _backup_invalid_target(target: Path) -> Path:
    """Move an invalid new-home file aside without clobbering older backups."""
    backup = target.with_name(target.stem + ".corrupt.json")
    counter = 2
    while backup.exists():
        backup = target.with_name(f"{target.stem}.corrupt.{counter}.json")
        counter += 1
    os.replace(target, backup)
    return backup


def _atomic_copy_verified(data: bytes, target: Path, validator: Validator) -> None:
    """Write ``data`` to a temp file, verify it, then atomically replace target."""
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_name(target.name + MIGRATING_SUFFIX)
    try:
        if temp.exists():
            temp.unlink()
        with open(temp, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        written = temp.read_bytes()
        if written != data:
            raise OSError("verification failed: copied bytes differ from the original")
        if not validator(written):
            raise OSError("verification failed: copied file is not valid")
        os.replace(temp, target)
    except BaseException:
        try:
            if temp.exists():
                temp.unlink()
        except OSError:
            pass
        raise


def _migrate_one(
    spec: _FileSpec,
    target_home: Path,
    candidates: list[Path],
) -> FileMigration:
    target = target_home / spec.relative
    _remove_leftover_temp(target)

    target_invalid = False
    if target.exists():
        _existing, reason = _read_valid(target, spec.validator)
        if not reason:
            # Valid data already in the new home always wins.
            return FileMigration(spec.kind, None, target, "kept_new")
        target_invalid = True
        logger.warning("Existing %s file is invalid (%s); a valid legacy copy may replace it.", spec.kind, reason)

    invalid_sources: list[str] = []
    for candidate in candidates:
        source = candidate / spec.relative
        data, reason = _read_valid(source, spec.validator)
        if data is None:
            if reason not in ("missing", "not a regular file"):
                invalid_sources.append(f"{source}: {reason}")
            continue

        detail = ""
        if target_invalid:
            try:
                backup = _backup_invalid_target(target)
            except OSError as exc:
                logger.warning("Could not back up invalid %s before migration: %s", target, exc)
                return FileMigration(spec.kind, source, target, "failed", str(exc))
            detail = f"replaced invalid target (backed up to {backup.name})"
            logger.warning("Backed up invalid %s target to %s before migration.", spec.kind, backup)

        try:
            _atomic_copy_verified(data, target, spec.validator)
        except OSError as exc:
            logger.warning("Could not migrate %s from %s: %s", spec.kind, source, exc)
            return FileMigration(spec.kind, source, target, "failed", str(exc))

        logger.info("Migrated legacy %s from %s", spec.kind, source)
        return FileMigration(spec.kind, source, target, "migrated", detail)

    if invalid_sources:
        return FileMigration(spec.kind, None, target, "invalid_source", "; ".join(invalid_sources))
    return FileMigration(spec.kind, None, target, "no_source")


# --------------------------------------------------------------- public API
def migrate_legacy_data(
    target_home: Optional[str | Path] = None,
    *,
    candidates: Optional[Iterable[str | Path]] = None,
) -> MigrationReport:
    """Copy valid legacy settings/messages into ``target_home`` safely.

    ``target_home`` defaults to :func:`spidy.utils.paths.app_data_dir` and
    ``candidates`` to :func:`legacy_home_candidates`.  The function never
    raises for per-file problems; inspect the returned report instead.
    """
    home = _safe_resolve(target_home if target_home is not None else paths.app_data_dir())
    if candidates is None:
        candidate_list = legacy_home_candidates()
    else:
        candidate_list = []
        seen: set[str] = set()
        for item in candidates:
            resolved = _safe_resolve(item)
            key = str(resolved).casefold()
            if key == str(home).casefold() or key in seen:
                continue
            seen.add(key)
            candidate_list.append(resolved)

    report = MigrationReport(target_home=home)
    for spec in _FILE_SPECS:
        try:
            item = _migrate_one(spec, home, candidate_list)
        except Exception as exc:  # pragma: no cover - defensive safety net
            logger.exception("Unexpected error while migrating %s: %s", spec.kind, exc)
            item = FileMigration(spec.kind, None, home / spec.relative, "failed", str(exc))
        report.files.append(item)
    return report


def run_migration() -> MigrationReport:
    """Startup entry point: run migration and never prevent the app from starting."""
    try:
        report = migrate_legacy_data()
    except Exception as exc:  # pragma: no cover - defensive safety net
        logger.exception("Legacy data migration failed unexpectedly: %s", exc)
        return MigrationReport(target_home=paths.app_data_dir())
    if report.any_migrated:
        logger.info("Legacy data migration finished: %s", report.summary())
    return report
