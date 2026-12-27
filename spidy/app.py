"""Application entry point, single-instance guard and controller wiring."""

from __future__ import annotations

import argparse
import getpass
import hashlib
import logging
import sys
import tempfile
from pathlib import Path
from typing import Any, Callable, Optional

from PySide6.QtCore import QLockFile, QObject, Qt, Signal
from PySide6.QtGui import QColor, QGuiApplication, QPalette
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication, QMessageBox

from spidy.core.audio_manager import AudioManager
from spidy.core.message_manager import MessageError, MessageManager
from spidy.core.scheduler import NotificationScheduler
from spidy.core.settings_manager import SettingsError, SettingsManager
from spidy.ui import theme
from spidy.ui.floating_widget import FloatingWidget
from spidy.ui.main_window import MainWindow
from spidy.ui.tray_manager import TrayManager
from spidy.utils import migration, paths
from spidy.utils.startup import IS_WINDOWS, StartupError, StartupManager

logger = logging.getLogger(__name__)

_UNSET = object()


# ----------------------------------------------------------- single instance
class SingleInstance(QObject):
    """Prevents duplicate instances and forwards "show" to the primary one."""

    showRequested = Signal()

    def __init__(
        self,
        *,
        lock_path: Optional[str | Path] = None,
        server_name: Optional[str] = None,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        user = getpass.getuser() or "user"
        token = hashlib.sha1(user.encode("utf-8")).hexdigest()[:12]
        instance_id = paths.instance_id()
        self._server_name = server_name or f"{instance_id}_{token}"
        resolved_lock = (
            Path(lock_path)
            if lock_path is not None
            else Path(tempfile.gettempdir()) / f"{instance_id}_{token}.lock"
        )
        self._lock = QLockFile(str(resolved_lock))
        self._lock.setStaleLockTime(30_000)
        self._acquired = False
        self._server = QLocalServer(self)
        self._server.newConnection.connect(self._on_new_connection)

    @property
    def server_name(self) -> str:
        return self._server_name

    @property
    def server_is_listening(self) -> bool:
        return self._server.isListening()

    def try_acquire(self) -> bool:
        if not self._lock.tryLock(150):
            return False
        self._acquired = True
        # We own the lock, so any leftover endpoint is stale.
        QLocalServer.removeServer(self._server_name)
        if not self._server.listen(self._server_name):
            logger.warning("Single-instance server could not listen: %s", self._server.errorString())
        logger.debug("Single-instance server listening=%s", self._server.isListening())
        return True

    def notify_existing(self) -> bool:
        socket = QLocalSocket()
        socket.connectToServer(self._server_name)
        if not socket.waitForConnected(600):
            logger.debug("Could not reach the running instance: %s", socket.errorString())
            return False
        socket.write(b"show\n")
        socket.flush()
        wrote = socket.waitForBytesWritten(600)
        socket.disconnectFromServer()
        logger.debug("Forwarded show request to running instance (wrote=%s)", wrote)
        return True

    def _on_new_connection(self) -> None:
        while self._server.hasPendingConnections():
            socket = self._server.nextPendingConnection()
            if socket is None:
                continue
            socket.waitForReadyRead(200)
            payload = bytes(socket.readAll()).decode("utf-8", errors="ignore").strip()
            socket.disconnectFromServer()
            socket.deleteLater()
            logger.debug("Single-instance request received: %r", payload)
            if payload in ("", "show"):
                self.showRequested.emit()

    def release(self) -> None:
        if self._server.isListening():
            self._server.close()
        if self._acquired:
            self._lock.unlock()
            self._acquired = False


# ---------------------------------------------------------------- controller
class NajsniController(QObject):
    """Owns every long-lived object and coordinates UI, storage, audio and scheduling."""

    sessionCountChanged = Signal(int)

    def __init__(
        self,
        qt_app: QApplication,
        *,
        start_minimized: bool = False,
        settings_path: Optional[str | Path] = None,
        messages_path: Optional[str | Path] = None,
        startup_manager: Optional[StartupManager] = None,
        single_instance: Optional[SingleInstance] = None,
        audio_factory: Optional[Callable[[SettingsManager], Any]] = None,
    ) -> None:
        super().__init__(qt_app)
        self._app = qt_app
        self._single_instance = single_instance
        self._quitting = False
        self._shutdown_done = False
        self._session_count = 0
        self._last_displayed_id: Optional[str] = None

        self.startup = startup_manager or StartupManager()
        # A normal launch (no explicit paths) first migrates legacy MORV NUDGE
        # data into the NAJASNI home.  Explicit paths are used by tests and
        # never trigger automatic migration.
        if settings_path is None and messages_path is None:
            migration.run_migration()
        self.settings = SettingsManager(settings_path, parent=self)
        self.messages = MessageManager(messages_path)
        self.audio = (
            audio_factory(self.settings) if audio_factory is not None else AudioManager(self.settings)
        )
        self.widget = FloatingWidget()
        self.scheduler = NotificationScheduler(self._provide_message, parent=self)
        self.tray = TrayManager(parent=self)
        self.main_window = MainWindow(
            self,
            self.scheduler,
            self.settings,
            messages_path=self.messages.path,
            messages=self.messages,
            audio=self.audio,
        )

        self._configure_scheduler_from_settings()
        self._wire_signals()

        # Keep an existing startup entry pointed at the current executable /
        # script path (important when a folder or Python environment moves).
        # Migration itself never writes the registry; this refresh only runs
        # when the user's saved preference is already True.
        if self.settings.general().get("start_with_windows") and IS_WINDOWS:
            try:
                self.startup.enable()
                cleanup = getattr(self.startup, "remove_legacy_entries", None)
                if callable(cleanup):
                    cleanup()
            except StartupError as exc:
                logger.warning("Could not refresh the startup entry: %s", exc)

        self.main_window.on_settings_changed(self.settings.as_dict())
        self.main_window.on_session_count_changed(self._session_count)
        self.tray.set_running(False)

        if self.settings.notifications_enabled:
            self.scheduler.resume()
        self.main_window.sync_general_from_settings(self.settings.as_dict())
        self.tray.set_running(self.scheduler.is_enabled)

        # Start a random track only when the user previously turned music on
        # and the library still has playable files.
        try:
            self.audio.start_music_if_enabled()
        except Exception as exc:  # audio must never block startup
            logger.warning("Could not start background music: %s", exc)
        self._sync_audio_ui()

        self.tray.show()
        if not start_minimized or not self.tray.available:
            self.main_window.show()

    # ------------------------------------------------------------- wiring
    def _wire_signals(self) -> None:
        self.scheduler.notificationRequested.connect(self._on_notification_requested)
        self.scheduler.stateChanged.connect(self._on_scheduler_state_changed)
        self.scheduler.scheduleChanged.connect(self._on_schedule_changed)
        self.widget.notificationFinished.connect(self._on_widget_finished)

        self.tray.openRequested.connect(self.show_main_window)
        self.tray.pauseRequested.connect(self._pause_from_tray)
        self.tray.resumeRequested.connect(self._resume_from_tray)
        self.tray.testRequested.connect(self.show_test_notification)
        self.tray.exitRequested.connect(self.request_exit)

        self.audio.musicStateChanged.connect(self._on_audio_state_changed)
        self.audio.musicTrackChanged.connect(self._on_audio_track_changed)
        self.audio.audioError.connect(self._on_audio_error)

        if self._single_instance is not None:
            self._single_instance.showRequested.connect(self.show_main_window)
        self._app.aboutToQuit.connect(self.shutdown)

    def _configure_scheduler_from_settings(self) -> None:
        timing = self.settings.timing()
        self.scheduler.configure(
            int(timing["min_interval_minutes"]) * 60,
            int(timing["max_interval_minutes"]) * 60,
            bool(timing["random_interval"]),
        )

    def _provide_message(self, exclude_id: Optional[str]) -> Optional[dict[str, Any]]:
        return self.messages.random_message(
            exclude_id=exclude_id or self._last_displayed_id
        )

    # ------------------------------------------------------ scheduler events
    def _on_notification_requested(self, token: int, message: object) -> None:
        if not isinstance(message, dict):
            self.scheduler.notification_finished(token)
            return
        self._show_widget_message(message, token=token)

    def _on_widget_finished(self, token: object) -> None:
        if isinstance(token, int) and not isinstance(token, bool):
            self.scheduler.notification_finished(token)

    def _on_scheduler_state_changed(self, running: bool) -> None:
        self.tray.set_running(running)
        self.main_window.on_state_changed(running)

    def _on_schedule_changed(self) -> None:
        self.main_window.on_schedule_changed()

    def _show_widget_message(self, message: dict[str, Any], *, token: Optional[int]) -> bool:
        text = str(message.get("text", "")).strip()
        if not text:
            if token is not None:
                self.scheduler.notification_finished(token)
            return False

        timing = self.settings.timing()
        general = self.settings.general()
        self._last_displayed_id = str(message.get("id") or self._last_displayed_id or "")
        try:
            self.widget.show_notification(
                text,
                token=token,
                duration_ms=int(timing["display_duration_seconds"]) * 1000,
                animations_enabled=bool(general["animations_enabled"]),
            )
        except Exception as exc:  # never leave the scheduler blocked
            logger.exception("Could not display notification: %s", exc)
            if token is not None:
                self.scheduler.notification_finished(token)
            self.main_window.show_toast(f"Could not display notification: {exc}", "error")
            return False

        # Play the message's assigned sound effect (default chime when unset).
        # Audio problems are logged/reported by the manager and never block
        # the notification itself.
        try:
            self.audio.play_notification_effect(message.get("sound_id"))
        except Exception as exc:  # pragma: no cover - defensive safety net
            logger.warning("Could not play notification sound: %s", exc)

        self._session_count += 1
        self.sessionCountChanged.emit(self._session_count)
        self.main_window.on_session_count_changed(self._session_count)
        return True

    # ------------------------------------------------------------ public API
    @property
    def session_count(self) -> int:
        return self._session_count

    @property
    def current_message_text(self) -> str:
        return self.widget.message_text

    def show_main_window(self) -> None:
        logger.debug("Showing main window")
        self.main_window.present()

    def _pause_from_tray(self) -> None:
        self.set_notifications_enabled(False)

    def _resume_from_tray(self) -> None:
        self.set_notifications_enabled(True)

    def set_notifications_enabled(self, enabled: bool) -> bool:
        """Start/pause scheduling and persist the preference."""
        enabled = bool(enabled)
        if self.settings.notifications_enabled != enabled:
            try:
                self.settings.set_notifications_enabled(enabled)
            except SettingsError as exc:
                self.main_window.sync_general_from_settings(self.settings.as_dict())
                self.main_window.show_toast(str(exc), "error")
                return False

        if enabled:
            if not self.scheduler.is_enabled:
                self.scheduler.resume()
        else:
            if self.scheduler.is_enabled:
                self.scheduler.pause()
            if self.widget.is_active:
                animations_on = bool(self.settings.general().get("animations_enabled", True))
                self.widget.dismiss(animated=animations_on)

        self.main_window.sync_general_from_settings(self.settings.as_dict())
        return True

    def apply_timing(
        self,
        min_interval_minutes: int,
        max_interval_minutes: int,
        random_interval: bool,
        display_duration_seconds: int,
    ) -> bool:
        """Validate, persist and apply timing settings; restart countdown."""
        try:
            saved = self.settings.set_timing(
                min_interval_minutes,
                max_interval_minutes,
                random_interval,
                display_duration_seconds,
            )
        except SettingsError as exc:
            self.main_window.show_toast(str(exc), "error")
            return False

        self.scheduler.configure(
            int(saved["min_interval_minutes"]) * 60,
            int(saved["max_interval_minutes"]) * 60,
            bool(saved["random_interval"]),
        )
        self.main_window.on_settings_changed(self.settings.as_dict())
        self.main_window.show_toast("Timing settings saved.", "success")
        return True

    def set_start_with_windows(self, enabled: bool) -> bool:
        """Update the HKCU Run entry and persist only after registry success."""
        enabled = bool(enabled)
        previous = bool(self.settings.general().get("start_with_windows", False))
        try:
            self.startup.sync(enabled)
        except StartupError as exc:
            self.main_window.sync_general_from_settings(self.settings.as_dict())
            self.main_window.show_toast(str(exc), "error")
            return False

        try:
            self.settings.set_general(start_with_windows=enabled)
        except SettingsError as exc:
            try:
                self.startup.sync(previous)
            except StartupError as rollback_exc:
                logger.error("Could not roll back startup entry: %s", rollback_exc)
            self.main_window.sync_general_from_settings(self.settings.as_dict())
            self.main_window.show_toast(str(exc), "error")
            return False

        self.main_window.sync_general_from_settings(self.settings.as_dict())
        self.main_window.show_toast(
            f"{paths.APP_NAME} will start with Windows." if enabled else "Start with Windows disabled.",
            "success",
        )
        return True

    def set_launch_minimized(self, enabled: bool) -> bool:
        return self._set_general_flag("launch_minimized", enabled)

    def set_animations_enabled(self, enabled: bool) -> bool:
        return self._set_general_flag("animations_enabled", enabled)

    def _set_general_flag(self, key: str, enabled: bool) -> bool:
        try:
            self.settings.set_general(**{key: bool(enabled)})
        except SettingsError as exc:
            self.main_window.sync_general_from_settings(self.settings.as_dict())
            self.main_window.show_toast(str(exc), "error")
            return False
        self.main_window.sync_general_from_settings(self.settings.as_dict())
        return True

    def reset_settings(self) -> bool:
        """Restore defaults everywhere, including the Windows startup entry."""
        previous_startup = bool(self.settings.general().get("start_with_windows", False))
        try:
            self.startup.sync(False)
        except StartupError as exc:
            self.main_window.show_toast(str(exc), "error")
            return False

        try:
            self.settings.reset()
        except SettingsError as exc:
            if previous_startup:
                try:
                    self.startup.sync(True)
                except StartupError as rollback_exc:
                    logger.error("Could not restore startup entry: %s", rollback_exc)
            self.main_window.on_settings_changed(self.settings.as_dict())
            self.main_window.show_toast(str(exc), "error")
            return False

        self._configure_scheduler_from_settings()
        if self.settings.notifications_enabled:
            if not self.scheduler.is_enabled:
                self.scheduler.resume()
        else:
            if self.scheduler.is_enabled:
                self.scheduler.pause()
            if self.widget.is_active:
                animations_on = bool(self.settings.general().get("animations_enabled", True))
                self.widget.dismiss(animated=animations_on)

        try:
            self.audio.apply_settings()
        except Exception as exc:  # pragma: no cover - defensive
            logger.warning("Could not apply reset audio settings: %s", exc)
        self.main_window.on_settings_changed(self.settings.as_dict())
        self.main_window.sync_general_from_settings(self.settings.as_dict())
        self._sync_audio_ui()
        self.tray.set_running(self.scheduler.is_enabled)
        self.main_window.show_toast("All settings were restored to defaults.", "success")
        return True

    def show_test_notification(self) -> bool:
        """Immediately display one sample message without changing the schedule."""
        message = self.messages.random_message(exclude_id=self._last_displayed_id)
        if message is None:
            self.main_window.show_toast("No enabled messages are available.", "error")
            return False
        return self._show_widget_message(message, token=None)

    # ------------------------------------------------------ message library
    # Every handler below validates and persists through MessageManager, then
    # re-renders the Messages page and reports the outcome.  The scheduler
    # reads the live manager on its next tick, so changes apply immediately.
    def _message_error(self, exc: MessageError) -> None:
        self.main_window.refresh_messages()
        self.main_window.show_toast(str(exc), "error")

    def add_message(
        self,
        text: str,
        category: str,
        enabled: bool = True,
        sound_id: Optional[str] = None,
    ) -> bool:
        try:
            self.messages.add_message(
                text, category, enabled=enabled, sound_id=sound_id
            )
        except MessageError as exc:
            self._message_error(exc)
            return False
        self.main_window.refresh_messages()
        self.main_window.show_toast("Message added to your library.", "success")
        return True

    def update_message(
        self,
        message_id: str,
        text: str,
        category: str,
        enabled: bool,
        sound_id: Any = _UNSET,
    ) -> bool:
        kwargs: dict[str, Any] = {}
        if sound_id is not _UNSET:
            kwargs["sound_id"] = sound_id
        try:
            self.messages.update_message(
                message_id, text=text, category=category, enabled=enabled, **kwargs
            )
        except MessageError as exc:
            self._message_error(exc)
            return False
        self.main_window.refresh_messages()
        self.main_window.show_toast("Message updated.", "success")
        return True

    def delete_message(self, message_id: str) -> bool:
        try:
            self.messages.delete_message(message_id)
        except MessageError as exc:
            self._message_error(exc)
            return False
        self.main_window.refresh_messages()
        self.main_window.show_toast("Message deleted.", "success")
        return True

    def set_message_enabled(self, message_id: str, enabled: bool) -> bool:
        try:
            self.messages.set_message_enabled(message_id, enabled)
        except MessageError as exc:
            self._message_error(exc)
            return False
        self.main_window.refresh_messages()
        self.main_window.show_toast(
            "Message turned on." if enabled else "Message turned off.", "success"
        )
        return True

    def set_category_enabled(self, category_id: str, enabled: bool) -> bool:
        try:
            self.messages.set_category_enabled(category_id, enabled)
        except MessageError as exc:
            self._message_error(exc)
            return False
        self.main_window.refresh_messages()
        self.main_window.show_toast(
            "Category turned on." if enabled else "Category turned off.", "success"
        )
        return True

    def restore_default_messages(self) -> bool:
        """Replace the library with the built-in defaults (UI asks first)."""
        try:
            self.messages.restore_defaults()
        except MessageError as exc:
            self._message_error(exc)
            return False
        self.main_window.refresh_messages()
        self.main_window.show_toast(
            f"Default library restored — {self.messages.total_count} messages.", "success"
        )
        return True

    # ---------------------------------------------------------------- audio
    def _sync_audio_ui(self) -> None:
        """Refresh the Audio page and Now Playing state from settings/manager."""
        page = getattr(self.main_window, "audio_page", None)
        if page is None:
            return
        try:
            playable = bool(self.audio.playable_music())
            state = self.audio.music_state
            track = self.audio.current_track_name
        except Exception:  # pragma: no cover - defensive
            playable, state, track = False, "stopped", ""
        page.sync_from_settings(
            self.settings.as_dict(),
            music_state=state,
            current_track=track,
            has_playable=playable,
        )

    def _on_audio_state_changed(self, state: str) -> None:
        page = getattr(self.main_window, "audio_page", None)
        if page is not None:
            page.set_playback_state(
                state,
                self.audio.current_track_name,
                has_playable=bool(self.audio.playable_music()),
            )

    def _on_audio_track_changed(self, _track: str) -> None:
        self._on_audio_state_changed(self.audio.music_state)

    def _on_audio_error(self, message: str) -> None:
        if message:
            self.main_window.show_toast(message, "error")

    def _set_audio_flag(self, key: str, value: bool) -> bool:
        try:
            self.settings.set_audio(**{key: bool(value)})
        except SettingsError as exc:
            self._sync_audio_ui()
            self.main_window.show_toast(str(exc), "error")
            return False
        self.audio.apply_settings()
        self._sync_audio_ui()
        return True

    def set_audio_muted(self, muted: bool) -> bool:
        return self._set_audio_flag("muted", muted)

    def set_effects_enabled(self, enabled: bool) -> bool:
        return self._set_audio_flag("effects_enabled", enabled)

    def set_music_enabled(self, enabled: bool) -> bool:
        """Turn background music on (starts a random track) or off (stops it)."""
        enabled = bool(enabled)
        if enabled:
            try:
                playable = self.audio.playable_music()
            except Exception:
                playable = []
            if not playable:
                self._sync_audio_ui()
                self.main_window.show_toast(
                    "Add at least one music file on the Audio page before turning music on.",
                    "error",
                )
                return False
            try:
                self.settings.set_audio(music_enabled=True)
            except SettingsError as exc:
                self._sync_audio_ui()
                self.main_window.show_toast(str(exc), "error")
                return False
            self.audio.apply_settings()
            if self.audio.play_random_music() is None:
                # Playback could not start (for example every file vanished
                # between the check and playback): revert the toggle.
                try:
                    self.settings.set_audio(music_enabled=False)
                except SettingsError:
                    pass
                self.audio.apply_settings()
                self._sync_audio_ui()
                return False
            self._sync_audio_ui()
            return True
        return self._set_audio_flag("music_enabled", False)

    def _set_audio_volume(self, key: str, value: int) -> bool:
        try:
            self.settings.set_audio(**{key: int(value)})
        except (SettingsError, TypeError, ValueError) as exc:
            self._sync_audio_ui()
            self.main_window.show_toast(str(exc), "error")
            return False
        self.audio.apply_settings()
        self._sync_audio_ui()
        return True

    def set_master_volume(self, value: int) -> bool:
        return self._set_audio_volume("master_volume", value)

    def set_effects_volume(self, value: int) -> bool:
        return self._set_audio_volume("effects_volume", value)

    def set_music_volume(self, value: int) -> bool:
        return self._set_audio_volume("music_volume", value)

    def add_music_files(self, paths_list: Any) -> bool:
        """Add user-picked music files to the library (never copies them)."""
        try:
            files = [str(item) for item in (paths_list or [])]
        except TypeError:
            files = []
        added, rejected = self.audio.add_music_files(files)
        self._sync_audio_ui()
        if added and rejected:
            self.main_window.show_toast(
                f"Added {len(added)} music file(s); skipped {len(rejected)}.", "success"
            )
            return True
        if added:
            label = "track" if len(added) == 1 else "tracks"
            self.main_window.show_toast(
                f"Added {len(added)} {label} to your music library.", "success"
            )
            return True
        if rejected:
            self.main_window.show_toast(f"No files added — {rejected[0]}.", "error")
        else:
            self.main_window.show_toast("No files were selected.", "error")
        return False

    def remove_music_file(self, path: str) -> bool:
        try:
            removed = self.audio.remove_music_file(path)
        except SettingsError as exc:
            self._sync_audio_ui()
            self.main_window.show_toast(str(exc), "error")
            return False
        self._sync_audio_ui()
        if removed:
            self.main_window.show_toast("Removed from your music library.", "success")
        else:
            self.main_window.show_toast("That file is not in your music library.", "error")
        return bool(removed)

    def play_music(self) -> bool:
        """Play/resume random music from the library.

        Pressing Play while the Background music toggle is off is treated as
        explicit intent to listen: the toggle is switched on first (which
        still fails gracefully when the library has no playable files).
        """
        if not self.settings.audio().get("music_enabled"):
            return self.set_music_enabled(True)
        state = self.audio.music_state
        if state == "playing":
            self._sync_audio_ui()
            return True
        if state == "paused":
            ok = self.audio.resume_music()
        else:
            ok = self.audio.play_random_music() is not None
        self._sync_audio_ui()
        return bool(ok)

    def pause_music(self) -> bool:
        if self.audio.music_state != "playing":
            self._sync_audio_ui()
            return False
        ok = self.audio.pause_music()
        self._sync_audio_ui()
        return bool(ok)

    def stop_music(self) -> bool:
        self.audio.stop_music()
        self._sync_audio_ui()
        return True

    # -------------------------------------------------------------- shutdown
    def request_exit(self) -> None:
        """Exit command: close everything and terminate all timers."""
        if self._quitting:
            return
        self._quitting = True
        self.main_window.force_close()
        self.shutdown()
        self._app.quit()

    def shutdown(self) -> None:
        """Idempotent cleanup used by Exit and aboutToQuit."""
        if self._shutdown_done:
            return
        self._shutdown_done = True
        try:
            self.audio.shutdown()
        except Exception:
            pass
        try:
            self.scheduler.shutdown()
        except Exception:
            pass
        try:
            self.widget.shutdown()
        except Exception:
            pass
        try:
            self.tray.hide()
        except Exception:
            pass
        try:
            if self.main_window is not None and self.main_window.isVisible():
                self.main_window.force_close()
        except Exception:
            pass
        if self._single_instance is not None:
            try:
                self._single_instance.release()
            except Exception:
                pass


# ---------------------------------------------------------- application setup
def configure_qt_application(qt_app: QApplication) -> None:
    """Apply identity, Fusion style, dark palette and the custom stylesheet."""
    qt_app.setApplicationName(paths.APP_NAME)
    qt_app.setApplicationDisplayName(paths.APP_NAME)
    qt_app.setOrganizationName(paths.COMPANY_NAME)
    qt_app.setApplicationVersion(paths.APP_VERSION)
    qt_app.setQuitOnLastWindowClosed(False)
    qt_app.setStyle("Fusion")

    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Window, QColor(theme.BG))
    palette.setColor(QPalette.ColorRole.WindowText, QColor(theme.TEXT))
    palette.setColor(QPalette.ColorRole.Base, QColor("#12151B"))
    palette.setColor(QPalette.ColorRole.AlternateBase, QColor("#171A21"))
    palette.setColor(QPalette.ColorRole.ToolTipBase, QColor("#1A1D25"))
    palette.setColor(QPalette.ColorRole.ToolTipText, QColor(theme.TEXT))
    palette.setColor(QPalette.ColorRole.Text, QColor(theme.TEXT))
    palette.setColor(QPalette.ColorRole.Button, QColor("#171A21"))
    palette.setColor(QPalette.ColorRole.ButtonText, QColor(theme.TEXT))
    palette.setColor(QPalette.ColorRole.BrightText, QColor("#FFFFFF"))
    palette.setColor(QPalette.ColorRole.Highlight, QColor(theme.GOLD))
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor("#171207"))
    palette.setColor(QPalette.ColorRole.PlaceholderText, QColor(theme.MUTED))
    qt_app.setPalette(palette)
    qt_app.setFont(theme.make_font(13))
    qt_app.setWindowIcon(theme.load_icon("app_icon.ico"))
    qt_app.setStyleSheet(theme.build_stylesheet())


