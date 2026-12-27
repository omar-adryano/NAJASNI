"""Settings pages embedded in the main control-panel window.

``TimingSettingsPage`` and ``GeneralSettingsPage`` own only presentation and
draft state.  Persistence, scheduling and Windows startup side effects are
performed by the application controller, which calls back into
``load_from_settings`` / ``sync_from_settings`` after every decision.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from spidy.core.settings_manager import (
    MAX_DISPLAY_SECONDS,
    MAX_INTERVAL_MINUTES,
    MIN_DISPLAY_SECONDS,
    MIN_INTERVAL_MINUTES,
)
from spidy.ui import theme
from spidy.ui.widgets import NumberStepper, ToggleSwitch


# ---------------------------------------------------------------- helpers
def _label(text: str, variant: str, *, wrap: bool = False, parent: Optional[QWidget] = None) -> QLabel:
    label = QLabel(text, parent)
    label.setProperty("variant", variant)
    label.setWordWrap(wrap)
    return label


def _page_header(title: str, subtitle: str) -> tuple[QWidget, QVBoxLayout]:
    header = QWidget()
    layout = QVBoxLayout(header)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(4)
    layout.addWidget(_label(title, "pageTitle"))
    layout.addWidget(_label(subtitle, "pageSubtitle", wrap=True))
    return header, layout


def _card_header(title: str, subtitle: str, parent: QWidget) -> QVBoxLayout:
    layout = QVBoxLayout()
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(4)
    layout.addWidget(_label(title, "sectionTitle", parent=parent))
    layout.addWidget(_label(subtitle, "sectionSubtitle", wrap=True, parent=parent))
    return layout


def _separator(parent: QWidget) -> QFrame:
    line = QFrame(parent)
    line.setProperty("role", "separator")
    line.setFixedHeight(1)
    return line


def _row(title: str, helper: str, control: QWidget, parent: QWidget) -> QWidget:
    row = QWidget(parent)
    layout = QHBoxLayout(row)
    layout.setContentsMargins(0, 12, 0, 12)
    layout.setSpacing(24)

    text_layout = QVBoxLayout()
    text_layout.setContentsMargins(0, 0, 0, 0)
    text_layout.setSpacing(3)
    text_layout.addWidget(_label(title, "rowTitle", parent=row))
    text_layout.addWidget(_label(helper, "rowHelper", wrap=True, parent=row))

    layout.addLayout(text_layout, 1)
    layout.addWidget(control, 0, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    return row


class _SettingsPage(QWidget):
    """Common page scaffolding."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._root = QVBoxLayout(self)
        self._root.setContentsMargins(34, 26, 34, 28)
        self._root.setSpacing(18)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)


