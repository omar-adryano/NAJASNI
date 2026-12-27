"""Local audio playback: notification sound effects and the user's music library.

Design
------
* Two independent :class:`QtAudioEngine` players wrap ``QMediaPlayer`` +
  ``QAudioOutput`` from PySide6 Qt Multimedia: one for short sound effects
  (and editor previews), one for background music.  There is never more than
  one music player, so two tracks can never overlap: loading a new track first
  stops the current one.
* The user's music files are referenced in place (their paths are stored in
  ``settings.json``); they are never copied, downloaded or bundled.  Built-in
  sound effects are tiny original WAV files generated procedurally by
  ``scripts/generate_audio_assets.py``.  Files the user picks for a message
  (WAV/MP3) are copied into ``%APPDATA%\\NAJASNI\\audio\\effects`` so the
  assignment keeps working even if the original file is moved.
* Missing, empty, unsupported or unreadable files never raise into the UI:
  each operation reports failure through its return value / ``last_error`` and
  logs a warning.

Qt backend limits
-----------------
Playback goes through the Qt Multimedia plugins shipped with PySide6
(``ffmpegmediaplugin`` and ``windowsmediaplugin`` on Windows).  WAV and MP3
are the verified formats across those backends; WMA/M4A/AAC/OGG/FLAC depend on
the codecs installed for the active plugin.  If Qt Multimedia cannot be
initialised (for example on a stripped-down system) the manager still works
in a graceful "unavailable" mode and simply plays nothing.  Volumes are
per-application software attenuation (0..100 master × channel); the OS volume
is never changed.
"""

from __future__ import annotations

import hashlib
import logging
import os
import random
import re
from pathlib import Path
from typing import Any, Callable, Iterable, Optional, Protocol, Sequence

from PySide6.QtCore import QObject, Signal

from spidy.core.settings_manager import (
    MAX_MUSIC_LIBRARY,
    SettingsError,
    SettingsManager,
)
from spidy.utils import paths

logger = logging.getLogger(__name__)

try:  # Qt Multimedia ships with PySide6; guard against stripped installations.
    from PySide6.QtCore import QUrl
    from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer

    QT_MULTIMEDIA_AVAILABLE = True
except Exception as exc:  # pragma: no cover - only on incomplete PySide6 installs
    QUrl = None  # type: ignore[assignment]
    QAudioOutput = None  # type: ignore[assignment]
    QMediaPlayer = None  # type: ignore[assignment]
    QT_MULTIMEDIA_AVAILABLE = False
    logger.warning("Qt Multimedia is not available: %s", exc)

# Verified across both Windows Qt Multimedia plugins (ffmpeg + windowsmedia).
EFFECT_EXTENSIONS: tuple[str, ...] = (".wav", ".mp3")
# Accepted for the music library; actual decoding depends on installed codecs.
SUPPORTED_AUDIO_EXTENSIONS: tuple[str, ...] = (
    ".wav",
    ".mp3",
    ".ogg",
    ".flac",
    ".m4a",
    ".aac",
    ".wma",
)

DEFAULT_SOUND_ID = "builtin:chime"
SILENT_SOUND_ID = "none"

# (sound_id, human label, bundled file name)
BUILTIN_SOUNDS: tuple[tuple[str, str, str], ...] = (
    ("builtin:chime", "Bell chime", "chime.wav"),
    ("builtin:pop", "Soft pop", "pop.wav"),
    ("builtin:ding", "Bright ding", "ding.wav"),
    ("builtin:alert", "Gentle alert", "alert.wav"),
)

MUSIC_STOPPED = "stopped"
MUSIC_PLAYING = "playing"
MUSIC_PAUSED = "paused"

_CUSTOM_TOKEN_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,100}$")
_HASH_SUFFIX_PATTERN = re.compile(r"-[0-9a-f]{8}$")


class AudioError(RuntimeError):
    """Raised when a user-chosen sound file cannot be imported."""


