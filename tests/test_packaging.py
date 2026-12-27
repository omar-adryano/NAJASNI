"""Packaging/resource sanity checks (no actual EXE build required)."""

from __future__ import annotations

import unittest
from pathlib import Path

from tests.support import ROOT
from spidy.utils import paths


class PackagingResourceTests(unittest.TestCase):
    def test_bundled_runtime_resources_exist(self) -> None:
        self.assertTrue(paths.icon_path().is_file())
        self.assertTrue((ROOT / "assets" / "icons" / "logo.svg").is_file())
        self.assertTrue((ROOT / "assets" / "icons" / "nav_audio.svg").is_file())
        self.assertTrue((ROOT / "data" / "messages.json").is_file())
        for name in ("chime.wav", "pop.wav", "ding.wav", "alert.wav"):
            self.assertTrue((paths.sounds_dir() / name).is_file(), name)

    def test_build_scripts_exist_and_reference_najasni_identity(self) -> None:
        build_ps1 = (ROOT / "scripts" / "build_exe.ps1").read_text(encoding="utf-8")
        self.assertIn("NAJASNI", build_ps1)
        self.assertIn("--name', $name", build_ps1.replace('"', "'"))
        self.assertIn("app_icon.ico", build_ps1)
        self.assertIn("QtMultimedia", build_ps1)
        self.assertIn("'--add-data'", build_ps1)
        self.assertIn("Join-Path $root 'assets'", build_ps1)
        self.assertIn("Join-Path $root 'data\\messages.json'", build_ps1)
        self.assertIn("[string]$DistPath", build_ps1)
        self.assertTrue((ROOT / "scripts" / "package_release.ps1").is_file())

        iss = (ROOT / "scripts" / "NAJASNI.iss").read_text(encoding="utf-8")
        self.assertIn('#define MyAppName "نجسني"', iss)
        self.assertIn('#define MyAppId "NAJASNI"', iss)
        self.assertIn("NAJASNI-Setup", iss)
        self.assertIn("A7E4B8D1-2D7A-4E9F-9A31-000000000001", iss)
        self.assertIn("DeleteStartupValue(HKCU, 'NAJASNI')", iss)
        self.assertIn("DeleteStartupValue(HKCU, 'MORV NUDGE')", iss)
        self.assertIn("Remove installed binaries only. Never delete %APPDATA%\\NAJASNI", iss)

    def test_frozen_bundle_layout_resolves_resources(self) -> None:
        # Simulate a PyInstaller onedir bundle layout.
        import os
        import sys
        from unittest import mock

        temp = ROOT / "tests" / "_artifacts" / "tmp_packaging_layout"
        try:
            bundle = temp / "_internal"
            (bundle / "assets" / "audio" / "sfx").mkdir(parents=True, exist_ok=True)
            (bundle / "assets" / "icons").mkdir(parents=True, exist_ok=True)
            (bundle / "data").mkdir(parents=True, exist_ok=True)
            (bundle / "data" / "messages.json").write_text("[]", encoding="utf-8")
            (bundle / "assets" / "icons" / "app_icon.ico").write_bytes(b"ico")
            (bundle / "assets" / "audio" / "sfx" / "chime.wav").write_bytes(b"wav")
            exe_dir = temp / "dist" / "NAJASNI"
            exe_dir.mkdir(parents=True, exist_ok=True)

            old = {}
            for name in ("frozen", "_MEIPASS", "executable"):
                old[name] = (hasattr(sys, name), getattr(sys, name, None))
            sys.frozen = True  # type: ignore[attr-defined]
            sys._MEIPASS = str(bundle)  # type: ignore[attr-defined]
            sys.executable = str(exe_dir / "NAJASNI.exe")
            try:
                with mock.patch.dict(os.environ, {"APPDATA": str(temp / "Roaming")}, clear=False):
                    os.environ.pop(paths.HOME_ENV_VAR, None)
                    self.assertEqual(paths.bundle_dir(), bundle.resolve())
                    self.assertEqual(paths.app_data_dir(), (temp / "Roaming" / "NAJASNI").resolve())
                    self.assertEqual(paths.icon_path(), (bundle / "assets" / "icons" / "app_icon.ico").resolve())
                    self.assertEqual(paths.sounds_dir(), (bundle / "assets" / "audio" / "sfx").resolve())
                    self.assertEqual(paths.messages_file(), (bundle / "data" / "messages.json").resolve())
            finally:
                for name, (existed, value) in old.items():
                    if existed:
                        setattr(sys, name, value)
                    elif hasattr(sys, name):
                        delattr(sys, name)
        finally:
            import shutil
            shutil.rmtree(temp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
