"""Shared helpers for the نجسني (NAJASNI) test-suite."""

from __future__ import annotations

import shutil
import sys
import tempfile
import time
from pathlib import Path
from typing import Callable, Optional

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QCoreApplication, QEventLoop, QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication, QDialog  # noqa: E402

from spidy.app import configure_qt_application  # noqa: E402
from spidy.utils.startup import StartupError  # noqa: E402

_APP: Optional[QApplication] = None


def get_app() -> QApplication:
    """Create (once) the real Windows Qt application used by all tests."""
    global _APP
    existing = QApplication.instance()
    if existing is not None:
        _APP = existing
        return existing
    _APP = QApplication([sys.argv[0] or "morv-tests"])
    configure_qt_application(_APP)
    return _APP


def process_events(ms: int = 40) -> None:
    app = QCoreApplication.instance()
    if app is not None:
        app.processEvents(QEventLoop.ProcessEventsFlag.AllEvents, ms)


def wait(ms: int) -> None:
    app = QCoreApplication.instance()
    if app is None:
        time.sleep(ms / 1000.0)
        return
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def wait_until(predicate: Callable[[], bool], timeout_ms: int = 3000, step_ms: int = 10) -> bool:
    """Process Qt events until predicate() is true or the timeout elapses."""
    deadline = time.monotonic() + timeout_ms / 1000.0
    while time.monotonic() < deadline:
        process_events(10)
        if predicate():
            return True
        time.sleep(step_ms / 1000.0)
    process_events(10)
    return bool(predicate())


def make_temp_dir(prefix: str = "morv_test_") -> Path:
    return Path(tempfile.mkdtemp(prefix=prefix))


def remove_temp_dir(path: Path) -> None:
    shutil.rmtree(path, ignore_errors=True)


class ModalDriver:
    """Drives a modal QDialog from inside its nested ``exec()`` event loop.

    Usage: create the driver with an ``action(dialog)`` callback, then trigger
    the UI that opens the dialog.  ``done`` tells whether the driver ran, and
    ``error`` holds an exception raised by the callback (if any).
    """

    def __init__(self, action: Callable[[QDialog], None], *, timeout_ms: int = 6000) -> None:
        self.action = action
        self.done = False
        self.timed_out = False
        self.seen = None
        self.error: Optional[BaseException] = None
        QTimer.singleShot(20, self._poll)
        QTimer.singleShot(timeout_ms, self._timeout)

    def _poll(self) -> None:
        if self.done:
            return
        modal = QApplication.activeModalWidget()
        if isinstance(modal, QDialog):
            self.seen = modal
            self.done = True
            try:
                self.action(modal)
            except BaseException as exc:  # pragma: no cover - surfaced by tests
                self.error = exc
                modal.reject()
            return
        QTimer.singleShot(20, self._poll)

    def _timeout(self) -> None:
        if self.done:
            return
        self.timed_out = True
        modal = QApplication.activeModalWidget()
        if modal is not None:
            modal.reject()


class FakeStartupManager:
    """In-memory stand-in for HKCU startup registration."""

    def __init__(self) -> None:
        self.enabled = False
        self.calls: list[bool] = []
        self.fail_when: set[bool] = set()

    def sync(self, enabled: bool) -> None:
        enabled = bool(enabled)
        self.calls.append(enabled)
        if enabled in self.fail_when:
            raise StartupError("Simulated startup registry failure.")
        self.enabled = enabled

    def enable(self) -> None:
        self.sync(True)

    def disable(self) -> None:
        self.sync(False)

    def is_enabled(self) -> bool:
        return self.enabled

    def is_current(self) -> bool:
        return self.enabled


class FakeEngineSignal:
    """Minimal Qt-like signal used by :class:`FakeAudioEngine`."""

    def __init__(self) -> None:
        self._slots: list[Callable[..., None]] = []

    def connect(self, slot: Callable[..., None]) -> None:
        self._slots.append(slot)

    def emit(self, *args) -> None:
        for slot in list(self._slots):
            slot(*args)


class FakeAudioEngine:
    """Deterministic in-memory stand-in for ``QtAudioEngine`` (no sound)."""

    def __init__(self) -> None:
        self.stateChanged = FakeEngineSignal()
        self.errorOccurred = FakeEngineSignal()
        self.endReached = FakeEngineSignal()
        self.state = "stopped"
        self.source: Optional[Path] = None
        self.volume = 1.0
        self.play_count = 0
        self.pause_count = 0
        self.stop_count = 0
        self.source_history: list[Path] = []
        self.shutdown_called = False

    def set_source(self, path: Path) -> None:
        self.source = Path(path)
        self.source_history.append(Path(path))

    def play(self) -> None:
        self.play_count += 1
        self.state = "playing"
        self.stateChanged.emit("playing")

    def pause(self) -> None:
        self.pause_count += 1
        self.state = "paused"
        self.stateChanged.emit("paused")

    def stop(self) -> None:
        self.stop_count += 1
        if self.state != "stopped":
            self.state = "stopped"
            self.stateChanged.emit("stopped")

    def set_volume(self, volume: float) -> None:
        self.volume = float(volume)

    def shutdown(self) -> None:
        self.shutdown_called = True

    # Test helpers -------------------------------------------------------
    def simulate_end(self) -> None:
        """Mimic natural end-of-track (Qt emits EndOfMedia)."""
        self.state = "stopped"
        self.endReached.emit()

    def simulate_error(self, message: str = "Simulated playback error") -> None:
        self.errorOccurred.emit(message)


def make_fake_audio_manager(settings, **kwargs):
    """Build a real ``AudioManager`` wired to :class:`FakeAudioEngine` players.

    ``manager.fake_engines`` is ``[effects_engine, music_engine]``; the engines
    record every call so tests can assert playback behaviour without sound.
    """
    from spidy.core.audio_manager import AudioManager

    engines: list[FakeAudioEngine] = []

    def factory() -> FakeAudioEngine:
        engine = FakeAudioEngine()
        engines.append(engine)
        return engine

    manager = AudioManager(settings, engine_factory=factory, **kwargs)
    manager.fake_engines = engines  # type: ignore[attr-defined]
    return manager


def fake_audio_factory(**kwargs) -> Callable:
    """Return an ``audio_factory(settings)`` callable for controller tests."""

    def factory(settings):
        return make_fake_audio_manager(settings, **kwargs)

    return factory
