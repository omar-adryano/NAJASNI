"""Identity and branding verification for نجسني (internal id NAJASNI)."""

from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from pathlib import Path

from PySide6.QtWidgets import QLabel, QPushButton

from tests.support import (
    ROOT,
    FakeStartupManager,
    fake_audio_factory,
    get_app,
    make_temp_dir,
    process_events,
    remove_temp_dir,
)
from spidy.app import NajsniController, SingleInstance, configure_qt_application
from spidy.ui import theme
from spidy.ui.audio_page import AudioSettingsPage
from spidy.ui.floating_widget import FloatingWidget
from spidy.ui.messages_page import MessageEditorDialog
from spidy.ui.settings_dialog import GeneralSettingsPage, TimingSettingsPage
from spidy.ui.tray_manager import TrayManager
from spidy.ui.widgets import ConfirmDialog
from spidy.utils import paths
from spidy.utils.startup import STARTUP_VALUE_NAME

SHIPPED_MESSAGES = ROOT / "data" / "messages.json"


class IdentityConstantsTests(unittest.TestCase):
    def test_visible_and_internal_identities(self) -> None:
        self.assertEqual(paths.APP_NAME, "نجسني")
        self.assertEqual(paths.APP_ID, "NAJASNI")
        self.assertEqual(paths.APP_SLUG, "NAJASNI")
        self.assertEqual(paths.EXECUTABLE_NAME, "NAJASNI")
        self.assertEqual(paths.COMPANY_NAME, "NAJASNI")
        self.assertEqual(paths.APP_VERSION, "1.2.0")
        self.assertEqual(paths.HOME_ENV_VAR, "NAJASNI_HOME")
        self.assertEqual(STARTUP_VALUE_NAME, "NAJASNI")

    def test_legacy_identity_constants_are_kept_for_migration(self) -> None:
        self.assertEqual(paths.LEGACY_APP_NAME, "MORV NUDGE")
        self.assertEqual(paths.LEGACY_APP_SLUG, "MORV-NUDGE")
        self.assertEqual(paths.LEGACY_HOME_ENV_VAR, "MORV_NUDGE_HOME")
        self.assertFalse(paths.is_frozen())

    def test_default_single_instance_endpoints_use_internal_identity(self) -> None:
        instance = SingleInstance()
        self.assertTrue(instance.server_name.startswith("NAJASNI_"))
        lock_path = Path(instance._lock.fileName())
        self.assertTrue(lock_path.name.startswith("NAJASNI_"))
        self.assertEqual(lock_path.suffix, ".lock")

    def test_required_brand_assets_exist_and_are_valid(self) -> None:
        icons = ROOT / "assets" / "icons"
        for name in (
            "app_icon.ico",
            "app_icon.png",
            "logo.svg",
            "nav_dashboard.svg",
            "nav_timing.svg",
            "nav_general.svg",
            "nav_messages.svg",
            "nav_audio.svg",
            "nav_test.svg",
        ):
            self.assertTrue((icons / name).is_file(), name)
        ico = (icons / "app_icon.ico").read_bytes()
        # ICONDIR header: reserved 0, type 1 (icon), 7 images.
        self.assertEqual(ico[:4], b"\x00\x00\x01\x00")
        self.assertEqual(int.from_bytes(ico[4:6], "little"), 7)
        logo = (icons / "logo.svg").read_text(encoding="utf-8")
        self.assertIn("<svg", logo)
        self.assertNotIn("MORV", logo.upper())


class WidgetBrandingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = get_app()

    def test_qt_application_identity(self) -> None:
        configure_qt_application(self.app)
        self.assertEqual(self.app.applicationName(), "نجسني")
        self.assertEqual(self.app.applicationDisplayName(), "نجسني")
        self.assertEqual(self.app.organizationName(), "NAJASNI")
        self.assertEqual(self.app.applicationVersion(), "1.2.0")
        self.assertFalse(self.app.windowIcon().isNull())

    def test_theme_logo_fallback_renders(self) -> None:
        pixmap = theme.fallback_pixmap(64)
        self.assertFalse(pixmap.isNull())
        self.assertEqual(pixmap.size().width(), 64)
        self.assertFalse(theme.load_icon("app_icon.ico").isNull())
        self.assertFalse(theme.load_pixmap("logo.svg", 44, 44).isNull())
        self.assertFalse(theme.load_icon("nav_audio.svg").isNull())

    def test_tray_and_floating_widget_use_visible_brand(self) -> None:
        tray = TrayManager()
        try:
            self.assertEqual(tray.tray_icon.toolTip(), "نجسني — Running")
            self.assertEqual(tray.open_action.text(), "Open نجسني")
            tray.set_running(False)
            self.assertEqual(tray.tray_icon.toolTip(), "نجسني — Paused")
        finally:
            tray.menu.deleteLater()
            tray.deleteLater()

        widget = FloatingWidget()
        try:
            self.assertEqual(widget.objectName(), "NAJASNINotificationWidget")
            self.assertEqual(widget.accessibleName(), "نجسني notification")
            self.assertEqual(widget._brand_label.text(), "نجسني")
        finally:
            widget.shutdown()
            widget.deleteLater()

    def test_dialog_titles_and_settings_copy_use_new_brand(self) -> None:
        dialog = MessageEditorDialog(mode="add", categories=[{"id": "x", "title": "X"}])
        try:
            self.assertEqual(dialog.windowTitle(), "نجسني")
        finally:
            dialog.deleteLater()
        confirm = ConfirmDialog(
            None, title="Title", body="Body", confirm_text="OK"
        )
        try:
            self.assertEqual(confirm.windowTitle(), "نجسني")
        finally:
            confirm.deleteLater()

        timing = TimingSettingsPage()
        general = GeneralSettingsPage()
        audio = AudioSettingsPage()
        try:
            texts = []
            for page in (timing, general, audio):
                for label in page.findChildren(QLabel):
                    texts.append(label.text())
                    if label.toolTip():
                        texts.append(label.toolTip())
                for button in page.findChildren(QPushButton):
                    texts.append(button.text())
            joined = "\n".join(texts)
            self.assertIn("نجسني", joined)
            self.assertIn("Audio", joined)
            for legacy in ("MORV", "NUDGE"):
                self.assertNotIn(legacy, joined)
        finally:
            timing.deleteLater()
            general.deleteLater()
            audio.deleteLater()


class ControllerBrandingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = get_app()

    def setUp(self) -> None:
        self.temp = make_temp_dir("najasni_brand_")
        self.settings_path = self.temp / "config" / "settings.json"
        self.messages_path = self.temp / "data" / "messages.json"
        self.messages_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(SHIPPED_MESSAGES, self.messages_path)
        self.startup = FakeStartupManager()
        self.ctrl = NajsniController(
            self.app,
            start_minimized=True,
            settings_path=self.settings_path,
            messages_path=self.messages_path,
            startup_manager=self.startup,
            audio_factory=fake_audio_factory(),
        )
        process_events(40)

    def tearDown(self) -> None:
        try:
            self.ctrl.shutdown()
            self.ctrl.tray.menu.deleteLater()
            self.ctrl.widget.deleteLater()
            self.ctrl.main_window.deleteLater()
            self.ctrl.deleteLater()
        except Exception:
            pass
        process_events(30)
        remove_temp_dir(self.temp)

    def test_main_window_and_controller_use_new_brand(self) -> None:
        win = self.ctrl.main_window
        self.assertEqual(win.windowTitle(), "نجسني")
        self.assertEqual(win._brand_label.text() if hasattr(win, "_brand_label") else "نجسني", "نجسني")
        brand = win.findChild(QLabel, "BrandName")
        self.assertIsNotNone(brand)
        self.assertEqual(brand.text(), "نجسني")
        eyebrow = win.findChildren(QLabel)
        self.assertTrue(any("نجسني" in label.text() for label in eyebrow))
        self.assertEqual(self.ctrl.tray.tray_icon.toolTip().split(" — ")[0], "نجسني")
        self.assertEqual(self.ctrl.widget.accessibleName(), "نجسني notification")
        # Launching with default settings must never write the startup registry.
        self.assertEqual(self.startup.calls, [])
        self.assertFalse(self.ctrl.settings.general()["start_with_windows"])

    def test_no_legacy_brand_in_user_facing_ui_strings(self) -> None:
        win = self.ctrl.main_window
        texts: list[str] = [win.windowTitle()]
        for label in win.findChildren(QLabel):
            texts.append(label.text())
            texts.append(label.toolTip())
        for button in win.findChildren(QPushButton):
            texts.append(button.text())
            texts.append(button.toolTip())
        for action in self.ctrl.tray.menu.actions():
            texts.append(action.text())
        texts.append(self.ctrl.tray.tray_icon.toolTip())
        texts.append(self.ctrl.widget.accessibleName())
        joined = "\n".join(texts)
        self.assertNotIn("MORV", joined)
        self.assertNotIn("NUDGE", joined)
        self.assertIn("نجسني", joined)

    def test_shipped_default_config_contains_audio_defaults(self) -> None:
        shipped = json.loads(
            (ROOT / "config" / "settings.json").read_text(encoding="utf-8")
        )
        self.assertEqual(
            shipped["audio"],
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
        self.assertFalse(shipped["general"]["start_with_windows"])


if __name__ == "__main__":
    unittest.main()
