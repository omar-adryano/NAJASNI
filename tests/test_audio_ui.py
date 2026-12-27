"""Audio settings page UI tests (no real audio playback)."""

from __future__ import annotations

import unittest

from tests.support import get_app, make_temp_dir, process_events, remove_temp_dir
from spidy.core.settings_manager import SettingsManager
from spidy.ui.audio_page import AudioSettingsPage


class AudioPageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = get_app()

    def setUp(self) -> None:
        self.temp = make_temp_dir("najasni_audio_ui_")
        self.settings = SettingsManager(self.temp / "config" / "settings.json")
        self.page = AudioSettingsPage()
        process_events()

    def tearDown(self) -> None:
        self.page.deleteLater()
        process_events()
        remove_temp_dir(self.temp)

    def test_sync_from_settings_populates_controls(self) -> None:
        self.settings.set_audio(
            muted=True,
            effects_enabled=False,
            music_enabled=True,
            master_volume=10,
            effects_volume=20,
            music_volume=30,
            music_library=["C:/Music/one.mp3", "C:/Music/two.wav"],
        )
        self.page.sync_from_settings(self.settings.as_dict(), music_state="stopped", current_track="", has_playable=True)
        self.assertTrue(self.page.mute_toggle.isChecked())
        self.assertFalse(self.page.effects_toggle.isChecked())
        self.assertTrue(self.page.music_toggle.isChecked())
        self.assertEqual(self.page.master_slider.value(), 10)
        self.assertEqual(self.page.effects_slider.value(), 20)
        self.assertEqual(self.page.music_slider.value(), 30)
        self.assertEqual(self.page.music_paths(), ["C:/Music/one.mp3", "C:/Music/two.wav"])
        self.assertIn("10%", self.page.master_value_label.text())

    def test_playback_state_updates_now_playing_and_buttons(self) -> None:
        self.page.sync_from_settings(self.settings.as_dict(), music_state="stopped", current_track="", has_playable=True)
        self.assertEqual(self.page.now_playing_label.text(), "Nothing playing")
        self.assertTrue(self.page.play_button.isEnabled())
        self.assertFalse(self.page.pause_button.isEnabled())
        self.assertFalse(self.page.stop_button.isEnabled())

        self.page.set_playback_state("playing", "song.mp3", has_playable=True)
        self.assertIn("Playing: song.mp3", self.page.now_playing_label.text())
        self.assertFalse(self.page.play_button.isEnabled())
        self.assertTrue(self.page.pause_button.isEnabled())
        self.assertTrue(self.page.stop_button.isEnabled())

        self.page.set_playback_state("paused", "song.mp3", has_playable=True)
        self.assertIn("Paused: song.mp3", self.page.now_playing_label.text())
        self.assertEqual(self.page.play_button.text(), "Resume")
        self.assertTrue(self.page.play_button.isEnabled())
        self.assertFalse(self.page.pause_button.isEnabled())
        self.assertTrue(self.page.stop_button.isEnabled())

    def test_signals_emit(self) -> None:
        seen = {}
        self.page.muteChanged.connect(lambda v: seen.setdefault("muted", v))
        self.page.masterVolumeChanged.connect(lambda v: seen.setdefault("master", v))
        self.page.playRequested.connect(lambda: seen.setdefault("play", True))

        # Enable play button by telling the page there is playable music.
        self.page.sync_from_settings(self.settings.as_dict(), music_state="stopped", has_playable=True)
        self.page.mute_toggle.setChecked(True)
        self.page.master_slider.setValue(55)
        # slider emits on user change; programmatic setValue emits valueChanged in Qt,
        # which is acceptable for this wiring.
        self.page.play_button.click()
        process_events()

        self.assertTrue(seen.get("muted"))
        self.assertEqual(seen.get("master"), 55)
        self.assertTrue(seen.get("play"))


if __name__ == "__main__":
    unittest.main()
