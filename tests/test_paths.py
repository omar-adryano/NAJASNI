"""Development / PyInstaller path resolution tests."""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path
from unittest import mock

from tests.support import ROOT, make_temp_dir, remove_temp_dir
from spidy.utils import paths


class PathTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = make_temp_dir()
        self._saved_attr = {}

    def tearDown(self) -> None:
        for name, existed, value in reversed(self._saved_attr_list):
            if existed:
                setattr(sys, name, value)
            else:
                try:
                    delattr(sys, name)
                except AttributeError:
                    pass
        remove_temp_dir(self.temp)

    @property
    def _saved_attr_list(self):
        return self.__dict__.setdefault("_saved_list", [])

    def _set_sys(self, name: str, value) -> None:
        existed = hasattr(sys, name)
        old = getattr(sys, name, None)
        self._saved_attr_list.append((name, existed, old))
        setattr(sys, name, value)

    def test_development_paths_without_override(self) -> None:
        roaming = self.temp / "Roaming"
        with mock.patch.dict(
            os.environ,
            {"APPDATA": str(roaming), "LOCALAPPDATA": str(self.temp / "Local")},
            clear=False,
        ):
            os.environ.pop(paths.HOME_ENV_VAR, None)
            self.assertFalse(paths.is_frozen())
            # Read-only resources come from the project folder...
            self.assertEqual(paths.bundle_dir(), ROOT)
            self.assertEqual(paths.icon_path(), ROOT / "assets" / "icons" / "app_icon.ico")
            self.assertEqual(paths.main_script(), ROOT / "main.py")
            self.assertEqual(paths.sounds_dir(), ROOT / "assets" / "audio" / "sfx")
            # ...while writable user data lives outside it, in %APPDATA%\NAJASNI.
            self.assertEqual(paths.app_data_dir(), (roaming / "NAJASNI").resolve())
            self.assertEqual(
                paths.settings_file(), (roaming / "NAJASNI" / "config" / "settings.json").resolve()
            )
            self.assertEqual(paths.data_dir(), (roaming / "NAJASNI" / "data").resolve())
            self.assertEqual(paths.effects_dir(), (roaming / "NAJASNI" / "audio" / "effects").resolve())
            # No local messages yet: the bundled default library is the fallback.
            self.assertEqual(paths.messages_file(), ROOT / "data" / "messages.json")
            self.assertTrue(paths.icon_path().exists())
            self.assertTrue(paths.main_script().exists())
            self.assertTrue((ROOT / "assets" / "audio" / "sfx" / "chime.wav").exists())

    def test_home_environment_override_relocates_writable_files(self) -> None:
        home = self.temp / "مجلد الإعدادات"
        with mock.patch.dict(os.environ, {paths.HOME_ENV_VAR: str(home)}):
            self.assertEqual(paths.app_data_dir(), home.resolve())
            self.assertEqual(paths.settings_file(), home.resolve() / "config" / "settings.json")
            self.assertEqual(paths.data_dir(), home.resolve() / "data")
            # Nothing exists in the override yet, so the bundled library is the fallback.
            self.assertEqual(paths.messages_file(), ROOT / "data" / "messages.json")
            self.assertEqual(paths.assets_dir(), ROOT / "assets")

    def test_local_messages_take_priority_over_bundled(self) -> None:
        (self.temp / "data").mkdir(parents=True)
        local = self.temp / "data" / "messages.json"
        local.write_text("[]", encoding="utf-8")
        with mock.patch.dict(os.environ, {paths.HOME_ENV_VAR: str(self.temp)}):
            self.assertEqual(paths.messages_file(), local.resolve())

    def test_frozen_paths_use_meipass_bundle_and_appdata_for_user_data(self) -> None:
        app_dir = self.temp / "Installed App"
        bundle = self.temp / "bundle" / "_internal"
        roaming = self.temp / "Roaming"
        (bundle / "data").mkdir(parents=True)
        (bundle / "data" / "messages.json").write_text("[]", encoding="utf-8")
        (bundle / "assets" / "icons").mkdir(parents=True)
        (bundle / "assets" / "icons" / "app_icon.ico").write_bytes(b"ico")
        (bundle / "assets" / "audio" / "sfx").mkdir(parents=True)
        (bundle / "assets" / "audio" / "sfx" / "chime.wav").write_bytes(b"wav")
        app_dir.mkdir()

        self._set_sys("frozen", True)
        self._set_sys("_MEIPASS", str(bundle))
        self._set_sys("executable", str(app_dir / "NAJASNI.exe"))
        with mock.patch.dict(os.environ, {"APPDATA": str(roaming)}, clear=False):
            os.environ.pop(paths.HOME_ENV_VAR, None)
            self.assertTrue(paths.is_frozen())
            self.assertEqual(paths.bundle_dir(), bundle.resolve())
            # User data never lives inside the installation folder.
            self.assertEqual(paths.app_data_dir(), (roaming / "NAJASNI").resolve())
            self.assertEqual(
                paths.settings_file(), (roaming / "NAJASNI" / "config" / "settings.json").resolve()
            )
            self.assertEqual(paths.messages_file(), bundle.resolve() / "data" / "messages.json")
            self.assertEqual(paths.icon_path(), bundle.resolve() / "assets" / "icons" / "app_icon.ico")
            self.assertEqual(paths.sounds_dir(), bundle.resolve() / "assets" / "audio" / "sfx")
            self.assertEqual(paths.main_script(), bundle.resolve() / "main.py")

            # Once the app creates a local library in %APPDATA%, that copy wins.
            local = paths.data_dir() / "messages.json"
            local.parent.mkdir(parents=True)
            local.write_text("[]", encoding="utf-8")
            self.assertEqual(paths.messages_file(), local.resolve())

    def test_frozen_without_meipass_uses_executable_directory(self) -> None:
        app_dir = self.temp / "onefile"
        roaming = self.temp / "Roaming"
        app_dir.mkdir()
        self._set_sys("frozen", True)
        self._set_sys("executable", str(app_dir / "NAJASNI.exe"))
        existed = hasattr(sys, "_MEIPASS")
        self._saved_attr_list.append(("_MEIPASS", existed, getattr(sys, "_MEIPASS", None)))
        if existed:
            delattr(sys, "_MEIPASS")
        with mock.patch.dict(os.environ, {"APPDATA": str(roaming)}, clear=False):
            os.environ.pop(paths.HOME_ENV_VAR, None)
            self.assertEqual(paths.bundle_dir(), app_dir.resolve())
            self.assertEqual(paths.app_data_dir(), (roaming / "NAJASNI").resolve())

    def test_portable_marker_keeps_data_and_instance_identity_next_to_exe(self) -> None:
        portable_dir = self.temp / "مسار محمول فيه مسافات" / "NAJASNI"
        portable_dir.mkdir(parents=True)
        (portable_dir / "portable.flag").write_text("", encoding="utf-8")
        self._set_sys("frozen", True)
        self._set_sys("executable", str(portable_dir / "NAJASNI.exe"))
        existed = hasattr(sys, "_MEIPASS")
        self._saved_attr_list.append(("_MEIPASS", existed, getattr(sys, "_MEIPASS", None)))
        if existed:
            delattr(sys, "_MEIPASS")
        with mock.patch.dict(os.environ, {"APPDATA": str(self.temp / "Roaming")}, clear=False):
            os.environ.pop(paths.HOME_ENV_VAR, None)
            self.assertTrue(paths.is_portable())
            self.assertEqual(paths.app_data_dir(), portable_dir.resolve() / "UserData")
            self.assertEqual(paths.instance_id(), "NAJASNI_PORTABLE")

    def test_ensure_parent_creates_nested_directories(self) -> None:
        target = self.temp / "a" / "b" / "c" / "file.json"
        paths.ensure_parent(target)
        self.assertTrue(target.parent.is_dir())


if __name__ == "__main__":
    unittest.main()
