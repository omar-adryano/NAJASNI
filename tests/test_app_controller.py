"""Application controller integration tests (real Qt widgets, isolated settings)."""

from __future__ import annotations

import contextlib
import copy
import io
import json
import time
import unittest
import uuid
from pathlib import Path
from unittest import mock

from PySide6.QtCore import QLockFile

from tests.support import (
    ROOT,
    FakeStartupManager,
    fake_audio_factory,
    get_app,
    make_temp_dir,
    process_events,
    remove_temp_dir,
    wait,
    wait_until,
)
from spidy.app import NajsniController as MorvNudgeController, SingleInstance, parse_args
from spidy.core.settings_manager import DEFAULT_SETTINGS, SettingsManager


class ControllerTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = get_app()

    def setUp(self) -> None:
        self.temp = make_temp_dir("morv_ctrl_")
        self.settings_path = self.temp / "config" / "settings.json"
        self.startup = FakeStartupManager()
        self._controllers: list[MorvNudgeController] = []
        self.ctrl = self.make_controller()

    def tearDown(self) -> None:
        for controller in reversed(self._controllers):
            self.dispose(controller)
        self._controllers.clear()
        remove_temp_dir(self.temp)

    # ------------------------------------------------------------ helpers
    def make_controller(self, *, startup=None, start_minimized=True, settings_path=None):
        controller = MorvNudgeController(
            self.app,
            start_minimized=start_minimized,
            settings_path=settings_path or self.settings_path,
            messages_path=ROOT / "data" / "messages.json",
            startup_manager=self.startup if startup is None else startup,
            audio_factory=fake_audio_factory(),
        )
        self._controllers.append(controller)
        return controller

    def dispose(self, controller: MorvNudgeController) -> None:
        try:
            controller.shutdown()
        except Exception:
            pass
        try:
            controller.tray.menu.deleteLater()
            controller.widget.deleteLater()
            controller.main_window.deleteLater()
            controller.deleteLater()
        except Exception:
            pass
        process_events(40)

    def write_settings(self, **changes) -> None:
        data = copy.deepcopy(DEFAULT_SETTINGS)
        for key, value in changes.items():
            if isinstance(value, dict) and isinstance(data.get(key), dict):
                data[key].update(value)
            else:
                data[key] = value
        self.settings_path.parent.mkdir(parents=True, exist_ok=True)
        self.settings_path.write_text(json.dumps(data), encoding="utf-8")

    def read_file(self) -> dict:
        return json.loads(self.settings_path.read_text(encoding="utf-8"))

    def pause_instant_animations(self, controller=None) -> None:
        """Turn animations off so test notifications appear/disappear instantly."""
        target = controller or self.ctrl
        self.assertTrue(target.set_animations_enabled(False))

    # ------------------------------------------------------------- tests
    def test_initialization_runs_scheduler_with_defaults_and_starts_hidden_in_tray(self) -> None:
        ctrl = self.ctrl
        win = ctrl.main_window
        self.assertEqual(ctrl.settings.as_dict(), DEFAULT_SETTINGS)
        self.assertTrue(self.settings_path.exists())
        if ctrl.tray.available:
            self.assertFalse(win.isVisible())
        self.assertEqual(ctrl.scheduler.min_interval_seconds, 600)
        self.assertEqual(ctrl.scheduler.max_interval_seconds, 900)
        self.assertFalse(ctrl.scheduler.random_enabled)
        self.assertTrue(ctrl.scheduler.is_enabled)
        self.assertTrue(ctrl.scheduler.timer_is_active)
        remaining = ctrl.scheduler.seconds_remaining()
        self.assertIsNotNone(remaining)
        self.assertGreater(remaining, 590)
        self.assertLessEqual(remaining, 600)
        self.assertEqual(ctrl.session_count, 0)
        self.assertFalse(win._countdown_timer.isActive())

        self.assertTrue(ctrl.tray.pause_action.isEnabled())
        self.assertFalse(ctrl.tray.resume_action.isEnabled())
        self.assertEqual(ctrl.tray.tray_icon.toolTip(), "نجسني — Running")
        self.assertEqual(win._status_pill.text(), "●  RUNNING")
        self.assertEqual(win._start_pause_button.text(), "Pause notifications")
        self.assertEqual(win._stat_interval.value_label.text(), "10 min")
        self.assertEqual(win._stat_interval.hint_label.text(), "Fixed interval")
        self.assertEqual(win._stat_count.value_label.text(), "0")
        self.assertEqual(win._stat_status.value_label.text(), "Running")
        self.assertRegex(win._hero_countdown.text(), r"^\d\d:\d\d$")
        self.assertTrue(win._sidebar_status_detail.text().startswith("Next nudge in "))

    def test_loaded_settings_restore_paused_state_and_custom_values(self) -> None:
        self.write_settings(
            notifications_enabled=False,
            timing={
                "min_interval_minutes": 5,
                "max_interval_minutes": 20,
                "random_interval": True,
                "display_duration_seconds": 8,
            },
            general={"animations_enabled": False, "launch_minimized": True},
        )
        ctrl = self.make_controller()
        win = ctrl.main_window
        self.assertFalse(ctrl.scheduler.is_enabled)
        self.assertFalse(ctrl.scheduler.timer_is_active)
        self.assertIsNone(ctrl.scheduler.seconds_remaining())
        self.assertEqual(ctrl.scheduler.min_interval_seconds, 300)
        self.assertEqual(ctrl.scheduler.max_interval_seconds, 1200)
        self.assertTrue(ctrl.scheduler.random_enabled)
        self.assertEqual(win._status_pill.text(), "●  PAUSED")
        self.assertEqual(win._start_pause_button.text(), "Start notifications")
        self.assertEqual(win._hero_countdown.text(), "--:--")
        self.assertEqual(win._sidebar_status_detail.text(), "Paused in tray")
        self.assertEqual(win._stat_interval.value_label.text(), "5–20 min")
        self.assertEqual(win._stat_interval.hint_label.text(), "Random interval")
        self.assertFalse(ctrl.tray.pause_action.isEnabled())
        self.assertTrue(ctrl.tray.resume_action.isEnabled())
        self.assertEqual(ctrl.tray.tray_icon.toolTip(), "نجسني — Paused")
        self.assertEqual(win.timing_page.draft_values(), (5, 20, True, 8))
        self.assertEqual(win.timing_page.preview_value.text(), "Random between 5 and 20 minutes")
        self.assertFalse(win.general_page.animations_toggle.isChecked())
        self.assertTrue(win.general_page.minimized_toggle.isChecked())
        self.assertFalse(win.general_page.notifications_toggle.isChecked())

    def test_dashboard_button_general_toggle_and_tray_stay_in_sync(self) -> None:
        ctrl = self.ctrl
        win = ctrl.main_window
        ctrl.show_main_window()
        process_events(60)
        self.assertTrue(win.isVisible())
        self.assertTrue(win._countdown_timer.isActive())

        # Dashboard: pause
        win._start_pause_button.click()
        process_events(30)
        self.assertFalse(ctrl.settings.notifications_enabled)
        self.assertFalse(self.read_file()["notifications_enabled"])
        self.assertFalse(ctrl.scheduler.is_enabled)
        self.assertFalse(ctrl.scheduler.timer_is_active)
        self.assertFalse(win.general_page.notifications_toggle.isChecked())
        self.assertFalse(ctrl.tray.pause_action.isEnabled())
        self.assertTrue(ctrl.tray.resume_action.isEnabled())
        self.assertEqual(win._status_pill.text(), "●  PAUSED")
        self.assertEqual(win._start_pause_button.text(), "Start notifications")
        self.assertEqual(win._hero_countdown.text(), "--:--")
        self.assertEqual(win._sidebar_status_detail.text(), "Paused in tray")
        self.assertEqual(win._stat_status.value_label.text(), "Paused")

        # Dashboard: resume
        win._start_pause_button.click()
        process_events(30)
        self.assertTrue(ctrl.settings.notifications_enabled)
        self.assertTrue(self.read_file()["notifications_enabled"])
        self.assertTrue(ctrl.scheduler.is_enabled)
        self.assertTrue(ctrl.scheduler.timer_is_active)
        self.assertTrue(win.general_page.notifications_toggle.isChecked())
        self.assertTrue(ctrl.tray.pause_action.isEnabled())
        self.assertFalse(ctrl.tray.resume_action.isEnabled())
        self.assertEqual(win._status_pill.text(), "●  RUNNING")
        self.assertRegex(win._hero_countdown.text(), r"^\d\d:\d\d$")

        # Keep an unsaved timing draft while toggling pause/resume elsewhere.
        win.navigate(1)
        win.timing_page.min_stepper.setValue(7)
        self.assertTrue(win.timing_page.has_unsaved_changes)
        win.navigate(0)

        # General toggle pauses and resumes.
        win.general_page.notifications_toggle.click()
        process_events(30)
        self.assertFalse(ctrl.scheduler.is_enabled)
        self.assertTrue(win.timing_page.has_unsaved_changes)
        self.assertEqual(win.timing_page.draft_values()[0], 7)
        self.assertTrue(win.timing_page.live_status_label.text().endswith("paused"))

        # Tray actions drive the same state.
        ctrl.tray.resume_action.trigger()
        process_events(30)
        self.assertTrue(ctrl.scheduler.is_enabled)
        self.assertTrue(win.general_page.notifications_toggle.isChecked())
        self.assertTrue(ctrl.tray.pause_action.isEnabled())

        ctrl.tray.pause_action.trigger()
        process_events(30)
        self.assertFalse(ctrl.scheduler.is_enabled)
        self.assertFalse(ctrl.settings.notifications_enabled)
        self.assertFalse(win.general_page.notifications_toggle.isChecked())
        self.assertFalse(ctrl.tray.pause_action.isEnabled())
        self.assertTrue(ctrl.tray.resume_action.isEnabled())
        self.assertTrue(win.timing_page.has_unsaved_changes)

        # Closing the window keeps the process and countdown alive.
        win.close()
        process_events(40)
        self.assertFalse(win.isVisible())
        ctrl.tray.pause_action.trigger()  # disabled while paused: ignored
        self.assertFalse(ctrl.scheduler.is_enabled)
        ctrl.tray.resume_action.trigger()
        process_events(30)
        self.assertTrue(ctrl.scheduler.is_enabled)
        self.assertFalse(win.isVisible())
        self.assertTrue(ctrl.scheduler.timer_is_active)

    def test_test_notification_works_when_paused_and_never_repeats_consecutively(self) -> None:
        ctrl = self.ctrl
        win = ctrl.main_window
        ctrl.show_main_window()
        win.navigate(0)
        process_events(50)
        self.pause_instant_animations()
        ctrl.set_notifications_enabled(False)
        self.assertFalse(ctrl.scheduler.timer_is_active)

        self.assertTrue(ctrl.show_test_notification())
        process_events(30)
        self.assertTrue(ctrl.widget.isVisible())
        self.assertEqual(ctrl.widget.state, ctrl.widget.STATE_VISIBLE)
        self.assertIsNone(ctrl.widget.token)
        self.assertEqual(ctrl.session_count, 1)
        self.assertEqual(win._stat_count.value_label.text(), "1")
        first_text = ctrl.widget.message_text
        self.assertTrue(first_text.strip())

        # Still paused: showing a test message must not arm the scheduler.
        self.assertFalse(ctrl.scheduler.is_enabled)
        self.assertFalse(ctrl.scheduler.timer_is_active)

        self.assertTrue(ctrl.show_test_notification())
        process_events(30)
        second_text = ctrl.widget.message_text
        self.assertNotEqual(second_text, first_text)
        self.assertEqual(ctrl.session_count, 2)
        self.assertEqual(win._stat_count.value_label.text(), "2")
        self.assertEqual(len([w for w in self.app.topLevelWidgets() if w is ctrl.widget and w.isVisible()]), 1)

        ctrl.widget.dismiss(animated=False)
        process_events(30)
        self.assertFalse(ctrl.widget.isVisible())
        self.assertEqual(ctrl.widget.state, ctrl.widget.STATE_IDLE)
        self.assertEqual(ctrl.session_count, 2)
        self.assertFalse(ctrl.scheduler.timer_is_active)

    def test_animation_preference_controls_test_notification_entry(self) -> None:
        ctrl = self.ctrl
        self.assertTrue(ctrl.settings.general()["animations_enabled"])
        ctrl.show_test_notification()
        self.assertEqual(ctrl.widget.state, ctrl.widget.STATE_ENTERING)
        ctrl.widget.shutdown()
        ctrl.set_animations_enabled(False)
        self.assertTrue(wait_until(lambda: ctrl.widget.state == ctrl.widget.STATE_IDLE, 500))
        ctrl.show_test_notification()
        self.assertEqual(ctrl.widget.state, ctrl.widget.STATE_VISIBLE)
        self.assertEqual(ctrl.widget.pos(), ctrl.widget.target_position)
        ctrl.widget.shutdown()

    def test_apply_timing_ui_flow_validation_and_paused_state(self) -> None:
        ctrl = self.ctrl
        win = ctrl.main_window
        page = win.timing_page
        ctrl.show_main_window()
        win.navigate(1)
        process_events(50)

        page.random_toggle.click()
        page.min_stepper.setValue(5)
        page.max_stepper.setValue(25)
        page.duration_stepper.setValue(9)
        self.assertTrue(page.has_unsaved_changes)
        page.apply_button.click()
        process_events(50)

        self.assertFalse(page.has_unsaved_changes)
        self.assertFalse(page.apply_button.isEnabled())
        self.assertEqual(ctrl.settings.timing()["min_interval_minutes"], 5)
        self.assertEqual(ctrl.settings.timing()["max_interval_minutes"], 25)
        self.assertTrue(ctrl.settings.timing()["random_interval"])
        self.assertEqual(ctrl.settings.timing()["display_duration_seconds"], 9)
        self.assertEqual(self.read_file()["timing"], ctrl.settings.timing())
        self.assertEqual(ctrl.scheduler.min_interval_seconds, 300)
        self.assertEqual(ctrl.scheduler.max_interval_seconds, 1500)
        self.assertTrue(ctrl.scheduler.random_enabled)
        self.assertTrue(ctrl.scheduler.timer_is_active)
        remaining = ctrl.scheduler.seconds_remaining()
        self.assertGreater(remaining, 295)
        self.assertLessEqual(remaining, 1500)
        self.assertEqual(win._stat_interval.value_label.text(), "5–25 min")
        self.assertEqual(win._stat_interval.hint_label.text(), "Random interval")
        self.assertTrue(page.live_status_label.text().startswith("Next notification in "))
        self.assertTrue(win._toast.isVisible())
        self.assertEqual(win._toast.text(), "Timing settings saved.")
        self.assertIn("#F4D47C", win._toast.styleSheet())

        # Controller rejects an inverted range and leaves everything untouched.
        before = ctrl.settings.as_dict()
        self.assertFalse(ctrl.apply_timing(30, 20, False, 6))
        self.assertEqual(ctrl.settings.as_dict(), before)
        self.assertEqual(ctrl.scheduler.min_interval_seconds, 300)
        self.assertEqual(ctrl.scheduler.max_interval_seconds, 1500)
        self.assertEqual(win._toast.text(), "Maximum interval must be at least the minimum interval.")
        self.assertIn("#F6B3B3", win._toast.styleSheet())

        for bad in ((4, 20, False, 6), (10, 121, False, 6), (10, 20, True, 1), (10, 20, True, 31)):
            self.assertFalse(ctrl.apply_timing(*bad))
            self.assertEqual(ctrl.settings.as_dict(), before)

        # Saving timing while paused persists values but does not start the timer.
        ctrl.set_notifications_enabled(False)
        self.assertTrue(ctrl.apply_timing(6, 30, False, 7))
        self.assertEqual(ctrl.scheduler.min_interval_seconds, 360)
        # The configured range is retained; fixed mode simply always uses the minimum.
        self.assertEqual(ctrl.scheduler.max_interval_seconds, 1800)
        self.assertEqual(ctrl.scheduler.choose_delay_seconds(), 360)
        self.assertTrue(ctrl.scheduler.is_paused)
        self.assertFalse(ctrl.scheduler.timer_is_active)
        self.assertEqual(page.draft_values(), (6, 30, False, 7))
        self.assertFalse(page.has_unsaved_changes)
        self.assertEqual(win._stat_interval.value_label.text(), "6 min")
        self.assertEqual(win._stat_interval.hint_label.text(), "Fixed interval")

    def test_general_flags_start_with_windows_and_failure_rollback(self) -> None:
        ctrl = self.ctrl
        win = ctrl.main_window
        ctrl.show_main_window()
        win.navigate(2)
        process_events(50)

        self.assertTrue(ctrl.set_launch_minimized(True))
        self.assertTrue(ctrl.settings.general()["launch_minimized"])
        self.assertTrue(win.general_page.minimized_toggle.isChecked())
        self.assertTrue(self.read_file()["general"]["launch_minimized"])
        self.assertTrue(ctrl.set_launch_minimized(False))
        self.assertFalse(win.general_page.minimized_toggle.isChecked())

        # Enable through the UI toggle -> real controller logic -> fake registry.
        win.general_page.startup_toggle.click()
        process_events(30)
        self.assertTrue(self.startup.enabled)
        self.assertTrue(ctrl.settings.general()["start_with_windows"])
        self.assertTrue(win.general_page.startup_toggle.isChecked())
        self.assertTrue(self.read_file()["general"]["start_with_windows"])
        self.assertEqual(self.startup.calls[-1], True)

        # Disable again.
        win.general_page.startup_toggle.click()
        process_events(30)
        self.assertFalse(self.startup.enabled)
        self.assertFalse(ctrl.settings.general()["start_with_windows"])
        self.assertFalse(win.general_page.startup_toggle.isChecked())

        # Failure while enabling rolls the toggle back and keeps the setting false.
        self.startup.fail_when = {True}
        win.general_page.startup_toggle.click()
        process_events(30)
        self.assertFalse(ctrl.settings.general()["start_with_windows"])
        self.assertFalse(self.startup.enabled)
        self.assertFalse(win.general_page.startup_toggle.isChecked())
        self.assertEqual(win._toast.text(), "Simulated startup registry failure.")
        self.assertIn("#F6B3B3", win._toast.styleSheet())

        # Failure while disabling keeps the setting and the toggle true.
        self.startup.fail_when = set()
        win.general_page.startup_toggle.click()
        process_events(30)
        self.assertTrue(self.startup.enabled)
        self.startup.fail_when = {False}
        win.general_page.startup_toggle.click()
        process_events(30)
        self.assertTrue(ctrl.settings.general()["start_with_windows"])
        self.assertTrue(self.startup.enabled)
        self.assertTrue(win.general_page.startup_toggle.isChecked())
        self.assertTrue(self.read_file()["general"]["start_with_windows"])

    def test_reset_requires_confirmation_and_restores_everything(self) -> None:
        ctrl = self.ctrl
        win = ctrl.main_window
        ctrl.show_main_window()
        ctrl.apply_timing(6, 30, True, 9)
        self.assertTrue(ctrl.set_start_with_windows(True))
        ctrl.set_launch_minimized(True)
        ctrl.set_animations_enabled(False)
        ctrl.set_notifications_enabled(False)
        win.navigate(2)
        process_events(50)

        # Cancel keeps every custom value.
        with mock.patch("spidy.ui.main_window.ConfirmDialog.ask", return_value=False) as ask:
            win.general_page.reset_button.click()
            process_events(30)
            ask.assert_called_once()
        self.assertEqual(ctrl.settings.timing()["min_interval_minutes"], 6)
        self.assertTrue(ctrl.settings.general()["start_with_windows"])
        self.assertTrue(self.startup.enabled)
        self.assertFalse(ctrl.scheduler.is_enabled)

        # Confirm resets settings, scheduler, tray and the Windows startup entry.
        with mock.patch("spidy.ui.main_window.ConfirmDialog.ask", return_value=True) as ask:
            win.general_page.reset_button.click()
            process_events(50)
            ask.assert_called_once()
            self.assertEqual(ask.call_args.kwargs["title"], "Reset all settings?")
            self.assertTrue(ask.call_args.kwargs["destructive"])
        self.assertEqual(ctrl.settings.as_dict(), DEFAULT_SETTINGS)
        self.assertEqual(self.read_file(), DEFAULT_SETTINGS)
        self.assertFalse(self.startup.enabled)
        self.assertEqual(self.startup.calls[-1], False)
        self.assertEqual(ctrl.scheduler.min_interval_seconds, 600)
        self.assertEqual(ctrl.scheduler.max_interval_seconds, 900)
        self.assertFalse(ctrl.scheduler.random_enabled)
        self.assertTrue(ctrl.scheduler.is_enabled)
        self.assertTrue(ctrl.scheduler.timer_is_active)
        self.assertTrue(win.general_page.notifications_toggle.isChecked())
        self.assertTrue(win.general_page.animations_toggle.isChecked())
        self.assertFalse(win.general_page.startup_toggle.isChecked())
        self.assertFalse(win.general_page.minimized_toggle.isChecked())
        self.assertEqual(win.timing_page.draft_values(), (10, 15, False, 6))
        self.assertFalse(win.timing_page.has_unsaved_changes)
        self.assertTrue(ctrl.tray.pause_action.isEnabled())
        self.assertFalse(ctrl.tray.resume_action.isEnabled())
        self.assertEqual(win._toast.text(), "All settings were restored to defaults.")

        # A failed registry cleanup aborts the reset and keeps prior settings.
        ctrl.apply_timing(7, 22, True, 8)
        ctrl.set_start_with_windows(True)
        self.startup.fail_when = {False}
        self.assertFalse(ctrl.reset_settings())
        self.assertEqual(ctrl.settings.timing()["min_interval_minutes"], 7)
        self.assertTrue(ctrl.settings.general()["start_with_windows"])
        self.assertTrue(self.startup.enabled)
        self.assertEqual(win._toast.text(), "Simulated startup registry failure.")
        self.startup.fail_when = set()

    def test_accelerated_scheduler_delivers_while_hidden_and_handles_replace_pause_resume(self) -> None:
        ctrl = self.ctrl
        win = ctrl.main_window
        self.assertFalse(win.isVisible())
        requests: list[tuple[int, str, str]] = []
        ctrl.scheduler.notificationRequested.connect(
            lambda token, message: requests.append((token, message["id"], message["text"]))
        )
        ctrl.scheduler._allowed_min = 0.08
        ctrl.scheduler._allowed_max = 0.08
        ctrl.scheduler.configure(0.08, 0.08, False)
        self.assertTrue(ctrl.scheduler.timer_is_active)

        # 1) First scheduled notification appears while the control panel is hidden.
        self.assertTrue(wait_until(lambda: len(requests) == 1 and ctrl.widget.token == requests[0][0], 2500))
        self.assertTrue(ctrl.widget.isVisible())
        self.assertFalse(win.isVisible())
        self.assertEqual(ctrl.scheduler.pending_token, requests[0][0])
        self.assertTrue(ctrl.scheduler.is_delivering)
        self.assertFalse(ctrl.scheduler.timer_is_active)
        self.assertIsNone(ctrl.scheduler.seconds_remaining())
        self.assertEqual(ctrl.session_count, 1)
        self.assertFalse(win._countdown_timer.isActive())

        # 2) Finish the notification; scheduler waits a fresh interval, then sends a different message.
        ctrl.widget.dismiss(animated=False)
        self.assertTrue(wait_until(lambda: len(requests) == 2 and ctrl.widget.token == requests[1][0], 2500))
        self.assertNotEqual(requests[1][1], requests[0][1])
        self.assertNotEqual(requests[1][2], requests[0][2])
        self.assertEqual(ctrl.session_count, 2)

        # 3) Pause while a notification is on screen: widget closes, no further requests.
        self.assertTrue(ctrl.set_notifications_enabled(False))
        self.assertTrue(ctrl.scheduler.is_paused)
        self.assertIsNone(ctrl.scheduler.pending_token)
        self.assertFalse(ctrl.scheduler.timer_is_active)
        self.assertTrue(wait_until(lambda: ctrl.widget.state == ctrl.widget.STATE_IDLE, 1500))
        self.assertEqual(ctrl.session_count, 2)
        wait(220)
        self.assertEqual(len(requests), 2)

        # 4) Resume starts a fresh countdown; next notification gets a new token.
        self.assertTrue(ctrl.set_notifications_enabled(True))
        self.assertTrue(wait_until(lambda: len(requests) == 3 and ctrl.widget.token == requests[2][0], 2500))
        self.assertEqual(ctrl.session_count, 3)
        self.assertNotEqual(requests[2][0], requests[1][0])

        # 5) A test notification replaces the pending scheduled one. The replaced token is
        #    reported first, so the scheduler is released and arms the next interval.
        self.assertTrue(ctrl.show_test_notification())
        process_events(30)
        self.assertIsNone(ctrl.widget.token)
        self.assertTrue(ctrl.widget.isVisible())
        self.assertIsNone(ctrl.scheduler.pending_token)
        self.assertTrue(ctrl.scheduler.timer_is_active)
        self.assertEqual(ctrl.session_count, 4)
        test_text = ctrl.widget.message_text
        ctrl.widget.dismiss(animated=False)
        self.assertTrue(wait_until(lambda: len(requests) == 4 and ctrl.widget.token == requests[3][0], 2500))
        self.assertEqual(ctrl.session_count, 5)
        self.assertNotEqual(ctrl.widget.message_text, test_text)
        self.assertFalse(win.isVisible())

        # 6) Let the auto-dismiss run to completion (real timers) and confirm the next cycle starts.
        self.assertTrue(wait_until(lambda: len(requests) == 5, 10000))
        self.assertEqual(ctrl.session_count, 6)
        self.assertFalse(win.isVisible())
        ctrl.set_notifications_enabled(False)
        self.assertTrue(wait_until(lambda: ctrl.widget.state == ctrl.widget.STATE_IDLE, 1500))

    def test_close_hides_to_tray_reopens_and_window_state_persists_across_restart(self) -> None:
        ctrl = self.ctrl
        win = ctrl.main_window
        ctrl.show_main_window()
        process_events(80)
        self.assertTrue(win.isVisible())
        win.resize(980, 660)
        win.move(70, 45)
        win.navigate(2)
        process_events(80)
        win.close()  # user clicks the window's X button
        process_events(80)
        self.assertFalse(win.isVisible())
        self.assertTrue(ctrl.scheduler.is_enabled)
        self.assertTrue(ctrl.scheduler.timer_is_active)

        saved = ctrl.settings.window()
        self.assertEqual(saved["width"], 980)
        self.assertEqual(saved["height"], 660)
        self.assertEqual(saved["active_page"], 2)
        self.assertIsNotNone(saved["x"])
        self.assertIsNotNone(saved["y"])
        persisted = self.read_file()["window"]
        self.assertEqual(persisted, saved)

        # Tray "Open نجسني" brings the same hidden window back on the same page.
        ctrl.tray.open_action.trigger()
        process_events(100)
        self.assertTrue(win.isVisible())
        self.assertEqual(win.current_page, 2)
        self.assertEqual(win._nav_buttons[2].isChecked(), True)
        win.close()
        process_events(50)

        # New process/controller reading the same settings restores the window.
        ctrl2 = self.make_controller(startup=FakeStartupManager())
        if ctrl2.tray.available:
            self.assertFalse(ctrl2.main_window.isVisible())
        ctrl2.tray.open_action.trigger()
        self.assertTrue(wait_until(lambda: ctrl2.main_window.isVisible(), 1000))
        process_events(100)
        win2 = ctrl2.main_window
        self.assertEqual(win2.current_page, 2)
        self.assertEqual(win2.width(), 980)
        self.assertEqual(win2.height(), 660)
        frame = win2.frameGeometry()
        self.assertLessEqual(abs(frame.x() - saved["x"]), 24, (frame.getRect(), saved))
        self.assertLessEqual(abs(frame.y() - saved["y"]), 24, (frame.getRect(), saved))

    def test_lost_offscreen_window_state_is_clamped_back_onto_the_screen(self) -> None:
        self.write_settings(
            window={
                "x": 50000,
                "y": 50000,
                "width": 2400,
                "height": 1300,
                "active_page": 1,
            }
        )
        ctrl = self.make_controller()
        ctrl.show_main_window()
        process_events(100)
        win = ctrl.main_window
        screen = self.app.primaryScreen().availableGeometry()
        frame = win.frameGeometry()
        self.assertEqual(win.current_page, 1)
        self.assertGreaterEqual(frame.left(), screen.left())
        self.assertGreaterEqual(frame.top(), screen.top())
        self.assertLessEqual(frame.right(), screen.right())
        self.assertLessEqual(frame.bottom(), screen.bottom())
        self.assertLessEqual(win.width(), screen.width() - 24)
        self.assertLessEqual(win.height(), screen.height() - 46)

    def test_exit_action_terminates_timers_widget_tray_and_window(self) -> None:
        ctrl = self.ctrl
        win = ctrl.main_window
        ctrl.show_main_window()
        process_events(60)
        ctrl.show_test_notification()
        self.assertTrue(ctrl.widget.isVisible())
        self.assertTrue(win.isVisible())
        self.assertTrue(ctrl.scheduler.timer_is_active)

        ctrl.tray.exit_action.trigger()
        process_events(80)
        self.assertFalse(win.isVisible())
        self.assertFalse(ctrl.widget.isVisible())
        self.assertEqual(ctrl.widget.state, ctrl.widget.STATE_IDLE)
        self.assertFalse(ctrl.scheduler.is_enabled)
        self.assertFalse(ctrl.scheduler.timer_is_active)
        self.assertFalse(win._countdown_timer.isActive())
        self.assertFalse(ctrl.tray.is_visible)
        self.assertTrue(ctrl._quitting)
        # Second exit request is harmless.
        ctrl.request_exit()

    def test_launch_minimized_setting_and_animation_toggle_persist(self) -> None:
        ctrl = self.ctrl
        ctrl.set_launch_minimized(True)
        ctrl.set_animations_enabled(False)
        ctrl.apply_timing(8, 22, True, 7)
        ctrl.set_notifications_enabled(False)
        self.dispose(ctrl)
        self._controllers.remove(ctrl)

        new_startup = FakeStartupManager()
        ctrl2 = self.make_controller(startup=new_startup)
        if ctrl2.tray.available:
            self.assertFalse(ctrl2.main_window.isVisible())
        self.assertEqual(ctrl2.settings.timing()["min_interval_minutes"], 8)
        self.assertTrue(ctrl2.settings.timing()["random_interval"])
        self.assertEqual(ctrl2.settings.timing()["display_duration_seconds"], 7)
        self.assertTrue(ctrl2.settings.general()["launch_minimized"])
        self.assertFalse(ctrl2.settings.general()["animations_enabled"])
        self.assertFalse(ctrl2.scheduler.is_enabled)
        self.assertFalse(ctrl2.scheduler.timer_is_active)
        self.assertEqual(ctrl2.scheduler.min_interval_seconds, 480)
        self.assertEqual(ctrl2.scheduler.max_interval_seconds, 1320)
        self.assertTrue(ctrl2.scheduler.random_enabled)
        self.assertTrue(ctrl2.tray.resume_action.isEnabled())
        self.assertFalse(ctrl2.main_window.general_page.animations_toggle.isChecked())
        self.assertTrue(ctrl2.main_window.general_page.minimized_toggle.isChecked())

    def test_startup_entry_is_refreshed_when_enabled_in_settings_at_launch(self) -> None:
        self.write_settings(general={"start_with_windows": True})
        startup = FakeStartupManager()
        ctrl = self.make_controller(startup=startup)
        self.assertTrue(startup.enabled)
        self.assertTrue(ctrl.settings.general()["start_with_windows"])
        self.assertTrue(ctrl.main_window.general_page.startup_toggle.isChecked())

        # A registry failure at launch must not prevent the app from starting.
        self.dispose(ctrl)
        self._controllers.remove(ctrl)
        failing = FakeStartupManager()
        failing.fail_when = {True}
        ctrl2 = self.make_controller(startup=failing)
        self.assertFalse(failing.enabled)
        self.assertTrue(ctrl2.scheduler.is_enabled)


class SingleInstanceAndCliTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = get_app()

    def test_single_instance_lock_and_show_forwarding(self) -> None:
        temp = make_temp_dir("morv_single_")
        name = f"NAJASNI_TEST_{uuid.uuid4().hex}"
        first = SingleInstance(lock_path=temp / "instance.lock", server_name=name)
        second = SingleInstance(lock_path=temp / "instance.lock", server_name=name)
        try:
            self.assertTrue(first.try_acquire())
            self.assertTrue(first.server_is_listening)
            self.assertFalse(second.try_acquire())
            seen: list[int] = []
            first.showRequested.connect(lambda: seen.append(1))
            self.assertTrue(second.notify_existing())
            self.assertTrue(wait_until(lambda: seen == [1], 1500))
            self.assertIsInstance(first._lock, QLockFile)
            first.release()
            self.assertFalse(first.server_is_listening)
            # Once released, a new instance can take over.
            self.assertTrue(second.try_acquire())
            second.release()
        finally:
            first.release()
            second.release()
            remove_temp_dir(temp)

    def test_parse_args(self) -> None:
        self.assertFalse(parse_args([]).minimized)
        self.assertTrue(parse_args(["--minimized"]).minimized)
        with contextlib.redirect_stdout(io.StringIO()) as buffer:
            with self.assertRaises(SystemExit) as raised:
                parse_args(["--version"])
        self.assertEqual(raised.exception.code, 0)
        self.assertIn("نجسني", buffer.getvalue())

    def test_qt_application_configuration_keeps_running_when_all_windows_hide(self) -> None:
        self.assertFalse(self.app.quitOnLastWindowClosed())
        self.assertEqual(self.app.applicationName(), "نجسني")
        self.assertEqual(self.app.applicationVersion(), "1.2.0")
        self.assertEqual(self.app.organizationName(), "NAJASNI")


if __name__ == "__main__":
    unittest.main()
