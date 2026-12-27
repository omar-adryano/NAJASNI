"""Single-shot Qt timer scheduler for floating notifications.

The scheduler is deliberately independent from the GUI: it asks a message
provider for the next message, emits ``notificationRequested(token, message)``
and waits for ``notification_finished(token)`` before arming the next one.
That handshake guarantees that two scheduled notifications can never overlap.
"""

from __future__ import annotations

import logging
import random
import time
from datetime import datetime, timedelta
from typing import Any, Callable, Optional

from PySide6.QtCore import QObject, Qt, QTimer, Signal

logger = logging.getLogger(__name__)

MIN_INTERVAL_SECONDS = 5 * 60
MAX_INTERVAL_SECONDS = 120 * 60
DEFAULT_MIN_INTERVAL_SECONDS = 10 * 60
DEFAULT_MAX_INTERVAL_SECONDS = 15 * 60

MessageProvider = Callable[[Optional[str]], Optional[dict[str, Any]]]


class NotificationScheduler(QObject):
    """Pause-aware, non-overlapping scheduler based on a single-shot QTimer."""

    notificationRequested = Signal(int, object)
    stateChanged = Signal(bool)
    scheduleChanged = Signal()
    configChanged = Signal()

    def __init__(
        self,
        message_provider: MessageProvider,
        *,
        parent: Optional[QObject] = None,
        allowed_min_seconds: float = MIN_INTERVAL_SECONDS,
        allowed_max_seconds: float = MAX_INTERVAL_SECONDS,
        rng: Optional[random.Random] = None,
    ) -> None:
        super().__init__(parent)
        self._message_provider = message_provider
        self._allowed_min = float(allowed_min_seconds)
        self._allowed_max = float(max(allowed_max_seconds, allowed_min_seconds))
        self._rng = rng or random.Random()

        self._min_seconds = self._clamp(DEFAULT_MIN_INTERVAL_SECONDS)
        self._max_seconds = self._clamp(DEFAULT_MAX_INTERVAL_SECONDS)
        self._random_enabled = False

        self._enabled = False
        self._pending_token: Optional[int] = None
        self._token_counter = 0
        self._deadline: Optional[float] = None
        self._last_message_id: Optional[str] = None

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setTimerType(Qt.TimerType.CoarseTimer)
        self._timer.timeout.connect(self._on_timeout)

    # ------------------------------------------------------------- config
    def _clamp(self, seconds: float) -> float:
        return max(self._allowed_min, min(self._allowed_max, float(seconds)))

    def configure(self, min_seconds: float, max_seconds: float, random_enabled: bool) -> None:
        """Apply the interval range. A running countdown restarts from now."""
        new_min = self._clamp(min_seconds)
        new_max = self._clamp(max(new_min, max_seconds))
        changed = (
            new_min != self._min_seconds
            or new_max != self._max_seconds
            or bool(random_enabled) != self._random_enabled
        )
        self._min_seconds = new_min
        self._max_seconds = new_max
        self._random_enabled = bool(random_enabled)

        if changed and self._enabled and self._pending_token is None:
            self._arm(self.choose_delay_seconds())
        else:
            self.scheduleChanged.emit()
        if changed:
            self.configChanged.emit()

    @property
    def min_interval_seconds(self) -> float:
        return self._min_seconds

    @property
    def max_interval_seconds(self) -> float:
        return self._max_seconds

    @property
    def random_enabled(self) -> bool:
        return self._random_enabled

    def choose_delay_seconds(self) -> float:
        """Return the delay before the next notification."""
        if self._random_enabled and self._max_seconds > self._min_seconds:
            return self._rng.uniform(self._min_seconds, self._max_seconds)
        return self._min_seconds

    # -------------------------------------------------------------- state
    @property
    def is_enabled(self) -> bool:
        return self._enabled

    @property
    def is_paused(self) -> bool:
        return not self._enabled

    @property
    def is_delivering(self) -> bool:
        """True while a requested notification is still being displayed."""
        return self._pending_token is not None

    @property
    def pending_token(self) -> Optional[int]:
        return self._pending_token

    @property
    def last_message_id(self) -> Optional[str]:
        return self._last_message_id

    @property
    def timer_is_active(self) -> bool:
        return self._timer.isActive()

    def seconds_remaining(self) -> Optional[float]:
        """Seconds until the next notification, or None while paused/delivering."""
        if not self._enabled or self._pending_token is not None or self._deadline is None:
            return None
        return max(0.0, self._deadline - time.monotonic())

    def next_notification_at(self) -> Optional[datetime]:
        remaining = self.seconds_remaining()
        if remaining is None:
            return None
        return datetime.now().astimezone() + timedelta(seconds=remaining)

    # ------------------------------------------------------------ control
    def resume(self) -> None:
        """Start (or restart) the countdown from a fresh interval."""
        if self._enabled:
            return
        self._enabled = True
        self._pending_token = None
        self.stateChanged.emit(True)
        self._arm(self.choose_delay_seconds())

    def pause(self) -> None:
        """Stop the timer and cancel any in-flight scheduled delivery."""
        if not self._enabled and self._pending_token is None:
            return
        self._enabled = False
        self._pending_token = None
        self._deadline = None
        self._timer.stop()
        self.stateChanged.emit(False)
        self.scheduleChanged.emit()

    def shutdown(self) -> None:
        """Stop everything quietly, without emitting UI-facing state changes."""
        self._enabled = False
        self._pending_token = None
        self._deadline = None
        self._timer.stop()

    def _arm(self, delay_seconds: float) -> None:
        delay = max(0.001, float(delay_seconds))
        self._timer.stop()
        self._deadline = time.monotonic() + delay
        self._timer.start(max(1, min(2_147_000_000, int(round(delay * 1000)))))
        self.scheduleChanged.emit()

    # ------------------------------------------------------------- events
    def _on_timeout(self) -> None:
        if not self._enabled or self._pending_token is not None:
            return

        # Guard against an early wake-up from a coarse OS timer.
        remaining = self.seconds_remaining()
        if remaining is not None and remaining > 0.02:
            self._timer.start(max(1, int(remaining * 1000)))
            return

        try:
            message = self._message_provider(self._last_message_id)
        except Exception as exc:  # keep the scheduler alive on provider errors
            logger.exception("Message provider failed: %s", exc)
            message = None

        if not message or not isinstance(message, dict) or not message.get("id"):
            # No usable message: try again after the next interval.
            self._deadline = None
            self._arm(self.choose_delay_seconds())
            return

        self._token_counter += 1
        token = self._token_counter
        self._pending_token = token
        self._deadline = None
        self._last_message_id = str(message["id"])
        self.scheduleChanged.emit()
        self.notificationRequested.emit(token, message)

    def notification_finished(self, token: Optional[int]) -> None:
        """Called by the controller once the requested widget has fully closed."""
        if token is None or token != self._pending_token:
            return
        self._pending_token = None
        if self._enabled:
            self._arm(self.choose_delay_seconds())
        else:
            self.scheduleChanged.emit()
