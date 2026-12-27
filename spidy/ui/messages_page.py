"""Messages management page (Phase 2, extended with per-message sounds).

``MessagesPage`` is presentation only: it reads a :class:`MessageManager` to
render the library, and emits intent signals when the user adds, edits,
deletes, toggles or restores messages.  ``NajsniController`` performs the
actual changes/persistence and then calls ``refresh`` again.  Each message
can carry a ``sound_id``; the editor offers a sound picker, preview and
import of a local WAV/MP3 through the optional :class:`AudioManager`.

Arabic message text is rendered RTL and right-aligned automatically using the
same bidi rule as the floating notification widget.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Optional

from PySide6.QtCore import QPoint, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QGuiApplication, QPainter, QPainterPath
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from spidy.core.message_manager import MAX_MESSAGE_LENGTH, MessageManager
from spidy.ui import theme
from spidy.ui.floating_widget import text_is_rtl
from spidy.ui.widgets import ConfirmDialog, ToggleSwitch
from spidy.utils import paths

SOUND_FILE_FILTER = "Sound effects (*.wav *.mp3);;All files (*)"
DEFAULT_SOUND_LABEL = "Default chime"
SILENT_SOUND_LABEL = "Silent"


# --------------------------------------------------------------- flow layout
class FlowLayout(QLayout):
    """Left-to-right wrapping layout used for the category filter chips."""

    def __init__(
        self,
        parent: Optional[QWidget] = None,
        margin: int = 0,
        h_spacing: int = 8,
        v_spacing: int = 8,
    ) -> None:
        super().__init__(parent)
        self._items: list[Any] = []
        self._h_spacing = h_spacing
        self._v_spacing = v_spacing
        self.setContentsMargins(margin, margin, margin, margin)

    def addItem(self, item: Any) -> None:  # noqa: N802 - Qt API
        self._items.append(item)

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, index: int) -> Any:  # noqa: N802 - Qt API
        if 0 <= index < len(self._items):
            return self._items[index]
        return None

    def takeAt(self, index: int) -> Any:  # noqa: N802 - Qt API
        if 0 <= index < len(self._items):
            return self._items.pop(index)
        return None

    def expandingDirections(self) -> Qt.Orientation:  # noqa: N802 - Qt API
        return Qt.Orientation(0)

    def hasHeightForWidth(self) -> bool:  # noqa: N802 - Qt API
        return True

    def heightForWidth(self, width: int) -> int:  # noqa: N802 - Qt API
        return self._do_layout(QRect(0, 0, width, 0), test_only=True)

    def setGeometry(self, rect: QRect) -> None:  # noqa: N802 - Qt API
        super().setGeometry(rect)
        self._do_layout(rect, test_only=False)

    def sizeHint(self) -> QSize:  # noqa: N802 - Qt API
        return self.minimumSize()

    def minimumSize(self) -> QSize:  # noqa: N802 - Qt API
        size = QSize()
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        margins = self.contentsMargins()
        size += QSize(margins.left() + margins.right(), margins.top() + margins.bottom())
        return size

    def _do_layout(self, rect: QRect, *, test_only: bool) -> int:
        margins = self.contentsMargins()
        effective = rect.adjusted(margins.left(), margins.top(), -margins.right(), -margins.bottom())
        x = effective.x()
        y = effective.y()
        line_height = 0
        for item in self._items:
            hint = item.sizeHint()
            next_x = x + hint.width() + self._h_spacing
            if next_x - self._h_spacing > effective.right() + 1 and line_height > 0:
                x = effective.x()
                y = y + line_height + self._v_spacing
                next_x = x + hint.width() + self._h_spacing
                line_height = 0
            if not test_only:
                item.setGeometry(QRect(QPoint(x, y), hint))
            x = next_x
            line_height = max(line_height, hint.height())
        return y + line_height - rect.y() + margins.bottom()


# -------------------------------------------------------------- small pieces
class SummaryTile(QFrame):
    """Compact metric tile shown at the top of the Messages page."""

    def __init__(self, key: str, caption: str, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName(f"MessageSummary_{key}")
        self.setProperty("statCard", True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 14, 18, 14)
        layout.setSpacing(2)

        self.value_label = QLabel("0", self)
        self.value_label.setProperty("variant", "statValue")
        self.caption_label = QLabel(caption.upper(), self)
        self.caption_label.setProperty("variant", "statLabel")
        theme.apply_letter_spacing(self.caption_label, 1.1)
        self.hint_label = QLabel("", self)
        self.hint_label.setProperty("variant", "statHint")
        self.hint_label.setWordWrap(True)

        layout.addWidget(self.value_label)
        layout.addWidget(self.caption_label)
        layout.addWidget(self.hint_label)

    def set_value(self, text: str, color: Optional[str] = None) -> None:
        self.value_label.setText(text)
        self.value_label.setStyleSheet(f"color: {color};" if color else "")

    def set_hint(self, text: str) -> None:
        self.hint_label.setText(text)


def _clear_layout(layout: QLayout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        widget = item.widget()
        if widget is not None:
            widget.hide()
            widget.setParent(None)
            widget.deleteLater()


# ------------------------------------------------------------------- row
class MessageRow(QFrame):
    """One message in the library: enable switch, text, category, edit, delete."""

    toggled = Signal(str, bool)
    editRequested = Signal(str)
    deleteRequested = Signal(str)

    def __init__(
        self,
        message: dict[str, Any],
        category_title: str,
        category_adult: bool,
        parent: Optional[QWidget] = None,
        sound_hint: str = "",
    ) -> None:
        super().__init__(parent)
        self.setProperty("messageRow", True)
        self.message_id = str(message.get("id", ""))
        self._enabled = True

        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 9, 10, 9)
        layout.setSpacing(12)

        self.toggle = ToggleSwitch(self)
        self.toggle.setAccessibleName("Show this message in notifications")
        self.toggle.toggled.connect(self._on_toggle)
        layout.addWidget(self.toggle, 0, Qt.AlignmentFlag.AlignVCenter)

        self.text_label = QLabel(self)
        self.text_label.setWordWrap(True)
        self.text_label.setFont(theme.message_font(14))
        self.text_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.text_label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        layout.addWidget(self.text_label, 1)

        self.category_label = QLabel(self)
        self.category_label.setProperty("variant", "badgeAdult" if category_adult else "badge")
        self.category_label.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.category_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        # Optional per-message sound indicator ("♪ Bell chime" / "Silent").
        # Hidden for messages using the default chime.
        self.sound_label = QLabel("", self)
        self.sound_label.setProperty("variant", "muted")
        self.sound_label.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.sound_label.hide()
        layout.addWidget(self.sound_label, 0, Qt.AlignmentFlag.AlignVCenter)

        layout.addWidget(self.category_label, 0, Qt.AlignmentFlag.AlignVCenter)

        self.edit_button = QPushButton("Edit", self)
        self.edit_button.setProperty("variant", "rowGhost")
        self.edit_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.edit_button.setAccessibleName("Edit this message")
        self.edit_button.clicked.connect(lambda: self.editRequested.emit(self.message_id))
        layout.addWidget(self.edit_button, 0, Qt.AlignmentFlag.AlignVCenter)

        self.delete_button = QPushButton("Delete", self)
        self.delete_button.setProperty("variant", "rowDanger")
        self.delete_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.delete_button.setAccessibleName("Delete this message")
        self.delete_button.clicked.connect(lambda: self.deleteRequested.emit(self.message_id))
        layout.addWidget(self.delete_button, 0, Qt.AlignmentFlag.AlignVCenter)

        self.update_message(message, category_title, category_adult, sound_hint)

    # ------------------------------------------------------------- state
    @property
    def text(self) -> str:
        return self.text_label.text()

    @property
    def is_rtl(self) -> bool:
        return self.text_label.layoutDirection() == Qt.LayoutDirection.RightToLeft

    def update_message(
        self,
        message: dict[str, Any],
        category_title: str,
        category_adult: bool,
        sound_hint: str = "",
    ) -> None:
        hint = str(sound_hint or "").strip()
        if hint:
            silent = hint.casefold() == SILENT_SOUND_LABEL.casefold()
            self.sound_label.setText(SILENT_SOUND_LABEL if silent else f"♪ {hint}")
            self.sound_label.setToolTip(
                "This message is silent." if silent else f"Notification sound: {hint}"
            )
            self.sound_label.show()
        else:
            self.sound_label.clear()
            self.sound_label.setToolTip("")
            self.sound_label.hide()
        text = str(message.get("text", ""))
        self.text_label.setText(text)
        if text_is_rtl(text):
            self.text_label.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
            self.text_label.setAlignment(
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
            )
        else:
            self.text_label.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
            self.text_label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.category_label.setText(category_title)
        adult_variant = "badgeAdult" if category_adult else "badge"
        if self.category_label.property("variant") != adult_variant:
            self.category_label.setProperty("variant", adult_variant)
            style = self.category_label.style()
            style.unpolish(self.category_label)
            style.polish(self.category_label)
        self.sync_enabled(bool(message.get("enabled", True)))

    def sync_enabled(self, enabled: bool) -> None:
        self._enabled = bool(enabled)
        self.toggle.set_checked_silently(self._enabled)
        self.text_label.setStyleSheet(
            f"color: {theme.TEXT};" if self._enabled else f"color: {theme.MUTED};"
        )
        self.toggle.setAccessibleName(
            "Message is on — click to hide it" if self._enabled else "Message is off — click to show it"
        )

    def _on_toggle(self, checked: bool) -> None:
        self._enabled = bool(checked)
        self.text_label.setStyleSheet(
            f"color: {theme.TEXT};" if self._enabled else f"color: {theme.MUTED};"
        )
        self.toggled.emit(self.message_id, bool(checked))


# ----------------------------------------------------------- editor dialog
class MessageEditorDialog(QDialog):
    """Styled modal dialog used to add a new message or edit an existing one."""

    SHADOW = 18

    def __init__(
        self,
        parent: Optional[QWidget] = None,
        *,
        mode: str = "add",
        message: Optional[dict[str, Any]] = None,
        categories: Optional[list[dict[str, Any]]] = None,
        initial_category: Optional[str] = None,
        audio: Any = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("MessageEditorDialog")
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setModal(True)
        self.setWindowTitle(paths.APP_NAME)
        self._mode = "edit" if mode == "edit" and message is not None else "add"
        self._message_id: Optional[str] = str(message.get("id")) if message is not None else None
        self._audio = audio
        self._parent_window = parent.window() if parent is not None else None

        outer = QVBoxLayout(self)
        outer.setContentsMargins(self.SHADOW, self.SHADOW, self.SHADOW, self.SHADOW)

        self.panel = QFrame(self)
        self.panel.setObjectName("EditorPanel")
        outer.addWidget(self.panel)

        layout = QVBoxLayout(self.panel)
        layout.setContentsMargins(24, 22, 24, 20)
        layout.setSpacing(8)

        title_text = "Edit message" if self._mode == "edit" else "Add a message"
        title_label = QLabel(title_text, self.panel)
        title_label.setObjectName("DialogTitle")
        title_label.setWordWrap(True)
        subtitle = QLabel(
            "Write it like you would say it to a friend. Arabic text is detected automatically "
            "and shown right-to-left.",
            self.panel,
        )
        subtitle.setObjectName("DialogBody")
        subtitle.setWordWrap(True)
        layout.addWidget(title_label)
        layout.addWidget(subtitle)
        layout.addSpacing(6)

        text_caption = QLabel("MESSAGE TEXT", self.panel)
        text_caption.setObjectName("FieldLabel")
        theme.apply_letter_spacing(text_caption, 1.0)
        layout.addWidget(text_caption)

        self.text_edit = QPlainTextEdit(self.panel)
        self.text_edit.setObjectName("MessageTextEdit")
        self.text_edit.setPlaceholderText("اكتب رسالة بالعامية المصرية…")
        self.text_edit.setAccessibleName("Message text")
        self.text_edit.setTabChangesFocus(True)
        self.text_edit.setMinimumHeight(92)
        self.text_edit.setMaximumHeight(130)
        layout.addWidget(self.text_edit)

        self.counter_label = QLabel(f"0 / {MAX_MESSAGE_LENGTH}", self.panel)
        self.counter_label.setObjectName("FieldCounter")
        self.counter_label.setAlignment(Qt.AlignmentFlag.AlignRight)
        layout.addWidget(self.counter_label)
        layout.addSpacing(2)

        category_caption = QLabel("CATEGORY", self.panel)
        category_caption.setObjectName("FieldLabel")
        theme.apply_letter_spacing(category_caption, 1.0)
        layout.addWidget(category_caption)

        self.category_combo = QComboBox(self.panel)
        self.category_combo.setObjectName("CategoryCombo")
        self.category_combo.setAccessibleName("Message category")
        self.category_combo.setCursor(Qt.CursorShape.PointingHandCursor)
        for summary in categories or []:
            label = summary["title"] + ("  (18+)" if summary.get("adult") else "")
            self.category_combo.addItem(label, summary["id"])
        layout.addWidget(self.category_combo)
        layout.addSpacing(4)

        # --- sound picker ------------------------------------------------
        sound_caption = QLabel("SOUND", self.panel)
        sound_caption.setObjectName("FieldLabel")
        theme.apply_letter_spacing(sound_caption, 1.0)
        layout.addWidget(sound_caption)

        sound_row = QWidget(self.panel)
        sound_layout = QHBoxLayout(sound_row)
        sound_layout.setContentsMargins(0, 0, 0, 0)
        sound_layout.setSpacing(8)

        self.sound_combo = QComboBox(sound_row)
        self.sound_combo.setObjectName("SoundCombo")
        self.sound_combo.setAccessibleName("Notification sound")
        self.sound_combo.setCursor(Qt.CursorShape.PointingHandCursor)
        self.sound_combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        initial_sound = message.get("sound_id") if message is not None else None
        self._populate_sound_options(initial_sound)

        self.preview_button = QPushButton("Preview", sound_row)
        self.preview_button.setProperty("variant", "secondary")
        self.preview_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.preview_button.setAccessibleName("Preview the selected notification sound")
        self.preview_button.clicked.connect(self._on_preview_clicked)
        if audio is None:
            self.preview_button.setEnabled(False)
            self.preview_button.setToolTip("Audio preview is not available.")

        self.choose_sound_button = QPushButton("Choose file…", sound_row)
        self.choose_sound_button.setProperty("variant", "ghost")
        self.choose_sound_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.choose_sound_button.setAccessibleName("Choose a WAV or MP3 sound file from this computer")
        self.choose_sound_button.clicked.connect(self._on_choose_sound_clicked)
        if audio is None:
            self.choose_sound_button.setEnabled(False)
            self.choose_sound_button.setToolTip("Sound files can be added on the Audio page.")

        sound_layout.addWidget(self.sound_combo, 1)
        sound_layout.addWidget(self.preview_button, 0)
        sound_layout.addWidget(self.choose_sound_button, 0)
        layout.addWidget(sound_row)

        self.sound_status_label = QLabel("", self.panel)
        self.sound_status_label.setObjectName("SoundStatus")
        self.sound_status_label.setProperty("variant", "rowHelper")
        self.sound_status_label.setWordWrap(True)
        self.sound_status_label.hide()
        layout.addWidget(self.sound_status_label)
        layout.addSpacing(4)

        enabled_row = QWidget(self.panel)
        enabled_layout = QHBoxLayout(enabled_row)
        enabled_layout.setContentsMargins(0, 4, 0, 4)
        enabled_layout.setSpacing(16)
        enabled_text = QVBoxLayout()
        enabled_text.setContentsMargins(0, 0, 0, 0)
        enabled_text.setSpacing(2)
        enabled_title = QLabel("Enabled", enabled_row)
        enabled_title.setProperty("variant", "rowTitle")
        enabled_helper = QLabel(
            "Turn it off to keep the message saved but never show it.", enabled_row
        )
        enabled_helper.setProperty("variant", "rowHelper")
        enabled_helper.setWordWrap(True)
        enabled_text.addWidget(enabled_title)
        enabled_text.addWidget(enabled_helper)
        enabled_layout.addLayout(enabled_text, 1)
        self.enabled_toggle = ToggleSwitch(enabled_row)
        self.enabled_toggle.setAccessibleName("Message enabled")
        self.enabled_toggle.set_checked_silently(
            bool(message.get("enabled", True)) if message is not None else True
        )
        enabled_layout.addWidget(self.enabled_toggle, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(enabled_row)

        self.error_label = QLabel("", self.panel)
        self.error_label.setObjectName("EditorError")
        self.error_label.setWordWrap(True)
        self.error_label.hide()
        layout.addWidget(self.error_label)

        layout.addSpacing(4)
        buttons = QHBoxLayout()
        buttons.setSpacing(10)
        buttons.addStretch(1)
        self.cancel_button = QPushButton("Cancel", self.panel)
        self.cancel_button.setProperty("variant", "secondary")
        self.cancel_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cancel_button.clicked.connect(self.reject)
        self.save_button = QPushButton(
            "Save changes" if self._mode == "edit" else "Add message", self.panel
        )
        self.save_button.setProperty("variant", "primary")
        self.save_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.save_button.setDefault(True)
        self.save_button.clicked.connect(self._on_save)
        buttons.addWidget(self.cancel_button)
        buttons.addWidget(self.save_button)
        layout.addLayout(buttons)

        self.setFixedWidth(460 + self.SHADOW * 2)

        if message is not None:
            self.text_edit.setPlainText(str(message.get("text", "")))
        preferred = initial_category or (message or {}).get("category")
        if preferred:
            index = self.category_combo.findData(preferred)
            if index >= 0:
                self.category_combo.setCurrentIndex(index)

        self.text_edit.textChanged.connect(self._on_text_changed)
        self._on_text_changed()

    # -------------------------------------------------------------- state
    @property
    def message_id(self) -> Optional[str]:
        return self._message_id

    @property
    def mode(self) -> str:
        return self._mode

    def values(self) -> tuple[str, str, bool]:
        text = " ".join(self.text_edit.toPlainText().split())
        category = str(self.category_combo.currentData() or "")
        return text, category, bool(self.enabled_toggle.isChecked())

    def sound_id(self) -> Optional[str]:
        """The selected ``sound_id``: ``None`` = default chime, ``"none"`` = silent."""
        data = self.sound_combo.currentData()
        if data is None:
            return None
        cleaned = str(data).strip()
        return cleaned or None

    # ------------------------------------------------------------- sounds
    def _sound_label_for(self, sound_id: str) -> str:
        audio = self._audio
        if audio is not None and hasattr(audio, "describe_sound"):
            try:
                return str(audio.describe_sound(sound_id))
            except Exception:
                pass
        if sound_id.casefold() == "none":
            return SILENT_SOUND_LABEL
        return sound_id

    def _populate_sound_options(self, initial_sound: Any) -> None:
        self.sound_combo.addItem(DEFAULT_SOUND_LABEL, None)
        self.sound_combo.addItem(SILENT_SOUND_LABEL, "none")

        sounds: list[dict[str, Any]] = []
        if self._audio is not None and hasattr(self._audio, "available_sounds"):
            try:
                sounds = list(self._audio.available_sounds())
            except Exception:
                sounds = []
        for sound in sounds:
            if not isinstance(sound, dict):
                continue
            sound_id = sound.get("id")
            label = sound.get("label") or sound_id
            if not sound_id or self.sound_combo.findData(sound_id) >= 0:
                continue
            self.sound_combo.addItem(str(label), str(sound_id))

        # Preserve an existing value even if it is not a known built-in or
        # imported effect (for example a legacy file reference): editing the
        # message text must never silently reset its sound.
        current = str(initial_sound).strip() if initial_sound is not None else ""
        if not current:
            self.sound_combo.setCurrentIndex(self.sound_combo.findData(None))
            return
        index = self.sound_combo.findData(current)
        if index < 0:
            label = self._sound_label_for(current)
            if label != current:
                label = f"{label} (saved)"
            else:
                label = f"{Path(current).name or current} (saved)"
            self.sound_combo.addItem(label, current)
            index = self.sound_combo.findData(current)
        if index >= 0:
            self.sound_combo.setCurrentIndex(index)
        self.sound_combo.setToolTip(
            "Saved sound assignment. It will be used if the file is available."
            if index >= 0
            else ""
        )

    def _set_sound_status(self, message: str, *, error: bool = False) -> None:
        if not message:
            self.sound_status_label.clear()
            self.sound_status_label.hide()
            return
        color = "#F6B3B3" if error else theme.SUCCESS
        self.sound_status_label.setStyleSheet(f"color: {color};")
        self.sound_status_label.setText(message)
        self.sound_status_label.show()

    def _on_preview_clicked(self) -> None:
        if self._audio is None:
            self._set_sound_status("Audio preview is not available.", error=True)
            return
        try:
            ok, message = self._audio.preview_effect(self.sound_id())
        except Exception as exc:  # never break the editor over audio
            ok, message = False, f"Could not preview that sound: {exc}"
        self._set_sound_status(str(message or ""), error=not ok)

    def _on_choose_sound_clicked(self) -> None:
        if self._audio is None:
            self._set_sound_status("Sound files can be added on the Audio page.", error=True)
            return
        source, _selected_filter = QFileDialog.getOpenFileName(
            self, "Choose a sound effect", "", SOUND_FILE_FILTER
        )
        if not source:
            return
        try:
            sound_id = self._audio.import_effect(source)
        except Exception as exc:
            self._set_sound_status(str(exc) or "That sound file could not be used.", error=True)
            return
        label = self._sound_label_for(sound_id)
        if label == sound_id:
            label = Path(source).stem or sound_id
        index = self.sound_combo.findData(sound_id)
        if index < 0:
            self.sound_combo.addItem(label, sound_id)
            index = self.sound_combo.findData(sound_id)
        if index >= 0:
            self.sound_combo.setCurrentIndex(index)
        self._set_sound_status(f"“{label}” is now this message's sound.", error=False)

    def _on_text_changed(self) -> None:
        raw = self.text_edit.toPlainText()
        self.counter_label.setText(f"{len(raw.strip())} / {MAX_MESSAGE_LENGTH}")
        cleaned = raw.strip()
        if cleaned:
            direction = (
                Qt.LayoutDirection.RightToLeft
                if text_is_rtl(cleaned)
                else Qt.LayoutDirection.LeftToRight
            )
            if self.text_edit.layoutDirection() != direction:
                self.text_edit.setLayoutDirection(direction)
        if self.error_label.isVisible():
            self.error_label.hide()

    def _show_error(self, message: str) -> None:
        self.error_label.setText(message)
        self.error_label.show()

    def _on_save(self) -> None:
        text = " ".join(self.text_edit.toPlainText().split())
        if not text:
            self._show_error("Type a message first.")
            self.text_edit.setFocus()
            return
        if len(text) > MAX_MESSAGE_LENGTH:
            self._show_error(f"Message text cannot be longer than {MAX_MESSAGE_LENGTH} characters.")
            self.text_edit.setFocus()
            return
        if not self.category_combo.currentData():
            self._show_error("Choose a category for the message.")
            return
        self.accept()

    # ------------------------------------------------------------- painting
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


# --------------------------------------------------------------- the page
class MessagesPage(QWidget):
    """Browse, search, edit and toggle the Egyptian slang library."""

    # ``sound_id`` travels as ``object`` so both ``None`` (default chime) and
    # string ids ("none", "builtin:chime", "custom:...") round-trip unchanged.
    addRequested = Signal(str, str, bool, object)
    editRequested = Signal(str, str, str, bool, object)
    deleteRequested = Signal(str)
    messageToggleRequested = Signal(str, bool)
    categoryToggleRequested = Signal(str, bool)
    restoreRequested = Signal()

    def __init__(self, parent: Optional[QWidget] = None, *, audio: Any = None) -> None:
        super().__init__(parent)
        self._audio = audio
        self._manager: Optional[MessageManager] = None
        self._summaries: dict[str, dict[str, Any]] = {}
        self._summary_order: list[str] = []
        self._selected_category: Optional[str] = None
        self._search_text = ""
        self._rows: dict[str, MessageRow] = {}
        self._row_order: list[str] = []
        self._category_rows: dict[str, dict[str, Any]] = {}
        self._category_order: list[str] = []
        self._updating_categories = False
        self._updating_chips = False

        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        root = QVBoxLayout(self)
        root.setContentsMargins(34, 26, 34, 28)
        root.setSpacing(18)

        # --- header ------------------------------------------------------
        header = QWidget(self)
        header_layout = QVBoxLayout(header)
        header_layout.setContentsMargins(0, 0, 0, 0)
        header_layout.setSpacing(4)
        title = QLabel("Messages", header)
        title.setProperty("variant", "pageTitle")
        subtitle = QLabel(
            "Your Egyptian slang library — browse it, search it, and decide exactly what is "
            "allowed to interrupt your day.",
            header,
        )
        subtitle.setProperty("variant", "pageSubtitle")
        subtitle.setWordWrap(True)
        header_layout.addWidget(title)
        header_layout.addWidget(subtitle)
        root.addWidget(header)

        # --- summary tiles ----------------------------------------------
        stats = QHBoxLayout()
        stats.setContentsMargins(0, 0, 0, 0)
        stats.setSpacing(12)
        self.total_tile = SummaryTile("total", "Total messages", self)
        self.enabled_tile = SummaryTile("enabled", "Enabled", self)
        self.ready_tile = SummaryTile("ready", "Available now", self)
        self.categories_tile = SummaryTile("categories", "Categories on", self)
        for tile in (self.total_tile, self.enabled_tile, self.ready_tile, self.categories_tile):
            stats.addWidget(tile, 1)
        root.addLayout(stats)

        # --- library card -----------------------------------------------
        library_card = QFrame(self)
        library_card.setProperty("card", True)
        library_layout = QVBoxLayout(library_card)
        library_layout.setContentsMargins(26, 22, 26, 22)
        library_layout.setSpacing(12)

        library_header = QHBoxLayout()
        library_header.setContentsMargins(0, 0, 0, 0)
        library_header.setSpacing(12)
        library_text = QVBoxLayout()
        library_text.setContentsMargins(0, 0, 0, 0)
        library_text.setSpacing(3)
        library_title = QLabel("Message library", library_card)
        library_title.setProperty("variant", "sectionTitle")
        library_subtitle = QLabel(
            "Tick a message to keep it in the rotation, or switch it off to save it for later.",
            library_card,
        )
        library_subtitle.setProperty("variant", "sectionSubtitle")
        library_subtitle.setWordWrap(True)
        library_text.addWidget(library_title)
        library_text.addWidget(library_subtitle)
        library_header.addLayout(library_text, 1)

        self.add_button = QPushButton("Add message", library_card)
        self.add_button.setProperty("variant", "primary")
        self.add_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.add_button.setAccessibleName("Add a custom message")
        self.add_button.clicked.connect(self._on_add_clicked)
        library_header.addWidget(self.add_button, 0, Qt.AlignmentFlag.AlignVCenter)
        library_layout.addLayout(library_header)

        search_row = QHBoxLayout()
        search_row.setContentsMargins(0, 0, 0, 0)
        search_row.setSpacing(10)
        self.search_edit = QLineEdit(library_card)
        self.search_edit.setObjectName("MessageSearch")
        self.search_edit.setPlaceholderText("Search messages by text…")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.setAccessibleName("Search messages by text")
        self.search_edit.textChanged.connect(self._on_search_changed)
        search_row.addWidget(self.search_edit, 1)

        self.restore_button = QPushButton("Restore defaults", library_card)
        self.restore_button.setProperty("variant", "secondary")
        self.restore_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.restore_button.setAccessibleName("Restore the original default message library")
        self.restore_button.clicked.connect(self._on_restore_clicked)
        search_row.addWidget(self.restore_button, 0)
        library_layout.addLayout(search_row)

        self.chips_widget = QWidget(library_card)
        self.chips_layout = FlowLayout(self.chips_widget, margin=0, h_spacing=8, v_spacing=8)
        library_layout.addWidget(self.chips_widget)
        self.filter_buttons: dict[Optional[str], QPushButton] = {}

        self.results_label = QLabel("", library_card)
        self.results_label.setProperty("variant", "muted")
        library_layout.addWidget(self.results_label)

        self.category_notice = QLabel("", library_card)
        self.category_notice.setProperty("variant", "notice")
        self.category_notice.setWordWrap(True)
        self.category_notice.hide()
        library_layout.addWidget(self.category_notice)

        self.list_scroll = QScrollArea(library_card)
        self.list_scroll.setObjectName("MessageList")
        self.list_scroll.setWidgetResizable(True)
        self.list_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.list_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.list_scroll.setFixedHeight(430)
        self.list_scroll.viewport().setAutoFillBackground(False)
        self.list_container = QWidget(self.list_scroll)
        self.list_container.setObjectName("MessageListContainer")
        self.list_container.setAutoFillBackground(False)
        self.list_layout = QVBoxLayout(self.list_container)
        self.list_layout.setContentsMargins(0, 0, 8, 0)
        self.list_layout.setSpacing(8)
        self.list_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.list_scroll.setWidget(self.list_container)
        library_layout.addWidget(self.list_scroll)

        self.empty_label = QLabel("No messages match your search.", library_card)
        self.empty_label.setProperty("variant", "muted")
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_label.setMinimumHeight(160)
        self.empty_label.setWordWrap(True)
        self.empty_label.hide()
        library_layout.addWidget(self.empty_label)

        root.addWidget(library_card)

        # --- categories card --------------------------------------------
        categories_card = QFrame(self)
        categories_card.setProperty("card", True)
        categories_layout = QVBoxLayout(categories_card)
        categories_layout.setContentsMargins(26, 22, 26, 22)
        categories_layout.setSpacing(0)
        categories_title = QLabel("Categories", categories_card)
        categories_title.setProperty("variant", "sectionTitle")
        categories_subtitle = QLabel(
            "Switch a whole category on or off. Disabled categories are skipped by scheduled and "
            "test notifications. Adult Humor (18+) is off by default.",
            categories_card,
        )
        categories_subtitle.setProperty("variant", "sectionSubtitle")
        categories_subtitle.setWordWrap(True)
        categories_layout.addWidget(categories_title)
        categories_layout.addWidget(categories_subtitle)
        categories_layout.addSpacing(8)
        self.category_list_widget = QWidget(categories_card)
        self.category_list_layout = QVBoxLayout(self.category_list_widget)
        self.category_list_layout.setContentsMargins(0, 0, 0, 0)
        self.category_list_layout.setSpacing(0)
        categories_layout.addWidget(self.category_list_widget)
        root.addWidget(categories_card)

        root.addStretch(1)

    # ---------------------------------------------------------- public API
    @property
    def manager(self) -> Optional[MessageManager]:
        return self._manager

    @property
    def selected_category(self) -> Optional[str]:
        return self._selected_category

    @property
    def visible_message_ids(self) -> list[str]:
        return list(self._row_order)

    @property
    def rows(self) -> dict[str, MessageRow]:
        return dict(self._rows)

    def summary(self, category_id: str) -> dict[str, Any]:
        return dict(self._summaries[category_id])

    def set_audio_service(self, audio: Any) -> None:
        """Attach the audio manager used for the editor's picker/preview/import."""
        self._audio = audio
        if self._manager is not None:
            self.refresh(self._manager)

    def _sound_hint(self, message: dict[str, Any]) -> str:
        sound_id = message.get("sound_id")
        if sound_id is None or not str(sound_id).strip():
            return ""
        cleaned = str(sound_id).strip()
        audio = self._audio
        if audio is not None and hasattr(audio, "describe_sound"):
            try:
                return str(audio.describe_sound(cleaned))
            except Exception:
                pass
        if cleaned.casefold() == "none":
            return SILENT_SOUND_LABEL
        return Path(cleaned).stem or cleaned

    def reset_filters(self) -> None:
        """Return to 'All' and clear the search box."""
        self._selected_category = None
        if self.search_edit.text():
            self.search_edit.blockSignals(True)
            self.search_edit.clear()
            self.search_edit.blockSignals(False)
        self._search_text = ""
        self._sync_chip_states()
        self._refresh_list()

    def refresh(self, manager: MessageManager) -> None:
        """Re-render every part of the page from the manager's live state."""
        self._manager = manager
        summaries = manager.category_summaries()
        self._summary_order = [s["id"] for s in summaries]
        self._summaries = {s["id"]: s for s in summaries}
        if self._selected_category not in self._summary_order:
            self._selected_category = None

        self._sync_stats(manager, summaries)
        self._sync_chips(manager, summaries)
        self._sync_categories(manager, summaries)
        self._refresh_list()

    # --------------------------------------------------------------- stats
    def _sync_stats(self, manager: MessageManager, summaries: list[dict[str, Any]]) -> None:
        total = manager.total_count
        enabled = manager.enabled_count
        ready = manager.selectable_count
        on_count = sum(1 for s in summaries if s["enabled"])

        self.total_tile.set_value(str(total))
        self.total_tile.set_hint("In your library")

        self.enabled_tile.set_value(str(enabled))
        self.enabled_tile.set_hint("Switched on individually")

        self.ready_tile.set_value(str(ready), "#F0A9A9" if ready == 0 else None)
        self.ready_tile.set_hint(
            "Nothing can be shown right now" if ready == 0 else "Message and category both on"
        )

        self.categories_tile.set_value(f"{on_count} / {len(summaries)}")
        off_titles = [s["title"] for s in summaries if not s["enabled"]]
        if not off_titles:
            hint = "All categories on"
        elif len(off_titles) == 1:
            hint = f"{off_titles[0]} is off"
        else:
            hint = f"{len(off_titles)} categories off"
        self.categories_tile.set_hint(hint)

    # --------------------------------------------------------------- chips
    def _sync_chips(self, manager: MessageManager, summaries: list[dict[str, Any]]) -> None:
        order: list[Optional[str]] = [None] + [s["id"] for s in summaries]
        if list(self.filter_buttons.keys()) != order:
            _clear_layout(self.chips_layout)
            self.filter_buttons = {}
            self._updating_chips = True
            try:
                for category_id in order:
                    button = QPushButton(self.chips_widget)
                    button.setCheckable(True)
                    button.setAutoExclusive(True)
                    button.setCursor(Qt.CursorShape.PointingHandCursor)
                    button.setAccessibleName("Filter messages by category")
                    button.clicked.connect(
                        lambda _checked=False, cid=category_id: self._on_filter_clicked(cid)
                    )
                    self.chips_layout.addWidget(button)
                    self.filter_buttons[category_id] = button
            finally:
                self._updating_chips = False

        all_button = self.filter_buttons[None]
        all_button.setProperty("variant", "chip")
        all_button.setText(f"All ({manager.total_count})")
        self._repolish(all_button)
        for summary in summaries:
            category_id = summary["id"]
            button = self.filter_buttons[category_id]
            adult = bool(summary["adult"])
            button.setProperty("variant", "chipAdult" if adult else "chip")
            prefix = "18+  " if adult else ""
            # "&" marks a keyboard mnemonic in QPushButton text, so escape it.
            button.setText(f"{prefix}{summary['title']} ({summary['total']})".replace("&", "&&"))
            button.setToolTip(summary["description"])
            self._repolish(button)
        self._sync_chip_states()

    @staticmethod
    def _repolish(widget: QWidget) -> None:
        style = widget.style()
        style.unpolish(widget)
        style.polish(widget)
        widget.update()

    def _sync_chip_states(self) -> None:
        self._updating_chips = True
        try:
            for category_id, button in self.filter_buttons.items():
                button.setChecked(category_id == self._selected_category)
        finally:
            self._updating_chips = False

    def _on_filter_clicked(self, category_id: Optional[str]) -> None:
        if self._updating_chips:
            return
        self._selected_category = category_id
        self._sync_chip_states()
        self._refresh_list()

    def _on_search_changed(self, text: str) -> None:
        self._search_text = text.strip().casefold()
        self._refresh_list()

    # ---------------------------------------------------------- categories
    def _sync_categories(self, manager: MessageManager, summaries: list[dict[str, Any]]) -> None:
        order = [s["id"] for s in summaries]
        if order != self._category_order:
            _clear_layout(self.category_list_layout)
            self._category_rows = {}
            self._category_order = list(order)
            for index, summary in enumerate(summaries):
                category_id = summary["id"]
                if index > 0:
                    separator = QFrame(self.category_list_widget)
                    separator.setProperty("role", "separator")
                    separator.setFixedHeight(1)
                    self.category_list_layout.addWidget(separator)

                row = QWidget(self.category_list_widget)
                row_layout = QHBoxLayout(row)
                row_layout.setContentsMargins(0, 12, 0, 12)
                row_layout.setSpacing(18)

                text_layout = QVBoxLayout()
                text_layout.setContentsMargins(0, 0, 0, 0)
                text_layout.setSpacing(3)
                title_row = QHBoxLayout()
                title_row.setContentsMargins(0, 0, 0, 0)
                title_row.setSpacing(8)
                title_label = QLabel(summary["title"], row)
                title_label.setProperty("variant", "rowTitle")
                title_row.addWidget(title_label, 0, Qt.AlignmentFlag.AlignVCenter)
                if summary.get("adult"):
                    badge = QLabel("18+", row)
                    badge.setProperty("variant", "badgeAdult")
                    badge.setToolTip("Adult category — off by default")
                    title_row.addWidget(badge, 0, Qt.AlignmentFlag.AlignVCenter)
                if summary.get("title_ar"):
                    arabic = QLabel(summary["title_ar"], row)
                    arabic.setProperty("variant", "categoryArabic")
                    arabic.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
                    title_row.addWidget(arabic, 0, Qt.AlignmentFlag.AlignVCenter)
                title_row.addStretch(1)
                text_layout.addLayout(title_row)

                description = QLabel(summary["description"], row)
                description.setProperty("variant", "rowHelper")
                description.setWordWrap(True)
                text_layout.addWidget(description)
                row_layout.addLayout(text_layout, 1)

                count_label = QLabel("", row)
                count_label.setProperty("variant", "muted")
                count_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                row_layout.addWidget(count_label, 0, Qt.AlignmentFlag.AlignVCenter)

                toggle = ToggleSwitch(row)
                toggle.setAccessibleName(f"Enable {summary['title']} category")
                toggle.toggled.connect(
                    lambda checked, cid=category_id: self._on_category_toggled(cid, checked)
                )
                row_layout.addWidget(toggle, 0, Qt.AlignmentFlag.AlignVCenter)

                self.category_list_layout.addWidget(row)
                self._category_rows[category_id] = {
                    "toggle": toggle,
                    "count_label": count_label,
                    "title_label": title_label,
                    "row": row,
                }

        self._updating_categories = True
        try:
            for summary in summaries:
                widgets = self._category_rows[summary["id"]]
                widgets["toggle"].set_checked_silently(bool(summary["enabled"]))
                widgets["count_label"].setText(
                    f"{summary['enabled_count']} of {summary['total']} on"
                )
        finally:
            self._updating_categories = False

    @property
    def category_toggles(self) -> dict[str, ToggleSwitch]:
        return {cid: widgets["toggle"] for cid, widgets in self._category_rows.items()}

    @property
    def category_count_labels(self) -> dict[str, QLabel]:
        return {cid: widgets["count_label"] for cid, widgets in self._category_rows.items()}

    def _on_category_toggled(self, category_id: str, checked: bool) -> None:
        if self._updating_categories:
            return
        self.categoryToggleRequested.emit(category_id, bool(checked))

    # --------------------------------------------------------------- list
    def _filtered_messages(self, manager: MessageManager) -> list[dict[str, Any]]:
        messages = manager.messages
        if self._selected_category is not None:
            messages = [m for m in messages if m.get("category") == self._selected_category]
        if self._search_text:
            messages = [m for m in messages if self._search_text in str(m.get("text", "")).casefold()]
        return messages

    def _refresh_list(self) -> None:
        manager = self._manager
        if manager is None:
            return
        filtered = self._filtered_messages(manager)
        order = [str(m["id"]) for m in filtered]

        if order == self._row_order and all(mid in self._rows for mid in order):
            for message in filtered:
                self._apply_row(self._rows[str(message["id"])], message)
        else:
            _clear_layout(self.list_layout)
            self._rows = {}
            self._row_order = order
            for message in filtered:
                summary = self._summaries.get(str(message.get("category", "")), {})
                row = MessageRow(
                    message,
                    str(summary.get("title", message.get("category", ""))),
                    bool(summary.get("adult", False)),
                    self.list_container,
                    self._sound_hint(message),
                )
                row.editRequested.connect(self._on_edit_requested)
                row.deleteRequested.connect(self._on_delete_requested)
                row.toggled.connect(self._on_row_toggled)
                self.list_layout.addWidget(row)
                self._rows[str(message["id"])] = row
            self.list_layout.addStretch(1)

        # Results caption
        total = manager.total_count
        if self._selected_category is None and not self._search_text:
            self.results_label.setText(f"Showing all {total} messages")
        else:
            self.results_label.setText(f"Showing {len(filtered)} of {total} messages")

        # Notice when the browsed category is switched off
        if self._selected_category is not None:
            summary = self._summaries.get(self._selected_category)
            if summary is not None and not summary["enabled"]:
                self.category_notice.setText(
                    f"{summary['title']} is turned off, so these messages will not appear in "
                    "notifications. Turn the category on below to include them."
                )
                self.category_notice.show()
            else:
                self.category_notice.hide()
        else:
            self.category_notice.hide()

        # Empty state
        if filtered:
            self.empty_label.hide()
            self.list_scroll.show()
        else:
            self.list_scroll.hide()
            if self._search_text and self._selected_category is not None:
                self.empty_label.setText("No messages match your search in this category.")
            elif self._search_text:
                self.empty_label.setText("No messages match your search.")
            elif self._selected_category is not None:
                self.empty_label.setText("No messages in this category yet.")
            else:
                self.empty_label.setText(
                    "Your library is empty. Add a message above or restore the default library."
                )
            self.empty_label.show()

    def _apply_row(self, row: MessageRow, message: dict[str, Any]) -> None:
        summary = self._summaries.get(str(message.get("category", "")), {})
        row.update_message(
            message,
            str(summary.get("title", message.get("category", ""))),
            bool(summary.get("adult", False)),
            self._sound_hint(message),
        )

    # ------------------------------------------------------------ handlers
    def _on_row_toggled(self, message_id: str, enabled: bool) -> None:
        self.messageToggleRequested.emit(message_id, bool(enabled))

    def _on_add_clicked(self) -> None:
        dialog = MessageEditorDialog(
            self,
            mode="add",
            categories=[dict(self._summaries[cid]) for cid in self._summary_order],
            initial_category=self._selected_category,
            audio=self._audio,
        )
        if dialog.exec() == QDialog.DialogCode.Accepted:
            text, category, enabled = dialog.values()
            self.addRequested.emit(text, category, enabled, dialog.sound_id())

    def _on_edit_requested(self, message_id: str) -> None:
        if self._manager is None:
            return
        message = self._manager.get_message(message_id)
        if message is None:
            return
        dialog = MessageEditorDialog(
            self,
            mode="edit",
            message=message,
            categories=[dict(self._summaries[cid]) for cid in self._summary_order],
            audio=self._audio,
        )
        if dialog.exec() == QDialog.DialogCode.Accepted:
            text, category, enabled = dialog.values()
            self.editRequested.emit(message_id, text, category, enabled, dialog.sound_id())

    def _on_delete_requested(self, message_id: str) -> None:
        if self._manager is None:
            return
        message = self._manager.get_message(message_id)
        if message is None:
            return
        text = str(message.get("text", ""))
        preview = text if len(text) <= 90 else text[:89].rstrip() + "…"
        accepted = ConfirmDialog.ask(
            self,
            title="Delete this message?",
            body=f"This will permanently remove\n“{preview}”\nfrom your message library.",
            confirm_text="Delete message",
            cancel_text="Keep it",
            destructive=True,
        )
        if accepted:
            self.deleteRequested.emit(message_id)

    def _on_restore_clicked(self) -> None:
        accepted = ConfirmDialog.ask(
            self,
            title="Restore default library?",
            body=(
                "This replaces every message in your library — including custom messages, edits, "
                "per-message sounds and on/off switches — with the original نجسني library. "
                "Adult Humor (18+) stays off. This cannot be undone."
            ),
            confirm_text="Restore defaults",
            cancel_text="Keep my library",
            destructive=True,
        )
        if accepted:
            self.restoreRequested.emit()
