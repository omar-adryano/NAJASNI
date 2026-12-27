"""Messages management page widget tests (presentation + intent signals)."""

from __future__ import annotations

import json
import shutil
import unittest
from unittest import mock

from PySide6.QtCore import Qt

from tests.support import (
    ROOT,
    ModalDriver,
    get_app,
    make_temp_dir,
    process_events,
    remove_temp_dir,
)
from spidy.core.default_messages import DEFAULT_CATEGORY_ORDER
from spidy.core.message_manager import MAX_MESSAGE_LENGTH, MessageManager
from spidy.ui.messages_page import MessageEditorDialog, MessagesPage
from spidy.ui.widgets import ConfirmDialog

SHIPPED_PATH = ROOT / "data" / "messages.json"


def plain(text: str) -> str:
    """Undo Qt's '&&' mnemonic escaping in button labels."""
    return text.replace("&&", "&")


class MessagesPageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = get_app()

    def setUp(self) -> None:
        self.temp = make_temp_dir("morv_msg_ui_")
        self.path = self.temp / "messages.json"
        shutil.copyfile(SHIPPED_PATH, self.path)
        self.manager = MessageManager(self.path)
        self.page = MessagesPage()
        self.page.refresh(self.manager)
        self.page.resize(1020, 1000)
        self.page.show()
        process_events(60)

        self.added: list[tuple[str, str, bool, object]] = []
        self.edited: list[tuple[str, str, str, bool, object]] = []
        self.deleted: list[str] = []
        self.message_toggles: list[tuple[str, bool]] = []
        self.category_toggles: list[tuple[str, bool]] = []
        self.restores = 0
        self.page.addRequested.connect(lambda *args: self.added.append(args))
        self.page.editRequested.connect(lambda *args: self.edited.append(args))
        self.page.deleteRequested.connect(self.deleted.append)
        self.page.messageToggleRequested.connect(lambda *args: self.message_toggles.append(args))
        self.page.categoryToggleRequested.connect(lambda *args: self.category_toggles.append(args))
        self.page.restoreRequested.connect(self._on_restore)

    def tearDown(self) -> None:
        self.page.close()
        self.page.deleteLater()
        process_events(30)
        remove_temp_dir(self.temp)

    def _on_restore(self) -> None:
        self.restores += 1

    def refresh(self) -> None:
        self.page.refresh(self.manager)
        process_events(30)

    # ------------------------------------------------------------ rendering
    def test_page_shows_counts_tiles_chips_and_every_message(self) -> None:
        page = self.page
        self.assertEqual(page.total_tile.value_label.text(), "166")
        self.assertEqual(page.enabled_tile.value_label.text(), "166")
        self.assertEqual(page.ready_tile.value_label.text(), "150")
        self.assertEqual(page.categories_tile.value_label.text(), "9 / 10")
        self.assertEqual(page.categories_tile.hint_label.text(), "Adult Humor is off")
        self.assertEqual(page.results_label.text(), "Showing all 166 messages")
        self.assertEqual(len(page.visible_message_ids), 166)
        self.assertEqual(len(page.rows), 166)

        self.assertEqual(
            list(page.filter_buttons.keys()), [None] + list(DEFAULT_CATEGORY_ORDER)
        )
        self.assertEqual(plain(page.filter_buttons[None].text()), "All (166)")
        self.assertEqual(
            plain(page.filter_buttons["tea_food"].text()), "Tea, Coffee & Food (17)"
        )
        self.assertEqual(plain(page.filter_buttons["adult"].text()), "18+  Adult Humor (16)")
        self.assertTrue(page.filter_buttons[None].isChecked())
        self.assertEqual(page.filter_buttons["tea_food"].property("variant"), "chip")
        self.assertEqual(page.filter_buttons["adult"].property("variant"), "chipAdult")

        labels = page.category_count_labels
        toggles = page.category_toggles
        self.assertEqual(list(toggles.keys()), list(DEFAULT_CATEGORY_ORDER))
        self.assertEqual(labels["tea_food"].text(), "17 of 17 on")
        self.assertEqual(labels["adult"].text(), "16 of 16 on")
        self.assertFalse(toggles["adult"].isChecked())
        for category_id in DEFAULT_CATEGORY_ORDER:
            if category_id != "adult":
                self.assertTrue(toggles[category_id].isChecked(), category_id)
        self.assertFalse(page.category_notice.isVisible())

    def test_arabic_messages_render_rtl_and_adult_rows_are_badged(self) -> None:
        page = self.page
        first = page.rows["tea_001"]
        self.assertEqual(first.message_id, "tea_001")
        self.assertEqual(first.text, "قم اعمل شاي يا ملك.")
        self.assertEqual(first.text_label.layoutDirection(), Qt.LayoutDirection.RightToLeft)
        self.assertTrue(first.text_label.alignment() & Qt.AlignmentFlag.AlignRight)
        self.assertEqual(first.category_label.text(), "Tea, Coffee & Food")
        self.assertEqual(first.category_label.property("variant"), "badge")
        self.assertTrue(first.toggle.isChecked())
        self.assertIn("on", first.toggle.accessibleName().lower())

        adult = page.rows["adult_001"]
        self.assertEqual(adult.category_label.text(), "Adult Humor")
        self.assertEqual(adult.category_label.property("variant"), "badgeAdult")
        self.assertEqual(adult.text_label.layoutDirection(), Qt.LayoutDirection.RightToLeft)

        # Latin text stays left-to-right and left-aligned.
        self.manager.add_message("Hello there, friend.", "tea_food")
        self.refresh()
        latin = page.rows["custom_001"]
        self.assertEqual(latin.text_label.layoutDirection(), Qt.LayoutDirection.LeftToRight)
        self.assertTrue(latin.text_label.alignment() & Qt.AlignmentFlag.AlignLeft)
        self.assertFalse(latin.is_rtl)

    # -------------------------------------------------------------- filters
    def test_category_chips_filter_the_list_and_explain_adult_off(self) -> None:
        page = self.page
        page.filter_buttons["adult"].click()
        process_events(30)
        self.assertEqual(page.selected_category, "adult")
        self.assertTrue(page.filter_buttons["adult"].isChecked())
        self.assertFalse(page.filter_buttons[None].isChecked())
        self.assertEqual(len(page.visible_message_ids), 16)
        self.assertTrue(all(mid.startswith("adult_") for mid in page.visible_message_ids))
        self.assertEqual(page.results_label.text(), "Showing 16 of 166 messages")
        self.assertTrue(page.category_notice.isVisible())
        self.assertIn("turned off", page.category_notice.text())
        self.assertIn("Adult Humor", page.category_notice.text())

        page.filter_buttons["tea_food"].click()
        process_events(30)
        self.assertEqual(page.selected_category, "tea_food")
        self.assertEqual(len(page.visible_message_ids), 17)
        self.assertTrue(all(mid.startswith("tea_") for mid in page.visible_message_ids))
        self.assertFalse(page.category_notice.isVisible())

        page.filter_buttons[None].click()
        process_events(30)
        self.assertEqual(page.selected_category, None)
        self.assertEqual(len(page.visible_message_ids), 166)
        self.assertFalse(page.category_notice.isVisible())

        # Turning the adult category on clears the notice when viewing it.
        page.filter_buttons["adult"].click()
        self.manager.set_category_enabled("adult", True)
        self.refresh()
        self.assertEqual(page.selected_category, "adult")
        self.assertFalse(page.category_notice.isVisible())
        self.assertEqual(page.categories_tile.value_label.text(), "10 / 10")
        self.assertEqual(page.ready_tile.value_label.text(), "166")

    def test_search_filters_by_text_and_shows_an_empty_state(self) -> None:
        page = self.page
        page.search_edit.setText("شاي")
        process_events(30)
        self.assertEqual(len(page.visible_message_ids), 8)
        self.assertIn("tea_001", page.visible_message_ids)
        self.assertTrue(all("شاي" in page.rows[mid].text for mid in page.visible_message_ids))
        self.assertEqual(page.results_label.text(), "Showing 8 of 166 messages")

        # Search combines with the selected category.
        page.filter_buttons["royal"].click()
        process_events(30)
        self.assertEqual(
            page.visible_message_ids, ["royal_006", "royal_012", "royal_015"]
        )
        self.assertEqual(page.results_label.text(), "Showing 3 of 166 messages")

        page.search_edit.setText("لا يوجد كلام كده")
        process_events(30)
        self.assertEqual(page.visible_message_ids, [])
        self.assertTrue(page.empty_label.isVisible())
        self.assertEqual(
            page.empty_label.text(), "No messages match your search in this category."
        )
        self.assertFalse(page.list_scroll.isVisible())

        page.filter_buttons[None].click()
        process_events(30)
        self.assertTrue(page.empty_label.isVisible())
        self.assertEqual(page.empty_label.text(), "No messages match your search.")

        # Latin search is case-insensitive.
        self.manager.add_message("Hello World from Cairo", "tea_food")
        page.reset_filters()
        self.refresh()
        page.search_edit.setText("hello world")
        process_events(30)
        self.assertEqual(page.visible_message_ids, ["custom_001"])
        self.assertTrue(page.list_scroll.isVisible())
        self.assertFalse(page.empty_label.isVisible())

    def test_category_with_no_messages_shows_empty_state(self) -> None:
        payload = {
            "version": 2,
            "categories": {"tea_food": {"enabled": True}},
            "messages": [
                {"id": "t1", "text": "شاي", "category": "tea_food", "enabled": True},
                {"id": "t2", "text": "قهوة", "category": "tea_food", "enabled": True},
            ],
        }
        self.path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        self.manager = MessageManager(self.path)
        self.refresh()
        page = self.page
        self.assertEqual(page.total_tile.value_label.text(), "2")
        self.assertEqual(page.category_count_labels["relax_break"].text(), "0 of 0 on")
        page.filter_buttons["relax_break"].click()
        process_events(30)
        self.assertEqual(page.visible_message_ids, [])
        self.assertTrue(page.empty_label.isVisible())
        self.assertEqual(page.empty_label.text(), "No messages in this category yet.")
        self.assertEqual(page.results_label.text(), "Showing 0 of 2 messages")

        # An entirely empty library has its own hint.
        self.path.write_text(json.dumps({"version": 2, "messages": []}), encoding="utf-8")
        self.manager = MessageManager(self.path)
        page.reset_filters()
        self.refresh()
        self.assertEqual(page.total_tile.value_label.text(), "0")
        self.assertEqual(page.ready_tile.value_label.text(), "0")
        self.assertTrue(page.empty_label.isVisible())
        self.assertIn("library is empty", page.empty_label.text())

    # -------------------------------------------------------------- toggles
    def test_row_toggle_emits_id_and_state_and_refresh_resyncs_widgets(self) -> None:
        page = self.page
        row = page.rows["tea_001"]
        row.toggle.click()
        process_events(20)
        self.assertEqual(self.message_toggles, [("tea_001", False)])
        self.assertFalse(row.toggle.isChecked())
        self.assertIn("#858A98", row.text_label.styleSheet())  # muted when off

        row.toggle.click()
        process_events(20)
        self.assertEqual(self.message_toggles[-1], ("tea_001", True))
        self.assertTrue(row.toggle.isChecked())

        # Controller-side change + refresh updates widgets without extra signals.
        self.message_toggles.clear()
        self.manager.set_message_enabled("tea_002", False)
        self.refresh()
        self.assertEqual(self.message_toggles, [])
        self.assertFalse(page.rows["tea_002"].toggle.isChecked())
        self.assertTrue(page.rows["tea_001"].toggle.isChecked())
        self.assertEqual(page.enabled_tile.value_label.text(), "165")
        self.assertEqual(page.ready_tile.value_label.text(), "149")
        self.assertEqual(page.category_count_labels["tea_food"].text(), "16 of 17 on")
        self.assertEqual(plain(page.filter_buttons["tea_food"].text()), "Tea, Coffee & Food (17)")

    def test_category_toggle_emits_and_reflects_refreshed_state(self) -> None:
        page = self.page
        page.category_toggles["adult"].click()
        process_events(20)
        self.assertEqual(self.category_toggles, [("adult", True)])
        # Nothing changes in the manager until the controller handles the signal.
        self.assertFalse(self.manager.category_enabled("adult"))

        self.manager.set_category_enabled("adult", True)
        self.refresh()
        self.assertEqual(self.category_toggles, [("adult", True)])
        self.assertTrue(page.category_toggles["adult"].isChecked())
        self.assertEqual(page.categories_tile.value_label.text(), "10 / 10")
        self.assertEqual(page.categories_tile.hint_label.text(), "All categories on")
        self.assertEqual(page.ready_tile.value_label.text(), "166")
        self.assertEqual(page.enabled_tile.value_label.text(), "166")

        page.category_toggles["tea_food"].click()
        process_events(20)
        self.assertEqual(self.category_toggles[-1], ("tea_food", False))
        self.manager.set_category_enabled("tea_food", False)
        self.refresh()
        self.assertFalse(page.category_toggles["tea_food"].isChecked())
        self.assertEqual(page.ready_tile.value_label.text(), "149")
        self.assertEqual(page.categories_tile.value_label.text(), "9 / 10")
        self.assertEqual(
            page.categories_tile.hint_label.text(), "Tea, Coffee & Food is off"
        )
        # A second disabled category switches the hint to a count.
        self.manager.set_category_enabled("royal", False)
        self.refresh()
        self.assertEqual(page.categories_tile.value_label.text(), "8 / 10")
        self.assertEqual(page.categories_tile.hint_label.text(), "2 categories off")
        self.assertEqual(page.ready_tile.value_label.text(), "133")

    # --------------------------------------------------------------- dialogs
    def test_add_button_opens_editor_and_emits_values(self) -> None:
        page = self.page
        page.filter_buttons["royal"].click()  # initial category follows the filter
        process_events(20)
        observed: dict[str, object] = {}

        def fill(modal: MessageEditorDialog) -> None:
            observed["mode"] = modal.mode
            observed["initial_category"] = modal.category_combo.currentData()
            modal.text_edit.setPlainText("  أمر   ملكي جديد من الاختبار  ")
            process_events(20)
            observed["direction"] = modal.text_edit.layoutDirection()
            observed["counter"] = modal.counter_label.text()
            modal.enabled_toggle.click()
            modal.save_button.click()

        driver = ModalDriver(fill)
        page.add_button.click()
        process_events(40)
        self.assertTrue(driver.done)
        self.assertFalse(driver.timed_out)
        self.assertIsNone(driver.error)
        self.assertEqual(observed["mode"], "add")
        self.assertEqual(observed["initial_category"], "royal")
        self.assertEqual(observed["direction"], Qt.LayoutDirection.RightToLeft)
        self.assertIn("/ 800", str(observed["counter"]))
        self.assertEqual(self.added, [("أمر ملكي جديد من الاختبار", "royal", False, None)])

    def test_editor_validates_input_before_accepting(self) -> None:
        page = self.page
        observed: list[str] = []

        def try_save(modal: MessageEditorDialog) -> None:
            modal.save_button.click()
            process_events(20)
            observed.append(modal.error_label.text())
            self.assertTrue(modal.isVisible())

            modal.text_edit.setPlainText("x" * (MAX_MESSAGE_LENGTH + 1))
            modal.save_button.click()
            process_events(20)
            observed.append(modal.error_label.text())
            self.assertTrue(modal.isVisible())

            modal.text_edit.setPlainText("نص سليم")
            modal.category_combo.setCurrentIndex(modal.category_combo.findData("absurd"))
            process_events(20)
            observed.append("fixed")
            modal.save_button.click()

        driver = ModalDriver(try_save)
        page.add_button.click()
        process_events(40)
        self.assertTrue(driver.done)
        self.assertFalse(driver.timed_out)
        self.assertIsNone(driver.error)
        self.assertEqual(observed[0], "Type a message first.")
        self.assertIn(str(MAX_MESSAGE_LENGTH), observed[1])
        self.assertEqual(observed[2], "fixed")
        self.assertEqual(self.added, [("نص سليم", "absurd", True, None)])

    def test_edit_button_prefills_editor_and_emits_changes(self) -> None:
        page = self.page
        page.filter_buttons["tea_food"].click()
        process_events(20)
        observed: dict[str, object] = {}

        def edit(modal: MessageEditorDialog) -> None:
            observed["mode"] = modal.mode
            observed["message_id"] = modal.message_id
            observed["text"] = modal.text_edit.toPlainText()
            observed["category"] = modal.category_combo.currentData()
            observed["enabled"] = modal.enabled_toggle.isChecked()
            modal.text_edit.setPlainText("نص متعدل")
            modal.category_combo.setCurrentIndex(modal.category_combo.findData("absurd"))
            modal.enabled_toggle.click()
            modal.save_button.click()

        driver = ModalDriver(edit)
        page.rows["tea_001"].edit_button.click()
        process_events(40)
        self.assertTrue(driver.done)
        self.assertFalse(driver.timed_out)
        self.assertIsNone(driver.error)
        self.assertEqual(observed["mode"], "edit")
        self.assertEqual(observed["message_id"], "tea_001")
        self.assertEqual(observed["text"], "قم اعمل شاي يا ملك.")
        self.assertEqual(observed["category"], "tea_food")
        self.assertTrue(observed["enabled"])
        self.assertEqual(self.edited, [("tea_001", "نص متعدل", "absurd", False, None)])

    def test_cancel_in_editor_emits_nothing(self) -> None:
        page = self.page
        driver = ModalDriver(lambda modal: modal.cancel_button.click())
        page.add_button.click()
        process_events(40)
        self.assertTrue(driver.done)
        self.assertFalse(driver.timed_out)
        self.assertIsNone(driver.error)
        self.assertEqual(self.added, [])

    def test_delete_requires_confirmation(self) -> None:
        page = self.page
        with mock.patch(
            "spidy.ui.messages_page.ConfirmDialog.ask", return_value=False
        ) as ask:
            page.rows["tea_001"].delete_button.click()
            process_events(20)
            ask.assert_called_once()
            kwargs = ask.call_args.kwargs
            self.assertEqual(kwargs["title"], "Delete this message?")
            self.assertEqual(kwargs["confirm_text"], "Delete message")
            self.assertTrue(kwargs["destructive"])
            self.assertIn("قم اعمل شاي يا ملك.", kwargs["body"])
            self.assertEqual(self.deleted, [])

        with mock.patch(
            "spidy.ui.messages_page.ConfirmDialog.ask", return_value=True
        ) as ask:
            page.rows["tea_001"].delete_button.click()
            process_events(20)
            ask.assert_called_once()
            self.assertEqual(self.deleted, ["tea_001"])
            # The page itself does not mutate the library; the controller does.
            self.assertIsNotNone(self.manager.get_message("tea_001"))

    def test_delete_confirmation_can_be_driven_through_the_real_dialog(self) -> None:
        page = self.page

        def accept(modal: ConfirmDialog) -> None:
            from PySide6.QtWidgets import QPushButton

            buttons = {b.text(): b for b in modal.findChildren(QPushButton)}
            self.assertIn("Delete message", buttons)
            self.assertIn("Keep it", buttons)
            buttons["Keep it"].click()

        driver = ModalDriver(accept)
        page.rows["tea_002"].delete_button.click()
        process_events(40)
        self.assertTrue(driver.done)
        self.assertFalse(driver.timed_out)
        self.assertIsNone(driver.error)
        self.assertEqual(self.deleted, [])

    def test_restore_requires_explicit_confirmation(self) -> None:
        page = self.page
        with mock.patch(
            "spidy.ui.messages_page.ConfirmDialog.ask", return_value=False
        ) as ask:
            page.restore_button.click()
            process_events(20)
            ask.assert_called_once()
            kwargs = ask.call_args.kwargs
            self.assertEqual(kwargs["title"], "Restore default library?")
            self.assertEqual(kwargs["confirm_text"], "Restore defaults")
            self.assertEqual(kwargs["cancel_text"], "Keep my library")
            self.assertTrue(kwargs["destructive"])
            self.assertIn("custom messages", kwargs["body"])
            self.assertEqual(self.restores, 0)

        with mock.patch(
            "spidy.ui.messages_page.ConfirmDialog.ask", return_value=True
        ) as ask:
            page.restore_button.click()
            process_events(20)
            ask.assert_called_once()
            self.assertEqual(self.restores, 1)


class MessageEditorDialogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = get_app()

    def make_dialog(self, **kwargs) -> MessageEditorDialog:
        categories = [
            {"id": "tea_food", "title": "Tea, Coffee & Food", "adult": False},
            {"id": "adult", "title": "Adult Humor", "adult": True},
        ]
        dialog = MessageEditorDialog(None, categories=categories, **kwargs)
        self.addCleanup(dialog.deleteLater)
        return dialog

    def test_direction_follows_the_typed_text(self) -> None:
        dialog = self.make_dialog(mode="add")
        dialog.show()
        process_events(40)
        dialog.text_edit.setPlainText("رسالة بالعامية")
        process_events(20)
        self.assertEqual(dialog.text_edit.layoutDirection(), Qt.LayoutDirection.RightToLeft)
        dialog.text_edit.setPlainText("An English message")
        process_events(20)
        self.assertEqual(dialog.text_edit.layoutDirection(), Qt.LayoutDirection.LeftToRight)
        self.assertEqual(dialog.counter_label.text(), f"18 / {MAX_MESSAGE_LENGTH}")
        dialog.close()

    def test_category_combo_marks_adult_and_prefills_message(self) -> None:
        message = {"id": "adult_001", "text": "نكتة", "category": "adult", "enabled": False}
        dialog = self.make_dialog(mode="edit", message=message)
        self.assertEqual(dialog.mode, "edit")
        self.assertEqual(dialog.message_id, "adult_001")
        self.assertEqual(dialog.values(), ("نكتة", "adult", False))
        labels = [dialog.category_combo.itemText(i) for i in range(dialog.category_combo.count())]
        self.assertEqual(labels, ["Tea, Coffee & Food", "Adult Humor  (18+)"])
        self.assertEqual(dialog.category_combo.currentData(), "adult")
        self.assertEqual(dialog.save_button.text(), "Save changes")
        dialog.close()

    def test_initial_category_is_honoured(self) -> None:
        dialog = self.make_dialog(mode="add", initial_category="adult")
        self.assertEqual(dialog.category_combo.currentData(), "adult")
        self.assertEqual(dialog.save_button.text(), "Add message")
        dialog.close()


if __name__ == "__main__":
    unittest.main()