# ----------------------------------------------------------- timing page
class TimingSettingsPage(_SettingsPage):
    """Timing draft editor with explicit Apply & Save."""

    applyRequested = Signal(int, int, bool, int)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._saved_tuple: Optional[tuple[int, int, bool, int]] = None
        self._updating = False
        self._dirty = False

        header, _ = _page_header(
            "Timing",
            "Decide how often نجسني checks in — and how long each message stays on screen.",
        )
        self._root.addWidget(header)

        # --- rhythm card ------------------------------------------------
        card = QFrame(self)
        card.setProperty("card", True)
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(26, 22, 26, 22)
        card_layout.setSpacing(0)
        card_layout.addLayout(
            _card_header(
                "Notification rhythm",
                "Intervals are measured in minutes. Saving restarts the next countdown.",
                card,
            )
        )
        card_layout.addSpacing(12)

        self.random_toggle = ToggleSwitch(card)
        self.random_toggle.setAccessibleName("Random timing")

        self.min_stepper = NumberStepper(
            MIN_INTERVAL_MINUTES,
            MAX_INTERVAL_MINUTES,
            10,
            "min",
            "Minimum interval in minutes",
            card,
        )
        self.max_stepper = NumberStepper(
            MIN_INTERVAL_MINUTES,
            MAX_INTERVAL_MINUTES,
            15,
            "min",
            "Maximum interval in minutes",
            card,
        )
        self.duration_stepper = NumberStepper(
            MIN_DISPLAY_SECONDS,
            MAX_DISPLAY_SECONDS,
            6,
            "sec",
            "Notification display duration in seconds",
            card,
        )

        card_layout.addWidget(
            _row(
                "Random timing",
                "Choose a fresh interval between the minimum and maximum each time.",
                self.random_toggle,
                card,
            )
        )
        card_layout.addWidget(_separator(card))
        card_layout.addWidget(
            _row(
                "Minimum interval",
                "At least 5 minutes between notifications; 10 minutes is the default.",
                self.min_stepper,
                card,
            )
        )
        card_layout.addWidget(_separator(card))
        card_layout.addWidget(
            _row(
                "Maximum interval",
                "Used when random timing is on. Up to 120 minutes.",
                self.max_stepper,
                card,
            )
        )
        card_layout.addWidget(_separator(card))
        card_layout.addWidget(
            _row(
                "Display duration",
                "How long the floating message stays visible before sliding away.",
                self.duration_stepper,
                card,
            )
        )

        card_layout.addSpacing(14)
        preview = QFrame(card)
        preview.setProperty("innerCard", True)
        preview_layout = QHBoxLayout(preview)
        preview_layout.setContentsMargins(18, 13, 18, 13)
        preview_layout.setSpacing(18)

        preview_text = QVBoxLayout()
        preview_text.setContentsMargins(0, 0, 0, 0)
        preview_text.setSpacing(3)
        preview_eyebrow = _label("INTERVAL PREVIEW", "statLabel", parent=preview)
        theme.apply_letter_spacing(preview_eyebrow, 1.1)
        self.preview_value = QLabel("Every 10 minutes (fixed)", preview)
        self.preview_value.setFont(theme.make_font(14, weight=QFont.Weight.DemiBold))
        self.preview_value.setStyleSheet(f"color: {theme.GOLD_BRIGHT};")
        preview_text.addWidget(preview_eyebrow)
        preview_text.addWidget(self.preview_value)
        preview_layout.addLayout(preview_text, 1)

        self.live_status_label = QLabel("Next notification: --:--", preview)
        self.live_status_label.setProperty("variant", "muted")
        preview_layout.addWidget(self.live_status_label, 0, Qt.AlignmentFlag.AlignVCenter)

        card_layout.addWidget(preview)
        self._root.addWidget(card)

        # --- action bar -------------------------------------------------
        actions = QWidget(self)
        actions_layout = QHBoxLayout(actions)
        actions_layout.setContentsMargins(2, 0, 2, 0)
        actions_layout.setSpacing(10)

        self.dirty_label = _label("Unsaved changes", "notice", parent=actions)
        self.dirty_label.hide()
        actions_layout.addWidget(self.dirty_label)
        actions_layout.addWidget(
            _label("Saving restarts the countdown.", "footerNote", parent=actions)
        )
        actions_layout.addStretch(1)

        self.discard_button = QPushButton("Discard changes", actions)
        self.discard_button.setProperty("variant", "secondary")
        self.discard_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.discard_button.setEnabled(False)

        self.apply_button = QPushButton("Apply && Save", actions)
        self.apply_button.setProperty("variant", "primary")
        self.apply_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.apply_button.setEnabled(False)

        actions_layout.addWidget(self.discard_button)
        actions_layout.addWidget(self.apply_button)
        self._root.addWidget(actions)
        self._root.addStretch(1)

        self.random_toggle.toggled.connect(self._on_random_toggled)
        self.min_stepper.valueChanged.connect(self._on_min_changed)
        self.max_stepper.valueChanged.connect(self._on_max_changed)
        self.duration_stepper.valueChanged.connect(self._on_duration_changed)
        self.discard_button.clicked.connect(self.discard_changes)
        self.apply_button.clicked.connect(self._apply_clicked)

    # -------------------------------------------------------------- state
    @property
    def has_unsaved_changes(self) -> bool:
        return self._dirty

    def draft_values(self) -> tuple[int, int, bool, int]:
        return (
            self.min_stepper.value(),
            self.max_stepper.value(),
            self.random_toggle.isChecked(),
            self.duration_stepper.value(),
        )

    def load_from_settings(self, timing: dict[str, Any]) -> None:
        """Replace the draft with the persisted timing values."""
        min_v = int(timing.get("min_interval_minutes", 10))
        max_v = int(timing.get("max_interval_minutes", 15))
        random_on = bool(timing.get("random_interval", False))
        duration = int(timing.get("display_duration_seconds", 6))
        self._saved_tuple = (min_v, max_v, random_on, duration)

        self._updating = True
        try:
            self.min_stepper.set_checked_silently(min_v)
            self.max_stepper.set_checked_silently(max_v)
            self.duration_stepper.set_checked_silently(duration)
            self.random_toggle.set_checked_silently(random_on)
        finally:
            self._updating = False
        self._refresh_draft_ui()

    def discard_changes(self) -> None:
        if self._saved_tuple is None:
            return
        min_v, max_v, random_on, duration = self._saved_tuple
        self.load_from_settings(
            {
                "min_interval_minutes": min_v,
                "max_interval_minutes": max_v,
                "random_interval": random_on,
                "display_duration_seconds": duration,
            }
        )

    def set_live_status(self, text: str) -> None:
        self.live_status_label.setText(text)

    # ------------------------------------------------------------- events
    def _on_random_toggled(self, _checked: bool) -> None:
        if self._updating:
            return
        self._refresh_draft_ui()

    def _on_min_changed(self, value: int) -> None:
        if self._updating:
            return
        if value > self.max_stepper.value():
            self._updating = True
            try:
                self.max_stepper.setValue(value)
            finally:
                self._updating = False
        self._refresh_draft_ui()

    def _on_max_changed(self, value: int) -> None:
        if self._updating:
            return
        if value < self.min_stepper.value():
            self._updating = True
            try:
                self.min_stepper.setValue(value)
            finally:
                self._updating = False
        self._refresh_draft_ui()

    def _on_duration_changed(self, _value: int) -> None:
        if self._updating:
            return
        self._refresh_draft_ui()

    def _refresh_draft_ui(self) -> None:
        min_v, max_v, random_on, duration = self.draft_values()
        self.max_stepper.setEnabled(random_on)

        if random_on and max_v > min_v:
            preview = f"Random between {min_v} and {max_v} minutes"
        elif random_on:
            preview = f"Every {min_v} minutes (fixed range)"
        else:
            preview = f"Every {min_v} minutes (fixed)"
        self.preview_value.setText(preview)

        self._dirty = self._saved_tuple is not None and (min_v, max_v, random_on, duration) != self._saved_tuple
        self.dirty_label.setVisible(self._dirty)
        self.discard_button.setEnabled(self._dirty)
        self.apply_button.setEnabled(self._dirty)

    def _apply_clicked(self) -> None:
        if not self._dirty:
            return
        min_v, max_v, random_on, duration = self.draft_values()
        self.applyRequested.emit(min_v, max_v, random_on, duration)


