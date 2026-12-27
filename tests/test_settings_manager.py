"""Settings persistence, repair and validation tests."""

from __future__ import annotations

import copy
import json
import unittest

from tests.support import make_temp_dir, remove_temp_dir
from spidy.core.settings_manager import (
    DEFAULT_SETTINGS,
    SettingsError,
    SettingsManager,
    sanitize_settings,
)


class SettingsManagerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = make_temp_dir()
        self.path = self.temp / "config" / "settings.json"

    def tearDown(self) -> None:
        remove_temp_dir(self.temp)

    def test_missing_file_creates_valid_defaults(self) -> None:
        manager = SettingsManager(self.path)
        self.assertTrue(self.path.exists())
        self.assertEqual(manager.as_dict(), DEFAULT_SETTINGS)
        self.assertTrue(manager.notifications_enabled)
        stored = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(stored["timing"]["min_interval_minutes"], 10)
        self.assertEqual(stored["timing"]["max_interval_minutes"], 15)
        self.assertFalse(stored["timing"]["random_interval"])
        self.assertEqual(stored["timing"]["display_duration_seconds"], 6)
        self.assertFalse(stored["general"]["start_with_windows"])
        self.assertFalse(stored["general"]["launch_minimized"])
        self.assertTrue(stored["general"]["animations_enabled"])

    def test_changes_persist_across_instances(self) -> None:
        manager = SettingsManager(self.path)
        manager.set_timing(5, 25, True, 9)
        manager.set_general(start_with_windows=True, launch_minimized=True, animations_enabled=False)
        manager.set_notifications_enabled(False)
        manager.set_window_state(x=123, y=77, width=1000, height=680, active_page=2)

        reloaded = SettingsManager(self.path)
        self.assertEqual(
            reloaded.timing(),
            {
                "min_interval_minutes": 5,
                "max_interval_minutes": 25,
                "random_interval": True,
                "display_duration_seconds": 9,
            },
        )
        self.assertEqual(
            reloaded.general(),
            {
                "start_with_windows": True,
                "launch_minimized": True,
                "animations_enabled": False,
            },
        )
        self.assertFalse(reloaded.notifications_enabled)
        self.assertEqual(
            reloaded.window(),
            {"x": 123, "y": 77, "width": 1000, "height": 680, "active_page": 2},
        )

    def test_unicode_directory_and_contents_survive_round_trip(self) -> None:
        unicode_path = self.temp / "إعدادات" / "settings.json"
        manager = SettingsManager(unicode_path)
        manager.set_timing(7, 30, True, 11)
        reloaded = SettingsManager(unicode_path)
        self.assertEqual(reloaded.timing()["max_interval_minutes"], 30)
        self.assertTrue(reloaded.timing()["random_interval"])
        self.assertIn("30", unicode_path.read_text(encoding="utf-8"))

    def test_corrupted_json_restores_defaults_and_keeps_backup(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text("{ this is not valid json", encoding="utf-8")
        manager = SettingsManager(self.path)
        self.assertEqual(manager.as_dict(), DEFAULT_SETTINGS)
        self.assertIsNotNone(manager.load_error)
        backup = self.temp / "config" / "settings.corrupt.json"
        self.assertTrue(backup.exists())
        self.assertIn("not valid json", backup.read_text(encoding="utf-8"))
        # The active file is repaired immediately.
        stored = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(stored, DEFAULT_SETTINGS)

    def test_non_object_root_restores_defaults(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text("[1, 2, 3]", encoding="utf-8")
        manager = SettingsManager(self.path)
        self.assertEqual(manager.as_dict(), DEFAULT_SETTINGS)
        self.assertIsNotNone(manager.load_error)

    def test_sanitizer_repairs_partial_and_out_of_range_values(self) -> None:
        dirty = {
            "notifications_enabled": "yes",
            "timing": {
                "min_interval_minutes": 500,
                "max_interval_minutes": 4,
                "random_interval": 1,
                "display_duration_seconds": -20,
            },
            "general": {"start_with_windows": "true", "animations_enabled": False},
            "window": {
                "x": "left",
                "y": 999999,
                "width": 50,
                "height": 99999,
                "active_page": 99,
            },
        }
        cleaned = sanitize_settings(dirty)
        self.assertTrue(cleaned["notifications_enabled"])
        self.assertEqual(cleaned["timing"]["min_interval_minutes"], 120)
        self.assertEqual(cleaned["timing"]["max_interval_minutes"], 120)
        self.assertFalse(cleaned["timing"]["random_interval"])
        self.assertEqual(cleaned["timing"]["display_duration_seconds"], 2)
        self.assertFalse(cleaned["general"]["start_with_windows"])
        # Missing or wrongly typed booleans fall back to their documented default.
        self.assertFalse(cleaned["general"]["launch_minimized"])
        self.assertFalse(cleaned["general"]["animations_enabled"])
        self.assertIsNone(cleaned["window"]["x"])
        self.assertIsNone(cleaned["window"]["y"])
        self.assertEqual(cleaned["window"]["width"], 900)
        self.assertEqual(cleaned["window"]["height"], 3500)
        # Phase 3 added the Audio page: valid pages are now 0..4.
        self.assertEqual(cleaned["window"]["active_page"], 4)

    def test_load_normalizes_invalid_fields_on_disk(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        raw = {"timing": {"min_interval_minutes": 2, "display_duration_seconds": 999}}
        self.path.write_text(json.dumps(raw), encoding="utf-8")
        manager = SettingsManager(self.path)
        timing = manager.timing()
        self.assertEqual(timing["min_interval_minutes"], 5)
        # The missing maximum falls back to its default (15), which is >= the clamped minimum.
        self.assertEqual(timing["max_interval_minutes"], 15)
        self.assertEqual(timing["display_duration_seconds"], 30)
        # Repaired values are persisted, not only kept in memory.
        stored = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(stored, manager.as_dict())

    def test_validation_rejects_bad_input_without_changing_state(self) -> None:
        manager = SettingsManager(self.path)
        before = manager.as_dict()
        invalid_calls = [
            lambda: manager.set_timing(4, 10, False, 6),
            lambda: manager.set_timing(10, 121, False, 6),
            lambda: manager.set_timing(20, 10, False, 6),
            lambda: manager.set_timing(10, 20, False, 1),
            lambda: manager.set_timing(10, 20, False, 31),
            lambda: manager.set_timing(True, 20, False, 6),
            lambda: manager.set_timing(10.5, 20, False, 6),
            lambda: manager.set_timing(10, 20, "yes", 6),
            lambda: manager.set_general(animations_enabled=1),
            lambda: manager.set_general(unknown_flag=True),
            lambda: manager.set_notifications_enabled("no"),
        ]
        for call in invalid_calls:
            with self.assertRaises(SettingsError):
                call()
            self.assertEqual(manager.as_dict(), before)

    def test_boundary_timing_values_are_accepted(self) -> None:
        manager = SettingsManager(self.path)
        manager.set_timing(5, 120, True, 2)
        self.assertEqual(manager.timing()["max_interval_minutes"], 120)
        manager.set_timing(120, 120, True, 30)
        self.assertEqual(manager.timing()["min_interval_minutes"], 120)
        self.assertEqual(manager.timing()["display_duration_seconds"], 30)

    def test_signal_emitted_and_reset_restores_defaults(self) -> None:
        manager = SettingsManager(self.path)
        received: list[dict] = []
        manager.settingsChanged.connect(lambda payload: received.append(copy.deepcopy(payload)))
        manager.set_timing(6, 18, True, 4)
        self.assertEqual(len(received), 1)
        self.assertEqual(received[0]["timing"]["min_interval_minutes"], 6)
        manager.reset()
        self.assertEqual(manager.as_dict(), DEFAULT_SETTINGS)
        self.assertEqual(len(received), 2)
        self.assertEqual(SettingsManager(self.path).as_dict(), DEFAULT_SETTINGS)

    def test_no_temporary_files_remain_after_save(self) -> None:
        manager = SettingsManager(self.path)
        manager.set_timing(8, 22, True, 5)
        leftovers = list(self.path.parent.glob("*.tmp"))
        self.assertEqual(leftovers, [])


if __name__ == "__main__":
    unittest.main()
