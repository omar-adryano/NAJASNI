"""Premium dark control panel for نجسني."""

from __future__ import annotations

import ctypes
import logging
import math
import sys
from pathlib import Path
from typing import Any, Optional

from PySide6.QtCore import QEvent, QRect, QSize, Qt, QTime, QTimer
from PySide6.QtGui import QCloseEvent, QGuiApplication
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from spidy.core.message_manager import MessageManager
from spidy.core.settings_manager import (
    MAX_WINDOW_HEIGHT,
    MAX_WINDOW_WIDTH,
    MIN_WINDOW_HEIGHT,
    MIN_WINDOW_WIDTH,
    PAGE_COUNT,
    SettingsError,
    SettingsManager,
)
from spidy.ui import theme
from spidy.ui.audio_page import AudioSettingsPage
from spidy.ui.messages_page import MessagesPage
from spidy.ui.settings_dialog import GeneralSettingsPage, TimingSettingsPage
from spidy.ui.widgets import ConfirmDialog, HeroCard, StatCard
from spidy.utils import paths

logger = logging.getLogger(__name__)

PAGE_DASHBOARD = 0
PAGE_TIMING = 1
PAGE_GENERAL = 2
PAGE_MESSAGES = 3
PAGE_AUDIO = 4


class MainWindow(QMainWindow):
    """Control panel shell: sidebar navigation, dashboard and settings pages."""

    def __init__(
        self,
        controller: Any,
        scheduler: Any,
        settings_manager: SettingsManager,
        *,
        messages_path: Optional[Path] = None,
        messages: Optional[MessageManager] = None,
        audio: Any = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._controller = controller
        self._scheduler = scheduler
        self._settings = settings_manager
        self._audio = audio
        self._messages = (
            messages if messages is not None else MessageManager(messages_path)
        )
        self._allow_close = False
        self._current_page = PAGE_DASHBOARD
        self._dark_titlebar_applied = False
        self._session_count = 0
        self._quitting = False

        self.setObjectName("MainWindow")
        self.setWindowTitle(paths.APP_NAME)
        self.setWindowIcon(theme.load_icon("app_icon.ico"))
        self.setMinimumSize(MIN_WINDOW_WIDTH, MIN_WINDOW_HEIGHT)

        root = QWidget(self)
        root.setObjectName("AppRoot")
        self.setCentralWidget(root)
        root_layout = QHBoxLayout(root)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        root_layout.addWidget(self._build_sidebar(root))

        self._stack = QStackedWidget(root)
        self._stack.setObjectName("ContentStack")
        root_layout.addWidget(self._stack, 1)

        self._dashboard_page = self._build_dashboard()
        self._timing_page = TimingSettingsPage()
        self._general_page = GeneralSettingsPage(
            settings_path=settings_manager.path,
            messages_path=messages_path or self._messages.path,
        )
        self._messages_page = MessagesPage()
        self._messages_page.set_audio_service(self._audio)
        self._messages_page.refresh(self._messages)
        self._audio_page = AudioSettingsPage()
        self._audio_page.sync_from_settings(settings_manager.as_dict())
        self._stack.addWidget(self._scroll_wrap(self._dashboard_page))
        self._stack.addWidget(self._scroll_wrap(self._timing_page))
        self._stack.addWidget(self._scroll_wrap(self._general_page))
        self._stack.addWidget(self._scroll_wrap(self._messages_page))
        self._stack.addWidget(self._scroll_wrap(self._audio_page))

        # Countdown is refreshed only while the window is visible.
        self._countdown_timer = QTimer(self)
        self._countdown_timer.setInterval(500)
        self._countdown_timer.timeout.connect(self._update_countdown)

        self._toast_timer = QTimer(self)
        self._toast_timer.setSingleShot(True)
        self._toast_timer.timeout.connect(self._hide_toast)
        self._toast = QLabel(root)
        self._toast.setObjectName("Toast")
        self._toast.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._toast.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._toast.hide()

        self._connect_signals()
        self._restore_window_geometry()
        self._refresh_interval_card(settings_manager.timing())
        self._apply_running_state(scheduler.is_enabled)
        self._update_countdown()

    # ------------------------------------------------------------- building
    def _build_sidebar(self, parent: QWidget) -> QFrame:
        sidebar = QFrame(parent)
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(238)
        layout = QVBoxLayout(sidebar)
        layout.setContentsMargins(20, 24, 20, 18)
        layout.setSpacing(6)

        # Brand block
        brand = QWidget(sidebar)
        brand_layout = QHBoxLayout(brand)
        brand_layout.setContentsMargins(2, 0, 0, 0)
        brand_layout.setSpacing(11)

        logo = QLabel(brand)
        logo.setFixedSize(44, 44)
        logo.setPixmap(theme.load_pixmap("logo.svg", 44, 44))
        logo.setStyleSheet("background: transparent;")
        brand_layout.addWidget(logo)

        brand_text = QVBoxLayout()
        brand_text.setContentsMargins(0, 1, 0, 0)
        brand_text.setSpacing(0)
        title_row = QHBoxLayout()
        title_row.setContentsMargins(0, 0, 0, 0)
        title_row.setSpacing(5)
        # Arabic brand name: do not add letter spacing (it would break the
        # connected script).  The label scales with the surrounding font.
        brand_name = QLabel(paths.APP_NAME, brand)
        brand_name.setProperty("variant", "brandTitle")
        brand_name.setObjectName("BrandName")
        brand_name.setStyleSheet("font-size: 23px;")
        brand_name.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        title_row.addWidget(brand_name)
        title_row.addStretch(1)
        brand_text.addLayout(title_row)

        tagline = QLabel("DESKTOP COMPANION", brand)
        tagline.setProperty("variant", "brandTagline")
        theme.apply_letter_spacing(tagline, 1.3)
        brand_text.addWidget(tagline)
        brand_layout.addLayout(brand_text, 1)
        layout.addWidget(brand)

        layout.addSpacing(26)
        section = QLabel("WORKSPACE", sidebar)
        section.setProperty("variant", "sideSection")
        theme.apply_letter_spacing(section, 1.4)
        section.setContentsMargins(6, 0, 0, 4)
        layout.addWidget(section)

        self._nav_buttons: list[QPushButton] = []
        for index, (label, icon_name) in enumerate(
            (
                ("Dashboard", "nav_dashboard.svg"),
                ("Timing", "nav_timing.svg"),
                ("General", "nav_general.svg"),
                ("Messages", "nav_messages.svg"),
                ("Audio", "nav_audio.svg"),
            )
        ):
            button = QPushButton(label, sidebar)
            button.setProperty("variant", "nav")
            button.setCheckable(True)
            button.setAutoExclusive(True)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setIcon(theme.load_icon(icon_name))
            button.setIconSize(QSize(18, 18))
            button.setMinimumHeight(44)
            button.setAccessibleName(f"Open {label} page")
            button.clicked.connect(lambda _checked=False, i=index: self.navigate(i))
            layout.addWidget(button)
            self._nav_buttons.append(button)

        layout.addStretch(1)

        # Live status card
        status_card = QFrame(sidebar)
        status_card.setObjectName("SidebarStatus")
        status_layout = QHBoxLayout(status_card)
        status_layout.setContentsMargins(13, 11, 12, 11)
        status_layout.setSpacing(9)
        self._sidebar_dot = QLabel("●", status_card)
        self._sidebar_dot.setStyleSheet(f"color: {theme.GOLD}; font-size: 13px; background: transparent;")
        status_layout.addWidget(self._sidebar_dot, 0, Qt.AlignmentFlag.AlignTop)
        status_text = QVBoxLayout()
        status_text.setContentsMargins(0, 0, 0, 0)
        status_text.setSpacing(1)
        self._sidebar_status_title = QLabel("Paused", status_card)
        self._sidebar_status_title.setProperty("variant", "sideStatusTitle")
        self._sidebar_status_detail = QLabel("Next nudge in --:--", status_card)
        self._sidebar_status_detail.setProperty("variant", "sideStatusDetail")
        status_text.addWidget(self._sidebar_status_title)
        status_text.addWidget(self._sidebar_status_detail)
        status_layout.addLayout(status_text, 1)
        layout.addWidget(status_card)

        layout.addSpacing(8)
        self._sidebar_test_button = QPushButton("Send test notification", sidebar)
        self._sidebar_test_button.setProperty("variant", "sidebarTest")
        self._sidebar_test_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self._sidebar_test_button.setIcon(theme.load_icon("nav_test.svg"))
        self._sidebar_test_button.setIconSize(QSize(17, 17))
        self._sidebar_test_button.setAccessibleName("Send a test notification now")
        self._sidebar_test_button.clicked.connect(self._controller.show_test_notification)
        layout.addWidget(self._sidebar_test_button)

        layout.addSpacing(6)
        footer = QHBoxLayout()
        footer.setContentsMargins(4, 0, 4, 0)
        version = QLabel(f"v{paths.APP_VERSION}", sidebar)
        version.setProperty("variant", "sideFooter")
        offline = QLabel("100% offline", sidebar)
        offline.setProperty("variant", "sideFooter")
        footer.addWidget(version)
        footer.addStretch(1)
        footer.addWidget(offline)
        layout.addLayout(footer)

        return sidebar

    def _scroll_wrap(self, page: QWidget) -> QScrollArea:
        area = QScrollArea(self._stack)
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.Shape.NoFrame)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        area.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        area.setWidget(page)
        area.viewport().setAutoFillBackground(False)
        page.setAutoFillBackground(False)
        return area

    def _page_header_row(self, title: str, subtitle: str, parent: QWidget) -> QWidget:
        holder = QWidget(parent)
        layout = QHBoxLayout(holder)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(16)

        text_layout = QVBoxLayout()
        text_layout.setContentsMargins(0, 0, 0, 0)
        text_layout.setSpacing(4)
        title_label = QLabel(title, holder)
        title_label.setProperty("variant", "pageTitle")
        subtitle_label = QLabel(subtitle, holder)
        subtitle_label.setProperty("variant", "pageSubtitle")
        subtitle_label.setWordWrap(True)
        text_layout.addWidget(title_label)
        text_layout.addWidget(subtitle_label)
        layout.addLayout(text_layout, 1)

        self._status_pill = QLabel("●  PAUSED", holder)
        self._status_pill.setProperty("variant", "pillPaused")
        self._status_pill.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._status_pill.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        layout.addWidget(self._status_pill, 0, Qt.AlignmentFlag.AlignVCenter)
        return holder

    def _build_dashboard(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(34, 26, 34, 28)
        layout.setSpacing(18)

        layout.addWidget(
            self._page_header_row(
                "Dashboard",
                "A calm, quiet companion for your desktop.",
                page,
            )
        )

        # --- hero -------------------------------------------------------
        hero = HeroCard(page)
        hero_layout = QVBoxLayout(hero)
        hero_layout.setContentsMargins(28, 22, 28, 22)
        hero_layout.setSpacing(0)

        hero_eyebrow = QLabel(f"{paths.APP_NAME}  ·  YOUR DESKTOP COMPANION", hero)
        hero_eyebrow.setProperty("variant", "heroEyebrow")
        theme.apply_letter_spacing(hero_eyebrow, 1.15)
        hero_layout.addWidget(hero_eyebrow)
        hero_layout.addSpacing(7)

        self._hero_title = QLabel("Your quiet companion is active.", hero)
        self._hero_title.setProperty("variant", "heroTitle")
        self._hero_title.setWordWrap(True)
        hero_layout.addWidget(self._hero_title)
        hero_layout.addSpacing(5)

        self._hero_subtitle = QLabel(
            f"{paths.APP_NAME} will float a gentle reminder at the top of your screen, right on schedule.",
            hero,
        )
        self._hero_subtitle.setProperty("variant", "heroSubtitle")
        self._hero_subtitle.setWordWrap(True)
        self._hero_subtitle.setMaximumWidth(610)
        hero_layout.addWidget(self._hero_subtitle)
        hero_layout.addStretch(1)

        bottom = QHBoxLayout()
        bottom.setContentsMargins(0, 10, 0, 0)
        bottom.setSpacing(14)

        self._hero_countdown = QLabel("--:--", hero)
        self._hero_countdown.setProperty("variant", "heroCountdown")
        self._hero_countdown.setAccessibleName("Time until next notification")
        bottom.addWidget(self._hero_countdown, 0, Qt.AlignmentFlag.AlignBottom)

        countdown_caption = QVBoxLayout()
        countdown_caption.setContentsMargins(0, 0, 0, 6)
        countdown_caption.setSpacing(2)
        countdown_caption.addStretch(1)
        next_caption = QLabel("UNTIL NEXT NOTIFICATION", hero)
        next_caption.setProperty("variant", "heroCountdownLabel")
        theme.apply_letter_spacing(next_caption, 1.0)
        self._hero_schedule = QLabel("Notifications are paused", hero)
        self._hero_schedule.setProperty("variant", "heroSchedule")
        countdown_caption.addWidget(next_caption)
        countdown_caption.addWidget(self._hero_schedule)
        bottom.addLayout(countdown_caption)
        bottom.addStretch(1)

        self._start_pause_button = QPushButton("Pause notifications", hero)
        self._start_pause_button.setProperty("variant", "primary")
        self._start_pause_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self._start_pause_button.setMinimumWidth(196)
        self._start_pause_button.setAccessibleName("Start or pause scheduled notifications")
        self._start_pause_button.clicked.connect(self._on_start_pause_clicked)
        bottom.addWidget(self._start_pause_button, 0, Qt.AlignmentFlag.AlignBottom)

        hero_layout.addLayout(bottom)
        layout.addWidget(hero)

        # --- stats ------------------------------------------------------
        stats = QHBoxLayout()
        stats.setContentsMargins(0, 0, 0, 0)
        stats.setSpacing(14)
        self._stat_status = StatCard(
            "status", "Application status", "Paused", "Scheduler is paused", page
        )
        self._stat_interval = StatCard(
            "interval", "Current interval", "10 min", "Fixed interval", page
        )
        self._stat_count = StatCard(
            "session", "Session notifications", "0", "Shown since launch", page
        )
        stats.addWidget(self._stat_status, 1)
        stats.addWidget(self._stat_interval, 1)
        stats.addWidget(self._stat_count, 1)
        layout.addLayout(stats)

        # --- quick action ----------------------------------------------
        quick = QFrame(page)
        quick.setProperty("card", True)
        quick_layout = QHBoxLayout(quick)
        quick_layout.setContentsMargins(22, 16, 22, 16)
        quick_layout.setSpacing(18)

        quick_text = QVBoxLayout()
        quick_text.setContentsMargins(0, 0, 0, 0)
        quick_text.setSpacing(3)
        quick_title = QLabel("See it in action", quick)
        quick_title.setProperty("variant", "sectionTitle")
        quick_helper = QLabel(
            "Send a sample message to the top of your screen — even while scheduled notifications are paused.",
            quick,
        )
        quick_helper.setProperty("variant", "rowHelper")
        quick_helper.setWordWrap(True)
        quick_text.addWidget(quick_title)
        quick_text.addWidget(quick_helper)
        quick_layout.addLayout(quick_text, 1)

        self._dashboard_test_button = QPushButton("Send test notification", quick)
        self._dashboard_test_button.setProperty("variant", "secondary")
        self._dashboard_test_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self._dashboard_test_button.clicked.connect(self._controller.show_test_notification)
        quick_layout.addWidget(self._dashboard_test_button, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(quick)

        layout.addStretch(1)
        return page

    # ------------------------------------------------------------ geometry
    def _available_primary(self) -> QRect:
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            return QRect(0, 0, 1366, 728)
        geometry = screen.availableGeometry()
        return QRect(geometry) if geometry.isValid() else QRect(0, 0, 1366, 728)

    def _restore_window_geometry(self) -> None:
        window = self._settings.window()
        available = self._available_primary()
        min_w, min_h = self.minimumWidth(), self.minimumHeight()
        max_w = max(min_w, available.width() - 24)
        max_h = max(min_h, available.height() - 46)

        width = min(max(int(window.get("width") or 1100), min_w), max_w, MAX_WINDOW_WIDTH)
        height = min(max(int(window.get("height") or 720), min_h), max_h, MAX_WINDOW_HEIGHT)
        self.resize(width, height)

        saved_x = window.get("x")
        saved_y = window.get("y")
        if saved_x is None or saved_y is None:
            self._center_on_primary(width, height)
        else:
            if not self._place_on_visible_screen(int(saved_x), int(saved_y), width, height):
                self._center_on_primary(width, height)

        page = int(window.get("active_page") or 0)
        self.navigate(max(0, min(PAGE_COUNT - 1, page)))

    def _center_on_primary(self, width: int, height: int) -> None:
        available = self._available_primary()
        x = available.left() + max(0, (available.width() - width) // 2)
        y = available.top() + max(0, (available.height() - (height + 31)) // 2)
        self.move(x, y)

    def _place_on_visible_screen(self, x: int, y: int, width: int, height: int) -> bool:
        """Clamp a restored frame onto an existing screen; reject lost windows."""
        frame_height = height + 32
        candidate = QRect(x, y, width, frame_height)
        for screen in QGuiApplication.screens():
            available = screen.availableGeometry()
            intersection = available.intersected(candidate)
            if intersection.width() < 180 or intersection.height() < 90:
                continue
            target_x = x
            target_y = y
            if width <= available.width():
                target_x = max(available.left(), min(x, available.right() - width + 1))
            else:
                target_x = available.left()
            if frame_height <= available.height():
                target_y = max(available.top(), min(y, available.bottom() - frame_height + 1))
            else:
                target_y = available.top()
            self.move(target_x, target_y)
            return True
        return False

    def save_window_state(self) -> None:
        """Persist frame position, client size and the active page."""
        if not self.isVisible() or self.isMinimized():
            return
        try:
            frame = self.frameGeometry()
            self._settings.set_window_state(
                x=frame.x(),
                y=frame.y(),
                width=self.width(),
                height=self.height(),
                active_page=self._current_page,
            )
        except SettingsError as exc:
            logger.warning("Could not save window state: %s", exc)

    def present(self) -> None:
        """Bring the control panel to the foreground from the tray."""
        if self.isMinimized():
            self.showNormal()
        else:
            self.show()
        self.raise_()
        self.activateWindow()
        self._update_countdown()

    def force_close(self) -> None:
        self._quitting = True
        self.save_window_state()
        self._countdown_timer.stop()
        self._allow_close = True
        self.close()

    # ------------------------------------------------------------- signals
    def _connect_signals(self) -> None:
        self._timing_page.applyRequested.connect(self._controller.apply_timing)
        self._general_page.startWithWindowsChanged.connect(self._controller.set_start_with_windows)
        self._general_page.launchMinimizedChanged.connect(self._controller.set_launch_minimized)
        self._general_page.notificationsEnabledChanged.connect(self._controller.set_notifications_enabled)
        self._general_page.animationsEnabledChanged.connect(self._controller.set_animations_enabled)
        self._general_page.resetRequested.connect(self._on_reset_requested)
        self._messages_page.addRequested.connect(self._controller.add_message)
        self._messages_page.editRequested.connect(self._controller.update_message)
        self._messages_page.deleteRequested.connect(self._controller.delete_message)
        self._messages_page.messageToggleRequested.connect(self._controller.set_message_enabled)
        self._messages_page.categoryToggleRequested.connect(self._controller.set_category_enabled)
        self._messages_page.restoreRequested.connect(self._controller.restore_default_messages)
        self._audio_page.muteChanged.connect(self._controller.set_audio_muted)
        self._audio_page.effectsEnabledChanged.connect(self._controller.set_effects_enabled)
        self._audio_page.musicEnabledChanged.connect(self._controller.set_music_enabled)
        self._audio_page.masterVolumeChanged.connect(self._controller.set_master_volume)
        self._audio_page.effectsVolumeChanged.connect(self._controller.set_effects_volume)
        self._audio_page.musicVolumeChanged.connect(self._controller.set_music_volume)
        self._audio_page.musicFilesAdded.connect(self._controller.add_music_files)
        self._audio_page.removeMusicRequested.connect(self._controller.remove_music_file)
        self._audio_page.playRequested.connect(self._controller.play_music)
        self._audio_page.pauseRequested.connect(self._controller.pause_music)
        self._audio_page.stopRequested.connect(self._controller.stop_music)

    def _on_start_pause_clicked(self) -> None:
        self._controller.set_notifications_enabled(not self._scheduler.is_enabled)

    def _on_reset_requested(self) -> None:
        accepted = ConfirmDialog.ask(
            self,
            title="Reset all settings?",
            body=(
                "Timing, startup, visibility, animation, audio and saved window preferences will "
                "return to their defaults (your music files stay on disk). Your message library "
                "will not be changed."
            ),
            confirm_text="Reset settings",
            cancel_text="Keep my settings",
            destructive=True,
        )
        if accepted:
            self._controller.reset_settings()

    # -------------------------------------------------------- controller API
    def on_state_changed(self, running: bool) -> None:
        self._apply_running_state(running)
        self._update_countdown()

    def _apply_running_state(self, running: bool) -> None:
        if running:
            self._status_pill.setText("●  RUNNING")
            self._set_pill_variant("pillRunning")
            self._hero_title.setText("Your quiet companion is active.")
            self._hero_subtitle.setText(
                f"{paths.APP_NAME} will float a gentle reminder at the top of your screen, right on schedule."
            )
            self._stat_status.set_value("Running", "#9BE8B6")
            self._stat_status.set_hint("Scheduler is active")
            self._start_pause_button.setText("Pause notifications")
            self._sidebar_status_title.setText("Running")
            self._sidebar_dot.setStyleSheet(f"color: {theme.SUCCESS}; font-size: 13px; background: transparent;")
        else:
            self._status_pill.setText("●  PAUSED")
            self._set_pill_variant("pillPaused")
            self._hero_title.setText("Take a breather — nudges are paused.")
            self._hero_subtitle.setText(
                "The scheduler is resting. Start it again whenever you want the next gentle reminder."
            )
            self._stat_status.set_value("Paused", theme.GOLD_BRIGHT)
            self._stat_status.set_hint("Scheduler is paused")
            self._start_pause_button.setText("Start notifications")
            self._sidebar_status_title.setText("Paused")
            self._sidebar_dot.setStyleSheet(f"color: {theme.GOLD}; font-size: 13px; background: transparent;")

    def _set_pill_variant(self, variant: str) -> None:
        self._status_pill.setProperty("variant", variant)
        style = self._status_pill.style()
        style.unpolish(self._status_pill)
        style.polish(self._status_pill)
        self._status_pill.update()

    def on_settings_changed(self, settings: dict[str, Any]) -> None:
        timing = settings.get("timing", {})
        self._timing_page.load_from_settings(timing)
        self._general_page.sync_from_settings(settings)
        self._sync_audio_page(settings)
        self._refresh_interval_card(timing)
        self._apply_running_state(self._scheduler.is_enabled)
        self._update_countdown()

    def _sync_audio_page(self, settings: dict[str, Any]) -> None:
        audio = getattr(self._controller, "audio", None)
        if audio is None:
            audio = self._audio
        if audio is not None:
            try:
                self._audio_page.sync_from_settings(
                    settings,
                    music_state=audio.music_state,
                    current_track=audio.current_track_name,
                    has_playable=bool(audio.playable_music()),
                )
                return
            except Exception:
                logger.debug("Could not read audio playback state", exc_info=True)
        self._audio_page.sync_from_settings(settings)

    def _refresh_interval_card(self, timing: dict[str, Any]) -> None:
        min_v = int(timing.get("min_interval_minutes", 10))
        max_v = int(timing.get("max_interval_minutes", 15))
        random_on = bool(timing.get("random_interval", False))
        if random_on and max_v > min_v:
            self._stat_interval.set_value(f"{min_v}–{max_v} min")
            self._stat_interval.set_hint("Random interval")
        elif random_on:
            self._stat_interval.set_value(f"{min_v} min")
            self._stat_interval.set_hint("Random range (single value)")
        else:
            self._stat_interval.set_value(f"{min_v} min")
            self._stat_interval.set_hint("Fixed interval")

    def sync_general_from_settings(self, settings: dict[str, Any]) -> None:
        """Refresh only the general toggles (used by pause/resume/tray actions)."""
        self._general_page.sync_from_settings(settings)

    def on_session_count_changed(self, count: int) -> None:
        self._session_count = int(count)
        self._stat_count.set_value(str(self._session_count))
        self._stat_count.set_hint("Shown since launch")

    def on_schedule_changed(self) -> None:
        self._update_countdown()

    def _update_countdown(self) -> None:
        enabled = self._scheduler.is_enabled
        remaining = self._scheduler.seconds_remaining()

        if enabled and self._scheduler.is_delivering:
            countdown = "Now"
            schedule = "A message is on screen"
            sidebar_detail = "Delivering now"
            live_status = "Next notification: showing now"
        elif enabled and remaining is not None:
            total = max(0, int(math.ceil(remaining)))
            minutes, seconds = divmod(total, 60)
            countdown = f"{minutes:02d}:{seconds:02d}"
            clock = QTime.currentTime().addSecs(total).toString("HH:mm")
            schedule = f"Scheduled for {clock}"
            sidebar_detail = f"Next nudge in {countdown}"
            live_status = f"Next notification in {countdown}"
        else:
            countdown = "--:--"
            schedule = "Notifications are paused"
            sidebar_detail = "Paused in tray"
            live_status = "Next notification: paused"

        if self._hero_countdown.text() != countdown:
            self._hero_countdown.setText(countdown)
        if self._hero_schedule.text() != schedule:
            self._hero_schedule.setText(schedule)
        if self._sidebar_status_detail.text() != sidebar_detail:
            self._sidebar_status_detail.setText(sidebar_detail)
        self._timing_page.set_live_status(live_status)

    # --------------------------------------------------------------- toast
    def show_toast(self, message: str, tone: str = "success") -> None:
        if tone == "error":
            style = (
                "background-color: #251518; color: #F6B3B3; border: 1px solid #5A3036; "
                "border-radius: 12px; padding: 10px 18px; font-size: 13px; font-weight: 600;"
            )
        else:
            style = (
                "background-color: #1D1A12; color: #F4D47C; border: 1px solid #463B22; "
                "border-radius: 12px; padding: 10px 18px; font-size: 13px; font-weight: 600;"
            )
        self._toast.setStyleSheet(style)
        self._toast.setText(message)
        self._toast.setMaximumWidth(max(260, self.centralWidget().width() - 80))
        self._toast.adjustSize()
        self._position_toast()
        self._toast.show()
        self._toast.raise_()
        self._toast_timer.start(2800)

    def _hide_toast(self) -> None:
        self._toast.hide()

    def _position_toast(self) -> None:
        if not hasattr(self, "_toast") or not self._toast.isVisible():
            return
        central = self.centralWidget()
        if central is None:
            return
        self._toast.adjustSize()
        x = (central.width() - self._toast.width()) // 2
        y = central.height() - self._toast.height() - 22
        self._toast.move(max(12, x), max(12, y))

    # ------------------------------------------------------------ navigation
    def navigate(self, index: int, *, persist: bool = False) -> None:
        index = max(0, min(PAGE_COUNT - 1, int(index)))
        self._current_page = index
        self._stack.setCurrentIndex(index)
        if 0 <= index < len(self._nav_buttons):
            self._nav_buttons[index].setChecked(True)
        if index == PAGE_TIMING:
            self._update_countdown()
        if persist:
            self.save_window_state()

    @property
    def current_page(self) -> int:
        return self._current_page

    @property
    def timing_page(self) -> TimingSettingsPage:
        return self._timing_page

    @property
    def general_page(self) -> GeneralSettingsPage:
        return self._general_page

    @property
    def messages_page(self) -> MessagesPage:
        return self._messages_page

    @property
    def audio_page(self) -> AudioSettingsPage:
        return self._audio_page

    @property
    def messages(self) -> MessageManager:
        return self._messages

    def refresh_messages(self) -> None:
        """Re-render the Messages page from the live library."""
        self._messages_page.refresh(self._messages)

    # -------------------------------------------------------------- Qt events
    def _apply_dark_titlebar(self) -> None:
        if self._dark_titlebar_applied or sys.platform != "win32":
            return
        try:
            hwnd = int(self.winId())
            enabled = ctypes.c_int(1)
            dwmapi = ctypes.windll.dwmapi
            for attribute in (20, 19):
                dwmapi.DwmSetWindowAttribute(
                    ctypes.c_void_p(hwnd),
                    ctypes.c_uint(attribute),
                    ctypes.byref(enabled),
                    ctypes.sizeof(enabled),
                )
            self._dark_titlebar_applied = True
        except Exception as exc:  # pragma: no cover - cosmetic only
            logger.debug("Dark title bar unavailable: %s", exc)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._apply_dark_titlebar()
        if not self._countdown_timer.isActive():
            self._countdown_timer.start()
        self._update_countdown()

    def hideEvent(self, event) -> None:  # noqa: N802
        self._countdown_timer.stop()
        self._toast_timer.stop()
        self._toast.hide()
        super().hideEvent(event)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._position_toast()

    def changeEvent(self, event) -> None:  # noqa: N802
        if event.type() == QEvent.Type.WindowStateChange and self.isMinimized():
            self._countdown_timer.stop()
        elif event.type() == QEvent.Type.WindowStateChange and self.isVisible():
            if not self._countdown_timer.isActive():
                self._countdown_timer.start()
            self._update_countdown()
        super().changeEvent(event)

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        if self._allow_close or self._quitting:
            self.save_window_state()
            event.accept()
            return
        # Standard close hides to the system tray; the process keeps running.
        self.save_window_state()
        event.ignore()
        self.hide()