# ---------------------------------------------------------- general page
class GeneralSettingsPage(_SettingsPage):
    """Immediate-apply general preferences."""

    startWithWindowsChanged = Signal(bool)
    launchMinimizedChanged = Signal(bool)
    notificationsEnabledChanged = Signal(bool)
    animationsEnabledChanged = Signal(bool)
    resetRequested = Signal()

    def __init__(
        self,
        settings_path: Optional[Path] = None,
        messages_path: Optional[Path] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._syncing = False

        header, _ = _page_header(
            "General",
            "Startup, visibility and the feel of every nudge. Changes here save automatically.",
        )
        self._root.addWidget(header)

        # --- startup & window ------------------------------------------
        startup_card, startup_layout = self._make_card(
            "Startup & window",
            "Small conveniences for how نجسني fits into your Windows day.",
        )
        self.startup_toggle = ToggleSwitch(startup_card)
        self.startup_toggle.setAccessibleName("Start with Windows")
        self.minimized_toggle = ToggleSwitch(startup_card)
        self.minimized_toggle.setAccessibleName("Launch minimized")

        startup_layout.addWidget(
            _row(
                "Start with Windows",
                "Open نجسني automatically when you sign in. Per-user only — no administrator rights needed.",
                self.startup_toggle,
                startup_card,
            )
        )
        startup_layout.addWidget(_separator(startup_card))
        startup_layout.addWidget(
            _row(
                "Launch minimized",
                "Start quietly in the system tray instead of opening this window.",
                self.minimized_toggle,
                startup_card,
            )
        )
        self._root.addWidget(startup_card)

        # --- notifications & motion ------------------------------------
        behavior_card, behavior_layout = self._make_card(
            "Notifications & motion",
            "Control scheduled messages and how they enter and leave the screen.",
        )
        self.notifications_toggle = ToggleSwitch(behavior_card)
        self.notifications_toggle.setAccessibleName("Floating notifications")
        self.animations_toggle = ToggleSwitch(behavior_card)
        self.animations_toggle.setAccessibleName("Animations")

        behavior_layout.addWidget(
            _row(
                "Floating notifications",
                "Allow scheduled messages to appear above your windows. Turning this off pauses the countdown.",
                self.notifications_toggle,
                behavior_card,
            )
        )
        behavior_layout.addWidget(_separator(behavior_card))
        behavior_layout.addWidget(
            _row(
                "Animations",
                "Slide messages smoothly in and out. Turn off to show and hide them instantly.",
                self.animations_toggle,
                behavior_card,
            )
        )
        self._root.addWidget(behavior_card)

        # --- data & reset ----------------------------------------------
        data_card, data_layout = self._make_card(
            "Local data & reset",
            "Everything stays on this PC. No account, no cloud, no tracking.",
        )
        if settings_path is not None:
            settings_caption = _label("SETTINGS FILE", "statLabel", parent=data_card)
            theme.apply_letter_spacing(settings_caption, 1.0)
            settings_value = _label(str(settings_path), "path", wrap=True, parent=data_card)
            settings_value.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            data_layout.addWidget(settings_caption)
            data_layout.addWidget(settings_value)
            data_layout.addSpacing(8)
        if messages_path is not None:
            messages_caption = _label("MESSAGE LIBRARY", "statLabel", parent=data_card)
            theme.apply_letter_spacing(messages_caption, 1.0)
            messages_value = _label(str(messages_path), "path", wrap=True, parent=data_card)
            messages_value.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            data_layout.addWidget(messages_caption)
            data_layout.addWidget(messages_value)

        data_layout.addSpacing(8)
        data_layout.addWidget(_separator(data_card))
        self.reset_button = QPushButton("Reset settings", data_card)
        self.reset_button.setProperty("variant", "danger")
        self.reset_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.reset_button.clicked.connect(self.resetRequested.emit)
        data_layout.addWidget(
            _row(
                "Reset all settings",
                "Restore timing, startup, visibility, animation and window preferences to their defaults. Messages are not changed.",
                self.reset_button,
                data_card,
            )
        )
        self._root.addWidget(data_card)
        self._root.addStretch(1)

        self.startup_toggle.toggled.connect(self._emit_startup)
        self.minimized_toggle.toggled.connect(self._emit_minimized)
        self.notifications_toggle.toggled.connect(self._emit_notifications)
        self.animations_toggle.toggled.connect(self._emit_animations)

    def _make_card(self, title: str, subtitle: str) -> tuple[QFrame, QVBoxLayout]:
        card = QFrame(self)
        card.setProperty("card", True)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(26, 22, 26, 22)
        layout.setSpacing(0)
        layout.addLayout(_card_header(title, subtitle, card))
        layout.addSpacing(10)
        return card, layout

    # -------------------------------------------------------------- sync
    def sync_from_settings(self, settings: dict[str, Any]) -> None:
        general = settings.get("general", {})
        self._syncing = True
        try:
            self.startup_toggle.set_checked_silently(bool(general.get("start_with_windows", False)))
            self.minimized_toggle.set_checked_silently(bool(general.get("launch_minimized", False)))
            self.notifications_toggle.set_checked_silently(bool(settings.get("notifications_enabled", True)))
            self.animations_toggle.set_checked_silently(bool(general.get("animations_enabled", True)))
        finally:
            self._syncing = False

    # ------------------------------------------------------------- events
    def _emit_startup(self, checked: bool) -> None:
        if not self._syncing:
            self.startWithWindowsChanged.emit(checked)

    def _emit_minimized(self, checked: bool) -> None:
        if not self._syncing:
            self.launchMinimizedChanged.emit(checked)

    def _emit_notifications(self, checked: bool) -> None:
        if not self._syncing:
            self.notificationsEnabledChanged.emit(checked)

    def _emit_animations(self, checked: bool) -> None:
        if not self._syncing:
            self.animationsEnabledChanged.emit(checked)
