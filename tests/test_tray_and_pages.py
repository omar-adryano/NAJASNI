"""System tray menu and settings page widget tests."""

from __future__ import annotations

import unittest
from unittest import mock

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QDialog

from tests.support import get_app, process_events, wait, wait_until
from spidy.core.settings_manager import DEFAULT_SETTINGS
from spidy.ui.settings_dialog import GeneralSettingsPage, TimingSettingsPage
from spidy.ui.tray_manager import TrayManager
from spidy.ui.widgets import ConfirmDialog, NumberStepper, ToggleSwitch


class TrayManagerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = get_app()

    def setUp(self) -> None:
        self.tray = TrayManager()
        self.events: list[str] = []
        self.tray.openRequested.connect(lambda: self.events.append("open"))
        self.tray.pauseRequested.connect(lambda: self.events.append("pause"))
        self.tray.resumeRequested.connect(lambda: self.events.append("resume"))
        self.tray.testRequested.connect(lambda: self.events.append("test"))
        self.tray.exitRequested.connect(lambda: self.events.append("exit"))

    def tearDown(self) -> None:
        self.tray.hide()
        self.tray.menu.deleteLater()
        self.tray.deleteLater()
        process_events(30)

    def test_context_menu_has_required_actions_in_order(self) -> None:
        labels = [action.text() for action in self.tray.menu.actions() if not action.isSeparator()]
        self.assertEqual(
            labels,
            [
                "Open نجسني",
                "Pause notifications",
                "Resume notifications",
                "Show test notification",
                "Exit",
            ],
        )
        self.assertEqual(self.tray.open_action.text(), "Open نجسني")
        self.assertTrue(self.tray.open_action.font().bold())
        self.assertIs(self.tray.tray_icon.contextMenu(), self.tray.menu)
        self.assertEqual(self.tray.tray_icon.toolTip(), "نجسني — Running")

    def test_actions_emit_expected_signals(self) -> None:
        self.tray.set_running(True)
        self.tray.open_action.trigger()
        self.tray.pause_action.trigger()
        self.tray.test_action.trigger()
        self.assertEqual(self.events, ["open", "pause", "test"])

        # The controller flips running state in response; Pause/Resume are never both usable.
        self.tray.set_running(False)
        self.assertFalse(self.tray.pause_action.isEnabled())
        self.assertTrue(self.tray.resume_action.isEnabled())
        self.tray.resume_action.trigger()
        self.tray.exit_action.trigger()
        self.assertEqual(self.events, ["open", "pause", "test", "resume", "exit"])

    def test_pause_resume_enabled_state_and_tooltip_follow_running(self) -> None:
        self.tray.set_running(True)
        self.assertTrue(self.tray.pause_action.isEnabled())
        self.assertFalse(self.tray.resume_action.isEnabled())
        self.assertEqual(self.tray.tray_icon.toolTip(), "نجسني — Running")

        self.tray.set_running(False)
        self.assertFalse(self.tray.pause_action.isEnabled())
        self.assertTrue(self.tray.resume_action.isEnabled())
        self.assertEqual(self.tray.tray_icon.toolTip(), "نجسني — Paused")
        # Pause and Resume remain present in the menu at all times.
        actions = self.tray.menu.actions()
        self.assertIn(self.tray.pause_action, actions)
        self.assertIn(self.tray.resume_action, actions)

    def test_double_click_opens_but_single_click_does_not(self) -> None:
        from PySide6.QtWidgets import QSystemTrayIcon

        self.tray._on_activated(QSystemTrayIcon.ActivationReason.Trigger)
        self.assertEqual(self.events, [])
        self.tray._on_activated(QSystemTrayIcon.ActivationReason.DoubleClick)
        self.assertEqual(self.events, ["open"])

    def test_show_and_hide_when_tray_available(self) -> None:
        if not self.tray.available:
            self.skipTest("No system tray on this test machine")
        self.tray.show()
        process_events(60)
        self.assertTrue(self.tray.is_visible)
        self.assertTrue(self.tray.tray_icon.isVisible())
        self.tray.hide()
        process_events(40)
        self.assertFalse(self.tray.is_visible)


class TimingPageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = get_app()

    def setUp(self) -> None:
        self.page = TimingSettingsPage()
        self.page.load_from_settings(DEFAULT_SETTINGS["timing"])
        self.emitted: list[tuple[int, int, bool, int]] = []
        self.page.applyRequested.connect(lambda *args: self.emitted.append(args))
        self.page.show()
        process_events(40)

    def tearDown(self) -> None:
        self.page.close()
        self.page.deleteLater()
        process_events(20)

    def test_loaded_defaults_are_clean_and_disabled_for_saving(self) -> None:
        self.assertEqual(self.page.draft_values(), (10, 15, False, 6))
        self.assertFalse(self.page.has_unsaved_changes)
        self.assertFalse(self.page.apply_button.isEnabled())
        self.assertFalse(self.page.discard_button.isEnabled())
        self.assertFalse(self.page.dirty_label.isVisible())
        self.assertFalse(self.page.max_stepper.isEnabled())
        self.assertEqual(self.page.preview_value.text(), "Every 10 minutes (fixed)")
        self.assertEqual(self.page.live_status_label.text(), "Next notification: --:--")
        self.page.set_live_status("Next notification in 09:59")
        self.assertEqual(self.page.live_status_label.text(), "Next notification in 09:59")

    def test_edits_mark_dirty_and_discard_restores_saved_values(self) -> None:
        self.page.random_toggle.click()
        self.assertTrue(self.page.has_unsaved_changes)
        self.assertTrue(self.page.max_stepper.isEnabled())
        self.assertTrue(self.page.dirty_label.isVisible())
        self.assertTrue(self.page.apply_button.isEnabled())
        self.assertTrue(self.page.discard_button.isEnabled())

        self.page.min_stepper.plus_button.click()
        self.page.max_stepper.plus_button.click()
        self.page.duration_stepper.plus_button.click()
        self.assertEqual(self.page.draft_values(), (11, 16, True, 7))
        self.assertEqual(self.page.preview_value.text(), "Random between 11 and 16 minutes")

        self.page.discard_button.click()
        self.assertEqual(self.page.draft_values(), (10, 15, False, 6))
        self.assertFalse(self.page.has_unsaved_changes)
        self.assertFalse(self.page.apply_button.isEnabled())
        self.assertFalse(self.page.max_stepper.isEnabled())
        self.assertEqual(self.emitted, [])

    def test_reverting_edit_manually_becomes_clean_again(self) -> None:
        self.page.duration_stepper.plus_button.click()
        self.assertTrue(self.page.has_unsaved_changes)
        self.page.duration_stepper.minus_button.click()
        self.assertFalse(self.page.has_unsaved_changes)
        self.assertFalse(self.page.apply_button.isEnabled())

    def test_apply_emits_draft_values_once_and_waits_for_controller(self) -> None:
        self.page.min_stepper.setValue(5)
        self.page.max_stepper.setValue(30)
        self.page.random_toggle.click()
        self.page.duration_stepper.setValue(9)
        self.assertTrue(self.page.has_unsaved_changes)
        self.page.apply_button.click()
        self.assertEqual(self.emitted, [(5, 30, True, 9)])
        # The page itself does not clear dirty state; the controller reloads it.
        self.assertTrue(self.page.has_unsaved_changes)
        self.page.load_from_settings(
            {
                "min_interval_minutes": 5,
                "max_interval_minutes": 30,
                "random_interval": True,
                "display_duration_seconds": 9,
            }
        )
        self.assertFalse(self.page.has_unsaved_changes)
        self.assertEqual(self.page.preview_value.text(), "Random between 5 and 30 minutes")

    def test_min_and_max_stay_ordered(self) -> None:
        self.page.max_stepper.setValue(20)
        self.page.min_stepper.setValue(25)
        self.assertEqual(self.page.max_stepper.value(), 25)
        self.assertEqual(self.page.draft_values()[:2], (25, 25))
        self.page.max_stepper.setValue(12)
        self.assertEqual(self.page.min_stepper.value(), 12)
        self.assertEqual(self.page.draft_values()[:2], (12, 12))

    def test_random_with_single_value_preview(self) -> None:
        self.page.random_toggle.click()
        self.page.max_stepper.setValue(10)
        self.assertEqual(self.page.preview_value.text(), "Every 10 minutes (fixed range)")

    def test_stepper_bounds_disable_buttons(self) -> None:
        stepper = NumberStepper(5, 8, 5, "min")
        try:
            self.assertFalse(stepper.minus_button.isEnabled())
            self.assertTrue(stepper.plus_button.isEnabled())
            for _ in range(10):
                stepper.plus_button.click()
            self.assertEqual(stepper.value(), 8)
            self.assertFalse(stepper.plus_button.isEnabled())
            self.assertTrue(stepper.minus_button.isEnabled())
            stepper.setEnabled(False)
            self.assertFalse(stepper.plus_button.isEnabled())
            self.assertFalse(stepper.minus_button.isEnabled())
        finally:
            stepper.deleteLater()

    def test_bad_external_load_is_clamped_by_widget(self) -> None:
        # The settings layer validates first; page widgets still clamp defensively.
        self.page.load_from_settings(
            {
                "min_interval_minutes": 999,
                "max_interval_minutes": -5,
                "random_interval": True,
                "display_duration_seconds": 1,
            }
        )
        self.assertEqual(self.page.draft_values(), (120, 5, True, 2))


class GeneralPageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = get_app()

    def setUp(self) -> None:
        self.page = GeneralSettingsPage()
        self.events: list[tuple[str, bool]] = []
        self.page.startWithWindowsChanged.connect(lambda v: self.events.append(("startup", v)))
        self.page.launchMinimizedChanged.connect(lambda v: self.events.append(("minimized", v)))
        self.page.notificationsEnabledChanged.connect(lambda v: self.events.append(("notifications", v)))
        self.page.animationsEnabledChanged.connect(lambda v: self.events.append(("animations", v)))
        self.page.resetRequested.connect(lambda: self.events.append(("reset", True)))
        self.page.sync_from_settings(DEFAULT_SETTINGS)
        self.page.show()
        process_events(40)

    def tearDown(self) -> None:
        self.page.close()
        self.page.deleteLater()
        process_events(20)

    def test_sync_sets_toggles_without_emitting(self) -> None:
        self.assertTrue(self.page.notifications_toggle.isChecked())
        self.assertTrue(self.page.animations_toggle.isChecked())
        self.assertFalse(self.page.startup_toggle.isChecked())
        self.assertFalse(self.page.minimized_toggle.isChecked())
        custom = {
            "notifications_enabled": False,
            "general": {
                "start_with_windows": True,
                "launch_minimized": True,
                "animations_enabled": False,
            },
        }
        self.page.sync_from_settings(custom)
        self.assertFalse(self.page.notifications_toggle.isChecked())
        self.assertTrue(self.page.startup_toggle.isChecked())
        self.assertTrue(self.page.minimized_toggle.isChecked())
        self.assertFalse(self.page.animations_toggle.isChecked())
        self.assertEqual(self.events, [])

    def test_each_toggle_emits_its_signal(self) -> None:
        self.page.startup_toggle.click()
        self.page.minimized_toggle.click()
        self.page.notifications_toggle.click()
        self.page.animations_toggle.click()
        self.assertEqual(
            self.events,
            [
                ("startup", True),
                ("minimized", True),
                ("notifications", False),
                ("animations", False),
            ],
        )

    def test_reset_button_emits_request(self) -> None:
        self.page.reset_button.click()
        self.assertEqual(self.events, [("reset", True)])

    def test_toggle_keyboard_space_toggles(self) -> None:
        toggle = ToggleSwitch()
        seen: list[bool] = []
        toggle.toggled.connect(seen.append)
        toggle.setChecked(False)
        toggle.setFocus()
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        QTest.keyClick(toggle, Qt.Key.Key_Space)
        self.assertTrue(toggle.isChecked())
        self.assertEqual(seen, [True])
        toggle.deleteLater()


class ConfirmDialogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = get_app()

    def test_ask_accepts_and_rejects_through_modal_dialog(self) -> None:
        results: list[bool] = []

        def accept_modal() -> None:
            dialog = QApplication.activeModalWidget()
            if isinstance(dialog, ConfirmDialog):
                dialog.accept()

        QTimer.singleShot(80, accept_modal)
        results.append(
            ConfirmDialog.ask(
                None,
                title="Reset all settings?",
                body="Test body",
                confirm_text="Reset settings",
                destructive=True,
            )
        )

        def reject_modal() -> None:
            dialog = QApplication.activeModalWidget()
            if isinstance(dialog, ConfirmDialog):
                dialog.reject()

        QTimer.singleShot(80, reject_modal)
        results.append(
            ConfirmDialog.ask(
                None,
                title="Reset all settings?",
                body="Test body",
                confirm_text="Reset settings",
                destructive=True,
            )
        )
        self.assertEqual(results, [True, False])

    def test_dialog_contents_and_shadow_margins(self) -> None:
        dialog = ConfirmDialog(
            None,
            title="Reset all settings?",
            body="Body text",
            confirm_text="Reset settings",
            cancel_text="Keep my settings",
            destructive=True,
        )
        try:
            from PySide6.QtWidgets import QLabel, QPushButton

            texts = [label.text() for label in dialog.findChildren(QLabel)]
            self.assertIn("Reset all settings?", texts)
            self.assertIn("Body text", texts)
            button_texts = [button.text() for button in dialog.findChildren(QPushButton)]
            self.assertEqual(button_texts, ["Keep my settings", "Reset settings"])
            self.assertTrue(dialog.isModal())
            dialog.show()
            process_events(60)
            self.assertGreater(dialog.width(), 440)  # panel + transparent shadow margin
            self.assertTrue(wait_until(lambda: dialog.isVisible(), 500))
        finally:
            dialog.close()
            dialog.deleteLater()
            process_events(20)


if __name__ == "__main__":
    unittest.main()
