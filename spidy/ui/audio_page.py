"""Audio page: sound effect settings, volumes, music library and transport.

Like the other settings pages this widget is presentation only: it renders
persisted values and emits intent signals.  :class:`spidy.app.NajsniController`
and :class:`spidy.core.audio_manager.AudioManager` perform validation,
playback and persistence, then call :meth:`sync_from_settings` again.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from spidy.core.settings_manager import MAX_VOLUME, MIN_VOLUME
from spidy.ui import theme
from spidy.ui.settings_dialog import (
    _card_header,
    _label,
    _page_header,
    _row,
    _separator,
    _SettingsPage,
)
from spidy.ui.widgets import ToggleSwitch

AUDIO_FILE_FILTER = (
    "Audio files (*.wav *.mp3 *.ogg *.flac *.m4a *.aac *.wma);;"
    "WAV and MP3 (*.wav *.mp3);;All files (*)"
)


class AudioSettingsPage(_SettingsPage):
    """Immediate-apply audio preferences and the user's music library."""

    muteChanged = Signal(bool)
    effectsEnabledChanged = Signal(bool)
    musicEnabledChanged = Signal(bool)
    masterVolumeChanged = Signal(int)
    effectsVolumeChanged = Signal(int)
    musicVolumeChanged = Signal(int)
    musicFilesAdded = Signal(list)
    removeMusicRequested = Signal(str)
    playRequested = Signal()
    pauseRequested = Signal()
    stopRequested = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._syncing = False
        self._music_state = "stopped"
        self._current_track = ""
        self._has_playable = False

        header, _ = _page_header(
            "Audio",
            "Soft sound effects for notifications and random music from your own files — "
            "all local, nothing downloaded.",
        )
        self._root.addWidget(header)

        # --- sound & effects card --------------------------------------
        sound_card, sound_layout = self._make_card(
            "Sound & effects",
            "Master mute, notification sound effects and volume levels. Changes save automatically.",
        )
        self.mute_toggle = ToggleSwitch(sound_card)
        self.mute_toggle.setAccessibleName("Mute all sound")
        self.mute_toggle.setToolTip("Silence all sound effects and music")
        self.effects_toggle = ToggleSwitch(sound_card)
        self.effects_toggle.setAccessibleName("Notification sound effects")

        sound_layout.addWidget(
            _row(
                "Master mute",
                "Silence every sound effect and all music without losing your volume levels.",
                self.mute_toggle,
                sound_card,
            )
        )
        sound_layout.addWidget(_separator(sound_card))
        sound_layout.addWidget(
            _row(
                "Sound effects",
                "Play a short sound when a notification appears (the message's assigned sound, "
                "or the default chime).",
                self.effects_toggle,
                sound_card,
            )
        )
        sound_layout.addWidget(_separator(sound_card))

        master_row, self.master_slider, self.master_value_label = self._make_volume(
            sound_card, "Master volume", 80
        )
        sound_layout.addWidget(
            _row(
                "Master volume",
                "Overall loudness for everything the app plays.",
                master_row,
                sound_card,
            )
        )
        sound_layout.addWidget(_separator(sound_card))

        effects_row, self.effects_slider, self.effects_value_label = self._make_volume(
            sound_card, "Effects volume", 80
        )
        sound_layout.addWidget(
            _row(
                "Effects volume",
                "Loudness of notification sounds and editor previews, relative to the master volume.",
                effects_row,
                sound_card,
            )
        )
        self._root.addWidget(sound_card)

        # --- music card -------------------------------------------------
        music_card, music_layout = self._make_card(
            "Music",
            "Random playback from music files that already live on this PC. No bundled music, "
            "no streaming, no overlapping tracks.",
        )
        self.music_toggle = ToggleSwitch(music_card)
        self.music_toggle.setAccessibleName("Background music")

        music_layout.addWidget(
            _row(
                "Background music",
                "Turn music on to start a random track from your library. Turning it off stops playback.",
                self.music_toggle,
                music_card,
            )
        )
        music_layout.addWidget(_separator(music_card))

        music_row, self.music_slider, self.music_value_label = self._make_volume(
            music_card, "Music volume", 60
        )
        music_layout.addWidget(
            _row(
                "Music volume",
                "Loudness of music, relative to the master volume.",
                music_row,
                music_card,
            )
        )
        music_layout.addWidget(_separator(music_card))

        # playback transport
        transport = QWidget(music_card)
        transport_layout = QHBoxLayout(transport)
        transport_layout.setContentsMargins(0, 12, 0, 12)
        transport_layout.setSpacing(14)

        now_layout = QVBoxLayout()
        now_layout.setContentsMargins(0, 0, 0, 0)
        now_layout.setSpacing(3)
        now_layout.addWidget(_label("NOW PLAYING", "statLabel", parent=transport))
        self.now_playing_label = _label("Nothing playing", "rowTitle", parent=transport)
        self.now_playing_label.setWordWrap(True)
        now_layout.addWidget(self.now_playing_label)
        transport_layout.addLayout(now_layout, 1)

        self.play_button = QPushButton("Play", transport)
        self.play_button.setProperty("variant", "secondary")
        self.play_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.play_button.setAccessibleName("Play random music")
        self.play_button.clicked.connect(self.playRequested.emit)

        self.pause_button = QPushButton("Pause", transport)
        self.pause_button.setProperty("variant", "secondary")
        self.pause_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.pause_button.setAccessibleName("Pause music")
        self.pause_button.clicked.connect(self.pauseRequested.emit)

        self.stop_button = QPushButton("Stop", transport)
        self.stop_button.setProperty("variant", "secondary")
        self.stop_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.stop_button.setAccessibleName("Stop music")
        self.stop_button.clicked.connect(self.stopRequested.emit)

        transport_layout.addWidget(self.play_button, 0, Qt.AlignmentFlag.AlignVCenter)
        transport_layout.addWidget(self.pause_button, 0, Qt.AlignmentFlag.AlignVCenter)
        transport_layout.addWidget(self.stop_button, 0, Qt.AlignmentFlag.AlignVCenter)
        music_layout.addWidget(transport)
        music_layout.addWidget(_separator(music_card))

        # library header + buttons
        library_header = QHBoxLayout()
        library_header.setContentsMargins(0, 12, 0, 6)
        library_header.setSpacing(10)
        library_text = QVBoxLayout()
        library_text.setContentsMargins(0, 0, 0, 0)
        library_text.setSpacing(3)
        library_text.addWidget(_label("YOUR MUSIC LIBRARY", "statLabel", parent=music_card))
        library_hint = _label(
            "Add your own WAV/MP3 (and other Qt-supported) files. Files that are moved or "
            "deleted later are marked as missing and skipped during playback.",
            "rowHelper",
            wrap=True,
            parent=music_card,
        )
        library_text.addWidget(library_hint)
        library_header.addLayout(library_text, 1)

        self.add_music_button = QPushButton("Add music files…", music_card)
        self.add_music_button.setProperty("variant", "secondary")
        self.add_music_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.add_music_button.setAccessibleName("Add music files from this computer")
        self.add_music_button.clicked.connect(self._on_add_clicked)

        self.remove_music_button = QPushButton("Remove selected", music_card)
        self.remove_music_button.setProperty("variant", "ghost")
        self.remove_music_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.remove_music_button.setAccessibleName("Remove the selected file from the music library")
        self.remove_music_button.setEnabled(False)
        self.remove_music_button.clicked.connect(self._on_remove_clicked)

        library_header.addWidget(self.add_music_button, 0, Qt.AlignmentFlag.AlignVCenter)
        library_header.addWidget(self.remove_music_button, 0, Qt.AlignmentFlag.AlignVCenter)
        music_layout.addLayout(library_header)

        self.music_list = QListWidget(music_card)
        self.music_list.setObjectName("MusicList")
        self.music_list.setAccessibleName("Music library")
        self.music_list.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.music_list.setFixedHeight(178)
        self.music_list.itemSelectionChanged.connect(self._on_selection_changed)
        music_layout.addWidget(self.music_list)

        self.empty_library_label = _label(
            "No music added yet. Use “Add music files…” to choose songs from this PC.",
            "muted",
            wrap=True,
            parent=music_card,
        )
        music_layout.addWidget(self.empty_library_label)

        self.backend_note = _label(
            "Playback uses Qt Multimedia with the codecs installed on Windows. WAV and MP3 are "
            "the verified formats; other formats depend on the available media backend.",
            "footerNote",
            wrap=True,
            parent=music_card,
        )
        music_layout.addWidget(self.backend_note)

        self._root.addWidget(music_card)
        self._root.addStretch(1)

        self.mute_toggle.toggled.connect(self._emit_mute)
        self.effects_toggle.toggled.connect(self._emit_effects)
        self.music_toggle.toggled.connect(self._emit_music)
        self.master_slider.valueChanged.connect(self._on_master_changed)
        self.effects_slider.valueChanged.connect(self._on_effects_changed)
        self.music_slider.valueChanged.connect(self._on_music_volume_changed)

        self._refresh_playback_controls()

    # ------------------------------------------------------------ building
    def _make_card(self, title: str, subtitle: str) -> tuple[QFrame, QVBoxLayout]:
        card = QFrame(self)
        card.setProperty("card", True)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(26, 22, 26, 22)
        layout.setSpacing(0)
        layout.addLayout(_card_header(title, subtitle, card))
        layout.addSpacing(10)
        return card, layout

    def _make_volume(
        self, parent: QWidget, accessible_name: str, value: int
    ) -> tuple[QWidget, QSlider, QLabel]:
        holder = QWidget(parent)
        layout = QHBoxLayout(holder)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        slider = QSlider(Qt.Orientation.Horizontal, holder)
        slider.setObjectName("VolumeSlider")
        slider.setRange(MIN_VOLUME, MAX_VOLUME)
        slider.setSingleStep(5)
        slider.setPageStep(10)
        slider.setValue(value)
        # Only emit while dragging when the handle is released; setValue() still
        # emits immediately (keyboard, mouse click and tests).
        slider.setTracking(False)
        slider.setFixedWidth(200)
        slider.setAccessibleName(accessible_name)
        slider.setCursor(Qt.CursorShape.PointingHandCursor)

        value_label = QLabel(f"{value}%", holder)
        value_label.setProperty("variant", "muted")
        value_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        value_label.setFixedWidth(44)

        layout.addWidget(slider, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(value_label, 0, Qt.AlignmentFlag.AlignVCenter)
        return holder, slider, value_label

    # --------------------------------------------------------------- sync
    def sync_from_settings(
        self,
        settings: dict[str, Any],
        *,
        music_state: str = "stopped",
        current_track: str = "",
        has_playable: Optional[bool] = None,
    ) -> None:
        audio = settings.get("audio", {}) if isinstance(settings, dict) else {}
        if not isinstance(audio, dict):
            audio = {}

        self._syncing = True
        try:
            self.mute_toggle.set_checked_silently(bool(audio.get("muted", False)))
            self.effects_toggle.set_checked_silently(bool(audio.get("effects_enabled", True)))
            self.music_toggle.set_checked_silently(bool(audio.get("music_enabled", False)))
            self._set_slider(self.master_slider, self.master_value_label, audio.get("master_volume", 80))
            self._set_slider(self.effects_slider, self.effects_value_label, audio.get("effects_volume", 80))
            self._set_slider(self.music_slider, self.music_value_label, audio.get("music_volume", 60))
        finally:
            self._syncing = False

        self._populate_library(audio.get("music_library", []))
        self._music_state = str(music_state or "stopped")
        self._current_track = str(current_track or "")
        if has_playable is not None:
            self._has_playable = bool(has_playable)
        else:
            self._has_playable = any(
                Path(path).expanduser().is_file() for path in audio.get("music_library", [])
            )
        self._refresh_playback_controls()

    @staticmethod
    def _set_slider(slider: QSlider, label: QLabel, value: Any) -> None:
        try:
            number = int(value)
        except (TypeError, ValueError):
            number = 0
        number = max(MIN_VOLUME, min(MAX_VOLUME, number))
        slider.setValue(number)
        label.setText(f"{number}%")

    def _populate_library(self, raw_paths: Any) -> None:
        paths: list[str] = []
        if isinstance(raw_paths, (list, tuple)):
            paths = [str(item) for item in raw_paths if isinstance(item, str) and item.strip()]
        current = self.music_paths()
        if paths == current and self.music_list.count() == len(paths):
            return
        self.music_list.blockSignals(True)
        try:
            self.music_list.clear()
            for path in paths:
                file_path = Path(path).expanduser()
                name = file_path.name or path
                missing = not file_path.is_file()
                text = f"{name}  (missing)" if missing else name
                item = QListWidgetItem(text)
                item.setData(Qt.ItemDataRole.UserRole, path)
                item.setToolTip(path)
                self.music_list.addItem(item)
        finally:
            self.music_list.blockSignals(False)
        self.empty_library_label.setVisible(not paths)
        self.music_list.setVisible(bool(paths))
        self._on_selection_changed()

    def music_paths(self) -> list[str]:
        result: list[str] = []
        for row in range(self.music_list.count()):
            item = self.music_list.item(row)
            if item is not None:
                result.append(str(item.data(Qt.ItemDataRole.UserRole)))
        return result

    def selected_music_path(self) -> Optional[str]:
        item = self.music_list.currentItem()
        if item is None or not item.isSelected():
            return None
        return str(item.data(Qt.ItemDataRole.UserRole))

    def _on_selection_changed(self) -> None:
        self.remove_music_button.setEnabled(self.selected_music_path() is not None)

    def set_playback_state(
        self, state: str, current_track: str = "", *, has_playable: Optional[bool] = None
    ) -> None:
        self._music_state = str(state or "stopped")
        self._current_track = str(current_track or "")
        if has_playable is not None:
            self._has_playable = bool(has_playable)
        self._refresh_playback_controls()

    def _refresh_playback_controls(self) -> None:
        state = self._music_state
        track = self._current_track
        if state == "playing":
            self.now_playing_label.setText(f"Playing: {track}" if track else "Playing")
        elif state == "paused":
            self.now_playing_label.setText(f"Paused: {track}" if track else "Paused")
        else:
            self.now_playing_label.setText("Nothing playing")

        self.play_button.setEnabled(self._has_playable and state != "playing")
        self.play_button.setText("Resume" if state == "paused" else "Play")
        self.pause_button.setEnabled(state == "playing")
        self.stop_button.setEnabled(state in ("playing", "paused"))
        if not self._has_playable and state == "stopped":
            self.play_button.setToolTip("Add at least one playable music file first.")
        elif state == "paused":
            self.play_button.setToolTip("Resume the paused track.")
        else:
            self.play_button.setToolTip("Play a random track from your music library.")

    # ------------------------------------------------------------- events
    def _emit_mute(self, checked: bool) -> None:
        if not self._syncing:
            self.muteChanged.emit(bool(checked))

    def _emit_effects(self, checked: bool) -> None:
        if not self._syncing:
            self.effectsEnabledChanged.emit(bool(checked))

    def _emit_music(self, checked: bool) -> None:
        if not self._syncing:
            self.musicEnabledChanged.emit(bool(checked))

    def _on_master_changed(self, value: int) -> None:
        self.master_value_label.setText(f"{int(value)}%")
        if not self._syncing:
            self.masterVolumeChanged.emit(int(value))

    def _on_effects_changed(self, value: int) -> None:
        self.effects_value_label.setText(f"{int(value)}%")
        if not self._syncing:
            self.effectsVolumeChanged.emit(int(value))

    def _on_music_volume_changed(self, value: int) -> None:
        self.music_value_label.setText(f"{int(value)}%")
        if not self._syncing:
            self.musicVolumeChanged.emit(int(value))

    def _on_add_clicked(self) -> None:
        files, _selected_filter = QFileDialog.getOpenFileNames(
            self, "Add music files", "", AUDIO_FILE_FILTER
        )
        if files:
            self.musicFilesAdded.emit([str(path) for path in files])

    def _on_remove_clicked(self) -> None:
        path = self.selected_music_path()
        if path:
            self.removeMusicRequested.emit(path)
