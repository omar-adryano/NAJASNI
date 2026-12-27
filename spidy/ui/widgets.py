"""Small reusable widgets used by the control panel."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import (
    QEasingCurve,
    QEvent,
    QPointF,
    QRectF,
    QSize,
    Qt,
    QVariantAnimation,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QFont,
    QGuiApplication,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
)
from PySide6.QtWidgets import (
    QAbstractButton,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from spidy.ui import theme


# --------------------------------------------------------------- toggle
class ToggleSwitch(QAbstractButton):
    """Animated pill switch with keyboard and accessibility support."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setFixedSize(48, 28)
        self._position = 0.0
        self._animation = QVariantAnimation(self)
        self._animation.setDuration(160)
        self._animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._animation.valueChanged.connect(self._on_animation_value)
        self.toggled.connect(self._animate)

    def sizeHint(self) -> QSize:
        return QSize(48, 28)

    def _animate(self, checked: bool) -> None:
        self._animation.stop()
        self._animation.setStartValue(float(self._position))
        self._animation.setEndValue(1.0 if checked else 0.0)
        self._animation.start()

    def _on_animation_value(self, value: object) -> None:
        self._position = float(value)
        self.update()

    def set_checked_silently(self, checked: bool) -> None:
        """Update state without emitting signals or animating."""
        self._animation.stop()
        was_blocked = self.blockSignals(True)
        try:
            self.setChecked(bool(checked))
        finally:
            self.blockSignals(was_blocked)
        self._position = 1.0 if checked else 0.0
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt API
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(0.0, 0.0, 48.0, 28.0)
        position = self._position

        off_track = QColor("#252A35")
        on_track = QColor(theme.GOLD)
        track = QColor(
            int(off_track.red() + (on_track.red() - off_track.red()) * position),
            int(off_track.green() + (on_track.green() - off_track.green()) * position),
            int(off_track.blue() + (on_track.blue() - off_track.blue()) * position),
        )
        border = QColor("#3A4050") if position < 0.5 else QColor(theme.GOLD_BRIGHT)

        if not self.isEnabled():
            painter.setOpacity(0.4)
        elif self.underMouse():
            track = track.lighter(108) if position > 0.5 else track.lighter(118)
            border = border.lighter(112)

        painter.setPen(QPen(border, 1.0))
        painter.setBrush(track)
        painter.drawRoundedRect(rect.adjusted(0.5, 0.5, -0.5, -0.5), 13.5, 13.5)

        knob_off = QColor("#D3D6DE")
        knob_on = QColor("#17130A")
        knob = QColor(
            int(knob_off.red() + (knob_on.red() - knob_off.red()) * position),
            int(knob_off.green() + (knob_on.green() - knob_off.green()) * position),
            int(knob_off.blue() + (knob_on.blue() - knob_off.blue()) * position),
        )
        center = QPointF(14.0 + 20.0 * position, 14.0)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, 32))
        painter.drawEllipse(center + QPointF(0.0, 1.0), 10.0, 10.0)
        painter.setBrush(knob)
        painter.drawEllipse(center, 9.5, 9.5)

        if self.hasFocus():
            painter.setOpacity(1.0)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor(theme.GOLD_BRIGHT), 1.5))
            painter.drawRoundedRect(rect.adjusted(-3.0, -3.0, 3.0, 3.0), 16.0, 16.0)
        painter.end()

    def enterEvent(self, event) -> None:  # noqa: N802
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self.update()
        super().leaveEvent(event)


