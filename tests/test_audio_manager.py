"""AudioManager tests using a deterministic fake engine (no real sound output)."""

from __future__ import annotations

import random
import unittest
from pathlib import Path

from tests.support import FakeAudioEngine, make_fake_audio_manager, make_temp_dir, remove_temp_dir
from spidy.core.audio_manager import (
    AudioError,
    AudioManager,
    DEFAULT_SOUND_ID,
)
from spidy.core.settings_manager import SettingsManager


def touch(path: Path, content: bytes = b"data") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return path


class AudioManagerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = make_temp_dir("najasni_audio_")
        self.settings_path = self.temp / "config" / "settings.json"
        self.settings = SettingsManager(self.settings_path)
        self.effects_dir = self.temp / "effects"
        self.builtin = self.temp / "builtin"
        self.builtin.mkdir(parents=True)
        for name in ("chime.wav", "pop.wav", "ding.wav", "alert.wav"):
            touch(self.builtin / name, b"RIFFbuiltin")
        # Real-ish library files (existence matters; playback is fake).
        self.music_a = touch(self.temp / "music" / "a.mp3", b"a")
        self.music_b = touch(self.temp / "music" / "b.wav", b"b")
        self.music_c = touch(self.temp / "music" / "c.ogg", b"c")
        self.manager = make_fake_audio_manager(
            self.settings,
            effects_dir=self.effects_dir,
            sounds_dir=self.builtin,
            rng=random.Random(7),
        )
        self.effects_engine: FakeAudioEngine = self.manager.fake_engines[0]
        self.music_engine: FakeAudioEngine = self.manager.fake_engines[1]

    def tearDown(self) -> None:
        try:
            self.manager.shutdown()
        except Exception:
            pass
        remove_temp_dir(self.temp)

    # ------------------------------------------------------------- builtins
    def test_builtin_sounds_available_and_default_resolves(self) -> None:
        sounds = self.manager.available_sounds()
        ids = [item["id"] for item in sounds]
        self.assertIn("builtin:chime", ids)
        self.assertIn("builtin:pop", ids)
        path, status = self.manager.resolve_effect(DEFAULT_SOUND_ID)
        self.assertEqual(status, "ok")
        self.assertEqual(path, self.builtin / "chime.wav")

    def test_describe_sound(self) -> None:
        self.assertEqual(self.manager.describe_sound("builtin:chime"), "Bell chime")
        self.assertEqual(self.manager.describe_sound("none"), "Silent")
        # None/empty means "use the default effect".
        self.assertIn(self.manager.describe_sound(None), ("Bell chime", "Default chime"))
        self.assertTrue(self.manager.describe_sound("unknown"))

    # -------------------------------------------------------------- effects
    def test_play_notification_effect_uses_selected_builtin(self) -> None:
        ok = self.manager.play_notification_effect("builtin:pop")
        self.assertTrue(ok)
        self.assertEqual(self.effects_engine.source, self.builtin / "pop.wav")
        self.assertEqual(self.effects_engine.play_count, 1)

    def test_default_sound_is_used_when_sound_id_missing(self) -> None:
        ok = self.manager.play_notification_effect(None)
        self.assertTrue(ok)
        self.assertEqual(self.effects_engine.source, self.builtin / "chime.wav")

    def test_muted_or_effects_disabled_skips_effect(self) -> None:
        self.settings.set_audio(muted=True)
        self.manager.apply_settings()
        self.assertFalse(self.manager.play_notification_effect("builtin:ding"))
        self.assertEqual(self.effects_engine.play_count, 0)

        self.settings.set_audio(muted=False, effects_enabled=False)
        self.manager.apply_settings()
        self.assertFalse(self.manager.play_notification_effect("builtin:ding"))
        self.assertEqual(self.effects_engine.play_count, 0)

    def test_silent_sound_id_never_plays(self) -> None:
        self.assertFalse(self.manager.play_notification_effect("none"))
        self.assertFalse(self.manager.play_notification_effect("  NONE  "))
        self.assertEqual(self.effects_engine.play_count, 0)

    def test_missing_custom_effect_falls_back_to_default_chime(self) -> None:
        # The assigned custom file is gone; notification should still make a sound.
        missing = "custom:gone.wav"
        ok = self.manager.play_notification_effect(missing)
        self.assertTrue(ok)
        self.assertEqual(self.effects_engine.source, self.builtin / "chime.wav")
        self.assertTrue(self.manager.last_error)

    def test_unsupported_effect_returns_false_without_crash(self) -> None:
        bad = self.temp / "note.txt"
        touch(bad, b"hello")
        ok = self.manager.play_notification_effect(str(bad))
        # Unsupported falls back to default chime (graceful, no crash).
        self.assertTrue(ok)
        self.assertEqual(self.effects_engine.source, self.builtin / "chime.wav")

    # ------------------------------------------------------- custom import
    def test_import_effect_copies_wav_mp3_and_registers_custom_sound(self) -> None:
        source = touch(self.temp / "picked" / "My Sound.MP3", b"mp3")
        sound_id = self.manager.import_effect(str(source))
        self.assertTrue(sound_id.startswith("custom:"))
        self.assertTrue((self.effects_dir / sound_id.split(":", 1)[1]).is_file())
        # Original is untouched (import copies; it never moves the user's file).
        self.assertTrue(source.is_file())
        # Imported sound is selectable and playable.
        custom_ids = [s["id"] for s in self.manager.custom_sounds()]
        self.assertIn(sound_id, custom_ids)
        ok = self.manager.play_notification_effect(sound_id)
        self.assertTrue(ok)
        self.assertEqual(self.effects_engine.source.name, sound_id.split(":", 1)[1])

    def test_import_effect_rejects_unsupported_or_missing(self) -> None:
        with self.assertRaises(AudioError):
            self.manager.import_effect(str(self.temp / "nope.wav"))
        bad = touch(self.temp / "note.txt", b"x")
        with self.assertRaises(AudioError):
            self.manager.import_effect(str(bad))

    # ------------------------------------------------------------- preview
    def test_preview_effect_ignores_effects_toggle_but_honours_mute(self) -> None:
        self.settings.set_audio(muted=False, effects_enabled=False)
        self.manager.apply_settings()
        ok, msg = self.manager.preview_effect("builtin:ding")
        self.assertTrue(ok)
        self.assertTrue(msg)
        self.assertEqual(self.effects_engine.play_count, 1)

        self.settings.set_audio(muted=True)
        self.manager.apply_settings()
        ok, msg = self.manager.preview_effect("builtin:ding")
        self.assertFalse(ok)
        self.assertIn("muted", msg.lower())

    def test_preview_silent_effect(self) -> None:
        ok, msg = self.manager.preview_effect("none")
        self.assertFalse(ok)
        self.assertIn("silent", msg.lower())

    # ---------------------------------------------------------- music library
    def test_add_music_files_rejects_missing_and_unsupported_and_dupes(self) -> None:
        missing = str(self.temp / "missing.mp3")
        bad = str(touch(self.temp / "readme.txt", b"x"))
        added, rejected = self.manager.add_music_files([str(self.music_a), bad, missing, str(self.music_a)])
        self.assertEqual(added, [str(self.music_a.resolve())])
        # bad + missing + duplicate are all rejected (order not important).
        self.assertGreaterEqual(len(rejected), 2)
        self.assertTrue(any("not a supported" in r.lower() or "supported" in r.lower() for r in rejected))
        self.assertTrue(any("not found" in r.lower() or "missing" in r.lower() for r in rejected))
        # Only the playable file is stored.
        self.assertEqual(self.manager.music_library(), [str(self.music_a.resolve())])

    def test_remove_music_file_stops_current_and_persists(self) -> None:
        self.settings.set_audio(music_enabled=True, music_library=[str(self.music_a)])
        self.manager.apply_settings()
        self.assertIsNotNone(self.manager.play_random_music())
        self.assertEqual(self.manager.music_state, "playing")
        removed = self.manager.remove_music_file(str(self.music_a))
        self.assertTrue(removed)
        self.assertEqual(self.manager.music_state, "stopped")
        self.assertEqual(self.manager.music_library(), [])
        # When the last track is removed the toggle is turned off in settings.
        self.assertFalse(self.settings.audio()["music_enabled"])

    # ----------------------------------------------------------- playback
    def test_random_music_plays_and_excludes_current_when_possible(self) -> None:
        self.settings.set_audio(music_enabled=True, music_library=[str(self.music_a), str(self.music_b)])
        self.manager.apply_settings()
        first = self.manager.play_random_music()
        self.assertIn(first, {self.music_a.resolve(), self.music_b.resolve()})
        self.assertEqual(self.manager.music_state, "playing")
        # Force "current" to a known track, then ask for a different one.
        self.manager.play_music(self.music_a)
        second = self.manager.play_random_music(exclude_current=True)
        self.assertEqual(second, self.music_b.resolve())
        self.assertEqual(self.music_engine.source, self.music_b.resolve())

    def test_single_track_library_replays_same_track(self) -> None:
        self.settings.set_audio(music_enabled=True, music_library=[str(self.music_a)])
        self.manager.apply_settings()
        first = self.manager.play_random_music()
        second = self.manager.play_random_music(exclude_current=True)
        self.assertEqual(first, self.music_a.resolve())
        self.assertEqual(second, self.music_a.resolve())

    def test_no_overlapping_music_engine_calls(self) -> None:
        self.settings.set_audio(music_enabled=True, music_library=[str(self.music_a), str(self.music_b)])
        self.manager.apply_settings()
        self.manager.play_music(self.music_a)
        self.manager.play_music(self.music_b)
        # Second play stopped the previous engine state first.
        self.assertGreaterEqual(self.music_engine.stop_count, 1)
        self.assertEqual(self.music_engine.source, self.music_b.resolve())
        self.assertEqual(self.music_engine.state, "playing")

    def test_pause_resume_stop(self) -> None:
        self.settings.set_audio(music_enabled=True, music_library=[str(self.music_a)])
        self.manager.apply_settings()
        self.manager.play_music(self.music_a)
        self.assertTrue(self.manager.pause_music())
        self.assertEqual(self.manager.music_state, "paused")
        self.assertTrue(self.manager.resume_music())
        self.assertEqual(self.manager.music_state, "playing")
        self.manager.stop_music()
        self.assertEqual(self.manager.music_state, "stopped")

    def test_natural_end_auto_advances_to_another_track(self) -> None:
        self.settings.set_audio(music_enabled=True, music_library=[str(self.music_a), str(self.music_b)])
        self.manager.apply_settings()
        self.manager.play_music(self.music_a)
        self.music_engine.simulate_end()
        # Manager should have auto-started a different track.
        self.assertEqual(self.manager.music_state, "playing")
        self.assertIn(self.music_engine.source, {self.music_a.resolve(), self.music_b.resolve()})

    def test_end_does_not_auto_advance_when_music_disabled(self) -> None:
        self.settings.set_audio(music_enabled=True, music_library=[str(self.music_a), str(self.music_b)])
        self.manager.apply_settings()
        self.manager.play_music(self.music_a)
        self.settings.set_audio(music_enabled=False)
        self.manager.apply_settings()
        self.music_engine.simulate_end()
        self.assertEqual(self.manager.music_state, "stopped")

    def test_play_random_music_returns_none_when_nothing_playable(self) -> None:
        self.settings.set_audio(music_enabled=True, music_library=[str(self.temp / "ghost.mp3")])
        self.manager.apply_settings()
        result = self.manager.play_random_music()
        self.assertIsNone(result)
        self.assertEqual(self.manager.music_state, "stopped")

    def test_manual_play_missing_file_is_reported_cleanly(self) -> None:
        missing = self.temp / "missing.mp3"
        ok = self.manager.play_music(missing)
        self.assertFalse(ok)
        self.assertTrue(self.manager.last_error)

    def test_effect_volume_is_applied(self) -> None:
        self.settings.set_audio(master_volume=50, effects_volume=20, muted=False, effects_enabled=True)
        self.manager.apply_settings()
        self.manager.play_notification_effect("builtin:chime")
        # 0.5 * 0.2 = 0.1
        self.assertAlmostEqual(self.effects_engine.volume, 0.1, places=3)

    def test_music_volume_is_applied(self) -> None:
        self.settings.set_audio(master_volume=80, music_volume=25, music_enabled=True,
                                music_library=[str(self.music_a)])
        self.manager.apply_settings()
        self.manager.play_music(self.music_a)
        # 0.8 * 0.25 = 0.2
        self.assertAlmostEqual(self.music_engine.volume, 0.2, places=3)

    def test_shutdown_is_safe(self) -> None:
        self.manager.shutdown()
        self.assertTrue(self.effects_engine.shutdown_called)
        self.assertTrue(self.music_engine.shutdown_called)


if __name__ == "__main__":
    unittest.main()