def parse_args(argv: Optional[list[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog=paths.APP_NAME,
        description="Lightweight animated reminders at the top of your Windows screen.",
    )
    parser.add_argument(
        "--minimized",
        action="store_true",
        help="Start quietly in the system tray without showing the control panel.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"{paths.APP_NAME} ({paths.APP_ID}) {paths.APP_VERSION}",
    )
    return parser.parse_args(argv)


def run(argv: Optional[list[str]] = None) -> int:
    """Create the Qt application, enforce single instance and run the event loop."""
    args = parse_args(argv)
    try:
        QGuiApplication.setHighDpiScaleFactorRoundingPolicy(
            Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
        )
    except Exception:  # pragma: no cover - older Qt platforms
        pass

    qt_app = QApplication([sys.argv[0]])
    configure_qt_application(qt_app)

    instance = SingleInstance()
    if not instance.try_acquire():
        # A second launch just asks the running instance to show its window.
        instance.notify_existing()
        return 0

    # Copy legacy MORV NUDGE settings/messages into %APPDATA%\NAJASNI before
    # any settings are read.  It never overwrites valid new data, never
    # deletes the originals and never writes the startup registry.
    try:
        migration.run_migration()
    except Exception as exc:  # pragma: no cover - run_migration already guards
        logger.warning("Legacy migration skipped: %s", exc)

    controller: Optional[NajsniController] = None
    try:
        minimized = bool(args.minimized) or bool(
            SettingsManager().general().get("launch_minimized", False)
        )
        controller = NajsniController(
            qt_app,
            start_minimized=minimized,
            single_instance=instance,
        )
        logger.debug("Entering Qt event loop (start_minimized=%s)", minimized)
        return int(qt_app.exec())
    except Exception as exc:
        logger.exception("%s failed to start: %s", paths.APP_NAME, exc)
        instance.release()
        try:
            QMessageBox.critical(
                None,
                paths.APP_NAME,
                f"{paths.APP_NAME} could not start.\n\n{exc}",
            )
        except Exception:
            pass
        return 1
    finally:
        if controller is not None:
            controller.shutdown()
        else:
            instance.release()
