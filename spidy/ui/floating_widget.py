"""Custom frameless, always-on-top floating notification widget (Glass Red)."""

from __future__ import annotations

import ctypes
import logging
import sys
import unicodedata
from typing import Any, Optional

from PySide6.QtCore import (
    QEasingCurve,
    QEvent,
    QObject,
    QPoint,
    QPointF,
    QPropertyAnimation,
    QRect,
    QRectF,
    QSize,
    Qt,
    QTimer,
    QVariantAnimation,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QGuiApplication,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
    QScreen,
)
from PySide6.QtWidgets import (
    QBoxLayout,
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from spidy.ui import theme
from spidy.utils import paths

logger = logging.getLogger(__name__)

_TOKEN_UNSET = object()


def text_is_rtl(text: str) -> bool:
    """Unicode bidi rule P2/P3: the first strong character sets direction."""
    for char in text:
        direction = unicodedata.bidirectional(char)
        if direction == "L":
            return False
        if direction in ("R", "AL"):
            return True
    return False


def _draw_crown_pixmap(size: int = 40) -> QPixmap:
    """Draw the small red/gold crown mark used in the notification header."""
    size = max(24, int(size))
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pm)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    scale = size / 64.0
    painter.scale(scale, scale)

    # soft inner glow
    glow = QRadialGradient(QPointF(32, 34), 28)
    glow.setColorAt(0.0, QColor(255, 90, 90, 55))
    glow.setColorAt(1.0, QColor(255, 90, 90, 0))
    painter.fillRect(QRectF(0, 0, 64, 64), glow)

    # crown body
    crown = QPainterPath()
    crown.moveTo(16.0, 44.0)
    crown.lineTo(12.5, 24.0)
    crown.lineTo(23.5, 31.0)
    crown.lineTo(32.0, 18.0)
    crown.lineTo(40.5, 31.0)
    crown.lineTo(51.5, 24.0)
    crown.lineTo(48.0, 44.0)
    crown.closeSubpath()

    grad = QLinearGradient(QPointF(16, 18), QPointF(48, 46))
    grad.setColorAt(0.0, QColor("#FF8297"))
    grad.setColorAt(0.45, QColor("#FF244D"))
    grad.setColorAt(1.0, QColor("#A80029"))
    painter.setPen(QPen(QColor(255, 170, 150, 120), 1.2))
    painter.setBrush(grad)
    painter.drawPath(crown)

    # base
    base = QPainterPath()
    base.addRoundedRect(QRectF(16.0, 45.0, 32.0, 5.0), 2.5, 2.5)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#F12C52"))
    painter.drawPath(base)

    # jewels
    painter.setBrush(QColor("#FFF2F5"))
    for cx, cy, r in ((32.0, 18.0, 2.6), (12.5, 24.0, 2.2), (51.5, 24.0, 2.2)):
        painter.drawEllipse(QPointF(cx, cy), r, r)
    painter.setBrush(QColor("#FFC1CF"))
    for cx, cy, r in ((24.5, 30.0, 1.8), (39.5, 30.0, 1.8), (32.0, 34.5, 2.0)):
        painter.drawEllipse(QPointF(cx, cy), r, r)

    painter.end()
    return pm


