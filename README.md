# نجسني (NAJASNI)

نجسني is a lightweight, offline Windows desktop companion built with Python + PySide6.
It shows short Egyptian-Arabic reminder messages in a frameless always-on-top
widget near the top of the screen, with a dark-gold control panel, tray icon,
and local message/sound settings.

- Visible app name: **نجسني**
- Internal/package identity: **NAJASNI**
- Version: **1.2.0**
- Platform target: Windows 10/11 (works from source on other desktop OSes for development, but startup integration and packaging are Windows-focused)

## What it does

- Floating reminder widget (frameless, always-on-top, no taskbar entry) with fade/slide animation, close (X), and auto-dismiss.
- Configurable timing: min/max interval, fixed or random interval, display duration.
- Start/Pause/Resume/Show test notification from the control panel or tray.
- Message library (166 Egyptian Arabic messages across 10 categories) with add/edit/delete, per-message enable, per-category enable, filter/search, and restore-defaults.
- Per-message sound: default chime, silent, built-in sounds, or your own local WAV/MP3 file. Preview before saving.
- Audio settings: master mute, notification sounds on/off, random background music on/off, master/effects/music volume, and a local music library (user-added files). No bundled copyrighted music and no online/download APIs.
- Settings persist to JSON. Runs offline.
- Optional Windows startup (current user only, HKCU Run). Never enabled automatically.

## Project layout

```
MORV-NUDGE/
  main.py
  requirements.txt
  README.md
  assets/
    icons/                # app_icon.ico/png, logo.svg, nav_*.svg
    audio/sfx/            # built-in notification sounds (WAV)
  config/                 # local dev defaults (not the packaged user-data location)
  data/
    messages.json         # bundled default message library
  scripts/
    generate_icons.py
    generate_audio_assets.py
    build_exe.ps1         # reproducible PyInstaller build
    NAJASNI.iss           # Inno Setup installer script
  spidy/
    app.py
    core/
      scheduler.py
      settings_manager.py
      message_manager.py
      audio_manager.py
      default_messages.py
    ui/
      main_window.py
      audio_page.py
      messages_page.py
      floating_widget.py
      tray_manager.py
      theme.py
      widgets.py
      settings_dialog.py
    utils/
      paths.py
      migration.py
      startup.py
  tests/
```

## Run from source

```powershell
cd D:\نجسني\MORV-NUDGE
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py
# start minimized to tray:
.\.venv\Scripts\python.exe main.py --minimized
```

## User data location

Normal/dev-packaged runtime user data is stored outside the project/exe folder:

- `%APPDATA%\NAJASNI\config\settings.json`
- `%APPDATA%\NAJASNI\data\messages.json`
- `%APPDATA%\NAJASNI\audio\effects\` (custom imported notification sounds copied here)

The bundled default library ships in `data/messages.json` and is used as a read-only fallback.

For development/testing you can override the data home:

```powershell
$env:NAJASNI_HOME = 'C:\temp\najasni-home'
.\.venv\Scripts\python.exe main.py
```

## Legacy migration (MORV NUDGE -> NAJASNI)

On normal startup (no explicit test paths), نجسني safely migrates legacy MORV NUDGE data:

- Looks for old `config/settings.json` and `data/messages.json` in legacy locations (legacy `MORV_NUDGE_HOME`, old project/exe folders, and old `%APPDATA%`/`%LOCALAPPDATA%` MORV names).
- Copies only those two files into `%APPDATA%\NAJASNI`.
- Never overwrites valid existing NAJASNI data.
- If a target file is corrupt and a valid legacy source exists, the corrupt target is backed up as `*.corrupt.json` before replacement.
- Copies are verified (byte + JSON parse) and written atomically; interrupted runs do not leave partial targets.
- Legacy files are never deleted or modified.
- Startup registry is not auto-enabled; the saved `start_with_windows` preference is preserved in migrated settings.
- If old data is missing/invalid, the app starts normally with defaults.

## Audio notes

- Uses Qt Multimedia (`QMediaPlayer`/`QAudioOutput`) when available.
- Notification sounds: built-in WAVs plus user-selected local `.wav`/`.mp3` files.
- Preview plays even when notification effects are disabled (unless muted).
- Missing/unsupported/moved audio files never crash the app; the UI shows a safe message.
- Music library stores local file paths selected by the user (no copying of large music files). Only one music track plays at a time.
- Qt Multimedia backend support depends on Windows media codecs/backends available on the machine. WAV is the safest built-in format; MP3/music formats depend on installed system codecs/backends.

## Build the Windows EXE (PyInstaller)

Prerequisites: project venv + dependencies + PyInstaller.

```powershell
cd D:\نجسني\MORV-NUDGE
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip install pyinstaller
powershell -ExecutionPolicy Bypass -File .\scripts\build_exe.ps1 -Clean
```

Output:

- `dist\NAJASNI\NAJASNI.exe` (onedir build)

The build script bundles `assets/` and `data/messages.json`, and collects QtMultimedia plugins/DLLs.

## Build the installer (Inno Setup)

Prerequisite: Inno Setup 6 (`ISCC.exe`) installed.

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\build_exe.ps1 -Clean
& 'C:\Users\<you>\AppData\Local\Programs\Inno Setup 6\ISCC.exe' .\scripts\NAJASNI.iss
```

Output:

- `dist\installer\NAJASNI-Setup.exe`

Installer behavior:
- Installs the NAJASNI app.
- Optional Desktop shortcut and Start Menu shortcut.
- Adds normal uninstall entry.
- Uninstall removes installed binaries only; it does **not** delete `%APPDATA%\NAJASNI` user settings/messages/audio imports.
- Uninstall removes `NAJASNI` and legacy `MORV NUDGE` HKCU Run values; it never enables startup.

## Tests

Run the full automated suite:

```powershell
cd D:\نجسني\MORV-NUDGE
$env:PYTHONUTF8='1'
.\.venv\Scripts\python.exe -m compileall spidy
.\.venv\Scripts\python.exe -m unittest discover -s tests -t . -v
```

The suite uses temporary files for settings/messages and fake audio engines; it does not touch real user `%APPDATA%` data.

## Manual smoke checklist

- Launch `dist\NAJASNI\NAJASNI.exe` (or `python main.py`).
- Confirm window title/tray/tooltips show نجسني.
- Start/Pause/Resume/Show test notification.
- Add/edit/delete a message, set a custom sound, preview it.
- Add local music files, Play/Pause/Stop, toggle mute/volumes.
- Close window to tray (if tray available), reopen from tray, Exit from tray.
- Confirm data is created under `%APPDATA%\NAJASNI` (packaged/normal run).
