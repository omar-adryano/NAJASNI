"""Legacy MORV NUDGE -> NAJASNI data migration tests (safe, copy-only)."""

from __future__ import annotations

import json
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

from tests.support import make_temp_dir, remove_temp_dir
from spidy.core.message_manager import MessageManager
from spidy.core.settings_manager import SettingsManager
from spidy.utils import migration, paths


def legacy_settings(**overrides) -> dict:
    data = {
        "version": 1,
        "notifications_enabled": False,
        "timing": {
            "min_interval_minutes": 7,
            "max_interval_minutes": 19,
            "random_interval": True,
            "display_duration_seconds": 9,
        },
        "general": {
            "start_with_windows": True,
            "launch_minimized": True,
            "animations_enabled": False,
        },
        "window": {"x": 11, "y": 22, "width": 1000, "height": 640, "active_page": 3},
    }
    data.update(overrides)
    return data


def legacy_messages() -> dict:
    return {
        "version": 2,
        "categories": {
            "tea_food": {"enabled": False},
            "adult": {"enabled": True},
        },
        "messages": [
            {"id": "tea_001", "text": "رسالة معدلة خاصة", "category": "tea_food", "enabled": False, "sound_id": "custom:my-sound.wav"},
            {"id": "custom_0042", "text": "My own message ♪", "category": "adult", "enabled": True, "sound_id": "none"},
        ],
    }


class MigrationTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = make_temp_dir("najasni_migrate_")
        self.legacy = self.temp / "legacy"
        self.target = self.temp / "new_home"

    def tearDown(self) -> None:
        remove_temp_dir(self.temp)

    def write_legacy(self, *, settings=None, messages=None) -> None:
        if settings is not None:
            path = self.legacy / "config" / "settings.json"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(
                settings if isinstance(settings, str) else json.dumps(settings, ensure_ascii=False),
                encoding="utf-8",
            )
        if messages is not None:
            path = self.legacy / "data" / "messages.json"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(
                messages if isinstance(messages, str) else json.dumps(messages, ensure_ascii=False),
                encoding="utf-8",
            )

    def migrate(self, candidates=None):
        return migration.migrate_legacy_data(
            self.target, candidates=candidates if candidates is not None else [self.legacy]
        )

    # ------------------------------------------------------------ happy path
    def test_migrates_settings_and_messages_exactly_and_keeps_originals(self) -> None:
        self.write_legacy(settings=legacy_settings(), messages=legacy_messages())
        old_settings_bytes = (self.legacy / "config" / "settings.json").read_bytes()
        old_messages_bytes = (self.legacy / "data" / "messages.json").read_bytes()

        report = self.migrate()

        self.assertTrue(report.any_migrated)
        self.assertEqual(report.for_kind("settings").action, "migrated")
        self.assertEqual(report.for_kind("messages").action, "migrated")
        new_settings = self.target / "config" / "settings.json"
        new_messages = self.target / "data" / "messages.json"
        self.assertEqual(new_settings.read_bytes(), old_settings_bytes)
        self.assertEqual(new_messages.read_bytes(), old_messages_bytes)
        # Originals are left untouched.
        self.assertEqual((self.legacy / "config" / "settings.json").read_bytes(), old_settings_bytes)
        self.assertEqual((self.legacy / "data" / "messages.json").read_bytes(), old_messages_bytes)
        self.assertIn("migrated", report.summary())

        # The migrated files load into the real managers with every preference preserved.
        settings = SettingsManager(new_settings)
        self.assertFalse(settings.notifications_enabled)
        self.assertEqual(settings.timing()["min_interval_minutes"], 7)
        self.assertTrue(settings.timing()["random_interval"])
        self.assertEqual(settings.timing()["display_duration_seconds"], 9)
        self.assertTrue(settings.general()["start_with_windows"])
        self.assertTrue(settings.general()["launch_minimized"])
        self.assertFalse(settings.general()["animations_enabled"])
        self.assertEqual(settings.window()["active_page"], 3)

        manager = MessageManager(new_messages)
        self.assertEqual(manager.total_count, 2)
        self.assertFalse(manager.category_enabled("tea_food"))
        self.assertTrue(manager.category_enabled("adult"))
        custom = manager.get_message("tea_001")
        self.assertEqual(custom["text"], "رسالة معدلة خاصة")
        self.assertEqual(custom["sound_id"], "custom:my-sound.wav")
        self.assertFalse(custom["enabled"])
        mine = manager.get_message("custom_0042")
        self.assertEqual(mine["sound_id"], "none")
        self.assertTrue(mine["enabled"])

    def test_only_settings_or_only_messages_can_be_migrated(self) -> None:
        self.write_legacy(settings=legacy_settings())
        report = self.migrate()
        self.assertEqual(report.for_kind("settings").action, "migrated")
        self.assertEqual(report.for_kind("messages").action, "no_source")
        self.assertTrue((self.target / "config" / "settings.json").is_file())
        self.assertFalse((self.target / "data" / "messages.json").exists())

        # Later the legacy messages appear: the next run fills only that gap.
        self.write_legacy(messages=legacy_messages())
        report2 = self.migrate()
        self.assertEqual(report2.for_kind("settings").action, "kept_new")
        self.assertEqual(report2.for_kind("messages").action, "migrated")
        self.assertTrue((self.target / "data" / "messages.json").is_file())

    def test_extra_legacy_files_are_not_copied(self) -> None:
        self.write_legacy(settings=legacy_settings(), messages=legacy_messages())
        (self.legacy / "data" / "other.json").write_text("{}", encoding="utf-8")
        (self.legacy / "notes.txt").write_text("private", encoding="utf-8")
        self.migrate()
        copied = sorted(
            p.relative_to(self.target).as_posix() for p in self.target.rglob("*") if p.is_file()
        )
        self.assertEqual(copied, ["config/settings.json", "data/messages.json"])

    def test_message_list_root_format_is_also_valid(self) -> None:
        self.write_legacy(messages=[{"id": "a", "text": "نص", "category": "royal", "enabled": True}])
        report = self.migrate()
        self.assertEqual(report.for_kind("settings").action, "no_source")
        self.assertEqual(report.for_kind("messages").action, "migrated")
        self.assertEqual(self.migrate().for_kind("messages").action, "kept_new")

    # --------------------------------------------------------- never overwrite
    def test_existing_valid_new_data_is_never_overwritten(self) -> None:
        new_settings = legacy_settings(
            timing={
                "min_interval_minutes": 25,
                "max_interval_minutes": 40,
                "random_interval": False,
                "display_duration_seconds": 4,
            }
        )
        new_messages = {
            "version": 2,
            "categories": {},
            "messages": [{"id": "new_1", "text": "New home message", "category": "royal", "enabled": True, "sound_id": None}],
        }
        (self.target / "config").mkdir(parents=True)
        (self.target / "data").mkdir(parents=True)
        target_settings = self.target / "config" / "settings.json"
        target_messages = self.target / "data" / "messages.json"
        target_settings.write_text(json.dumps(new_settings), encoding="utf-8")
        target_messages.write_text(json.dumps(new_messages), encoding="utf-8")
        self.write_legacy(settings=legacy_settings(), messages=legacy_messages())

        report = self.migrate()

        self.assertEqual(report.for_kind("settings").action, "kept_new")
        self.assertEqual(report.for_kind("messages").action, "kept_new")
        self.assertFalse(report.any_migrated)
        self.assertEqual(json.loads(target_settings.read_text(encoding="utf-8")), new_settings)
        self.assertEqual(json.loads(target_messages.read_text(encoding="utf-8")), new_messages)
        self.assertIn("kept existing new data", report.summary())

    # ----------------------------------------------------- corrupt handling
    def test_corrupt_new_file_is_backed_up_and_replaced_by_valid_legacy(self) -> None:
        (self.target / "config").mkdir(parents=True)
        target_settings = self.target / "config" / "settings.json"
        target_settings.write_text("{ broken json", encoding="utf-8")
        self.write_legacy(settings=legacy_settings())

        report = self.migrate()

        item = report.for_kind("settings")
        self.assertEqual(item.action, "migrated")
        self.assertIn("backed up", item.detail)
        backup = self.target / "config" / "settings.corrupt.json"
        self.assertTrue(backup.is_file())
        self.assertEqual(backup.read_text(encoding="utf-8"), "{ broken json")
        self.assertEqual(
            json.loads(target_settings.read_text(encoding="utf-8")), legacy_settings()
        )

    def test_repeated_corrupt_backups_do_not_clobber_earlier_ones(self) -> None:
        (self.target / "config").mkdir(parents=True)
        target_settings = self.target / "config" / "settings.json"
        target_settings.write_text("{ first corruption", encoding="utf-8")
        self.write_legacy(settings=legacy_settings())
        self.migrate()
        target_settings.write_text("[bad again]", encoding="utf-8")
        self.migrate()
        self.assertEqual(
            (self.target / "config" / "settings.corrupt.json").read_text(encoding="utf-8"),
            "{ first corruption",
        )
        self.assertEqual(
            (self.target / "config" / "settings.corrupt.2.json").read_text(encoding="utf-8"),
            "[bad again]",
        )

    def test_corrupt_new_file_with_no_valid_legacy_is_left_alone(self) -> None:
        (self.target / "config").mkdir(parents=True)
        target_settings = self.target / "config" / "settings.json"
        target_settings.write_text("{ broken", encoding="utf-8")
        self.write_legacy(settings="{ also broken legacy")
        report = self.migrate()
        self.assertEqual(report.for_kind("settings").action, "invalid_source")
        self.assertEqual(target_settings.read_text(encoding="utf-8"), "{ broken")
        self.assertFalse((self.target / "config" / "settings.corrupt.json").exists())
        self.assertIn("legacy file was invalid", report.summary())

    def test_invalid_legacy_settings_or_wrong_shape_is_skipped(self) -> None:
        for bad in ("{ not json", "[1, 2, 3]", '"text"', "null"):
            with self.subTest(bad=bad):
                remove_temp_dir(self.legacy)
                remove_temp_dir(self.target)
                self.write_legacy(settings=bad, messages="not json at all")
                report = self.migrate()
                self.assertEqual(report.for_kind("settings").action, "invalid_source")
                self.assertEqual(report.for_kind("messages").action, "invalid_source")
                self.assertFalse((self.target / "config" / "settings.json").exists())
                self.assertFalse((self.target / "data" / "messages.json").exists())

    def test_messages_dict_without_messages_list_is_invalid(self) -> None:
        self.write_legacy(messages={"version": 2, "categories": {}})
        report = self.migrate()
        self.assertEqual(report.for_kind("messages").action, "invalid_source")
        self.assertFalse((self.target / "data" / "messages.json").exists())

    # ------------------------------------------------------ interruption safety
    def test_failed_final_replace_leaves_no_partial_target_and_retry_works(self) -> None:
        self.write_legacy(settings=legacy_settings(), messages=legacy_messages())
        real_replace = os.replace

        def failing_replace(src, dst):
            if str(dst).endswith("settings.json"):
                raise OSError("simulated interruption")
            return real_replace(src, dst)

        with mock.patch.object(migration.os, "replace", side_effect=failing_replace):
            report = self.migrate()

        failed = report.for_kind("settings")
        self.assertEqual(failed.action, "failed")
        self.assertIn("simulated interruption", failed.detail)
        self.assertIn("migration failed", report.summary())
        self.assertFalse((self.target / "config" / "settings.json").exists())
        self.assertFalse((self.target / "config" / "settings.json.migrating").exists())
        # The other file still migrated and the legacy data is intact.
        self.assertEqual(report.for_kind("messages").action, "migrated")
        self.assertEqual(
            json.loads((self.legacy / "config" / "settings.json").read_text(encoding="utf-8")),
            legacy_settings(),
        )

        retry = self.migrate()
        self.assertEqual(retry.for_kind("settings").action, "migrated")
        self.assertEqual(retry.for_kind("messages").action, "kept_new")
        self.assertEqual(
            json.loads((self.target / "config" / "settings.json").read_text(encoding="utf-8")),
            legacy_settings(),
        )

    def test_verification_failure_does_not_install_target(self) -> None:
        self.write_legacy(settings=legacy_settings())
        calls = {"count": 0}
        real_validator = migration.is_valid_settings_bytes

        def flaky_validator(data: bytes) -> bool:
            calls["count"] += 1
            # First call validates the legacy source (True); the second call
            # simulates a corrupted temp copy (False) -> migration must abort.
            if calls["count"] == 1:
                return real_validator(data)
            return False

        patched_spec = migration._FileSpec(
            "settings", migration.SETTINGS_RELATIVE, flaky_validator
        )
        with mock.patch.object(
            migration, "_FILE_SPECS", (patched_spec, migration._FILE_SPECS[1])
        ):
            report = self.migrate()
        self.assertEqual(calls["count"], 2)
        self.assertEqual(report.for_kind("settings").action, "failed")
        self.assertIn("verification failed", report.for_kind("settings").detail)
        self.assertFalse((self.target / "config" / "settings.json").exists())
        self.assertFalse((self.target / "config" / "settings.json.migrating").exists())
        # The legacy original is intact so a later retry can still succeed.
        self.assertEqual(
            json.loads((self.legacy / "config" / "settings.json").read_text(encoding="utf-8")),
            legacy_settings(),
        )

    def test_leftover_temp_file_is_cleaned_and_never_blocks_migration(self) -> None:
        (self.target / "config").mkdir(parents=True)
        leftover = self.target / "config" / "settings.json.migrating"
        leftover.write_text("half-written garbage", encoding="utf-8")
        self.write_legacy(settings=legacy_settings())

        report = self.migrate()

        self.assertEqual(report.for_kind("settings").action, "migrated")
        self.assertFalse(leftover.exists())
        self.assertEqual(
            json.loads((self.target / "config" / "settings.json").read_text(encoding="utf-8")),
            legacy_settings(),
        )

    def test_migration_is_idempotent(self) -> None:
        self.write_legacy(settings=legacy_settings(), messages=legacy_messages())
        first = self.migrate()
        self.assertTrue(first.any_migrated)
        new_settings_mtime = (self.target / "config" / "settings.json").stat().st_mtime_ns
        second = self.migrate()
        self.assertFalse(second.any_migrated)
        self.assertEqual(second.for_kind("settings").action, "kept_new")
        self.assertEqual(second.for_kind("messages").action, "kept_new")
        self.assertEqual(
            (self.target / "config" / "settings.json").stat().st_mtime_ns, new_settings_mtime
        )

    # --------------------------------------------------------- candidate rules
    def test_candidate_precedence_uses_first_valid_legacy_source(self) -> None:
        older = self.temp / "older"
        newer = self.temp / "newer"
        for folder, minutes in ((older, 5), (newer, 33)):
            path = folder / "config" / "settings.json"
            path.parent.mkdir(parents=True)
            data = legacy_settings()
            data["timing"]["min_interval_minutes"] = minutes
            path.write_text(json.dumps(data), encoding="utf-8")
        report = self.migrate(candidates=[older, newer])
        item = report.for_kind("settings")
        self.assertEqual(item.action, "migrated")
        self.assertEqual(item.source, older.resolve() / "config" / "settings.json")
        self.assertEqual(
            json.loads((self.target / "config" / "settings.json").read_text(encoding="utf-8"))["timing"]["min_interval_minutes"],
            5,
        )

        # A corrupt higher-priority candidate is skipped in favour of the next valid one.
        remove_temp_dir(self.target)
        (older / "config" / "settings.json").write_text("{ corrupt", encoding="utf-8")
        report2 = self.migrate(candidates=[older, newer])
        self.assertEqual(report2.for_kind("settings").action, "migrated")
        self.assertEqual(
            report2.for_kind("settings").source, newer.resolve() / "config" / "settings.json"
        )

    def test_target_home_is_never_used_as_a_source(self) -> None:
        # Target == legacy folder (for example portable in-place): the folder
        # is excluded as a source, existing valid target data is kept untouched.
        self.write_legacy(settings=legacy_settings())
        report = migration.migrate_legacy_data(self.legacy, candidates=[self.legacy])
        self.assertFalse(report.any_migrated)
        self.assertEqual(report.for_kind("settings").action, "kept_new")
        self.assertEqual(
            json.loads((self.legacy / "config" / "settings.json").read_text(encoding="utf-8")),
            legacy_settings(),
        )

    def test_legacy_candidates_include_old_env_project_and_appdata_but_not_new_home(self) -> None:
        roaming = self.temp / "Roaming"
        local = self.temp / "Local"
        legacy_env = self.temp / "old env home"
        with mock.patch.dict(
            os.environ,
            {
                "APPDATA": str(roaming),
                "LOCALAPPDATA": str(local),
                paths.LEGACY_HOME_ENV_VAR: str(legacy_env),
                paths.HOME_ENV_VAR: str(self.target),
            },
        ), mock.patch.object(paths, "is_frozen", return_value=False):
            candidates = migration.legacy_home_candidates()
            keys = [str(p).casefold() for p in candidates]
            self.assertEqual(candidates[0], legacy_env.resolve())
            self.assertIn(str(paths.bundle_dir().resolve()).casefold(), keys)
            self.assertIn(str((roaming / "MORV NUDGE").resolve()).casefold(), keys)
            self.assertIn(str((local / "MORV-NUDGE").resolve()).casefold(), keys)
            self.assertNotIn(str(self.target.resolve()).casefold(), keys)
            self.assertNotIn(str((roaming / "NAJASNI").resolve()).casefold(), keys)

    def test_frozen_candidates_include_executable_directory_and_local_programs(self) -> None:
        app_dir = self.temp / "Install"
        app_dir.mkdir()
        roaming = self.temp / "Roaming"
        local = self.temp / "Local"
        with mock.patch.dict(
            os.environ,
            {
                "APPDATA": str(roaming),
                "LOCALAPPDATA": str(local),
                paths.HOME_ENV_VAR: str(self.target),
            },
        ), mock.patch.object(paths, "is_frozen", return_value=True), mock.patch.object(
            sys, "executable", str(app_dir / "NAJASNI.exe")
        ):
            os.environ.pop(paths.LEGACY_HOME_ENV_VAR, None)
            candidates = migration.legacy_home_candidates()
            resolved = [p.resolve() for p in candidates]
            self.assertIn(app_dir.resolve(), resolved)
            self.assertIn((local / "Programs" / "MORV NUDGE").resolve(), resolved)
            self.assertNotIn((roaming / "NAJASNI").resolve(), resolved)

    def test_default_target_is_appdata_najasni_and_legacy_env_is_honoured(self) -> None:
        roaming = self.temp / "Roaming"
        legacy_env = self.temp / "legacy_env"
        (legacy_env / "config").mkdir(parents=True)
        (legacy_env / "config" / "settings.json").write_text(
            json.dumps(legacy_settings()), encoding="utf-8"
        )
        with mock.patch.dict(
            os.environ,
            {
                "APPDATA": str(roaming),
                paths.LEGACY_HOME_ENV_VAR: str(legacy_env),
            },
        ):
            os.environ.pop(paths.HOME_ENV_VAR, None)
            report = migration.migrate_legacy_data()
        expected_home = (roaming / "NAJASNI").resolve()
        self.assertEqual(report.target_home, expected_home)
        self.assertEqual(report.for_kind("settings").action, "migrated")
        self.assertTrue((expected_home / "config" / "settings.json").is_file())

    def test_run_migration_never_raises(self) -> None:
        with mock.patch.object(
            migration, "migrate_legacy_data", side_effect=RuntimeError("boom")
        ), mock.patch.object(paths, "app_data_dir", return_value=self.target):
            report = migration.run_migration()
        self.assertEqual(report.target_home, self.target)
        self.assertEqual(report.files, [])
        self.assertFalse(report.any_migrated)

    def test_deleted_legacy_folder_is_harmless(self) -> None:
        report = self.migrate(candidates=[self.temp / "does-not-exist"])
        self.assertFalse(report.any_migrated)
        self.assertEqual(report.for_kind("settings").action, "no_source")
        self.assertEqual(report.for_kind("messages").action, "no_source")
        self.assertIn("nothing to migrate", migration.MigrationReport(self.target).summary())


if __name__ == "__main__":
    unittest.main()
