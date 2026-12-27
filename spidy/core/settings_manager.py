"""Safe, validated JSON settings persistence for نجسني."""

from __future__ import annotations

import copy
import json
import logging
import math
import os
import tempfile
from pathlib import Path
from typing import Any, Iterable, Optional

from PySide6.QtCore import QObject, Signal

from spidy.utils import paths

logger = logging.getLogger(__name__)

MIN_INTERVAL_MINUTES = 5
MAX_INTERVAL_MINUTES = 120
DEFAULT_MIN_INTERVAL_MINUTES = 10
DEFAULT_MAX_INTERVAL_MINUTES = 15

MIN_DISPLAY_SECONDS = 2
MAX_DISPLAY_SECONDS = 30
DEFAULT_DISPLAY_SECONDS = 6

MIN_WINDOW_WIDTH = 900
MIN_WINDOW_HEIGHT = 620
MAX_WINDOW_WIDTH = 5000
MAX_WINDOW_HEIGHT = 3500
PAGE_COUNT = 5

MIN_VOLUME = 0
MAX_VOLUME = 100
DEFAULT_MASTER_VOLUME = 80
DEFAULT_EFFECTS_VOLUME = 80
DEFAULT_MUSIC_VOLUME = 60
MAX_MUSIC_LIBRARY = 500
MAX_MUSIC_PATH_LENGTH = 500

DEFAULT_SETTINGS: dict[str, Any] = {
    "version": 1,
    "notifications_enabled": True,
    "timing": {
        "min_interval_minutes": DEFAULT_MIN_INTERVAL_MINUTES,
        "max_interval_minutes": DEFAULT_MAX_INTERVAL_MINUTES,
        "random_interval": False,
        "display_duration_seconds": DEFAULT_DISPLAY_SECONDS,
    },
    "general": {
        "start_with_windows": False,
        "launch_minimized": False,
        "animations_enabled": True,
    },
    "audio": {
        "muted": False,
        "effects_enabled": True,
        "music_enabled": False,
        "master_volume": DEFAULT_MASTER_VOLUME,
        "effects_volume": DEFAULT_EFFECTS_VOLUME,
        "music_volume": DEFAULT_MUSIC_VOLUME,
        "music_library": [],
    },
    "window": {
        "x": None,
        "y": None,
        "width": 1100,
        "height": 720,
        "active_page": 0,
    },
}


class SettingsError(RuntimeError):
    """Raised when settings cannot be written or contain invalid input."""


def _is_number(value: Any) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
    )


def _clamped_int(value: Any, default: int, low: int, high: int) -> int:
    if not _is_number(value):
        return default
    return max(low, min(high, int(value)))


def _optional_int(value: Any) -> Optional[int]:
    if not _is_number(value):
        return None
    number = int(value)
    if abs(number) > 100_000:
        return None
    return number


def _bool(value: Any, default: bool) -> bool:
    return value if isinstance(value, bool) else default


def _section(raw: dict[str, Any], name: str) -> dict[str, Any]:
    value = raw.get(name)
    return value if isinstance(value, dict) else {}


def _clean_music_library(value: Any) -> list[str]:
    """Keep a de-duplicated, bounded list of plausible local file paths."""
    if not isinstance(value, (list, tuple)):
        return []
    result: list[str] = []
    seen: set[str] = set()
    for item in value:
        if not isinstance(item, str):
            continue
        cleaned = item.strip()
        if not cleaned or len(cleaned) > MAX_MUSIC_PATH_LENGTH:
            continue
        key = cleaned.casefold()
        if key in seen:
            continue
        seen.add(key)
        result.append(cleaned)
        if len(result) >= MAX_MUSIC_LIBRARY:
            break
    return result


