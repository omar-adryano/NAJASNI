"""Optional per-user Windows startup registration.

The application writes a single value under
``HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run``.  No administrator
rights are required and the fixed value name guarantees that repeated toggles
never create duplicate entries.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from typing import Callable, Optional

from spidy.utils import paths

try:  # pragma: no cover - the application targets Windows
    import winreg
except ImportError:  # pragma: no cover - non-Windows development environments
    winreg = None  # type: ignore[assignment]

IS_WINDOWS = sys.platform == "win32" and winreg is not None

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
# Internal identity (ASCII) so the registry value is stable across releases.
STARTUP_VALUE_NAME = paths.APP_ID
# Older "MORV NUDGE" releases used a differently named value.  The app never
# adds or rewrites those entries; it only removes them when explicitly asked
# (for example after successfully enabling the new value, or on uninstall).
LEGACY_STARTUP_VALUE_NAMES: tuple[str, ...] = (paths.LEGACY_APP_NAME,)


class StartupError(RuntimeError):
    """Raised when the startup entry cannot be read or updated."""


def build_launch_command(
    *,
    executable: Optional[str | Path] = None,
    main_script: Optional[str | Path] = None,
    frozen: Optional[bool] = None,
    extra_args: Optional[list[str]] = None,
) -> str:
    """Return a correctly quoted command line for the startup entry.

    Development builds launch ``pythonw.exe`` (no console window) with
    ``main.py``.  Packaged builds launch the executable directly.  Paths with
    spaces are quoted by ``subprocess.list2cmdline``.
    """
    is_frozen_build = paths.is_frozen() if frozen is None else frozen
    args = list(extra_args or [])

    if is_frozen_build:
        exe = Path(executable) if executable is not None else Path(sys.executable)
        return subprocess.list2cmdline([str(exe.resolve()), *args])

    exe = Path(executable) if executable is not None else Path(sys.executable)
    # Prefer the windowless interpreter that sits beside python.exe.
    pythonw = exe.with_name("pythonw.exe")
    if pythonw.exists():
        exe = pythonw
    script = Path(main_script) if main_script is not None else paths.main_script()
    return subprocess.list2cmdline([str(exe.resolve()), str(script.resolve()), *args])


class StartupManager:
    """Read and update the per-user startup entry."""

    def __init__(
        self,
        *,
        value_name: str = STARTUP_VALUE_NAME,
        run_key: str = RUN_KEY,
        hive: Optional[object] = None,
        command_builder: Optional[Callable[[], str]] = None,
    ) -> None:
        self.value_name = (
            f"{STARTUP_VALUE_NAME}_PORTABLE"
            if paths.is_portable() and value_name == STARTUP_VALUE_NAME
            else value_name
        )
        self.run_key = run_key
        self.hive = winreg.HKEY_CURRENT_USER if hive is None and winreg else hive
        self._command_builder = command_builder

    # -- helpers ---------------------------------------------------------
    @staticmethod
    def _require_windows() -> None:
        if not IS_WINDOWS or winreg is None:
            raise StartupError("Start with Windows is only available on Windows.")

    def command(self) -> str:
        if self._command_builder is not None:
            return self._command_builder()
        return build_launch_command()

    def get_command(self) -> Optional[str]:
        """Return the registered command, or None when no entry exists."""
        if not IS_WINDOWS or winreg is None:
            return None
        try:
            with winreg.OpenKey(self.hive, self.run_key, 0, winreg.KEY_QUERY_VALUE) as key:
                value, _value_type = winreg.QueryValueEx(key, self.value_name)
        except FileNotFoundError:
            return None
        except OSError as exc:
            raise StartupError(f"Could not read the startup entry: {exc}") from exc
        return str(value) if value else None

    def is_enabled(self) -> bool:
        try:
            return bool(self.get_command())
        except StartupError:
            return False

    def is_current(self) -> bool:
        """True when the entry exists and already points at this launch command."""
        try:
            existing = self.get_command()
        except StartupError:
            return False
        return bool(existing) and existing == self.command()

    def enable(self) -> None:
        """Create or refresh the single startup value."""
        self._require_windows()
        assert winreg is not None
        command = self.command()
        try:
            with winreg.CreateKeyEx(self.hive, self.run_key, 0, winreg.KEY_SET_VALUE) as key:
                winreg.SetValueEx(key, self.value_name, 0, winreg.REG_SZ, command)
        except OSError as exc:
            raise StartupError(f"Could not enable Start with Windows: {exc}") from exc

    def disable(self) -> None:
        """Remove the startup value.  Missing values are treated as success."""
        self._require_windows()
        assert winreg is not None
        try:
            with winreg.OpenKey(self.hive, self.run_key, 0, winreg.KEY_SET_VALUE) as key:
                winreg.DeleteValue(key, self.value_name)
        except FileNotFoundError:
            return
        except OSError as exc:
            raise StartupError(f"Could not disable Start with Windows: {exc}") from exc

    def sync(self, enabled: bool) -> None:
        """Make the registry entry match the persisted preference."""
        if enabled:
            self.enable()
        else:
            self.disable()

    def remove_legacy_entries(self) -> list[str]:
        """Delete leftover ``MORV NUDGE`` startup values for this user.

        Called only after the new ``NAJASNI`` value has been written (or
        during uninstall).  Missing values are ignored; returns the names that
        were actually removed.
        """
        if not IS_WINDOWS or winreg is None:
            return []
        removed: list[str] = []
        for legacy_name in LEGACY_STARTUP_VALUE_NAMES:
            if not legacy_name or legacy_name == self.value_name:
                continue
            try:
                with winreg.OpenKey(self.hive, self.run_key, 0, winreg.KEY_SET_VALUE) as key:
                    winreg.DeleteValue(key, legacy_name)
                removed.append(legacy_name)
            except FileNotFoundError:
                continue
            except OSError as exc:
                import logging

                logging.getLogger(__name__).warning(
                    "Could not remove legacy startup value %r: %s", legacy_name, exc
                )
        return removed
