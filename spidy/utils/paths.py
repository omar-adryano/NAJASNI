"""Filesystem locations for نجسني (internal identity ``NAJASNI``).

Visible branding
----------------
``APP_NAME`` is the user-facing Arabic name (``نجسني``).  ``APP_ID`` /
``APP_SLUG`` hold the ASCII internal identity (``NAJASNI``) used for folder
names, executable names, registry value names, single-instance endpoints and
installer metadata.

Writable data
-------------
User configuration and data always live outside the application folder, in
``%APPDATA%\\NAJASNI`` on Windows (``~/AppData/Roaming/NAJASNI`` as a
fallback).  Development runs use the same location so behaviour matches the
packaged build.  Set ``NAJASNI_HOME`` to relocate writable config/data (useful
for portable setups and automated tests).

Bundled resources
-----------------
Read-only resources (icons, generated sound effects, default messages) live
next to the source in development and in ``sys._MEIPASS`` (PyInstaller
one-file) or ``_internal`` (PyInstaller one-dir) when frozen.  When the user
has not created a local ``data/messages.json`` yet, the bundled copy is used
as a read-only fallback.

Legacy data
-----------
Earlier versions were released as ``MORV NUDGE`` and stored their files next
to the project or executable.  :mod:`spidy.utils.migration` detects those old
locations and copies settings/messages into the new home without ever
deleting or overwriting valid user data.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

# ------------------------------------------------------------- visible brand
APP_NAME = "نجسني"

# ------------------------------------------------------------ internal brand
APP_ID = "NAJASNI"
APP_SLUG = "NAJASNI"
EXECUTABLE_NAME = "NAJASNI"
APP_VERSION = "1.2.0"
COMPANY_NAME = "NAJASNI"
HOME_ENV_VAR = "NAJASNI_HOME"

# ------------------------------------------------------------- legacy brand
LEGACY_APP_NAME = "MORV NUDGE"
LEGACY_APP_SLUG = "MORV-NUDGE"
LEGACY_HOME_ENV_VAR = "MORV_NUDGE_HOME"
LEGACY_APP_IDS = ("MORV NUDGE", "MORV-NUDGE", "MORV_NUDGE")


def is_frozen() -> bool:
    """Return True when running from a PyInstaller executable."""
    return bool(getattr(sys, "frozen", False))


def is_portable() -> bool:
    """Portable builds carry a marker beside the executable."""
    if not is_frozen():
        return False
    return (Path(sys.executable).resolve().parent / "portable.flag").is_file()


def instance_id() -> str:
    """Keep a portable copy independent from an installed copy."""
    return f"{APP_ID}_PORTABLE" if is_portable() else APP_ID


def bundle_dir() -> Path:
    """Directory containing bundled read-only resources."""
    if is_frozen():
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            return Path(meipass).resolve()
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[2]


def roaming_appdata() -> Path:
    """Per-user roaming application data root (``%APPDATA%`` on Windows)."""
    override = os.environ.get("APPDATA", "").strip()
    if override:
        return Path(override)
    return Path.home() / "AppData" / "Roaming"


def local_appdata() -> Path:
    """Per-user local application data root (``%LOCALAPPDATA%`` on Windows)."""
    override = os.environ.get("LOCALAPPDATA", "").strip()
    if override:
        return Path(override)
    return Path.home() / "AppData" / "Local"


def app_data_dir() -> Path:
    """Directory for writable configuration and data (outside the app folder)."""
    override = os.environ.get(HOME_ENV_VAR, "").strip()
    if override:
        return Path(override).expanduser().resolve()
    if is_portable():
        return Path(sys.executable).resolve().parent / "UserData"
    return (roaming_appdata() / APP_ID).resolve()


def config_dir() -> Path:
    return app_data_dir() / "config"


def settings_file() -> Path:
    return config_dir() / "settings.json"


def data_dir() -> Path:
    return app_data_dir() / "data"


def messages_file() -> Path:
    """Prefer a local mutable message library, falling back to the bundle."""
    primary = data_dir() / "messages.json"
    if primary.exists():
        return primary
    bundled = bundle_dir() / "data" / "messages.json"
    if bundled.exists():
        return bundled
    return primary


def assets_dir() -> Path:
    return bundle_dir() / "assets"


def icon_path(name: str = "app_icon.ico") -> Path:
    return assets_dir() / "icons" / name


def sounds_dir() -> Path:
    """Bundled, original sound effects shipped with the application."""
    return assets_dir() / "audio" / "sfx"


def audio_data_dir() -> Path:
    """Writable audio home for user-imported sound effects."""
    return app_data_dir() / "audio"


def effects_dir() -> Path:
    """Directory containing sound effects imported by the user."""
    return audio_data_dir() / "effects"


def main_script() -> Path:
    """The Python entry point used for the Windows startup command."""
    return bundle_dir() / "main.py"


def ensure_parent(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