# ------------------------------------------------------------------ engines
class QtAudioEngine(QObject):
    """Thin wrapper around one ``QMediaPlayer`` + ``QAudioOutput`` pair."""

    stateChanged = Signal(str)
    errorOccurred = Signal(str)
    endReached = Signal()

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._player: Any = None
        self._output: Any = None
        self._volume = 1.0
        self.available = False
        if QT_MULTIMEDIA_AVAILABLE:
            try:
                self._player = QMediaPlayer(self)
                self._output = QAudioOutput(self)
                self._player.setAudioOutput(self._output)
                self._player.playbackStateChanged.connect(self._on_state_changed)
                self._player.mediaStatusChanged.connect(self._on_media_status)
                self._player.errorOccurred.connect(self._on_error)
                self._output.setVolume(self._volume)
                self.available = True
            except Exception as exc:  # pragma: no cover - unusual Qt failure
                logger.warning("Could not initialise Qt audio engine: %s", exc)
                self._player = None
                self._output = None
                self.available = False

    # -- Qt signal adapters ---------------------------------------------
    @staticmethod
    def _state_name(state: Any) -> str:
        if QMediaPlayer is None:
            return MUSIC_STOPPED
        if state == QMediaPlayer.PlaybackState.PlayingState:
            return MUSIC_PLAYING
        if state == QMediaPlayer.PlaybackState.PausedState:
            return MUSIC_PAUSED
        return MUSIC_STOPPED

    def _on_state_changed(self, state: Any) -> None:
        self.stateChanged.emit(self._state_name(state))

    def _on_media_status(self, status: Any) -> None:
        if QMediaPlayer is not None and status == QMediaPlayer.MediaStatus.EndOfMedia:
            self.endReached.emit()

    def _on_error(self, error: Any, error_string: str = "") -> None:
        if QMediaPlayer is not None and error == QMediaPlayer.Error.NoError:
            return
        self.errorOccurred.emit(error_string or f"Qt Multimedia error ({error})")

    # -- engine API ------------------------------------------------------
    @property
    def state(self) -> str:
        if self._player is None:
            return MUSIC_STOPPED
        return self._state_name(self._player.playbackState())

    def set_source(self, path: Path) -> None:
        if self._player is None:
            return
        self._player.stop()
        self._player.setSource(QUrl.fromLocalFile(str(Path(path).resolve())))

    def play(self) -> None:
        if self._player is not None:
            self._player.play()

    def pause(self) -> None:
        if self._player is not None:
            self._player.pause()

    def stop(self) -> None:
        if self._player is not None:
            self._player.stop()

    def set_volume(self, volume: float) -> None:
        self._volume = max(0.0, min(1.0, float(volume)))
        if self._output is not None:
            self._output.setVolume(self._volume)

    def shutdown(self) -> None:
        if self._player is not None:
            try:
                self._player.stop()
                self._player.setSource(QUrl())
            except Exception:  # pragma: no cover - defensive during teardown
                pass


class AudioEngine(Protocol):
    """Minimal player interface; tests substitute an in-memory fake."""

    stateChanged: Any
    errorOccurred: Any
    endReached: Any

    def set_source(self, path: Path) -> None: ...
    def play(self) -> None: ...
    def pause(self) -> None: ...
    def stop(self) -> None: ...
    def set_volume(self, volume: float) -> None: ...
    def shutdown(self) -> None: ...


# ------------------------------------------------------------------ helpers
def _file_status(path: Path, extensions: Sequence[str]) -> str:
    """Return ``ok``, ``missing``, ``unsupported`` or ``empty`` for a local file."""
    try:
        if not path.exists() or not path.is_file():
            return "missing"
        if path.suffix.lower() not in extensions:
            return "unsupported"
        if path.stat().st_size <= 0:
            return "empty"
    except OSError:
        return "missing"
    return "ok"


def _slugify(text: str) -> str:
    slug = re.sub(r"[^A-Za-z0-9_-]+", "-", text).strip("-_")
    slug = re.sub(r"-{2,}", "-", slug)
    return slug[:32]