# --------------------------------------------------------- number stepper
class NumberStepper(QFrame):
    """Spin box with large custom minus / plus controls."""

    valueChanged = Signal(int)

    def __init__(
        self,
        minimum: int,
        maximum: int,
        value: int,
        suffix: str = "",
        accessible_name: str = "",
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("NumberStepper")
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(38)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(4, 3, 4, 3)
        layout.setSpacing(1)

        self.minus_button = QPushButton("−", self)
        self.minus_button.setObjectName("StepperButton")
        self.minus_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.minus_button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.minus_button.setAutoRepeat(True)
        self.minus_button.setAccessibleName(f"Decrease {accessible_name}".strip())

        self.spin = QSpinBox(self)
        self.spin.setObjectName("StepperValue")
        self.spin.setRange(minimum, maximum)
        self.spin.setValue(value)
        self.spin.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
        self.spin.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.spin.setAccessibleName(accessible_name)
        self.spin.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.spin.setKeyboardTracking(True)

        self.plus_button = QPushButton("+", self)
        self.plus_button.setObjectName("StepperButton")
        self.plus_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.plus_button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.plus_button.setAutoRepeat(True)
        self.plus_button.setAccessibleName(f"Increase {accessible_name}".strip())

        layout.addWidget(self.minus_button)
        layout.addWidget(self.spin)
        layout.addWidget(self.plus_button)

        self.suffix_label: Optional[QLabel] = None
        if suffix:
            self.suffix_label = QLabel(suffix, self)
            self.suffix_label.setObjectName("StepperSuffix")
            layout.addWidget(self.suffix_label)

        self.minus_button.clicked.connect(self.spin.stepDown)
        self.plus_button.clicked.connect(self.spin.stepUp)
        self.spin.valueChanged.connect(self._on_value_changed)
        self._update_buttons()

    def _on_value_changed(self, value: int) -> None:
        self._update_buttons()
        self.valueChanged.emit(value)

    def _update_buttons(self) -> None:
        enabled = self.isEnabled()
        self.minus_button.setEnabled(enabled and self.spin.value() > self.spin.minimum())
        self.plus_button.setEnabled(enabled and self.spin.value() < self.spin.maximum())

    def changeEvent(self, event) -> None:  # noqa: N802
        if event.type() == QEvent.Type.EnabledChange:
            self._update_buttons()
        super().changeEvent(event)

    # convenience wrappers
    def value(self) -> int:
        return self.spin.value()

    def setValue(self, value: int) -> None:  # noqa: N802
        self.spin.setValue(value)

    def set_checked_silently(self, value: int) -> None:
        blocked = self.spin.blockSignals(True)
        try:
            self.spin.setValue(value)
        finally:
            self.spin.blockSignals(blocked)
        self._update_buttons()


# --------------------------------------------------------------- stat card
class StatCard(QFrame):
    """Compact metric card for the dashboard."""

    def __init__(self, key: str, label: str, value: str = "—", hint: str = "", parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName(f"StatCard_{key}")
        self.setProperty("statCard", True)
        self.setMinimumHeight(126)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(4)

        self.label = QLabel(label.upper(), self)
        self.label.setProperty("variant", "statLabel")
        theme.apply_letter_spacing(self.label, 1.2)

        self.value_label = QLabel(value, self)
        self.value_label.setProperty("variant", "statValue")
        self.value_label.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)

        self.hint_label = QLabel(hint, self)
        self.hint_label.setProperty("variant", "statHint")

        layout.addWidget(self.label)
        layout.addWidget(self.value_label)
        layout.addWidget(self.hint_label)
        layout.addStretch(1)

    def set_value(self, text: str, color: Optional[str] = None) -> None:
        self.value_label.setText(text)
        self.value_label.setStyleSheet(f"color: {color};" if color else "")

    def set_hint(self, text: str) -> None:
        self.hint_label.setText(text)


# --------------------------------------------------------------- hero card
class HeroCard(QFrame):
    """Dashboard hero with a warm gradient and subtle gold ripple arcs."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("HeroCard")
        self.setMinimumHeight(236)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        bounds = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = QPainterPath()
        path.addRoundedRect(bounds, 21.5, 21.5)

        gradient = QLinearGradient(0.0, 0.0, float(self.width()), float(self.height()))
        gradient.setColorAt(0.0, QColor("#221D12"))
        gradient.setColorAt(0.42, QColor("#16161A"))
        gradient.setColorAt(1.0, QColor("#0F1218"))
        painter.fillPath(path, gradient)

        painter.save()
        painter.setClipPath(path)
        center = QPointF(float(self.width()) - 30.0, -10.0)
        for radius, alpha in ((95.0, 24), (150.0, 16), (210.0, 9)):
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor(226, 182, 76, alpha), 1.2))
            painter.drawEllipse(center, radius, radius)

        glow = QLinearGradient(0.0, float(self.height()), 0.0, float(self.height()) - 150.0)
        glow.setColorAt(0.0, QColor(226, 182, 76, 16))
        glow.setColorAt(1.0, QColor(226, 182, 76, 0))
        painter.fillRect(QRectF(0.0, float(self.height() - 150), float(self.width()), 150.0), glow)
        painter.restore()

        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor("#3B3220"), 1.0))
        painter.drawPath(path)
        painter.end()


# ---------------------------------------------------------- confirm dialog
class ConfirmDialog(QDialog):
    """Styled modal confirmation dialog (frameless + translucent shadow)."""

    SHADOW = 18

    def __init__(
        self,
        parent: Optional[QWidget],
        *,
        title: str,
        body: str,
        confirm_text: str,
        cancel_text: str = "Cancel",
        destructive: bool = False,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("ConfirmDialog")
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setModal(True)
        self.setWindowTitle("نجسني")
        self._destructive = destructive
        self._parent_window = parent.window() if parent is not None else None

        outer = QVBoxLayout(self)
        outer.setContentsMargins(self.SHADOW, self.SHADOW, self.SHADOW, self.SHADOW)

        self.panel = QFrame(self)
        self.panel.setObjectName("ConfirmPanel")
        self.panel.setStyleSheet(
            "QFrame#ConfirmPanel { background-color: #13161C; border: 1px solid #2C313D; border-radius: 18px; }"
        )
        outer.addWidget(self.panel)

        layout = QVBoxLayout(self.panel)
        layout.setContentsMargins(24, 22, 24, 20)
        layout.setSpacing(10)

        badge = QLabel("!", self.panel)
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        badge.setFixedSize(36, 36)
        badge.setStyleSheet(
            "background-color: #2A1A1D; color: #F0A9A9; border: 1px solid #503036; "
            "border-radius: 18px; font-size: 17px; font-weight: 800;"
            if destructive
            else "background-color: #251F12; color: #F4D47C; border: 1px solid #4A3E22; "
            "border-radius: 18px; font-size: 17px; font-weight: 800;"
        )
        layout.addWidget(badge, 0, Qt.AlignmentFlag.AlignLeft)

        title_label = QLabel(title, self.panel)
        title_label.setObjectName("DialogTitle")
        title_label.setWordWrap(True)
        body_label = QLabel(body, self.panel)
        body_label.setObjectName("DialogBody")
        body_label.setWordWrap(True)

        layout.addWidget(title_label)
        layout.addWidget(body_label)
        layout.addSpacing(8)

        buttons = QHBoxLayout()
        buttons.setSpacing(10)
        buttons.addStretch(1)
        cancel = QPushButton(cancel_text, self.panel)
        cancel.setProperty("variant", "secondary")
        cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        cancel.clicked.connect(self.reject)
        confirm = QPushButton(confirm_text, self.panel)
        confirm.setProperty("variant", "dangerSolid" if destructive else "primary")
        confirm.setCursor(Qt.CursorShape.PointingHandCursor)
        confirm.setDefault(True)
        confirm.clicked.connect(self.accept)
        buttons.addWidget(cancel)
        buttons.addWidget(confirm)
        layout.addLayout(buttons)

        self.setFixedWidth(440 + self.SHADOW * 2)

    @classmethod
    def ask(
        cls,
        parent: Optional[QWidget],
        *,
        title: str,
        body: str,
        confirm_text: str,
        cancel_text: str = "Cancel",
        destructive: bool = False,
    ) -> bool:
        dialog = cls(
            parent,
            title=title,
            body=body,
            confirm_text=confirm_text,
            cancel_text=cancel_text,
            destructive=destructive,
        )
        return dialog.exec() == QDialog.DialogCode.Accepted

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._center_on_parent()

    def _center_on_parent(self) -> None:
        self.adjustSize()
        parent = self._parent_window
        if parent is not None and parent.isVisible():
            center = parent.frameGeometry().center()
        else:
            screen = QGuiApplication.primaryScreen()
            if screen is None:
                return
            center = screen.availableGeometry().center()
        self.move(center.x() - self.width() // 2, center.y() - self.height() // 2)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        radius = 18 + self.SHADOW
        for step in range(self.SHADOW, 0, -1):
            alpha = max(1, int(18 * (1.0 - step / (self.SHADOW + 1)) ** 2))
            path = QPainterPath()
            path.addRoundedRect(
                QRectF(self.rect()).adjusted(step, step, -step, -step), radius, radius
            )
            painter.fillPath(path, QColor(0, 0, 0, alpha))
        painter.end()
