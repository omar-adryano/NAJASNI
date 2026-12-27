"""Message library loading, selection and RTL detection tests."""

from __future__ import annotations

import json
import random
import unittest

from tests.support import ROOT, make_temp_dir, remove_temp_dir
from spidy.core.default_messages import ADULT_CATEGORY_ID, DEFAULT_CATEGORY_ORDER
from spidy.core.message_manager import FALLBACK_MESSAGES, MAX_MESSAGE_LENGTH, MessageManager
from spidy.ui.floating_widget import text_is_rtl


class MessageManagerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = make_temp_dir()
        self.path = self.temp / "messages.json"

    def tearDown(self) -> None:
        remove_temp_dir(self.temp)

    def test_shipped_library_is_the_phase2_egyptian_collection(self) -> None:
        # Phase 2 replaced the neutral Phase 1 samples with the Egyptian slang
        # library; the detailed content checks live in test_message_library.py.
        manager = MessageManager(ROOT / "data" / "messages.json")
        self.assertIsNone(manager.load_error)
        self.assertGreaterEqual(manager.total_count, 150)
        self.assertEqual(manager.categories(), list(DEFAULT_CATEGORY_ORDER))
        self.assertEqual(manager.enabled_count, manager.total_count)
        self.assertFalse(manager.category_enabled(ADULT_CATEGORY_ID))
        self.assertLess(manager.selectable_count, manager.total_count)
        messages = manager.messages
        self.assertEqual(len({m["id"] for m in messages}), manager.total_count)
        self.assertTrue(all(m["text"].strip() and text_is_rtl(m["text"]) for m in messages))

    def test_missing_file_uses_builtin_fallback(self) -> None:
        manager = MessageManager(self.path)
        self.assertIsNotNone(manager.load_error)
        self.assertEqual(manager.messages, FALLBACK_MESSAGES)
        self.assertGreaterEqual(manager.enabled_count, 2)

    def test_corrupt_file_uses_builtin_fallback(self) -> None:
        self.path.write_text("{ definitely not json", encoding="utf-8")
        manager = MessageManager(self.path)
        self.assertIsNotNone(manager.load_error)
        self.assertEqual(manager.total_count, len(FALLBACK_MESSAGES))

    def test_wrong_shape_uses_builtin_fallback(self) -> None:
        self.path.write_text(json.dumps({"version": 1, "messages": "nope"}), encoding="utf-8")
        manager = MessageManager(self.path)
        self.assertIsNotNone(manager.load_error)
        self.assertEqual(manager.total_count, len(FALLBACK_MESSAGES))

    def test_parses_envelope_and_plain_list_with_sanitization(self) -> None:
        payload = {
            "version": 1,
            "messages": [
                {"id": "a", "text": "  Hello  ", "category": "focus", "enabled": True, "audio": "x.wav"},
                {"id": "a", "text": "Duplicate id becomes unique", "enabled": False},
                {"text": "No id or category"},
                "Plain string entry",
                {"id": "empty", "text": "   "},
                {"id": 42, "text": 99},
                None,
                123,
            ],
        }
        self.path.write_text(json.dumps(payload), encoding="utf-8")
        manager = MessageManager(self.path)
        self.assertIsNone(manager.load_error)
        self.assertEqual(manager.total_count, 4)
        first, second, third, fourth = manager.messages
        self.assertEqual(first["text"], "Hello")
        self.assertEqual(first["category"], "focus")
        self.assertEqual(first["audio"], "x.wav")  # extra fields preserved for Phase 3
        self.assertEqual(second["id"], "a-2")
        self.assertFalse(second["enabled"])
        self.assertEqual(third["category"], "general")
        self.assertEqual(third["id"], "message-003")
        self.assertEqual(fourth["text"], "Plain string entry")
        self.assertEqual(manager.categories(), ["focus", "general"])
        self.assertEqual(manager.enabled_count, 3)

    def test_plain_list_format_is_accepted(self) -> None:
        self.path.write_text(json.dumps(["One", "Two", "Three"]), encoding="utf-8")
        manager = MessageManager(self.path)
        self.assertEqual([m["text"] for m in manager.messages], ["One", "Two", "Three"])
        self.assertEqual(manager.total_count, 3)

    def test_overlong_text_is_truncated_with_ellipsis(self) -> None:
        self.path.write_text(json.dumps([{"id": "long", "text": "x" * 5000}]), encoding="utf-8")
        manager = MessageManager(self.path)
        text = manager.messages[0]["text"]
        self.assertEqual(len(text), MAX_MESSAGE_LENGTH)
        self.assertTrue(text.endswith("…"))

    def test_only_enabled_messages_are_selected(self) -> None:
        payload = [
            {"id": "on-1", "text": "Enabled one", "enabled": True},
            {"id": "off-1", "text": "Disabled one", "enabled": False},
            {"id": "on-2", "text": "Enabled two", "enabled": True},
        ]
        self.path.write_text(json.dumps(payload), encoding="utf-8")
        manager = MessageManager(self.path, rng=random.Random(7))
        picked = {manager.random_message()["id"] for _ in range(40)}
        self.assertEqual(picked, {"on-1", "on-2"})

    def test_no_enabled_messages_returns_none(self) -> None:
        payload = [{"id": "off", "text": "Disabled", "enabled": False}]
        self.path.write_text(json.dumps(payload), encoding="utf-8")
        manager = MessageManager(self.path)
        self.assertIsNone(manager.random_message())
        self.assertEqual(manager.total_count, 1)
        self.assertEqual(manager.enabled_count, 0)

    def test_never_returns_the_excluded_id_when_an_alternative_exists(self) -> None:
        payload = [{"id": f"m{i}", "text": f"Message {i}"} for i in range(4)]
        self.path.write_text(json.dumps(payload), encoding="utf-8")
        manager = MessageManager(self.path, rng=random.Random(123))
        previous = None
        for _ in range(200):
            message = manager.random_message(exclude_id=previous)
            self.assertIsNotNone(message)
            self.assertNotEqual(message["id"], previous)
            previous = message["id"]

    def test_single_message_is_returned_even_when_excluded(self) -> None:
        self.path.write_text(json.dumps([{"id": "only", "text": "Only one"}]), encoding="utf-8")
        manager = MessageManager(self.path)
        self.assertEqual(manager.random_message(exclude_id="only")["id"], "only")

    def test_category_filter(self) -> None:
        payload = [
            {"id": "a", "text": "A", "category": "focus"},
            {"id": "b", "text": "B", "category": "rest"},
            {"id": "c", "text": "C", "category": "focus"},
        ]
        self.path.write_text(json.dumps(payload), encoding="utf-8")
        manager = MessageManager(self.path, rng=random.Random(5))
        for _ in range(30):
            self.assertEqual(manager.random_message(categories=["rest"])["id"], "b")
        self.assertIsNone(manager.random_message(categories=["missing"]))
        self.assertIn(manager.random_message(categories=["focus"])["id"], {"a", "c"})

    def test_returned_messages_are_copies(self) -> None:
        self.path.write_text(json.dumps([{"id": "a", "text": "Original"}]), encoding="utf-8")
        manager = MessageManager(self.path)
        picked = manager.random_message()
        picked["text"] = "Mutated"
        self.assertEqual(manager.messages[0]["text"], "Original")
        listed = manager.messages
        listed[0]["text"] = "Also mutated"
        self.assertEqual(manager.messages[0]["text"], "Original")

    def test_rtl_detection_rules(self) -> None:
        self.assertTrue(text_is_rtl("خطوة صغيرة كل يوم ✨"))
        self.assertTrue(text_is_rtl("123 — مرحبا"))
        self.assertFalse(text_is_rtl("Take a moment 🌿 ثم"))
        self.assertFalse(text_is_rtl("12345 ✨"))
        self.assertFalse(text_is_rtl(""))


if __name__ == "__main__":
    unittest.main()
