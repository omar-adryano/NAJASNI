"""Audio settings persistence and validation tests."""

from __future__ import annotations

import json
import unittest

from tests.support import make_temp_dir, remove_temp_dir
from spidy.core.settings_manager import SettingsError, SettingsManager, sanitize_settings


class AudioSettingsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = make_temp_dir("najasni_audio_settings_")
        self.settings_path = self.temp / "config" / "settings.json"

    def tearDown(self) -> None:
        remove_temp_dir(self.temp)

    def test_defaults_include_audio_section(self) -> None:
        manager = SettingsManager(self.settings_path)
        audio = manager.audio()
        self.assertEqual(
            audio,
            {
                "muted": False,
                "effects_enabled": True,
                "music_enabled": False,
                "master_volume": 80,
                "effects_volume": 80,
                "music_volume": 60,
                "music_library": [],
            },
        )
        # Shipped defaults are persisted on first load.
        saved = json.loads(self.settings_path.read_text(encoding="utf-8"))
        self.assertIn("audio", saved)
        self.assertEqual(saved["audio"]["music_library"], [])

    def test_audio_settings_persist_across_instances(self) -> None:
        manager = SettingsManager(self.settings_path)
        music_a = str((self.temp / "tracks" / "a.mp3").resolve())
        music_b = str((self.temp / "tracks" / "b.wav").resolve())
        manager.set_audio(
            muted=True,
            effects_enabled=False,
            music_enabled=True,
            master_volume=12,
            effects_volume=34,
            music_volume=56,
            music_library=[music_a, music_b, music_a],
        )
        reloaded = SettingsManager(self.settings_path)
        audio = reloaded.audio()
        self.assertTrue(audio["muted"])
        self.assertFalse(audio["effects_enabled"])
        self.assertTrue(audio["music_enabled"])
        self.assertEqual(audio["master_volume"], 12)
        self.assertEqual(audio["effects_volume"], 34)
        self.assertEqual(audio["music_volume"], 56)
        # Deduped, resolved, order preserved.
        self.assertEqual(audio["music_library"], [music_a, music_b])

    def test_invalid_audio_values_are_rejected_without_partial_writes(self) -> None:
        manager = SettingsManager(self.settings_path)
        before = manager.audio()
        with self.assertRaises(SettingsError):
            manager.set_audio(master_volume=101)
        with self.assertRaises(SettingsError):
            manager.set_audio(effects_volume=-1)
        with self.assertRaises(SettingsError):
            manager.set_audio(muted="yes")
        with self.assertRaises(SettingsError):
            manager.set_audio(music_library="C:/song.mp3")
        with self.assertRaises(SettingsError):
            manager.set_audio(unknown=True)
        self.assertEqual(manager.audio(), before)

    def test_music_library_add_remove_helpers(self) -> None:
        manager = SettingsManager(self.settings_path)
        first = self.temp / "music" / "one.mp3"
        second = self.temp / "music" / "two.wav"
        added = manager.add_music_paths([str(first), str(second), str(first)])
        self.assertEqual(added, [str(first.resolve()), str(second.resolve())])
        # Removing a missing entry is harmless.
        self.assertFalse(manager.remove_music_path(str(self.temp / "missing.mp3")))
        self.assertTrue(manager.remove_music_path(str(first)))
        self.assertEqual(manager.audio()["music_library"], [str(second.resolve())])

    def test_sanitize_repairs_broken_audio_section(self) -> None:
        broken = {
            "audio": {
                "muted": "nope",
                "effects_enabled": None,
                "music_enabled": 1,
                "master_volume": 999,
                "effects_volume": -5,
                "music_volume": "loud",
                "music_library": ["", 42, "C:/a.mp3", "C:/a.mp3", "  C:/b.wav  "],
            }
        }
        cleaned = sanitize_settings(broken)
        audio = cleaned["audio"]
        self.assertFalse(audio["muted"])
        self.assertTrue(audio["effects_enabled"])
        self.assertFalse(audio["music_enabled"])  # bad type -> default False
        self.assertEqual(audio["master_volume"], 100)
        self.assertEqual(audio["effects_volume"], 0)
        self.assertEqual(audio["music_volume"], 60)
        # Non-empty strings kept, deduped case-insensitively, resolved.
        self.assertEqual(len(audio["music_library"]), 2)

    def test_legacy_settings_file_without_audio_gets_defaults(self) -> None:
        self.settings_path.parent.mkdir(parents=True, exist_ok=True)
        self.settings_path.write_text(
            json.dumps({"version": 1, "notifications_enabled": True, "timing": {}, "general": {}, "window": {}}),
            encoding="utf-8",
        )
        manager = SettingsManager(self.settings_path)
        self.assertEqual(manager.audio()["master_volume"], 80)
        self.assertFalse(manager.audio()["music_enabled"])
        # Original unrelated values survive normalization.
        self.assertTrue(manager.notifications_enabled)


if __name__ == "__main__":
    unittest.main()