class _NotificationPanel(QFrame):
    """Panel frame that paints a compact Discord-inspired toast."""

    def __init__(self, owner: "FloatingWidget", parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._owner = owner
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(1.0, 1.0, -1.0, -1.0)
        radius = 14.0
        path = QPainterPath()
        path.addRoundedRect(rect, radius, radius)

        # Flat, elevated charcoal surface with a faint neutral top lift.
        fill = QLinearGradient(rect.topLeft(), rect.bottomRight())
        fill.setColorAt(0.0, QColor(39, 40, 46, 250))
        fill.setColorAt(0.55, QColor(33, 34, 39, 252))
        fill.setColorAt(1.0, QColor(29, 30, 35, 252))
        painter.fillPath(path, fill)

        # Discord-like quiet outline, with no neon halo or thick frame.
        painter.setPen(QPen(QColor(57, 59, 66, 235), 1.0))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(path)

        # progress indicator at bottom edge, clipped to rounded card
        progress = max(0.0, min(1.0, float(self._owner.progress)))
        if progress > 0.0:
            painter.save()
            painter.setClipPath(path)
            track_h = 3.0
            track_rect = QRectF(rect.left() + 10.0, rect.bottom() - track_h - 5.0, rect.width() - 20.0, track_h)
            # track
            track_path = QPainterPath()
            track_path.addRoundedRect(track_rect, 1.5, 1.5)
            painter.fillPath(track_path, QColor(255, 255, 255, 17))
            # fill
            fill_w = track_rect.width() * progress
            if fill_w > 0.5:
                prog_rect = QRectF(track_rect.left(), track_rect.top(), fill_w, track_rect.height())
                prog_path = QPainterPath()
                prog_path.addRoundedRect(prog_rect, 1.5, 1.5)
                pg = QLinearGradient(prog_rect.left(), 0, prog_rect.right(), 0)
                pg.setColorAt(0.0, QColor("#7587FF"))
                pg.setColorAt(0.45, QColor("#5865F2"))
                pg.setColorAt(1.0, QColor("#8290FF"))
                painter.fillPath(prog_path, pg)
            painter.restore()

        painter.end()
        super().paintEvent(event)


class FloatingWidget(QWidget):
    """A single reusable translucent notification window.

    Only one message can be on screen at a time.  The widget uses a
    non-activating tool window and never takes keyboard focus.
    """

    notificationShown = Signal(object)
    notificationFinished = Signal(object)

    # Geometry constants (in logical pixels)
    SHADOW_H = 30
    SHADOW_TOP = 22
    SHADOW_BOTTOM = 34
    TOP_GAP = 14
    PANEL_WIDTH = 380
    PANEL_HEIGHT = 125
    PANEL_LEFT = 16
    PANEL_RIGHT = 14
    PANEL_TOP = 12
    PANEL_BOTTOM = 12
    ICON_SIZE = 40
    CLOSE_SIZE = 28
    HEADER_GAP = 10
    TEXT_GAP = 6
    CARD_RADIUS = 22

    MIN_CARD_WIDTH = PANEL_WIDTH
    MAX_CARD_WIDTH = PANEL_WIDTH
    MIN_CARD_HEIGHT = PANEL_HEIGHT
    ENTER_DURATION_MS = 420
    EXIT_DURATION_MS = 320
    MIN_DURATION_MS = 250
    PROGRESS_TICK_MS = 33

    STATE_IDLE = "idle"
    STATE_ENTERING = "entering"
    STATE_VISIBLE = "visible"
    STATE_EXITING = "exiting"

    _WINDOWS_GWL_EXSTYLE = -20
    _WS_EX_NOACTIVATE = 0x08000000
    _WS_EX_TOOLWINDOW = 0x00000080
    _WS_EX_APPWINDOW = 0x00040000
    _HWND_TOPMOST = -1
    _SWP_NOSIZE = 0x0001
    _SWP_NOMOVE = 0x0002
    _SWP_NOACTIVATE = 0x0010

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("NAJASNINotificationWidget")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setAutoFillBackground(False)
        transparent_palette = self.palette()
        transparent_palette.setColor(self.backgroundRole(), QColor(0, 0, 0, 0))
        self.setPalette(transparent_palette)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_QuitOnClose, False)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setAccessibleName(f"{paths.APP_NAME} notification")

        # State
        self._state = self.STATE_IDLE
        self._token: object = None
        self._message_text = ""
        self._rtl = False
        self._duration_ms = 6000
        self._animations_enabled = True
        self._target_pos = QPoint(0, 0)
        self._offscreen_pos = QPoint(0, -1000)
        self._native_prepared = False
        self._observed_screen: Optional[QScreen] = None
        self._progress = 1.0
        self._progress_remaining_ms = 0
        self._blur_applied = False

        # Layout
        outer = QVBoxLayout(self)
        outer.setContentsMargins(self.SHADOW_H, self.SHADOW_TOP, self.SHADOW_H, self.SHADOW_BOTTOM)
        outer.setSpacing(0)

        self._panel = _NotificationPanel(self, self)
        self._panel.setObjectName("NotificationPanel")
        self._panel.setStyleSheet(
            """
            QFrame#NotificationPanel {
                background: transparent;
                border: none;
                border-radius: 20px;
            }
            QLabel#WidgetBrand {
                color: #F2F3F5;
                background: transparent;
                font-family: "Segoe UI";
                font-size: 15px;
                font-weight: 700;
            }
            QLabel#WidgetSubtitle {
                color: #A8ABB5;
                background: transparent;
                font-family: "Segoe UI";
                font-size: 12px;
                font-weight: 500;
            }
            QLabel#WidgetSeparator {
                color: #737681;
                background: transparent;
                font-size: 12px;
            }
            QLabel#WidgetMessage {
                color: #FFF9FA;
                background: transparent;
            }
            QPushButton#CloseButton {
                background: rgba(255, 255, 255, 5);
                border: 1px solid rgba(255, 255, 255, 24);
                border-radius: 15px;
                color: rgba(255, 255, 255, 205);
                font-family: "Segoe UI";
                font-size: 16px;
                font-weight: 500;
                padding: 0px 0px 1px 0px;
            }
            QPushButton#CloseButton:hover {
                background: rgba(255, 45, 78, 95);
                border: 1px solid rgba(255, 95, 120, 180);
                color: #FFFFFF;
            }
            QPushButton#CloseButton:pressed {
                background: rgba(176, 18, 48, 180);
                color: #FFFFFF;
            }
            """
        )
        outer.addWidget(self._panel)

        root = QVBoxLayout(self._panel)
        root.setContentsMargins(self.PANEL_LEFT, self.PANEL_TOP, self.PANEL_RIGHT, self.PANEL_BOTTOM)
        root.setSpacing(self.TEXT_GAP)

        # Header row
        header = QHBoxLayout()
        self._header_layout = header
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(self.HEADER_GAP)
        # Keep the chrome anchored in the same physical corners for Arabic
        # and English. The message itself gets its own direction below.
        header.setDirection(QBoxLayout.Direction.LeftToRight)

        self._icon_wrap = QFrame(self._panel)
        self._icon_wrap.setObjectName("IconWrap")
        self._icon_wrap.setFixedSize(self.ICON_SIZE, self.ICON_SIZE)
        self._icon_wrap.setStyleSheet(
            """
            QFrame#IconWrap {
                background: #30242A;
                border: 1px solid #493039;
                border-radius: 22px;
            }
            """
        )
        icon_layout = QVBoxLayout(self._icon_wrap)
        icon_layout.setContentsMargins(0, 0, 0, 0)
        icon_layout.setSpacing(0)
        self._icon_label = QLabel(self._icon_wrap)
        self._icon_label.setObjectName("WidgetIcon")
        self._icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._icon_label.setPixmap(_draw_crown_pixmap(28))
        self._icon_label.setFixedSize(self.ICON_SIZE, self.ICON_SIZE)
        icon_layout.addWidget(self._icon_label, 0, Qt.AlignmentFlag.AlignCenter)

        title_row = QHBoxLayout()
        title_row.setContentsMargins(0, 0, 0, 0)
        title_row.setSpacing(8)
        title_row.setDirection(QBoxLayout.Direction.LeftToRight)

        self._brand_label = QLabel(paths.APP_NAME, self._panel)
        self._brand_label.setObjectName("WidgetBrand")
        self._brand_label.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
        self._brand_label.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self._brand_label.setFont(theme.make_font(15, weight=QFont.Weight.Bold))

        self._separator_label = QLabel("•", self._panel)
        self._separator_label.setObjectName("WidgetSeparator")
        self._separator_label.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)

        self._subtitle_label = QLabel("رسالة عشوائية", self._panel)
        self._subtitle_label.setObjectName("WidgetSubtitle")
        self._subtitle_label.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
        self._subtitle_label.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

        title_row.addWidget(self._brand_label, 0, Qt.AlignmentFlag.AlignVCenter)
        title_row.addWidget(self._separator_label, 0, Qt.AlignmentFlag.AlignVCenter)
        title_row.addWidget(self._subtitle_label, 0, Qt.AlignmentFlag.AlignVCenter)
        title_row.addStretch(1)

        self._close_button = QPushButton("×", self._panel)
        self._close_button.setObjectName("CloseButton")
        self._close_button.setFixedSize(self.CLOSE_SIZE, self.CLOSE_SIZE)
        self._close_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self._close_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._close_button.setAccessibleName("Dismiss notification")
        self._close_button.setToolTip("Dismiss")
        self._close_button.clicked.connect(self._on_close_clicked)

        header.addWidget(self._icon_wrap, 0, Qt.AlignmentFlag.AlignVCenter)
        header.addLayout(title_row, 1)
        header.addWidget(self._close_button, 0, Qt.AlignmentFlag.AlignTop)

        # Message
        self._message_label = QLabel("", self._panel)
        self._message_label.setObjectName("WidgetMessage")
        self._message_label.setWordWrap(True)
        self._message_label.setTextFormat(Qt.TextFormat.PlainText)
        self._message_label.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
        self._message_label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self._message_label.setFont(theme.message_font(18))

        root.addLayout(header)
        root.addWidget(self._message_label, 1)

        # Keep a hidden accent object for compatibility with external lookups.
        self._accent = QFrame(self._panel)
        self._accent.setObjectName("AccentBar")
        self._accent.hide()

        # Subtle neutral elevation shadow, like a native desktop toast.
        glow = QGraphicsDropShadowEffect(self._panel)
        glow.setBlurRadius(24)
        glow.setOffset(0, 5)
        glow.setColor(QColor(0, 0, 0, 110))
        self._panel.setGraphicsEffect(glow)

        # Animations & timers
        self._enter_anim = QPropertyAnimation(self, b"pos", self)
        self._enter_anim.setDuration(self.ENTER_DURATION_MS)
        self._enter_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._enter_anim.finished.connect(self._on_enter_finished)

        self._exit_anim = QPropertyAnimation(self, b"pos", self)
        self._exit_anim.setDuration(self.EXIT_DURATION_MS)
        self._exit_anim.setEasingCurve(QEasingCurve.Type.InCubic)
        self._exit_anim.finished.connect(self._on_exit_finished)

        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self._begin_exit)

        self._progress_anim = QVariantAnimation(self)
        self._progress_anim.setStartValue(1.0)
        self._progress_anim.setEndValue(0.0)
        self._progress_anim.setEasingCurve(QEasingCurve.Type.Linear)
        self._progress_anim.valueChanged.connect(self._on_progress_value)

        self._bind_screen_signals()

    # ----------------------------------------------------------- properties
    @property
    def state(self) -> str:
        return self._state

    @property
    def token(self) -> object:
        return self._token

    @property
    def message_text(self) -> str:
        return self._message_text

    @property
    def target_position(self) -> QPoint:
        return QPoint(self._target_pos)

    @property
    def offscreen_position(self) -> QPoint:
        return QPoint(self._offscreen_pos)

    @property
    def is_active(self) -> bool:
        return self._state != self.STATE_IDLE or self._token is not None

    @property
    def panel(self) -> QFrame:
        return self._panel

    @property
    def message_label(self) -> QLabel:
        return self._message_label

    @property
    def close_button(self) -> QPushButton:
        return self._close_button

    @property
    def enter_animation(self) -> QPropertyAnimation:
        return self._enter_anim

    @property
    def exit_animation(self) -> QPropertyAnimation:
        return self._exit_anim

    @property
    def progress(self) -> float:
        return float(self._progress)

    # --------------------------------------------------------------- screen
    def _bind_screen_signals(self) -> None:
        app = QGuiApplication.instance()
        if app is not None and hasattr(app, "primaryScreenChanged"):
            try:
                app.primaryScreenChanged.connect(self._on_primary_screen_changed)
            except (RuntimeError, TypeError):  # pragma: no cover - defensive
                pass
        self._attach_screen(QGuiApplication.primaryScreen())

    def _attach_screen(self, screen: Optional[QScreen]) -> None:
        if self._observed_screen is screen:
            return
        old = self._observed_screen
        if old is not None:
            for signal_name, slot in (
                ("geometryChanged", self._on_screen_geometry_changed),
                ("availableGeometryChanged", self._on_screen_geometry_changed),
                ("logicalDotsPerInchChanged", self._on_screen_geometry_changed),
            ):
                try:
                    getattr(old, signal_name).disconnect(slot)
                except (RuntimeError, TypeError):
                    pass
        self._observed_screen = screen
        if screen is not None:
            for signal_name, slot in (
                ("geometryChanged", self._on_screen_geometry_changed),
                ("availableGeometryChanged", self._on_screen_geometry_changed),
                ("logicalDotsPerInchChanged", self._on_screen_geometry_changed),
            ):
                try:
                    getattr(screen, signal_name).connect(slot)
                except (RuntimeError, TypeError):
                    pass

    def _on_primary_screen_changed(self, screen: Optional[QScreen]) -> None:
        self._attach_screen(screen)
        self._handle_screen_change()

    def _on_screen_geometry_changed(self, *_args: Any) -> None:
        self._handle_screen_change()

    def _available_geometry(self) -> QRect:
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            return QRect(0, 0, 1280, 720)
        geometry = screen.availableGeometry()
        if not geometry.isValid() or geometry.width() < 100 or geometry.height() < 100:
            geometry = screen.geometry()
        if not geometry.isValid():
            return QRect(0, 0, 1280, 720)
        return QRect(geometry)

    def _handle_screen_change(self) -> None:
        """Never leave an on-screen notification outside the new screen bounds."""
        if self._state == self.STATE_IDLE and not self.isVisible():
            return
        if self._state == self.STATE_EXITING:
            self._finish_exit()
            return
        if not self._message_text:
            return
        # Recompute geometry for the new screen.  A notification that was
        # entering is snapped to its final visible position while its remaining
        # display timer keeps running; this avoids an off-screen limbo state.
        remaining = self._hide_timer.remainingTime() if self._hide_timer.isActive() else None
        self._enter_anim.stop()
        self._layout_for_text(self._message_text)
        self.move(self._target_pos)
        if self._state == self.STATE_ENTERING:
            self._state = self.STATE_VISIBLE
            if remaining and remaining > 0:
                self._start_progress(remaining)
                self._hide_timer.start(remaining)
            else:
                self._start_progress(self._duration_ms)
                self._hide_timer.start(self._duration_ms)
        elif remaining is not None and remaining >= 0:
            rem = max(1, remaining)
            self._start_progress(rem)
            self._hide_timer.start(rem)

    # -------------------------------------------------------------- layout
    def _card_extra_width(self) -> int:
        # horizontal chrome = panel margins + icon + gaps + close
        return self.PANEL_LEFT + self.PANEL_RIGHT + self.ICON_SIZE + self.HEADER_GAP + self.CLOSE_SIZE + 8

    def _layout_for_text(self, text: str) -> None:
        """Compute adaptive size, direction and off-screen/target positions."""
        available = self._available_geometry()
        rtl = text_is_rtl(text)
        self._rtl = rtl
        direction = Qt.LayoutDirection.RightToLeft if rtl else Qt.LayoutDirection.LeftToRight
        # Keep the card chrome in physical LTR order and set direction only on
        # the message label. This keeps close and icon corners stable in Arabic.
        self._panel.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self._header_layout.setDirection(QBoxLayout.Direction.LeftToRight)
        self._icon_wrap.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self._close_button.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self._message_label.setLayoutDirection(direction)

        card_width = self.PANEL_WIDTH
        card_height = self.PANEL_HEIGHT
        label_width = card_width - self.PANEL_LEFT - self.PANEL_RIGHT
        wrap_flags = Qt.TextFlag.TextWordWrap
        font = theme.message_font(14)
        metrics = QFontMetrics(font)
        max_text_height = metrics.lineSpacing() * 2 + 2
        bounds = metrics.boundingRect(QRect(0, 0, label_width, 100_000), int(wrap_flags), text)
        text_height = max(metrics.lineSpacing(), bounds.height())

        display_text = text
        if text_height > max_text_height:
            display_text = self._truncate_to_fit(text, metrics, label_width, max_text_height, wrap_flags)
            bounds = metrics.boundingRect(
                QRect(0, 0, label_width, 100_000), int(wrap_flags), display_text
            )
            text_height = max(metrics.lineSpacing(), bounds.height())

        # Reserve exactly two message lines inside the fixed card.
        label_height = max_text_height + 2

        align = (
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
            if rtl
            else Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )
        self._brand_label.setAlignment(
            (Qt.AlignmentFlag.AlignRight if rtl else Qt.AlignmentFlag.AlignLeft)
            | Qt.AlignmentFlag.AlignVCenter
        )
        self._subtitle_label.setAlignment(
            (Qt.AlignmentFlag.AlignRight if rtl else Qt.AlignmentFlag.AlignLeft)
            | Qt.AlignmentFlag.AlignVCenter
        )
        self._message_label.setFont(font)
        self._message_label.setWordWrap(True)
        self._message_label.setAlignment(align)
        self._message_label.setMinimumHeight(label_height)
        self._message_label.setMaximumHeight(label_height)
        self._message_label.setText(display_text)

        window_width = card_width + self.SHADOW_H * 2
        window_height = card_height + self.SHADOW_TOP + self.SHADOW_BOTTOM
        self.setFixedSize(window_width, window_height)
        self._panel.setFixedSize(card_width, card_height)

        x = available.left() + (available.width() - window_width) // 2
        target_y = available.top() + self.TOP_GAP
        offscreen_y = available.top() - window_height - 6
        self._target_pos = QPoint(x, target_y)
        self._offscreen_pos = QPoint(x, offscreen_y)
        self.layout().activate()
        self.update()

    @staticmethod
    def _truncate_to_fit(
        text: str,
        metrics: QFontMetrics,
        width: int,
        max_height: int,
        flags: Qt.TextFlag,
    ) -> str:
        """Trim very long messages to the available screen height."""
        low, high = 0, len(text)
        best = "…"
        while low <= high:
            mid = (low + high) // 2
            candidate = text[:mid].rstrip() + "…"
            bounds = metrics.boundingRect(QRect(0, 0, width, 100_000), int(flags), candidate)
            if bounds.height() <= max_height:
                best = candidate
                low = mid + 1
            else:
                high = mid - 1
        return best

    # ----------------------------------------------------- native Windows
    def _prepare_native_window(self) -> None:
        if sys.platform != "win32":
            return
        try:
            hwnd = int(self.winId())
            user32 = ctypes.windll.user32
            if ctypes.sizeof(ctypes.c_void_p) == 8:
                get_long = user32.GetWindowLongPtrW
                set_long = user32.SetWindowLongPtrW
                get_long.restype = ctypes.c_longlong
                get_long.argtypes = [ctypes.c_void_p, ctypes.c_int]
                set_long.restype = ctypes.c_longlong
                set_long.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_longlong]
                style = int(get_long(ctypes.c_void_p(hwnd), self._WINDOWS_GWL_EXSTYLE))
                new_style = (
                    (style | self._WS_EX_NOACTIVATE | self._WS_EX_TOOLWINDOW | 0x00000008)
                    & ~self._WS_EX_APPWINDOW
                )
                set_long(ctypes.c_void_p(hwnd), self._WINDOWS_GWL_EXSTYLE, new_style)
            else:  # pragma: no cover - 32-bit Python
                get_long = user32.GetWindowLongW
                set_long = user32.SetWindowLongW
                style = int(get_long(ctypes.c_void_p(hwnd), self._WINDOWS_GWL_EXSTYLE))
                new_style = (
                    (style | self._WS_EX_NOACTIVATE | self._WS_EX_TOOLWINDOW | 0x00000008)
                    & ~self._WS_EX_APPWINDOW
                )
                set_long(ctypes.c_void_p(hwnd), self._WINDOWS_GWL_EXSTYLE, new_style)
            self._native_prepared = True
        except Exception as exc:  # pragma: no cover - native safety net
            logger.debug("Could not apply native window flags: %s", exc)

    def _apply_windows_backdrop(self) -> None:
        """Leave transparent margins to Qt's per-pixel window composition.

        DWM system backdrops cover the full native window rectangle on some
        Windows builds, including the rounded transparent margins. The card is
        intentionally self-painted so those margins remain alpha zero.
        """
        self._blur_applied = False

    def _enforce_topmost(self) -> None:
        if sys.platform != "win32" or not self._native_prepared:
            return
        try:
            hwnd = int(self.winId())
            user32 = ctypes.windll.user32
            user32.SetWindowPos.restype = ctypes.c_bool
            user32.SetWindowPos.argtypes = [
                ctypes.c_void_p,
                ctypes.c_void_p,
                ctypes.c_int,
                ctypes.c_int,
                ctypes.c_int,
                ctypes.c_int,
                ctypes.c_uint,
            ]
            user32.SetWindowPos(
                ctypes.c_void_p(hwnd),
                ctypes.c_void_p(self._HWND_TOPMOST),
                0,
                0,
                0,
                0,
                self._SWP_NOMOVE | self._SWP_NOSIZE | self._SWP_NOACTIVATE,
            )
        except Exception as exc:  # pragma: no cover
            logger.debug("Could not enforce topmost flag: %s", exc)

    # ------------------------------------------------------------- lifecycle
    def show_notification(
        self,
        message: str | dict[str, Any],
        *,
        token: object = None,
        duration_ms: int = 6000,
        animations_enabled: bool = True,
    ) -> None:
        """Display one message immediately, replacing any active message."""
        if isinstance(message, dict):
            text = str(message.get("text", ""))
            if token is None:
                token = message.get("_token")
        else:
            text = str(message)
        text = text.strip()
        if not text:
            text = "…"

        # Ensure an existing notification is fully closed and accounted for.
        if self._state != self.STATE_IDLE or self._token is not None or self.isVisible():
            self._cancel_current(emit=True)

        self._message_text = text
        self._token = token
        self._duration_ms = max(self.MIN_DURATION_MS, int(duration_ms))
        self._animations_enabled = bool(animations_enabled)
        self.setAccessibleDescription(text)

        self._layout_for_text(text)
        self._progress = 1.0
        self._panel.update()
        self._prepare_native_window()

        # Always start fully above the screen so repeated notifications can
        # never inherit a stale position from an interrupted exit animation.
        self.move(self._offscreen_pos)
        self.show()
        self._apply_windows_backdrop()
        self._enforce_topmost()
        self.notificationShown.emit(self._token)

        if self._animations_enabled:
            self._state = self.STATE_ENTERING
            self._enter_anim.stop()
            self._enter_anim.setStartValue(self._offscreen_pos)
            self._enter_anim.setEndValue(self._target_pos)
            self._enter_anim.setDuration(self.ENTER_DURATION_MS)
            self._enter_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
            self._enter_anim.start()
        else:
            self.move(self._target_pos)
            self._state = self.STATE_VISIBLE
            self._start_progress(self._duration_ms)
            self._hide_timer.start(self._duration_ms)

    def _on_enter_finished(self) -> None:
        if self._state != self.STATE_ENTERING:
            return
        self.move(self._target_pos)
        self._state = self.STATE_VISIBLE
        self._start_progress(self._duration_ms)
        self._hide_timer.start(self._duration_ms)

    def _begin_exit(self) -> None:
        if self._state != self.STATE_VISIBLE:
            return
        self._stop_progress()
        if self._animations_enabled:
            self._state = self.STATE_EXITING
            self._exit_anim.stop()
            self._exit_anim.setStartValue(self.pos())
            self._exit_anim.setEndValue(self._offscreen_pos)
            self._exit_anim.setDuration(self.EXIT_DURATION_MS)
            self._exit_anim.setEasingCurve(QEasingCurve.Type.InCubic)
            self._exit_anim.start()
        else:
            self._finish_exit()

    def _on_exit_finished(self) -> None:
        if self._state != self.STATE_EXITING:
            return
        self._finish_exit()

    def _finish_exit(self) -> None:
        if self._state == self.STATE_IDLE and not self.isVisible():
            return
        self._stop_runtime()
        token = self._token
        self._token = None
        self._message_text = ""
        self._state = self.STATE_IDLE
        self._progress = 0.0
        self.hide()
        self.move(self._offscreen_pos)
        self.notificationFinished.emit(token)

    def _stop_runtime(self) -> None:
        self._enter_anim.stop()
        self._exit_anim.stop()
        self._hide_timer.stop()
        self._stop_progress()

    def _cancel_current(self, *, emit: bool) -> None:
        was_active = self._state != self.STATE_IDLE or self._token is not None or self.isVisible()
        self._stop_runtime()
        token = self._token
        self._token = None
        self._message_text = ""
        self._state = self.STATE_IDLE
        self._progress = 0.0
        if self.isVisible():
            self.hide()
        self.move(self._offscreen_pos)
        if emit and was_active:
            self.notificationFinished.emit(token)

    def _on_close_clicked(self) -> None:
        self.dismiss(animated=True)

    def dismiss(self, *, animated: bool = True, token: object = _TOKEN_UNSET) -> None:
        """Close the current notification.

        ``token`` optionally targets a specific notification; when supplied,
        the request is ignored if another notification has replaced it.
        """
        if token is not _TOKEN_UNSET and token != self._token:
            return
        if self._state == self.STATE_IDLE:
            return
        if animated and self._animations_enabled and self._state in (self.STATE_VISIBLE, self.STATE_ENTERING):
            if self._state == self.STATE_ENTERING:
                self._enter_anim.stop()
                self._state = self.STATE_VISIBLE
            self._begin_exit()
        else:
            self._cancel_current(emit=True)

    def shutdown(self) -> None:
        """Immediately stop animations/timers and close without emitting."""
        self._stop_runtime()
        was_visible = self.isVisible()
        self._token = None
        self._message_text = ""
        self._state = self.STATE_IDLE
        self._progress = 1.0
        if was_visible:
            self.hide()
        self.move(self._offscreen_pos)

    # ------------------------------------------------------------- progress
    def _start_progress(self, duration_ms: int) -> None:
        duration = max(1, int(duration_ms))
        self._progress = 1.0
        self._progress_anim.stop()
        self._progress_anim.setDuration(duration)
        self._progress_anim.setStartValue(1.0)
        self._progress_anim.setEndValue(0.0)
        self._progress_anim.start()
        self._panel.update()

    def _stop_progress(self) -> None:
        self._progress_anim.stop()

    def _on_progress_value(self, value: object) -> None:
        try:
            self._progress = float(value)
        except (TypeError, ValueError):
            return
        if self._panel.isVisible():
            self._panel.update()

    # ----------------------------------------------------------------- Qt
    def event(self, event: QEvent) -> bool:
        # The window must never take keyboard focus, even if a native shell
        # tries to activate it.  Consuming activation events keeps typing in
        # the foreground application completely undisturbed.
        if event.type() in (QEvent.Type.WindowActivate, QEvent.Type.FocusIn):
            return True
        return super().event(event)

    def moveEvent(self, event) -> None:  # noqa: N802
        super().moveEvent(event)
        if self._state != self.STATE_IDLE:
            self.update()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self.update()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._apply_windows_backdrop()

    def paintEvent(self, event) -> None:  # noqa: N802
        """Paint a restrained neutral elevation shadow behind the toast."""
        painter = QPainter(self)
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
        painter.fillRect(self.rect(), QColor(0, 0, 0, 0))
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        card = QRectF(
            self.SHADOW_H,
            self.SHADOW_TOP,
            self.width() - self.SHADOW_H * 2,
            self.height() - self.SHADOW_TOP - self.SHADOW_BOTTOM,
        )

        # Dark drop shadow.
        max_shadow = min(self.SHADOW_H, self.SHADOW_BOTTOM) - 2
        for step in range(max_shadow, 0, -1):
            falloff = 1.0 - (step / float(max_shadow + 1))
            alpha = max(1, int(32 * falloff * falloff))
            shadow_rect = card.adjusted(-step, -step + 4.0, step, step + 5.0)
            path = QPainterPath()
            path.addRoundedRect(shadow_rect, self.CARD_RADIUS + step, self.CARD_RADIUS + step)
            painter.fillPath(path, QColor(0, 0, 0, alpha))

        painter.end()