def sanitize_settings(raw: Any) -> dict[str, Any]:
    """Return a complete, in-range settings dictionary from arbitrary JSON."""
    if not isinstance(raw, dict):
        return copy.deepcopy(DEFAULT_SETTINGS)

    defaults = DEFAULT_SETTINGS
    raw_timing = _section(raw, "timing")
    raw_general = _section(raw, "general")
    raw_audio = _section(raw, "audio")
    raw_window = _section(raw, "window")

    min_interval = _clamped_int(
        raw_timing.get("min_interval_minutes"),
        defaults["timing"]["min_interval_minutes"],
        MIN_INTERVAL_MINUTES,
        MAX_INTERVAL_MINUTES,
    )
    max_interval = _clamped_int(
        raw_timing.get("max_interval_minutes"),
        defaults["timing"]["max_interval_minutes"],
        MIN_INTERVAL_MINUTES,
        MAX_INTERVAL_MINUTES,
    )
    if max_interval < min_interval:
        max_interval = min_interval

    duration = _clamped_int(
        raw_timing.get("display_duration_seconds"),
        defaults["timing"]["display_duration_seconds"],
        MIN_DISPLAY_SECONDS,
        MAX_DISPLAY_SECONDS,
    )

    width = _clamped_int(
        raw_window.get("width"),
        defaults["window"]["width"],
        MIN_WINDOW_WIDTH,
        MAX_WINDOW_WIDTH,
    )
    height = _clamped_int(
        raw_window.get("height"),
        defaults["window"]["height"],
        MIN_WINDOW_HEIGHT,
        MAX_WINDOW_HEIGHT,
    )
    active_page = _clamped_int(
        raw_window.get("active_page"), 0, 0, PAGE_COUNT - 1
    )

    return {
        "version": defaults["version"],
        "notifications_enabled": _bool(
            raw.get("notifications_enabled"), defaults["notifications_enabled"]
        ),
        "timing": {
            "min_interval_minutes": min_interval,
            "max_interval_minutes": max_interval,
            "random_interval": _bool(
                raw_timing.get("random_interval"),
                defaults["timing"]["random_interval"],
            ),
            "display_duration_seconds": duration,
        },
        "general": {
            "start_with_windows": _bool(
                raw_general.get("start_with_windows"),
                defaults["general"]["start_with_windows"],
            ),
            "launch_minimized": _bool(
                raw_general.get("launch_minimized"),
                defaults["general"]["launch_minimized"],
            ),
            "animations_enabled": _bool(
                raw_general.get("animations_enabled"),
                defaults["general"]["animations_enabled"],
            ),
        },
        "audio": {
            "muted": _bool(raw_audio.get("muted"), defaults["audio"]["muted"]),
            "effects_enabled": _bool(
                raw_audio.get("effects_enabled"), defaults["audio"]["effects_enabled"]
            ),
            "music_enabled": _bool(
                raw_audio.get("music_enabled"), defaults["audio"]["music_enabled"]
            ),
            "master_volume": _clamped_int(
                raw_audio.get("master_volume"),
                defaults["audio"]["master_volume"],
                MIN_VOLUME,
                MAX_VOLUME,
            ),
            "effects_volume": _clamped_int(
                raw_audio.get("effects_volume"),
                defaults["audio"]["effects_volume"],
                MIN_VOLUME,
                MAX_VOLUME,
            ),
            "music_volume": _clamped_int(
                raw_audio.get("music_volume"),
                defaults["audio"]["music_volume"],
                MIN_VOLUME,
                MAX_VOLUME,
            ),
            "music_library": _clean_music_library(raw_audio.get("music_library")),
        },
        "window": {
            "x": _optional_int(raw_window.get("x")),
            "y": _optional_int(raw_window.get("y")),
            "width": width,
            "height": height,
            "active_page": active_page,
        },
    }


