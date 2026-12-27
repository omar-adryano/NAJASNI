"""Windows startup command quoting and HKCU Run registration tests."""

from __future__ import annotations

import subprocess
import unittest
import uuid

from tests.support import ROOT, make_temp_dir, remove_temp_dir
from spidy.utils import paths
from spidy.utils.startup import (
    IS_WINDOWS,
    RUN_KEY,
    StartupError,
    StartupManager,
    build_launch_command,
)


class LaunchCommandTests(unittest.TestCase):
    def test_frozen_command_quotes_spaces(self) -> None:
        executable = r"C:\Program Files\MORV NUDGE\MORV NUDGE.exe"
        command = build_launch_command(executable=executable, frozen=True)
        self.assertEqual(command, '"C:\\Program Files\\MORV NUDGE\\MORV NUDGE.exe"')
        command_min = build_launch_command(
            executable=executable, frozen=True, extra_args=["--minimized"]
        )
        self.assertEqual(command_min, '"C:\\Program Files\\MORV NUDGE\\MORV NUDGE.exe" --minimized')

    def test_development_command_prefers_pythonw_and_quotes_both_paths(self) -> None:
        temp = make_temp_dir()
        try:
            python_dir = temp / "Python Env"
            python_dir.mkdir()
            (python_dir / "python.exe").write_bytes(b"")
            (python_dir / "pythonw.exe").write_bytes(b"")
            script = temp / "My App Folder" / "main.py"
            script.parent.mkdir(parents=True)
            script.write_text("print('hi')", encoding="utf-8")

            command = build_launch_command(
                executable=python_dir / "python.exe",
                main_script=script,
                frozen=False,
                extra_args=["--minimized"],
            )
            expected = subprocess.list2cmdline(
                [
                    str((python_dir / "pythonw.exe").resolve()),
                    str(script.resolve()),
                    "--minimized",
                ]
            )
            self.assertEqual(command, expected)
            self.assertIn('"', command)
            self.assertIn("pythonw.exe", command.lower())
            self.assertIn("--minimized", command)
            # Split back with the Windows command-line rules: exactly 3 arguments.
            import shlex

            parts = shlex.split(command, posix=False)
            self.assertEqual(len(parts), 3)
            self.assertEqual(parts[0].strip('"'), str((python_dir / "pythonw.exe").resolve()))
            self.assertEqual(parts[1].strip('"'), str(script.resolve()))
        finally:
            remove_temp_dir(temp)

    def test_development_command_without_pythonw_falls_back_to_python(self) -> None:
        temp = make_temp_dir()
        try:
            python_dir = temp / "Only Python"
            python_dir.mkdir()
            (python_dir / "python.exe").write_bytes(b"")
            script = temp / "main.py"
            script.write_text("", encoding="utf-8")
            command = build_launch_command(
                executable=python_dir / "python.exe", main_script=script, frozen=False
            )
            self.assertIn("python.exe", command.lower())
            self.assertNotIn("pythonw.exe", command.lower())
            self.assertEqual(
                command,
                subprocess.list2cmdline([str((python_dir / "python.exe").resolve()), str(script.resolve())]),
            )
        finally:
            remove_temp_dir(temp)

    def test_default_command_targets_project_entrypoint_and_windowless_python(self) -> None:
        command = build_launch_command()
        self.assertIn("main.py", command)
        self.assertIn(str(ROOT).lower(), command.lower())
        executable = paths.main_script().with_name("main.py")
        self.assertTrue(executable.exists())
        pythonw = ROOT / ".venv" / "Scripts" / "pythonw.exe"
        if pythonw.exists():
            self.assertIn("pythonw.exe", command.lower())
            # Quoting is added exactly when the interpreter path needs it.
            expected = subprocess.list2cmdline([str(pythonw.resolve()), str(paths.main_script().resolve())])
            self.assertEqual(command, expected)
            if " " in str(pythonw.resolve()):
                self.assertTrue(command.startswith('"'))


@unittest.skipUnless(IS_WINDOWS, "HKCU Run registry tests require Windows")
class RegistryStartupTests(unittest.TestCase):
    """Exercises the real per-user registry with a unique disposable value name."""

    def setUp(self) -> None:
        self.value_name = f"MORV NUDGE Test {uuid.uuid4().hex}"
        self.command = '"C:\\Program Files\\MORV NUDGE\\MORV NUDGE.exe" --minimized'
        self.manager = StartupManager(
            value_name=self.value_name,
            command_builder=lambda: self.command,
        )

    def tearDown(self) -> None:
        # Guarantee the test value is removed even if assertions failed.
        self.manager.disable()
        self.assertIsNone(self.manager.get_command())

    def test_enable_is_idempotent_and_disable_removes_value(self) -> None:
        self.assertIsNone(self.manager.get_command())
        self.assertFalse(self.manager.is_enabled())
        self.assertFalse(self.manager.is_current())

        self.manager.enable()
        self.assertEqual(self.manager.get_command(), self.command)
        self.assertTrue(self.manager.is_enabled())
        self.assertTrue(self.manager.is_current())

        # Calling enable again updates the same single value, never duplicates it.
        self.command = '"C:\\Program Files\\MORV NUDGE\\MORV NUDGE.exe"'
        self.manager.enable()
        self.assertEqual(self.manager.get_command(), self.command)
        self.assertTrue(self.manager.is_current())

        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_QUERY_VALUE) as key:
            names = []
            index = 0
            while True:
                try:
                    name, _value, _kind = winreg.EnumValue(key, index)
                except OSError:
                    break
                names.append(name)
                index += 1
        self.assertEqual(names.count(self.value_name), 1)

        self.manager.disable()
        self.assertIsNone(self.manager.get_command())
        self.assertFalse(self.manager.is_enabled())
        # Disabling twice is harmless.
        self.manager.disable()
        self.assertIsNone(self.manager.get_command())

    def test_sync_toggles_and_is_current_detects_stale_command(self) -> None:
        self.manager.sync(True)
        self.assertEqual(self.manager.get_command(), self.command)
        self.command = '"C:\\Old\\MORV NUDGE.exe"'
        self.assertTrue(self.manager.is_enabled())
        self.assertFalse(self.manager.is_current())
        self.manager.enable()  # refreshes to the new command
        self.assertTrue(self.manager.is_current())
        self.manager.sync(False)
        self.assertIsNone(self.manager.get_command())

    def test_command_builder_errors_are_reported(self) -> None:
        def broken() -> str:
            raise StartupError("Simulated failure")

        manager = StartupManager(value_name=self.value_name, command_builder=broken)
        with self.assertRaises(StartupError):
            manager.enable()
        self.assertIsNone(self.manager.get_command())


if __name__ == "__main__":
    unittest.main()