# ------------------------------------------------------------------ manager
class AudioManager(QObject):
    """Coordinates sound effects, previews and random music playback."""

    musicStateChanged = Signal(str)
    musicTrackChanged = Signal(str)
    audioError = Signal(str)

    def __init__(
        self,
        settings: SettingsManager,
        *,
        engine_factory: Optional[Callable[[], Any]] = None,
        rng: Optional[random.Random] = None,
        sounds_dir: Optional[str | Path] = None,
        effects_dir: Optional[str | Path] = None,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self._settings = settings
        self._engine_factory = engine_factory or (lambda: QtAudioEngine())
        self._rng = rng or random.Random()
        self._sounds_dir = (
            Path(sounds_dir) if sounds_dir is not None else paths.sounds_dir()
        )
        self._effects_dir = (
            Path(effects_dir) if effects_dir is not None else paths.effects_dir()
        )
        self._effects: Any = self._engine_factory()
        self._music: Any = self._engine_factory()
        self._effects_state = MUSIC_STOPPED
        self._music_state = MUSIC_STOPPED
        self._current_track: Optional[Path] = None
        self._stop_requested = False
        self._switching = False
        self._last_error = ""
        self._shutdown = False

        self._effects.stateChanged.connect(self._on_effects_state)
        self._effects.errorOccurred.connect(
            lambda message: self._handle_engine_error("effects", message)
        )
        self._music.stateChanged.connect(self._on_music_state)
        self._music.errorOccurred.connect(
            lambda message: self._handle_engine_error("music", message)
        )
        self._music.endReached.connect(self._on_music_end)
        self.apply_settings()

    # ------------------------------------------------------------ settings
    def apply_settings(self) -> None:
        """Push persisted volume/mute/enable settings into the players."""
        audio = self._settings.audio()
        self._effects.set_volume(self.effective_volume("effects"))
        self._music.set_volume(self.effective_volume("music"))
        if audio.get("muted") and self._effects_state == MUSIC_PLAYING:
            self._stop_effect_engine()
        if not audio.get("music_enabled") and (
            self._music_state != MUSIC_STOPPED or self._current_track is not None
        ):
            self._stop_music_playback()

    def effective_volume(self, channel: str) -> float:
        """Effective 0.0..1.0 volume for ``effects`` or ``music`` after mute/master."""
        audio = self._settings.audio()
        if audio.get("muted"):
            return 0.0
        master = float(audio.get("master_volume", 100)) / 100.0
        specific = float(audio.get(f"{channel}_volume", 100)) / 100.0
        return max(0.0, min(1.0, master * specific))

    @property
    def last_error(self) -> str:
        return self._last_error

    # ------------------------------------------------------------- effects
    def builtin_sounds(self) -> list[dict[str, str]]:
        return [
            {"id": sound_id, "label": label, "kind": "builtin"}
            for sound_id, label, _filename in BUILTIN_SOUNDS
        ]

    def custom_sounds(self) -> list[dict[str, str]]:
        """User-imported effects found in the writable effects directory."""
        result: list[dict[str, str]] = []
        if not self._effects_dir.is_dir():
            return result
        try:
            entries = sorted(self._effects_dir.iterdir(), key=lambda p: p.name.casefold())
        except OSError:
            return result
        for path in entries:
            if _file_status(path, EFFECT_EXTENSIONS) != "ok":
                continue
            label = _HASH_SUFFIX_PATTERN.sub("", path.stem) or path.stem
            result.append(
                {"id": f"custom:{path.name}", "label": label, "kind": "custom"}
            )
        return result

    def available_sounds(self) -> list[dict[str, str]]:
        return self.builtin_sounds() + self.custom_sounds()

    def describe_sound(self, sound_id: Optional[str]) -> str:
        """Human-friendly label for a message's ``sound_id`` (never raises)."""
        if sound_id is None or not str(sound_id).strip():
            return "Default chime"
        cleaned = str(sound_id).strip()
        if cleaned.casefold() == SILENT_SOUND_ID:
            return "Silent"
        if cleaned.startswith("builtin:"):
            for builtin_id, label, _filename in BUILTIN_SOUNDS:
                if builtin_id == cleaned:
                    return label
            return "Unknown sound"
        if cleaned.startswith("custom:"):
            token = cleaned[len("custom:") :]
            label = _HASH_SUFFIX_PATTERN.sub("", Path(token).stem) or Path(token).stem
            return label or "Custom sound"
        return Path(cleaned).stem or "Custom sound"

    def resolve_effect(self, sound_id: Optional[str]) -> tuple[Optional[Path], str]:
        """Map a ``sound_id`` to a playable path.

        Returns ``(path, status)`` where status is ``ok``, ``silent``,
        ``missing`` or ``unsupported``.  ``None``/empty selects the default
        chime; ``none`` selects silence explicitly.
        """
        cleaned = str(sound_id).strip() if sound_id is not None else ""
        if not cleaned:
            cleaned = DEFAULT_SOUND_ID
        if cleaned.casefold() == SILENT_SOUND_ID:
            return None, "silent"

        if cleaned.startswith("builtin:"):
            match = next(
                (item for item in BUILTIN_SOUNDS if item[0] == cleaned), None
            )
            if match is None:
                return None, "missing"
            path = self._sounds_dir / match[2]
            status = _file_status(path, EFFECT_EXTENSIONS)
            return (path, "ok") if status == "ok" else (None, "missing")

        if cleaned.startswith("custom:"):
            token = cleaned[len("custom:") :]
            if (
                not token
                or ".." in token
                or not _CUSTOM_TOKEN_PATTERN.match(token)
                or Path(token).name != token
            ):
                return None, "missing"
            path = self._effects_dir / token
            status = _file_status(path, EFFECT_EXTENSIONS)
            if status == "ok":
                return path, "ok"
            return None, ("unsupported" if status == "unsupported" else "missing")

        # Legacy/external reference: an absolute path or a path relative to the bundle.
        candidate = Path(cleaned).expanduser()
        if not candidate.is_absolute():
            candidate = paths.bundle_dir() / candidate
        status = _file_status(candidate, EFFECT_EXTENSIONS)
        if status == "ok":
            return candidate, "ok"
        return None, ("unsupported" if status == "unsupported" else "missing")

    def import_effect(self, source: str | Path) -> str:
        """Copy a user-picked WAV/MP3 into the app data folder; return its sound_id."""
        src = Path(source).expanduser()
        status = _file_status(src, EFFECT_EXTENSIONS)
        if status == "missing":
            raise AudioError("That sound file could not be found.")
        if status == "unsupported":
            raise AudioError("Unsupported sound format. Choose a WAV or MP3 file.")
        if status == "empty":
            raise AudioError("That sound file is empty.")
        try:
            data = src.read_bytes()
        except OSError as exc:
            raise AudioError(f"Could not read that sound file: {exc}") from exc
        if not data:
            raise AudioError("That sound file is empty.")

        digest = hashlib.sha1(data).hexdigest()[:8]
        slug = _slugify(src.stem) or "sound"
        filename = f"{slug}-{digest}{src.suffix.lower()}"
        dest = self._effects_dir / filename
        try:
            existing_ok = False
            if dest.exists() and dest.is_file() and dest.stat().st_size == len(data):
                existing_ok = dest.read_bytes() == data
            if not existing_ok:
                self._effects_dir.mkdir(parents=True, exist_ok=True)
                temp = dest.with_name(dest.name + ".tmp")
                with open(temp, "wb") as handle:
                    handle.write(data)
                    handle.flush()
                    os.fsync(handle.fileno())
                os.replace(temp, dest)
        except OSError as exc:
            try:
                temp = dest.with_name(dest.name + ".tmp")
                if temp.exists():
                    temp.unlink()
            except OSError:
                pass
            raise AudioError(f"Could not import that sound file: {exc}") from exc
        return f"custom:{filename}"

    def play_notification_effect(self, sound_id: Optional[str] = None) -> bool:
        """Play the effect assigned to a message; no-op when muted/disabled/silent."""
        audio = self._settings.audio()
        if audio.get("muted") or not audio.get("effects_enabled"):
            return False
        path, status = self.resolve_effect(sound_id)
        if status != "ok" or path is None:
            if status in ("missing", "unsupported"):
                # Graceful fallback: a deleted/moved custom file (or unknown
                # id) never blocks the notification or spams an error toast;
                # fall back to the built-in default chime when available.
                self._last_error = (
                    f"Sound file is missing or unsupported for {self.describe_sound(sound_id)!r}."
                )
                logger.warning("Audio: %s Falling back to the default chime.", self._last_error)
                fallback, fallback_status = self.resolve_effect(DEFAULT_SOUND_ID)
                if fallback_status == "ok" and fallback is not None:
                    return self._play_effect(fallback)
            return False
        return self._play_effect(path)

    def preview_effect(self, sound_id: Optional[str] = None) -> tuple[bool, str]:
        """Preview button handler: ignores effects on/off, honours silence/mute."""
        cleaned = str(sound_id).strip() if sound_id is not None else ""
        if cleaned.casefold() == SILENT_SOUND_ID:
            return False, "This message is set to silent."
        path, status = self.resolve_effect(sound_id)
        if status == "silent":
            return False, "This message is set to silent."
        if status != "ok" or path is None:
            self._record_error("That sound file is missing or unsupported.")
            return False, "That sound file is missing or unsupported."
        if self._settings.audio().get("muted"):
            return False, "Sound is muted — unmute to preview."
        if not self._play_effect(path):
            return False, "Audio preview is not available right now."
        return True, f"Playing preview: {self.describe_sound(sound_id)}"

    def stop_effect(self) -> None:
        self._stop_effect_engine()

    def _play_effect(self, path: Path) -> bool:
        try:
            # Reuse one player: the new effect replaces (stops) any previous one.
            self._effects.stop()
            self._effects.set_source(path)
            self._effects.set_volume(self.effective_volume("effects"))
            self._effects.play()
            return True
        except Exception as exc:  # pragma: no cover - backend safety net
            self._record_error(f"Could not play sound effect: {exc}")
            return False

    def _stop_effect_engine(self) -> None:
        try:
            self._effects.stop()
        except Exception:  # pragma: no cover - defensive
            pass
        if self._effects_state != MUSIC_STOPPED:
            self._effects_state = MUSIC_STOPPED
            self._on_effects_state(MUSIC_STOPPED, force=True)

    def _on_effects_state(self, state: str, force: bool = False) -> None:
        if state not in (MUSIC_STOPPED, MUSIC_PLAYING, MUSIC_PAUSED):
            return
        if not force and state == self._effects_state:
            return
        self._effects_state = state

    @property
    def effects_playing(self) -> bool:
        return self._effects_state == MUSIC_PLAYING

    # --------------------------------------------------------------- music
    def music_library(self) -> list[str]:
        return list(self._settings.audio().get("music_library", []))

    def music_entry_status(self, path_text: str) -> str:
        """Status of one library entry: ok, missing, unsupported or empty."""
        return _file_status(Path(path_text).expanduser(), SUPPORTED_AUDIO_EXTENSIONS)

    def playable_music(self) -> list[Path]:
        """Existing, non-empty, supported files from the persisted library."""
        result: list[Path] = []
        for item in self.music_library():
            path = Path(item).expanduser()
            if _file_status(path, SUPPORTED_AUDIO_EXTENSIONS) == "ok":
                result.append(path)
        return result

    def add_music_files(
        self, paths_to_add: Iterable[str | Path]
    ) -> tuple[list[str], list[str]]:
        """Validate and persist new music files.

        Returns ``(added_paths, rejected_messages)``.  Files are referenced in
        place and never modified or deleted.
        """
        added: list[str] = []
        rejected: list[str] = []
        library = self.music_library()
        known = {item.strip().casefold() for item in library}
        for raw in paths_to_add:
            path = Path(str(raw)).expanduser()
            label = path.name or str(raw)
            status = _file_status(path, SUPPORTED_AUDIO_EXTENSIONS)
            if status == "missing":
                rejected.append(f"{label}: file not found")
                continue
            if status == "unsupported":
                rejected.append(f"{label}: unsupported audio format")
                continue
            if status == "empty":
                rejected.append(f"{label}: file is empty")
                continue
            try:
                resolved = str(path.resolve())
            except OSError:
                rejected.append(f"{label}: file not found")
                continue
            key = resolved.casefold()
            if key in known:
                rejected.append(f"{label}: already in your library")
                continue
            if len(library) + len(added) >= MAX_MUSIC_LIBRARY:
                rejected.append(f"{label}: music library is full")
                continue
            known.add(key)
            added.append(resolved)

        if added:
            try:
                persisted = self._settings.add_music_paths(added)
            except SettingsError as exc:
                self._record_error(str(exc))
                return [], rejected + [str(exc)]
            if len(persisted) != len(added):
                # Defensive: settings de-duplicated something we missed.
                persisted_keys = {p.casefold() for p in persisted}
                added = [p for p in added if p.casefold() in persisted_keys]
        return added, rejected

    def remove_music_file(self, path: str) -> bool:
        """Remove a library entry (never deletes the file on disk)."""
        key = str(path).strip().casefold()
        library = self.music_library()
        remaining = [item for item in library if item.strip().casefold() != key]
        if len(remaining) == len(library):
            return False
        current_key = str(self._current_track).casefold() if self._current_track else ""
        if current_key and (current_key == key or str(Path(key)) == current_key):
            self.stop_music()
        changes: dict[str, Any] = {"music_library": remaining}
        if not remaining and self._settings.audio().get("music_enabled"):
            changes["music_enabled"] = False
            self._stop_music_playback()
        self._settings.set_audio(**changes)
        return True

    def play_random_music(self, *, exclude_current: bool = True) -> Optional[Path]:
        """Start a random track from the user's library, replacing any current one."""
        if not self._settings.audio().get("music_enabled"):
            self._record_error("Music is turned off.")
            return None
        pool = self.playable_music()
        if not pool:
            if self.music_library():
                message = (
                    "No playable music files were found — they may have been moved or deleted."
                )
            else:
                message = "Your music library is empty. Add a few of your own music files first."
            self._stop_music_playback()
            self._record_error(message)
            return None

        current_key = ""
        if self._current_track is not None:
            try:
                current_key = str(self._current_track.resolve()).casefold()
            except OSError:
                current_key = str(self._current_track).casefold()
        choices = pool
        if exclude_current and current_key:
            filtered = []
            for path in pool:
                try:
                    key = str(path.resolve()).casefold()
                except OSError:
                    key = str(path).casefold()
                if key != current_key:
                    filtered.append(path)
            if filtered:
                choices = filtered

        chosen = self._rng.choice(choices)
        return chosen if self.play_music(chosen) else None

    def play_music(self, path: str | Path) -> bool:
        """Play one specific track; stops any previous track first."""
        if not self._settings.audio().get("music_enabled"):
            self._record_error("Music is turned off.")
            return False
        track = Path(path).expanduser()
        status = _file_status(track, SUPPORTED_AUDIO_EXTENSIONS)
        if status != "ok":
            self._record_error("That music file is missing, empty or unsupported.")
            return False
        try:
            track = track.resolve()
        except OSError:
            pass
        self._switching = True
        try:
            # One music player only: stop the old track before loading the new one.
            self._music.stop()
            self._music.set_source(track)
            self._music.set_volume(self.effective_volume("music"))
            self._current_track = track
            self._stop_requested = False
            self._music.play()
        except Exception as exc:  # pragma: no cover - backend safety net
            self._current_track = None
            self._set_music_state(MUSIC_STOPPED)
            self.musicTrackChanged.emit("")
            self._record_error(f"Could not play that music file: {exc}")
            return False
        finally:
            self._switching = False
        self._set_music_state(MUSIC_PLAYING)
        self.musicTrackChanged.emit(self.current_track_name or "")
        self._last_error = ""
        return True

    def pause_music(self) -> bool:
        if self._music_state != MUSIC_PLAYING or self._current_track is None:
            return False
        try:
            self._music.pause()
        except Exception as exc:  # pragma: no cover - backend safety net
            self._record_error(f"Could not pause music: {exc}")
            return False
        self._set_music_state(MUSIC_PAUSED)
        return True

    def resume_music(self) -> bool:
        if self._music_state != MUSIC_PAUSED or self._current_track is None:
            return False
        if not self._settings.audio().get("music_enabled"):
            return False
        try:
            self._music.set_volume(self.effective_volume("music"))
            self._stop_requested = False
            self._music.play()
        except Exception as exc:  # pragma: no cover - backend safety net
            self._record_error(f"Could not resume music: {exc}")
            return False
        self._set_music_state(MUSIC_PLAYING)
        return True

    def stop_music(self) -> None:
        self._stop_music_playback()

    def start_music_if_enabled(self) -> bool:
        """Auto-start setting used at launch: play random music when enabled."""
        audio = self._settings.audio()
        if not audio.get("music_enabled"):
            return False
        if self._music_state in (MUSIC_PLAYING, MUSIC_PAUSED):
            return True
        return self.play_random_music() is not None

    def _stop_music_playback(self) -> None:
        was_active = (
            self._music_state != MUSIC_STOPPED
            or self._current_track is not None
        )
        self._stop_requested = True
        self._switching = True
        try:
            self._music.stop()
        except Exception:  # pragma: no cover - defensive
            pass
        finally:
            self._switching = False
        had_track = self._current_track is not None
        self._current_track = None
        self._set_music_state(MUSIC_STOPPED)
        if had_track or was_active:
            self.musicTrackChanged.emit("")

    def _set_music_state(self, state: str) -> None:
        if state == self._music_state:
            return
        self._music_state = state
        self.musicStateChanged.emit(state)

    def _on_music_state(self, state: str) -> None:
        if self._switching:
            return
        if state not in (MUSIC_STOPPED, MUSIC_PLAYING, MUSIC_PAUSED):
            return
        if state == MUSIC_STOPPED and self._current_track is not None and not self._stop_requested:
            # The engine stopped on its own (for example EndOfMedia delivered
            # before the status signal, or a device change).  _on_music_end
            # advances to the next random track when appropriate.
            self._set_music_state(MUSIC_STOPPED)
            return
        self._set_music_state(state)

    def _on_music_end(self) -> None:
        if self._switching or self._stop_requested:
            return
        if self._current_track is None:
            return
        if not self._settings.audio().get("music_enabled"):
            self._stop_music_playback()
            return
        logger.debug("Music track ended; playing the next random track")
        self.play_random_music()

    # ------------------------------------------------------------- errors
    def _record_error(self, message: str) -> None:
        self._last_error = str(message)
        logger.warning("Audio: %s", self._last_error)
        self.audioError.emit(self._last_error)

    def _handle_engine_error(self, channel: str, message: str) -> None:
        text = message or f"{channel} playback error"
        self._last_error = str(text)
        logger.warning("Audio %s engine error: %s", channel, text)
        if channel == "music" and not self._switching:
            self._current_track = None
            self._set_music_state(MUSIC_STOPPED)
            self.musicTrackChanged.emit("")
        self.audioError.emit(self._last_error)

    # ------------------------------------------------------------ state API
    @property
    def music_state(self) -> str:
        return self._music_state

    @property
    def current_track(self) -> Optional[Path]:
        return self._current_track

    @property
    def current_track_name(self) -> str:
        return self._current_track.name if self._current_track is not None else ""

    @property
    def music_playing(self) -> bool:
        return self._music_state == MUSIC_PLAYING

    # -------------------------------------------------------------- cleanup
    def shutdown(self) -> None:
        """Stop and release both players; idempotent."""
        if self._shutdown:
            return
        self._shutdown = True
        self._stop_requested = True
        self._switching = True
        for engine in (self._effects, self._music):
            try:
                engine.stop()
            except Exception:  # pragma: no cover - defensive teardown
                pass
            try:
                engine.shutdown()
            except Exception:  # pragma: no cover - defensive teardown
                pass
        self._current_track = None
        self._music_state = MUSIC_STOPPED
        self._effects_state = MUSIC_STOPPED
