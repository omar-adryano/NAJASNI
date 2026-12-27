"""End-to-end Messages management tests through the real controller."""

from __future__ import annotations

import json
import random
import shutil
import unittest
from unittest import mock

from tests.support import (
    ROOT,
    FakeStartupManager,
    ModalDriver,
    fake_audio_factory,
    get_app,
    make_temp_dir,
    process_events,
    remove_temp_dir,
    wait,
    wait_until,
)
from spidy.app import NajsniController as MorvNudgeController
from spidy.core.default_messages import (
    ADULT_CATEGORY_ID,
    DEFAULT_CATEGORY_ORDER,
    default_library_payload,
)
from spidy.core.message_manager import MessageManager
from spidy.core.scheduler import NotificationScheduler
from spidy.ui.messages_page import MessageEditorDialog, MessagesPage

SHIPPED_PATH = ROOT / "data" / "messages.json"


class MessagesControllerTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = get_app()

    def setUp(self) -> None:
        self.temp = make_temp_dir("morv_msg_ctrl_")
        self.settings_path = self.temp / "config" / "settings.json"
        self.messages_path = self.temp / "data" / "messages.json"
        self.messages_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(SHIPPED_PATH, self.messages_path)
        self.startup = FakeStartupManager()
        self._controllers: list[MorvNudgeController] = []
        self.ctrl = self.make_controller()

    def tearDown(self) -> None:
        for controller in reversed(self._controllers):
            self.dispose(controller)
        self._controllers.clear()
        remove_temp_dir(self.temp)

    # ------------------------------------------------------------ helpers
    def make_controller(self, *, start_minimized: bool = True, settings_path=None):
        controller = MorvNudgeController(
            self.app,
            start_minimized=start_minimized,
            settings_path=settings_path or self.settings_path,
            messages_path=self.messages_path,
            startup_manager=self.startup,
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

    def restart_controller(self, *, settings_path=None):
        self.dispose(self.ctrl)
        self._controllers.remove(self.ctrl)
        self.ctrl = self.make_controller(settings_path=settings_path)
        return self.ctrl

    def open_messages_page(self, controller=None):
        ctrl = controller or self.ctrl
        ctrl.show_main_window()
        win = ctrl.main_window
        win.navigate(3)
        process_events(90)
        return win, win.messages_page

    def read_messages(self) -> dict:
        return json.loads(self.messages_path.read_text(encoding="utf-8"))

    def stored_message(self, message_id: str) -> dict:
        for message in self.read_messages()["messages"]:
            if message["id"] == message_id:
                return message
        raise AssertionError(f"{message_id} not found in {self.messages_path}")

    # -------------------------------------------------------------- tests
    def test_messages_page_is_wired_as_page_three_and_persists_across_restart(self) -> None:
        ctrl = self.ctrl
        win = ctrl.main_window
        self.assertEqual(
            [button.text() for button in win._nav_buttons],
            ["Dashboard", "Timing", "General", "Messages", "Audio"],
        )
        self.assertEqual(win._nav_buttons[3].accessibleName(), "Open Messages page")
        self.assertEqual(win._stack.count(), 5)
        # Phase 1 page indices are untouched.
        win.navigate(1)
        self.assertIs(win._stack.currentWidget().widget(), win.timing_page)
        win.navigate(2)
        self.assertIs(win._stack.currentWidget().widget(), win.general_page)

        win, page = self.open_messages_page()
        self.assertEqual(win.current_page, 3)
        self.assertEqual(win._stack.currentIndex(), 3)
        self.assertTrue(win._nav_buttons[3].isChecked())
        self.assertIsInstance(page, MessagesPage)
        self.assertIs(page.manager, ctrl.messages)
        self.assertIs(win.messages, ctrl.messages)
        self.assertEqual(len(page.visible_message_ids), 166)
        self.assertEqual(page.total_tile.value_label.text(), "166")
        self.assertEqual(page.ready_tile.value_label.text(), "150")
        self.assertEqual(page.filter_buttons["tea_food"].property("variant"), "chip")

        # Closing hides to tray and remembers the page; reopening returns to it.
        win.close()
        process_events(60)
        self.assertFalse(win.isVisible())
        ctrl.show_main_window()
        process_events(90)
        self.assertTrue(win.isVisible())
        self.assertEqual(win.current_page, 3)

        # A fresh controller restores the Messages page from settings.json.
        ctrl2 = self.restart_controller()
        win2 = ctrl2.main_window
        self.assertEqual(win2.current_page, 3)
        self.assertEqual(win2._stack.currentIndex(), 3)
        self.assertTrue(win2._nav_buttons[3].isChecked())
        self.assertEqual(len(win2.messages_page.visible_message_ids), 166)
        self.assertEqual(json.loads(self.settings_path.read_text(encoding="utf-8"))["window"]["active_page"], 3)

    def test_row_toggle_persists_updates_counts_and_survives_restart(self) -> None:
        ctrl = self.ctrl
        win, page = self.open_messages_page()
        self.assertEqual(page.ready_tile.value_label.text(), "150")

        page.rows["tea_001"].toggle.click()
        process_events(50)
        self.assertFalse(ctrl.messages.get_message("tea_001")["enabled"])
        self.assertIs(self.stored_message("tea_001")["enabled"], False)
        self.assertFalse(page.rows["tea_001"].toggle.isChecked())
        self.assertEqual(page.enabled_tile.value_label.text(), "165")
        self.assertEqual(page.ready_tile.value_label.text(), "149")
        self.assertEqual(page.category_count_labels["tea_food"].text(), "16 of 17 on")
        self.assertEqual(win._toast.text(), "Message turned off.")
        self.assertIn("#F4D47C", win._toast.styleSheet())

        stored = MessageManager(self.messages_path)
        self.assertFalse(stored.get_message("tea_001")["enabled"])
        self.assertNotIn("tea_001", {m["id"] for m in stored.selectable_messages})
        self.assertEqual(stored.selectable_count, 149)

        # Switching it back on works from the UI too.
        page.rows["tea_001"].toggle.click()
        process_events(50)
        self.assertTrue(ctrl.messages.get_message("tea_001")["enabled"])
        self.assertIs(self.stored_message("tea_001")["enabled"], True)
        self.assertEqual(page.ready_tile.value_label.text(), "150")
        self.assertEqual(win._toast.text(), "Message turned on.")

        # Persisted per-message state is visible after a full app restart.
        page.rows["tea_002"].toggle.click()
        process_events(50)
        ctrl2 = self.restart_controller()
        win2, page2 = self.open_messages_page(ctrl2)
        self.assertEqual(len(page2.visible_message_ids), 166)
        self.assertFalse(page2.rows["tea_002"].toggle.isChecked())
        self.assertTrue(page2.rows["tea_001"].toggle.isChecked())
        self.assertEqual(page2.enabled_tile.value_label.text(), "165")
        self.assertEqual(page2.category_count_labels["tea_food"].text(), "16 of 17 on")

    def test_adult_category_toggle_is_independent_persisted_and_never_leaks(self) -> None:
        ctrl = self.ctrl
        win, page = self.open_messages_page()
        ctrl.set_animations_enabled(False)
        self.assertTrue(ctrl.set_notifications_enabled(False))  # isolate test notifications
        self.assertFalse(ctrl.messages.category_enabled(ADULT_CATEGORY_ID))
        self.assertIs(self.read_messages()["categories"][ADULT_CATEGORY_ID]["enabled"], False)
        self.assertEqual(page.ready_tile.value_label.text(), "150")

        # Enable Adult Humor from the UI.
        page.category_toggles[ADULT_CATEGORY_ID].click()
        process_events(50)
        self.assertTrue(ctrl.messages.category_enabled(ADULT_CATEGORY_ID))
        self.assertIs(self.stored_category(ADULT_CATEGORY_ID), True)
        self.assertIs(page.category_toggles[ADULT_CATEGORY_ID].isChecked(), True)
        self.assertEqual(win._toast.text(), "Category turned on.")
        self.assertEqual(page.categories_tile.value_label.text(), "10 / 10")
        self.assertEqual(page.ready_tile.value_label.text(), "166")
        for category_id in DEFAULT_CATEGORY_ORDER:
            if category_id != ADULT_CATEGORY_ID:
                self.assertTrue(ctrl.messages.category_enabled(category_id), category_id)
        restarted = MessageManager(self.messages_path)
        self.assertTrue(restarted.category_enabled(ADULT_CATEGORY_ID))
        self.assertEqual(restarted.selectable_count, 166)

        # Leave only the adult category on: notifications must come from it.
        for category_id in DEFAULT_CATEGORY_ORDER:
            if category_id != ADULT_CATEGORY_ID:
                self.assertTrue(ctrl.set_category_enabled(category_id, False))
        process_events(40)
        self.assertEqual(page.ready_tile.value_label.text(), "16")
        adult_texts = {
            m["text"]
            for m in ctrl.messages.messages
            if m["category"] == ADULT_CATEGORY_ID
        }
        self.assertTrue(ctrl.show_test_notification())
        process_events(30)
        self.assertIn(ctrl.widget.message_text, adult_texts)
        self.assertTrue(ctrl._last_displayed_id.startswith("adult_"))
        ctrl.widget.dismiss(animated=False)
        process_events(30)

        # Switching Adult Humor off leaves nothing enabled: the test action
        # reports the problem and the scheduler stays alive.
        page.category_toggles[ADULT_CATEGORY_ID].click()
        process_events(50)
        self.assertFalse(ctrl.messages.category_enabled(ADULT_CATEGORY_ID))
        self.assertIs(self.stored_category(ADULT_CATEGORY_ID), False)
        self.assertEqual(win._toast.text(), "Category turned off.")
        self.assertEqual(page.ready_tile.value_label.text(), "0")
        self.assertFalse(ctrl.show_test_notification())
        self.assertEqual(win._toast.text(), "No enabled messages are available.")
        self.assertIn("#F6B3B3", win._toast.styleSheet())
        # Only the test notifications were paused above, not the app settings.
        self.assertTrue(ctrl.scheduler.is_paused)
        self.assertFalse(ctrl.settings.notifications_enabled)

        # Adult is still persisted as off after a reload.
        self.assertFalse(MessageManager(self.messages_path).category_enabled(ADULT_CATEGORY_ID))

    def stored_category(self, category_id: str) -> bool:
        return self.read_messages()["categories"][category_id]["enabled"]

    def test_add_edit_delete_through_ui_persists_across_restart(self) -> None:
        ctrl = self.ctrl
        win, page = self.open_messages_page()

        # 1) Add a custom message through the real modal editor.
        observed: dict[str, object] = {}

        def add_action(modal: MessageEditorDialog) -> None:
            observed["type"] = type(modal)
            modal.text_edit.setPlainText("  يا ملك، رسالة   مخصصة جديدة  ")
            modal.category_combo.setCurrentIndex(modal.category_combo.findData("royal"))
            process_events(20)
            observed["direction"] = modal.text_edit.layoutDirection()
            modal.save_button.click()

        driver = ModalDriver(add_action)
        page.add_button.click()
        process_events(60)
        self.assertTrue(driver.done)
        self.assertIsNone(driver.error)
        self.assertIs(observed["type"], MessageEditorDialog)
        self.assertEqual(win._toast.text(), "Message added to your library.")
        self.assertEqual(page.total_tile.value_label.text(), "167")
        self.assertEqual(page.ready_tile.value_label.text(), "151")
        self.assertIn("custom_001", page.visible_message_ids)
        self.assertEqual(page.rows["custom_001"].text, "يا ملك، رسالة مخصصة جديدة")
        self.assertEqual(page.rows["custom_001"].category_label.text(), "Royal Commands")
        stored = self.stored_message("custom_001")
        self.assertEqual(stored["text"], "يا ملك، رسالة مخصصة جديدة")
        self.assertEqual(stored["category"], "royal")
        self.assertIs(stored["enabled"], True)
        self.assertIsNone(stored["sound_id"])

        # 2) The custom message survives a full restart and is shown by the app.
        ctrl2 = self.restart_controller()
        win2, page2 = self.open_messages_page(ctrl2)
        self.assertEqual(page2.total_tile.value_label.text(), "167")
        self.assertIn("custom_001", page2.visible_message_ids)
        self.assertEqual(page2.rows["custom_001"].text, "يا ملك، رسالة مخصصة جديدة")

        # 3) Edit it back through the UI.
        def edit_action(modal: MessageEditorDialog) -> None:
            modal.text_edit.setPlainText("يا ملك، الرسالة دي اتعدلت")
            modal.category_combo.setCurrentIndex(modal.category_combo.findData("absurd"))
            modal.save_button.click()

        driver = ModalDriver(edit_action)
        page2.rows["custom_001"].edit_button.click()
        process_events(60)
        self.assertTrue(driver.done)
        self.assertIsNone(getattr(driver, "error", None))
        self.assertEqual(win2._toast.text(), "Message updated.")
        self.assertEqual(page2.rows["custom_001"].text, "يا ملك، الرسالة دي اتعدلت")
        self.assertEqual(page2.rows["custom_001"].category_label.text(), "Absurd & Unexpected")
        stored = self.stored_message("custom_001")
        self.assertEqual(stored["text"], "يا ملك، الرسالة دي اتعدلت")
        self.assertEqual(stored["category"], "absurd")
        self.assertEqual(MessageManager(self.messages_path).get_message("custom_001")["text"], "يا ملك، الرسالة دي اتعدلت")

        # 4) Delete requires confirmation: cancelling keeps it.
        with mock.patch(
            "spidy.ui.messages_page.ConfirmDialog.ask", return_value=False
        ) as ask:
            page2.rows["custom_001"].delete_button.click()
            process_events(30)
            ask.assert_called_once()
        self.assertIn("custom_001", page2.visible_message_ids)
        self.assertEqual(page2.total_tile.value_label.text(), "167")

        with mock.patch(
            "spidy.ui.messages_page.ConfirmDialog.ask", return_value=True
        ) as ask:
            page2.rows["custom_001"].delete_button.click()
            process_events(50)
            ask.assert_called_once()
        self.assertEqual(win2._toast.text(), "Message deleted.")
        self.assertNotIn("custom_001", page2.visible_message_ids)
        self.assertEqual(page2.total_tile.value_label.text(), "166")
        self.assertEqual(page2.ready_tile.value_label.text(), "150")
        self.assertEqual(
            [m["id"] for m in self.read_messages()["messages"]].count("custom_001"), 0
        )

        # 5) And deletion survives a restart too.
        ctrl3 = self.restart_controller()
        _win3, page3 = self.open_messages_page(ctrl3)
        self.assertEqual(page3.total_tile.value_label.text(), "166")
        self.assertNotIn("custom_001", page3.visible_message_ids)

    def test_restore_defaults_needs_confirmation_and_is_separate_from_reset_settings(self) -> None:
        ctrl = self.ctrl
        win, page = self.open_messages_page()

        # Customise the library heavily.
        self.assertTrue(ctrl.add_message("رسالة خاصة بي", "tea_food", True))
        self.assertTrue(ctrl.update_message("tea_001", "نص متعدل", "royal", False))
        self.assertTrue(ctrl.delete_message("royal_001"))
        self.assertTrue(ctrl.set_category_enabled("relax_break", False))
        self.assertTrue(ctrl.set_category_enabled(ADULT_CATEGORY_ID, True))
        process_events(40)
        # 166 shipped + 1 custom - 1 deleted = 166; 165 individually enabled.
        self.assertEqual(ctrl.messages.total_count, 166)
        self.assertEqual(ctrl.messages.enabled_count, 165)
        self.assertEqual(page.total_tile.value_label.text(), "166")
        self.assertEqual(page.enabled_tile.value_label.text(), "165")
        self.assertFalse(page.rows["tea_001"].toggle.isChecked())
        self.assertIs(self.stored_message("tea_001")["enabled"], False)

        # Phase 1 "Reset all settings" must NOT touch the message library.
        self.assertTrue(ctrl.reset_settings())
        process_events(40)
        self.assertEqual(ctrl.messages.total_count, 166)
        self.assertIsNotNone(ctrl.messages.get_message("custom_001"))
        self.assertIsNone(ctrl.messages.get_message("royal_001"))
        self.assertFalse(ctrl.messages.get_message("tea_001")["enabled"])
        self.assertTrue(ctrl.messages.category_enabled(ADULT_CATEGORY_ID))
        self.assertEqual(page.total_tile.value_label.text(), "166")
        self.assertEqual(self.stored_message("custom_001")["text"], "رسالة خاصة بي")

        # Cancel keeps the customised library untouched.
        with mock.patch(
            "spidy.ui.messages_page.ConfirmDialog.ask", return_value=False
        ) as ask:
            page.restore_button.click()
            process_events(30)
            ask.assert_called_once()
            self.assertEqual(ask.call_args.kwargs["title"], "Restore default library?")
            self.assertTrue(ask.call_args.kwargs["destructive"])
        self.assertEqual(ctrl.messages.total_count, 166)
        self.assertIsNotNone(ctrl.messages.get_message("custom_001"))
        self.assertIsNone(ctrl.messages.get_message("royal_001"))

        # Confirm restores the shipped defaults, adult off, and persists.
        with mock.patch(
            "spidy.ui.messages_page.ConfirmDialog.ask", return_value=True
        ) as ask:
            page.restore_button.click()
            process_events(60)
            ask.assert_called_once()
        self.assertEqual(win._toast.text(), "Default library restored — 166 messages.")
        self.assertEqual(ctrl.messages.total_count, 166)
        self.assertIsNone(ctrl.messages.get_message("custom_001"))
        self.assertEqual(ctrl.messages.get_message("tea_001")["text"], "قم اعمل شاي يا ملك.")
        self.assertTrue(ctrl.messages.get_message("tea_001")["enabled"])
        self.assertIsNotNone(ctrl.messages.get_message("royal_001"))
        self.assertTrue(ctrl.messages.category_enabled("relax_break"))
        self.assertFalse(ctrl.messages.category_enabled(ADULT_CATEGORY_ID))
        self.assertEqual(self.read_messages(), default_library_payload())
        self.assertEqual(page.total_tile.value_label.text(), "166")
        self.assertEqual(page.ready_tile.value_label.text(), "150")
        self.assertEqual(page.categories_tile.value_label.text(), "9 / 10")
        self.assertTrue(page.rows["tea_001"].toggle.isChecked())

        ctrl2 = self.restart_controller()
        _win2, page2 = self.open_messages_page(ctrl2)
        self.assertEqual(page2.total_tile.value_label.text(), "166")
        self.assertEqual(page2.categories_tile.value_label.text(), "9 / 10")
        self.assertNotIn("custom_001", page2.visible_message_ids)

    def test_test_notification_uses_live_changes_and_handles_single_or_no_messages(self) -> None:
        ctrl = self.ctrl
        win, page = self.open_messages_page()
        self.assertTrue(ctrl.set_animations_enabled(False))
        self.assertTrue(ctrl.set_notifications_enabled(False))

        # Leave exactly one selectable message: a fresh custom one.
        for category_id in DEFAULT_CATEGORY_ORDER:
            if category_id != "tea_food":
                self.assertTrue(ctrl.set_category_enabled(category_id, False))
        for message in ctrl.messages.messages:
            if message["category"] == "tea_food":
                self.assertTrue(ctrl.set_message_enabled(message["id"], False))
        self.assertTrue(ctrl.add_message("الرسالة الوحيدة المتاحة", "tea_food", True))
        process_events(40)
        self.assertEqual(page.ready_tile.value_label.text(), "1")

        self.assertTrue(ctrl.show_test_notification())
        process_events(30)
        self.assertEqual(ctrl.widget.message_text, "الرسالة الوحيدة المتاحة")
        self.assertTrue(ctrl.widget.isVisible())
        ctrl.widget.dismiss(animated=False)
        process_events(30)
        # With a single enabled message it is shown again rather than nothing.
        self.assertTrue(ctrl.show_test_notification())
        process_events(30)
        self.assertEqual(ctrl.widget.message_text, "الرسالة الوحيدة المتاحة")
        ctrl.widget.dismiss(animated=False)
        process_events(30)

        # Turning that one message off in the UI empties the pool immediately.
        page.rows["custom_001"].toggle.click()
        process_events(50)
        self.assertEqual(page.ready_tile.value_label.text(), "0")
        self.assertFalse(ctrl.show_test_notification())
        self.assertEqual(win._toast.text(), "No enabled messages are available.")
        self.assertIn("#F6B3B3", win._toast.styleSheet())

        # Turning a category back on is picked up without any reload.
        self.assertTrue(ctrl.set_category_enabled("night_sleep", True))
        process_events(40)
        self.assertEqual(page.ready_tile.value_label.text(), "16")
        self.assertTrue(ctrl.show_test_notification())
        process_events(30)
        self.assertTrue(ctrl._last_displayed_id.startswith("night_"))
        ctrl.widget.dismiss(animated=False)
        process_events(30)

        # The automation-facing methods validate input and report errors.
        before = self.messages_path.read_bytes()
        self.assertFalse(ctrl.add_message("", "tea_food", True))
        self.assertIn("#F6B3B3", win._toast.styleSheet())
        self.assertFalse(ctrl.update_message("missing", "نص", "tea_food", True))
        self.assertFalse(ctrl.delete_message("missing"))
        self.assertFalse(ctrl.set_category_enabled("missing", True))
        self.assertFalse(ctrl.set_message_enabled("tea_001", "yes"))
        self.assertEqual(self.messages_path.read_bytes(), before)


class SchedulerLibraryIntegrationTests(unittest.TestCase):
    """A real NotificationScheduler driven by a live MessageManager."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.app = get_app()

    def setUp(self) -> None:
        self.temp = make_temp_dir("morv_sched_lib_")
        self.path = self.temp / "messages.json"
        shutil.copyfile(SHIPPED_PATH, self.path)
        self.manager = MessageManager(self.path, rng=random.Random(77))
        self.requests: list[tuple[int, str, str]] = []
        self.scheduler = NotificationScheduler(
            lambda exclude_id: self.manager.random_message(exclude_id=exclude_id),
            allowed_min_seconds=0.05,
            allowed_max_seconds=0.05,
            rng=random.Random(4),
        )
        self.scheduler.configure(0.05, 0.05, False)
        self.scheduler.notificationRequested.connect(self._on_request)

    def tearDown(self) -> None:
        self.scheduler.shutdown()
        self.scheduler.deleteLater()
        process_events(30)
        remove_temp_dir(self.temp)

    def _on_request(self, token: int, message: dict) -> None:
        self.requests.append((token, message["id"], message["category"]))
        self.scheduler.notification_finished(token)  # finish instantly

    def test_running_scheduler_follows_live_library_changes(self) -> None:
        # Disabled category and the adult category are skipped from the start.
        self.assertFalse(self.manager.set_category_enabled("royal", False))
        self.scheduler.resume()

        self.assertTrue(wait_until(lambda: len(self.requests) >= 5, 4000))
        first = self.requests[:5]
        self.assertEqual([r[0] for r in first], [1, 2, 3, 4, 5])
        self.assertNotIn("royal", [r[2] for r in first])
        self.assertNotIn(ADULT_CATEGORY_ID, [r[2] for r in first])
        for previous, current in zip(first, first[1:]):
            self.assertNotEqual(previous[1], current[1])
        self.assertTrue(self.scheduler.is_enabled)

        # Change categories while it runs: only "questions" remains enabled.
        for category_id in DEFAULT_CATEGORY_ORDER:
            self.manager.set_category_enabled(category_id, category_id == "questions")
        start = len(self.requests)
        self.assertTrue(wait_until(lambda: len(self.requests) >= start + 3, 4000))
        new = self.requests[start : start + 3]
        self.assertEqual([r[2] for r in new], ["questions", "questions", "questions"])
        self.assertEqual(len({r[1] for r in new}), 3)
        self.assertNotEqual(new[0][1], self.requests[start - 1][1])

        # Everything switched off: nothing is delivered, yet it keeps ticking.
        self.manager.set_category_enabled("questions", False)
        quiet_start = len(self.requests)
        wait(320)
        self.assertEqual(len(self.requests), quiet_start)
        self.assertTrue(self.scheduler.is_enabled)
        self.assertTrue(self.scheduler.timer_is_active)
        self.assertIsNone(self.scheduler.pending_token)

        # Enable one category with exactly one message: that message is
        # delivered every tick (no consecutive repeat is impossible here).
        self.manager.set_category_enabled("tea_food", True)
        for message in self.manager.messages:
            if message["category"] == "tea_food" and message["id"] != "tea_005":
                self.manager.set_message_enabled(message["id"], False)
        start = len(self.requests)
        self.assertTrue(wait_until(lambda: len(self.requests) >= start + 2, 4000))
        self.assertEqual(
            [r[1] for r in self.requests[start : start + 2]], ["tea_005", "tea_005"]
        )
        self.assertTrue(all(r[2] == "tea_food" for r in self.requests[start:]))
        self.assertEqual(self.scheduler.last_message_id, "tea_005")


if __name__ == "__main__":
    unittest.main()