def _strict_int(value: Any, name: str, low: int, high: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise SettingsError(f"{name} must be a whole number.")
    if not low <= value <= high:
        raise SettingsError(f"{name} must be between {low} and {high}.")
    return value


def _strict_bool(value: Any, name: str) -> bool:
    if not isinstance(value, bool):
        raise SettingsError(f"{name} must be enabled or disabled.")
    return value


class SettingsManager(QObject):
    """Loads, validates, saves and broadcasts local application settings."""

    settingsChanged = Signal(dict)

    def __init__(self, path: Optional[str | Path] = None, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._path = Path(path) if path is not None else paths.settings_file()
        self._data: dict[str, Any] = copy.deepcopy(DEFAULT_SETTINGS)
        self._load_error: Optional[str] = None
        self.load()

    # ------------------------------------------------------------------ io
    @property
    def path(self) -> Path:
        return self._path

    @property
    def load_error(self) -> Optional[str]:
        return self._load_error

    def load(self) -> None:
        """Load settings, repairing missing or corrupted files safely."""
        self._load_error = None
        self._path.parent.mkdir(parents=True, exist_ok=True)

        if not self._path.exists():
            self._data = copy.deepcopy(DEFAULT_SETTINGS)
            self._try_save_defaults()
            return

        try:
            text = self._path.read_text(encoding="utf-8")
            raw = json.loads(text)
            if not isinstance(raw, dict):
                raise ValueError("The settings root must be a JSON object.")
            sanitized = sanitize_settings(raw)
            self._data = sanitized
            if sanitized != raw:
                # Persist repairs/additions so the file stays canonical.
                self._write_to_disk(sanitized)
        except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
            logger.warning("Settings file is unreadable; restoring defaults: %s", exc)
            self._load_error = str(exc)
            self._backup_corrupt_file()
            self._data = copy.deepcopy(DEFAULT_SETTINGS)
            self._try_save_defaults()

    def _try_save_defaults(self) -> None:
        try:
            self._write_to_disk(self._data)
        except SettingsError as exc:  # pragma: no cover - disk permission edge
            logger.error("Could not write default settings: %s", exc)

    def _backup_corrupt_file(self) -> None:
        backup = self._path.with_name(self._path.stem + ".corrupt.json")
        try:
            os.replace(self._path, backup)
        except OSError:
            try:
                backup.write_bytes(self._path.read_bytes())
            except OSError:
                pass

    def _write_to_disk(self, data: dict[str, Any]) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        tmp_name: Optional[str] = None
        try:
            fd, tmp_name = tempfile.mkstemp(
                prefix=self._path.name + ".", suffix=".tmp", dir=str(self._path.parent)
            )
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
                json.dump(data, handle, ensure_ascii=False, indent=2)
                handle.write("\n")
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp_name, self._path)
            tmp_name = None
        except OSError as exc:
            raise SettingsError(f"Could not save settings: {exc}") from exc
        finally:
            if tmp_name:
                try:
                    os.unlink(tmp_name)
                except OSError:
                    pass

    def save(self) -> None:
        """Atomically persist the current settings, raising SettingsError on failure."""
        self._write_to_disk(self._data)

    def _commit(self, candidate: dict[str, Any], *, emit: bool = True) -> None:
        previous = self._data
        self._data = candidate
        try:
            self._write_to_disk(candidate)
        except SettingsError:
            self._data = previous
            raise
        if emit:
            self.settingsChanged.emit(copy.deepcopy(self._data))

    # --------------------------------------------------------------- access
    def as_dict(self) -> dict[str, Any]:
        return copy.deepcopy(self._data)

    def timing(self) -> dict[str, Any]:
        return copy.deepcopy(self._data["timing"])

    def general(self) -> dict[str, Any]:
        return copy.deepcopy(self._data["general"])

    def audio(self) -> dict[str, Any]:
        return copy.deepcopy(self._data["audio"])

    def window(self) -> dict[str, Any]:
        return copy.deepcopy(self._data["window"])

    @property
    def notifications_enabled(self) -> bool:
        return bool(self._data["notifications_enabled"])

    # -------------------------------------------------------------- updates
    def set_notifications_enabled(self, enabled: bool) -> None:
        candidate = copy.deepcopy(self._data)
        candidate["notifications_enabled"] = _strict_bool(enabled, "notifications_enabled")
        self._commit(candidate)

    def set_timing(
        self,
        min_interval_minutes: int,
        max_interval_minutes: int,
        random_interval: bool,
        display_duration_seconds: int,
    ) -> dict[str, Any]:
        min_interval = _strict_int(
            min_interval_minutes, "Minimum interval", MIN_INTERVAL_MINUTES, MAX_INTERVAL_MINUTES
        )
        max_interval = _strict_int(
            max_interval_minutes, "Maximum interval", MIN_INTERVAL_MINUTES, MAX_INTERVAL_MINUTES
        )
        if max_interval < min_interval:
            raise SettingsError("Maximum interval must be at least the minimum interval.")
        duration = _strict_int(
            display_duration_seconds,
            "Notification display duration",
            MIN_DISPLAY_SECONDS,
            MAX_DISPLAY_SECONDS,
        )
        random_enabled = _strict_bool(random_interval, "random_interval")
        candidate = copy.deepcopy(self._data)
        candidate["timing"] = {
            "min_interval_minutes": min_interval,
            "max_interval_minutes": max_interval,
            "random_interval": random_enabled,
            "display_duration_seconds": duration,
        }
        self._commit(candidate)
        return self.timing()

    def set_general(self, **changes: Any) -> dict[str, Any]:
        allowed = {"start_with_windows", "launch_minimized", "animations_enabled"}
        unknown = set(changes) - allowed
        if unknown:
            raise SettingsError(f"Unknown general setting: {sorted(unknown)[0]}")
        candidate = copy.deepcopy(self._data)
        for key, value in changes.items():
            candidate["general"][key] = _strict_bool(value, key)
        self._commit(candidate)
        return self.general()

    def set_audio(self, **changes: Any) -> dict[str, Any]:
        """Validate and persist sound-effect / music preferences.

        Accepted keys: ``muted``, ``effects_enabled``, ``music_enabled``
        (booleans), ``master_volume``, ``effects_volume``, ``music_volume``
        (whole numbers 0..100) and ``music_library`` (list of file paths).
        """
        bool_keys = ("muted", "effects_enabled", "music_enabled")
        volume_labels = {
            "master_volume": "Master volume",
            "effects_volume": "Effects volume",
            "music_volume": "Music volume",
        }
        allowed = set(bool_keys) | set(volume_labels) | {"music_library"}
        unknown = set(changes) - allowed
        if unknown:
            raise SettingsError(f"Unknown audio setting: {sorted(unknown)[0]}")

        candidate = copy.deepcopy(self._data)
        audio = candidate["audio"]
        for key, value in changes.items():
            if key in bool_keys:
                audio[key] = _strict_bool(value, key)
            elif key in volume_labels:
                audio[key] = _strict_int(value, volume_labels[key], MIN_VOLUME, MAX_VOLUME)
            else:
                audio["music_library"] = self._strict_music_library(value)
        self._commit(candidate)
        return self.audio()

    @staticmethod
    def _strict_music_library(value: Any) -> list[str]:
        if not isinstance(value, (list, tuple)):
            raise SettingsError("Music library must be a list of file paths.")
        if len(value) > MAX_MUSIC_LIBRARY:
            raise SettingsError(f"The music library cannot hold more than {MAX_MUSIC_LIBRARY} files.")
        result: list[str] = []
        seen: set[str] = set()
        for item in value:
            if not isinstance(item, str):
                raise SettingsError("Music library entries must be file paths.")
            cleaned = item.strip()
            if not cleaned:
                raise SettingsError("Music library entries cannot be empty.")
            if len(cleaned) > MAX_MUSIC_PATH_LENGTH:
                raise SettingsError(
                    f"Music file paths cannot be longer than {MAX_MUSIC_PATH_LENGTH} characters."
                )
            key = cleaned.casefold()
            if key in seen:
                continue
            seen.add(key)
            result.append(cleaned)
        return result

    def add_music_paths(self, paths_to_add: Iterable[str]) -> list[str]:
        """Append new, non-duplicate paths to the music library and persist."""
        candidate = copy.deepcopy(self._data)
        library: list[str] = list(candidate["audio"]["music_library"])
        seen = {item.casefold() for item in library}
        added: list[str] = []
        for item in paths_to_add:
            if not isinstance(item, str):
                continue
            cleaned = item.strip()
            if not cleaned or len(cleaned) > MAX_MUSIC_PATH_LENGTH:
                continue
            key = cleaned.casefold()
            if key in seen:
                continue
            if len(library) >= MAX_MUSIC_LIBRARY:
                break
            seen.add(key)
            library.append(cleaned)
            added.append(cleaned)
        if added:
            candidate["audio"]["music_library"] = library
            self._commit(candidate)
        return added

    def remove_music_path(self, path: str) -> bool:
        """Remove one path from the music library; returns True when it existed."""
        if not isinstance(path, str):
            raise SettingsError("Music file path must be text.")
        key = path.strip().casefold()
        candidate = copy.deepcopy(self._data)
        library = list(candidate["audio"]["music_library"])
        remaining = [item for item in library if item.strip().casefold() != key]
        if len(remaining) == len(library):
            return False
        candidate["audio"]["music_library"] = remaining
        self._commit(candidate)
        return True

    def set_window_state(
        self,
        *,
        x: Optional[int],
        y: Optional[int],
        width: int,
        height: int,
        active_page: Optional[int] = None,
        emit: bool = False,
    ) -> None:
        candidate = copy.deepcopy(self._data)
        window = candidate["window"]
        window["x"] = _optional_int(x)
        window["y"] = _optional_int(y)
        window["width"] = _clamped_int(width, window["width"], MIN_WINDOW_WIDTH, MAX_WINDOW_WIDTH)
        window["height"] = _clamped_int(height, window["height"], MIN_WINDOW_HEIGHT, MAX_WINDOW_HEIGHT)
        if active_page is not None:
            window["active_page"] = _clamped_int(active_page, 0, 0, PAGE_COUNT - 1)
        self._commit(candidate, emit=emit)

    def reset(self) -> None:
        """Restore every setting to its documented default and save."""
        self._commit(copy.deepcopy(DEFAULT_SETTINGS))
