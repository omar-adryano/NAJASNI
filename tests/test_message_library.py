"""Phase 2 message library content, editing, selection and persistence tests."""

from __future__ import annotations

import difflib
import json
import random
import re
import shutil
import unittest

from tests.support import ROOT, make_temp_dir, remove_temp_dir
from spidy.core.default_messages import (
    ADULT_CATEGORY_ID,
    ADULT_CATEGORY_IDS,
    CATEGORY_DEFINITIONS,
    DEFAULT_CATEGORY_ORDER,
    default_category_states,
    default_library_payload,
    default_messages,
)
from spidy.core.message_manager import (
    FALLBACK_MESSAGES,
    MAX_MESSAGE_LENGTH,
    MessageError,
    MessageManager,
    is_valid_message_id,
    validate_message_id,
)
from spidy.ui.floating_widget import text_is_rtl

SHIPPED_PATH = ROOT / "data" / "messages.json"
_ARABIC = re.compile(r"[\u0600-\u06FF]")
_DIACRITICS_AND_TATWEEL = re.compile(r"[\u064B-\u0652\u0640]")
_NON_WORD = re.compile(r"[^\w\s]", flags=re.UNICODE)

# Phrase-level examples from the Phase 2 brief, one per non-adult category.
BRIEF_EXAMPLES = (
    "قم اعمل شاي يا ملك.",
    "قوم فك عن نفسك يا جدع.",
    "شغل أغنية حلوة يا ملك.",
    "أنت لسه قاعد يا ابن الكلب؟",
    "ما تقوم تضرب عشرة يا ملك؟",
    "يا ملك، قوم شوف الشعب عايز إيه.",
    "أنت بتعمل إيه أصلًا؟",
    "معلومة مهمة: البطاطس ملهاش ذنب.",
    "يا ملك، كفاية لحد كده.",
)


def normalise(text: str) -> str:
    """Loose comparison key: no diacritics, punctuation or case."""
    stripped = _DIACRITICS_AND_TATWEEL.sub("", text)
    stripped = _NON_WORD.sub("", stripped)
    return " ".join(stripped.split()).casefold()


def make_payload(messages, categories=None) -> dict:
    payload: dict = {"version": 2, "messages": messages}
    if categories is not None:
        payload["categories"] = categories
    return payload


class ShippedLibraryContentTests(unittest.TestCase):
    """The shipped data/messages.json fulfils the Phase 2 content brief."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.manager = MessageManager(SHIPPED_PATH)
        cls.messages = cls.manager.messages
        cls.summaries = {s["id"]: s for s in cls.manager.category_summaries()}

    def test_library_has_at_least_150_messages_in_all_ten_categories(self) -> None:
        self.assertIsNone(self.manager.load_error)
        self.assertGreaterEqual(self.manager.total_count, 150)
        self.assertEqual(len(CATEGORY_DEFINITIONS), 10)
        self.assertEqual(len(DEFAULT_CATEGORY_ORDER), 10)
        self.assertEqual(self.manager.categories(), list(DEFAULT_CATEGORY_ORDER))
        self.assertEqual(self.manager.category_ids(), list(DEFAULT_CATEGORY_ORDER))
        for category_id in DEFAULT_CATEGORY_ORDER:
            total = self.summaries[category_id]["total"]
            self.assertGreaterEqual(total, 12, category_id)
            self.assertEqual(self.summaries[category_id]["enabled_count"], total)
        self.assertEqual(sum(s["total"] for s in self.summaries.values()), self.manager.total_count)

    def test_every_message_matches_the_phase2_schema(self) -> None:
        ids = [m["id"] for m in self.messages]
        self.assertEqual(len(ids), len(set(ids)))
        for message in self.messages:
            self.assertEqual(
                set(message), {"id", "text", "category", "enabled", "sound_id"}
            )
            self.assertTrue(is_valid_message_id(message["id"]), message["id"])
            self.assertIn(message["category"], DEFAULT_CATEGORY_ORDER)
            self.assertIs(message["enabled"], True)
            self.assertIsNone(message["sound_id"])

    def test_messages_are_original_egyptian_arabic_with_varied_lengths(self) -> None:
        lengths = []
        for message in self.messages:
            text = message["text"]
            self.assertEqual(text, " ".join(text.split()), message["id"])
            self.assertRegex(text, _ARABIC, message["id"])
            self.assertTrue(text_is_rtl(text), message["id"])
            self.assertGreaterEqual(len(text), 10, message["id"])
            self.assertLessEqual(len(text), 120, message["id"])
            lengths.append(len(text))
        # A real mixture of short, medium and longer lines.
        self.assertGreaterEqual(sum(1 for n in lengths if n <= 32), 25)
        self.assertGreaterEqual(sum(1 for n in lengths if 33 <= n <= 55), 40)
        self.assertGreaterEqual(sum(1 for n in lengths if n > 55), 5)

    def test_no_duplicates_or_near_duplicates(self) -> None:
        keys = [normalise(m["text"]) for m in self.messages]
        self.assertEqual(len(keys), len(set(keys)), "duplicate message text found")
        worst_ratio = 0.0
        worst_pair = None
        for i, first in enumerate(keys):
            for j in range(i + 1, len(keys)):
                ratio = difflib.SequenceMatcher(None, first, keys[j]).ratio()
                if ratio > worst_ratio:
                    worst_ratio, worst_pair = ratio, (self.messages[i], self.messages[j])
        self.assertLess(
            worst_ratio,
            0.85,
            f"near-duplicate messages: {worst_pair[0]['id']} / {worst_pair[1]['id']} ({worst_ratio:.2f})",
        )

    def test_no_placeholders_or_english_motivational_cliches(self) -> None:
        lowered = [m["text"].casefold() for m in self.messages]
        banned = ("lorem", "todo", "placeholder", "insert ", "your message", "click here", "tbd")
        for text in lowered:
            for token in banned:
                self.assertNotIn(token, text)
        for message in self.messages:
            # Arabic text, not an English sentence with an Arabic word bolted on.
            arabic = len(_ARABIC.findall(message["text"]))
            self.assertGreater(arabic, len(message["text"]) * 0.35, message["id"])

    def test_shipped_json_matches_the_canonical_default_library(self) -> None:
        raw = json.loads(SHIPPED_PATH.read_text(encoding="utf-8"))
        self.assertEqual(raw, default_library_payload())
        self.assertEqual(raw["version"], 2)
        self.assertEqual(list(raw["categories"]), list(DEFAULT_CATEGORY_ORDER))
        self.assertEqual(raw["categories"][ADULT_CATEGORY_ID], {"enabled": False})
        for category_id in DEFAULT_CATEGORY_ORDER:
            if category_id != ADULT_CATEGORY_ID:
                self.assertEqual(raw["categories"][category_id], {"enabled": True})
        self.assertEqual(raw["messages"], default_messages())

    def test_adult_category_is_marked_off_by_default_and_isolated(self) -> None:
        self.assertEqual(ADULT_CATEGORY_IDS, frozenset({ADULT_CATEGORY_ID}))
        self.assertEqual(
            default_category_states()[ADULT_CATEGORY_ID], False
        )
        adult_summary = self.summaries[ADULT_CATEGORY_ID]
        self.assertTrue(adult_summary["adult"])
        self.assertFalse(adult_summary["enabled"])
        self.assertFalse(adult_summary["default_enabled"])
        self.assertGreaterEqual(adult_summary["total"], 12)
        for category_id, summary in self.summaries.items():
            if category_id == ADULT_CATEGORY_ID:
                continue
            self.assertFalse(summary["adult"], category_id)
            self.assertTrue(summary["enabled"], category_id)
            self.assertTrue(summary["default_enabled"], category_id)
        adult_ids = {m["id"] for m in self.messages if m["category"] == ADULT_CATEGORY_ID}
        self.assertTrue(all(message_id.startswith("adult_") for message_id in adult_ids))
        for message in self.messages:
            if message["id"].startswith("adult_"):
                self.assertEqual(message["category"], ADULT_CATEGORY_ID)
            if message["category"] != ADULT_CATEGORY_ID:
                self.assertNotIn(message["id"], adult_ids)

    def test_brief_example_messages_are_present(self) -> None:
        texts = {m["text"] for m in self.messages}
        for example in BRIEF_EXAMPLES:
            self.assertIn(example, texts)

    def test_default_selection_never_offers_adult_messages(self) -> None:
        manager = MessageManager(SHIPPED_PATH, rng=random.Random(2024))
        self.assertFalse(manager.category_enabled(ADULT_CATEGORY_ID))
        adult_total = self.summaries[ADULT_CATEGORY_ID]["total"]
        self.assertEqual(manager.enabled_count, manager.total_count)
        self.assertEqual(manager.selectable_count, manager.total_count - adult_total)
        seen: set[str] = set()
        for _ in range(400):
            message = manager.random_message()
            self.assertIsNotNone(message)
            self.assertNotEqual(message["category"], ADULT_CATEGORY_ID)
            self.assertFalse(message["id"].startswith("adult_"))
            seen.add(message["category"])
        self.assertEqual(seen, set(DEFAULT_CATEGORY_ORDER) - {ADULT_CATEGORY_ID})


class LibraryEditingTests(unittest.TestCase):
    """Add / edit / delete / toggle / restore, with real persistence."""

    def setUp(self) -> None:
        self.temp = make_temp_dir("morv_lib_")
        self.path = self.temp / "messages.json"
        shutil.copyfile(SHIPPED_PATH, self.path)

    def tearDown(self) -> None:
        remove_temp_dir(self.temp)

    def fresh(self, seed: int = 7) -> MessageManager:
        return MessageManager(self.path, rng=random.Random(seed))

    def test_add_custom_message_assigns_id_persists_and_survives_restart(self) -> None:
        manager = self.fresh()
        original_total = manager.total_count
        created = manager.add_message("  رسالة   جديدة مني  ", "tea_food")
        self.assertEqual(created["id"], "custom_001")
        self.assertEqual(created["text"], "رسالة جديدة مني")
        self.assertEqual(created["category"], "tea_food")
        self.assertTrue(created["enabled"])
        self.assertIsNone(created["sound_id"])
        self.assertEqual(manager.total_count, original_total + 1)
        self.assertEqual(manager.get_message("custom_001")["text"], "رسالة جديدة مني")

        second = manager.add_message("رسالة تانية", "royal", enabled=False)
        self.assertEqual(second["id"], "custom_002")
        self.assertFalse(second["enabled"])
        self.assertEqual(manager.enabled_count, original_total + 1)
        self.assertEqual(manager.category_counts()["royal"]["enabled"], 16)
        self.assertEqual(manager.category_counts()["royal"]["total"], 17)

        restarted = self.fresh()
        self.assertIsNone(restarted.load_error)
        self.assertEqual(restarted.total_count, original_total + 2)
        self.assertEqual(restarted.get_message("custom_001")["text"], "رسالة جديدة مني")
        self.assertFalse(restarted.get_message("custom_002")["enabled"])
        self.assertIn("custom_001", [m["id"] for m in restarted.messages])

        # The custom message is selectable straight away.
        picked = {
            restarted.random_message(categories=["tea_food"])["id"] for _ in range(300)
        }
        self.assertIn("custom_001", picked)
        self.assertNotIn("custom_002", picked)

    def test_add_message_rejects_invalid_input_without_side_effects(self) -> None:
        manager = self.fresh()
        before_bytes = self.path.read_bytes()
        before_total = manager.total_count
        bad_calls = (
            lambda: manager.add_message("", "tea_food"),
            lambda: manager.add_message("   \n\t ", "tea_food"),
            lambda: manager.add_message("x" * (MAX_MESSAGE_LENGTH + 1), "tea_food"),
            lambda: manager.add_message("نص", "not_a_real_category"),
            lambda: manager.add_message("نص", ""),
            lambda: manager.add_message("نص", "tea_food", enabled="yes"),
            lambda: manager.add_message("نص", "tea_food", enabled=1),
            lambda: manager.add_message("نص", "tea_food", sound_id=5),
            lambda: manager.add_message("نص", "tea_food", sound_id="s" * 121),
            lambda: manager.add_message(123, "tea_food"),
            lambda: manager.add_message(None, "tea_food"),
        )
        for call in bad_calls:
            with self.assertRaises(MessageError):
                call()
        self.assertEqual(manager.total_count, before_total)
        self.assertEqual(self.path.read_bytes(), before_bytes)
        self.assertEqual(self.fresh().total_count, before_total)

    def test_explicit_message_ids_are_validated_and_unique(self) -> None:
        manager = self.fresh()
        created = manager.add_message("نص", "nonsense", message_id="my-note_1")
        self.assertEqual(created["id"], "my-note_1")
        with self.assertRaises(MessageError):
            manager.add_message("نص تاني", "nonsense", message_id="my-note_1")
        with self.assertRaises(MessageError):
            manager.add_message("نص", "nonsense", message_id="tea_001")
        # ``None`` means "auto-generate", so only explicit bad ids are rejected.
        for bad_id in ("", "  ", "has space", "bad!", "-leading", "a" * 65):
            with self.assertRaises(MessageError):
                manager.add_message("نص", "nonsense", message_id=bad_id)

        self.assertTrue(is_valid_message_id("tea_001"))
        self.assertTrue(is_valid_message_id("my-note_1"))
        self.assertFalse(is_valid_message_id("bad id"))
        self.assertFalse(is_valid_message_id(None))
        self.assertFalse(is_valid_message_id(7))
        self.assertEqual(validate_message_id("  spaced_id  "), "spaced_id")

    def test_edit_message_updates_fields_and_persists(self) -> None:
        manager = self.fresh()
        before_total = manager.total_count
        updated = manager.update_message(
            "tea_001", text="  نص  معدل  ", category="royal", enabled=False, sound_id="ding"
        )
        self.assertEqual(updated["text"], "نص معدل")
        self.assertEqual(updated["category"], "royal")
        self.assertFalse(updated["enabled"])
        self.assertEqual(updated["sound_id"], "ding")
        self.assertEqual(manager.total_count, before_total)

        restarted = self.fresh()
        stored = restarted.get_message("tea_001")
        self.assertEqual(stored["text"], "نص معدل")
        self.assertEqual(stored["category"], "royal")
        self.assertFalse(stored["enabled"])
        self.assertEqual(stored["sound_id"], "ding")
        self.assertEqual(restarted.category_counts()["tea_food"]["total"], 16)
        self.assertEqual(restarted.category_counts()["royal"]["total"], 17)

        # Partial updates keep unspecified fields.
        partial = restarted.update_message("royal_001", enabled=False)
        self.assertEqual(partial["text"], manager.get_message("royal_001")["text"])
        self.assertEqual(partial["category"], "royal")
        self.assertFalse(partial["enabled"])
        cleared = restarted.update_message("tea_001", sound_id=None)
        self.assertIsNone(cleared["sound_id"])

        before_bytes = self.path.read_bytes()
        for bad_call in (
            lambda: restarted.update_message("missing", text="نص"),
            lambda: restarted.update_message("tea_002", text=""),
            lambda: restarted.update_message("tea_002", category="unknown"),
            lambda: restarted.update_message("tea_002", enabled="no"),
        ):
            with self.assertRaises(MessageError):
                bad_call()
        self.assertEqual(self.path.read_bytes(), before_bytes)

    def test_toggling_messages_persists_across_restart(self) -> None:
        manager = self.fresh()
        total = manager.total_count
        manager.set_message_enabled("tea_001", False)
        manager.set_message_enabled("tea_002", False)
        self.assertEqual(manager.enabled_count, total - 2)
        self.assertEqual(manager.category_counts()["tea_food"]["enabled"], 15)
        self.assertNotIn("tea_001", {m["id"] for m in manager.selectable_messages})

        restarted = self.fresh()
        self.assertFalse(restarted.get_message("tea_001")["enabled"])
        self.assertFalse(restarted.get_message("tea_002")["enabled"])
        self.assertEqual(restarted.enabled_count, total - 2)
        picked = {restarted.random_message()["id"] for _ in range(600)}
        self.assertNotIn("tea_001", picked)
        self.assertNotIn("tea_002", picked)

        restarted.set_message_enabled("tea_001", True)
        self.assertTrue(self.fresh().get_message("tea_001")["enabled"])
        with self.assertRaises(MessageError):
            restarted.set_message_enabled("missing", True)
        with self.assertRaises(MessageError):
            restarted.set_message_enabled("tea_001", "false")

    def test_toggling_categories_persists_and_skips_whole_category(self) -> None:
        manager = self.fresh()
        manager.set_category_enabled("relax_break", False)
        self.assertFalse(manager.category_enabled("relax_break"))
        summary = {s["id"]: s for s in manager.category_summaries()}["relax_break"]
        self.assertFalse(summary["enabled"])
        picked = {manager.random_message()["category"] for _ in range(500)}
        self.assertNotIn("relax_break", picked)
        self.assertIsNone(manager.random_message(categories=["relax_break"]))

        restarted = self.fresh()
        self.assertFalse(restarted.category_enabled("relax_break"))
        self.assertTrue(restarted.category_enabled("tea_food"))
        self.assertEqual(
            restarted.selectable_count,
            restarted.total_count - restarted.category_counts()["relax_break"]["total"] - restarted.category_counts()["adult"]["total"],
        )

        # Category switches survive a later message toggle too.
        restarted.set_message_enabled("tea_001", False)
        reloaded = self.fresh()
        self.assertFalse(reloaded.category_enabled("relax_break"))
        self.assertFalse(reloaded.get_message("tea_001")["enabled"])

        with self.assertRaises(MessageError):
            reloaded.set_category_enabled("missing", True)
        with self.assertRaises(MessageError):
            reloaded.set_category_enabled("tea_food", "no")

    def test_adult_category_toggle_is_independent_and_persists(self) -> None:
        manager = self.fresh(seed=99)
        adult_ids = {m["id"] for m in manager.messages if m["category"] == ADULT_CATEGORY_ID}
        self.assertFalse(manager.category_enabled(ADULT_CATEGORY_ID))

        self.assertTrue(manager.set_category_enabled(ADULT_CATEGORY_ID, True))
        self.assertTrue(manager.category_enabled(ADULT_CATEGORY_ID))
        for category_id in DEFAULT_CATEGORY_ORDER:
            if category_id != ADULT_CATEGORY_ID:
                self.assertTrue(manager.category_enabled(category_id))
        self.assertEqual(manager.selectable_count, manager.total_count)
        drawn = {manager.random_message()["id"] for _ in range(800)}
        self.assertTrue(drawn & adult_ids, "adult messages should be selectable once enabled")
        adult_only = {
            manager.random_message(categories=[ADULT_CATEGORY_ID])["id"] for _ in range(50)
        }
        self.assertTrue(adult_only <= adult_ids)

        restarted = self.fresh(seed=100)
        self.assertTrue(restarted.category_enabled(ADULT_CATEGORY_ID))
        self.assertEqual(restarted.selectable_count, restarted.total_count)

        # Switching other categories never turns adult on or off implicitly.
        restarted.set_category_enabled("tea_food", False)
        self.assertTrue(self.fresh().category_enabled(ADULT_CATEGORY_ID))
        restarted.set_category_enabled(ADULT_CATEGORY_ID, False)
        third = self.fresh(seed=101)
        self.assertFalse(third.category_enabled(ADULT_CATEGORY_ID))
        self.assertFalse(third.category_enabled("tea_food"))
        for _ in range(300):
            self.assertNotEqual(third.random_message()["category"], ADULT_CATEGORY_ID)

        raw = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(raw["categories"][ADULT_CATEGORY_ID], {"enabled": False})
        self.assertEqual(raw["categories"]["tea_food"], {"enabled": False})

    def test_delete_message_removes_it_and_persists(self) -> None:
        manager = self.fresh()
        total = manager.total_count
        removed = manager.delete_message("adult_001")
        self.assertEqual(removed["id"], "adult_001")
        self.assertEqual(manager.total_count, total - 1)
        self.assertIsNone(manager.get_message("adult_001"))
        self.assertEqual(manager.category_counts()["adult"]["total"], 15)

        restarted = self.fresh()
        self.assertEqual(restarted.total_count, total - 1)
        self.assertIsNone(restarted.get_message("adult_001"))
        self.assertNotIn("adult_001", {m["id"] for m in restarted.messages})

        with self.assertRaises(MessageError):
            restarted.delete_message("adult_001")
        with self.assertRaises(MessageError):
            restarted.delete_message("never-existed")

    def test_deleting_the_last_message_persists_an_empty_library_until_restored(self) -> None:
        small = make_payload(
            [
                {"id": "a1", "text": "رسالة أولى", "category": "tea_food", "enabled": True, "sound_id": None},
                {"id": "a2", "text": "رسالة تانية", "category": "tea_food", "enabled": True, "sound_id": None},
            ],
            {"tea_food": {"enabled": True}, "relax_break": {"enabled": True}},
        )
        self.path.write_text(json.dumps(small, ensure_ascii=False), encoding="utf-8")
        manager = self.fresh()
        manager.delete_message("a1")
        manager.delete_message("a2")
        self.assertEqual(manager.total_count, 0)
        self.assertEqual(manager.enabled_count, 0)
        self.assertEqual(manager.selectable_count, 0)
        self.assertEqual(manager.categories(), [])
        self.assertIsNone(manager.random_message())
        # Built-in categories with zero messages are still reported safely.
        summaries = {s["id"]: s for s in manager.category_summaries()}
        self.assertEqual(summaries["tea_food"]["total"], 0)
        self.assertEqual(summaries["relax_break"]["total"], 0)
        self.assertEqual(len(summaries), 10)

        restarted = self.fresh()
        self.assertIsNone(restarted.load_error)
        self.assertEqual(restarted.total_count, 0)
        self.assertIsNone(restarted.random_message())

        # Restoring defaults rescues the library.
        restarted.restore_defaults()
        self.assertEqual(restarted.total_count, len(default_messages()))
        self.assertEqual(self.fresh().total_count, len(default_messages()))

    def test_restore_defaults_replaces_all_customisations_and_resets_adult(self) -> None:
        manager = self.fresh()
        manager.add_message("رسالة مخصصة", "tea_food")
        manager.update_message("tea_001", text="نص متغير", enabled=False)
        manager.delete_message("royal_001")
        manager.set_category_enabled("relax_break", False)
        manager.set_category_enabled(ADULT_CATEGORY_ID, True)

        manager.restore_defaults()
        self.assertEqual(manager.total_count, len(default_messages()))
        self.assertEqual(manager.messages, default_messages())
        self.assertEqual(manager.category_states(), default_category_states())
        self.assertFalse(manager.category_enabled(ADULT_CATEGORY_ID))
        self.assertTrue(manager.category_enabled("relax_break"))
        self.assertIsNone(manager.get_message("custom_001"))
        self.assertTrue(manager.get_message("tea_001")["enabled"])
        self.assertEqual(manager.get_message("tea_001")["text"], "قم اعمل شاي يا ملك.")
        self.assertIsNotNone(manager.get_message("royal_001"))

        restarted = self.fresh()
        self.assertEqual(restarted.messages, default_messages())
        self.assertFalse(restarted.category_enabled(ADULT_CATEGORY_ID))
        self.assertEqual(
            json.loads(self.path.read_text(encoding="utf-8")), default_library_payload()
        )

    def test_corrupt_file_is_backed_up_and_restore_recovers_it(self) -> None:
        broken = "{ definitely not json"
        self.path.write_text(broken, encoding="utf-8")
        manager = self.fresh()
        self.assertIsNotNone(manager.load_error)
        self.assertEqual(manager.total_count, len(FALLBACK_MESSAGES))
        backup = self.temp / "messages.corrupt.json"
        self.assertTrue(backup.exists())
        self.assertEqual(backup.read_text(encoding="utf-8"), broken)

        manager.restore_defaults()
        self.assertIsNone(manager.load_error)
        self.assertEqual(manager.total_count, len(default_messages()))
        self.assertEqual(
            json.loads(self.path.read_text(encoding="utf-8")), default_library_payload()
        )
        restarted = self.fresh()
        self.assertIsNone(restarted.load_error)
        self.assertEqual(restarted.total_count, len(default_messages()))

    def test_restore_defaults_recovers_a_missing_file(self) -> None:
        missing = self.temp / "nowhere" / "messages.json"
        manager = MessageManager(missing)
        self.assertIsNotNone(manager.load_error)
        self.assertEqual(manager.messages, FALLBACK_MESSAGES)
        manager.restore_defaults()
        self.assertTrue(missing.exists())
        self.assertIsNone(manager.load_error)
        self.assertEqual(MessageManager(missing).total_count, len(default_messages()))

    def test_garbage_entries_only_library_falls_back_and_keeps_backup(self) -> None:
        raw = json.dumps({"version": 1, "messages": [{"id": "x", "text": "   "}, None, 5]})
        self.path.write_text(raw, encoding="utf-8")
        manager = self.fresh()
        self.assertIsNotNone(manager.load_error)
        self.assertEqual(manager.total_count, len(FALLBACK_MESSAGES))
        self.assertTrue((self.temp / "messages.corrupt.json").exists())
        self.assertEqual(
            (self.temp / "messages.corrupt.json").read_text(encoding="utf-8"), raw
        )

    def test_legacy_library_without_category_switches_keeps_adult_off(self) -> None:
        legacy = [
            {"id": "t1", "text": "شاي يا ملك", "category": "tea_food", "enabled": True},
            {"id": "adult-1", "text": "نكتة للكبار", "category": ADULT_CATEGORY_ID, "enabled": True},
        ]
        self.path.write_text(json.dumps(legacy, ensure_ascii=False), encoding="utf-8")
        manager = self.fresh(seed=11)
        self.assertIsNone(manager.load_error)
        self.assertFalse(manager.category_enabled(ADULT_CATEGORY_ID))
        self.assertTrue(manager.category_enabled("tea_food"))
        adult_summary = {s["id"]: s for s in manager.category_summaries()}[ADULT_CATEGORY_ID]
        self.assertTrue(adult_summary["adult"])
        self.assertFalse(adult_summary["enabled"])
        self.assertEqual(adult_summary["total"], 1)
        for _ in range(120):
            self.assertEqual(manager.random_message()["id"], "t1")

        manager.set_category_enabled(ADULT_CATEGORY_ID, True)
        picked = {manager.random_message()["id"] for _ in range(120)}
        self.assertEqual(picked, {"t1", "adult-1"})
        raw = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(raw["categories"][ADULT_CATEGORY_ID], {"enabled": True})
        self.assertEqual(raw["categories"]["tea_food"], {"enabled": True})
        self.assertEqual(len(raw["categories"]), len(DEFAULT_CATEGORY_ORDER))

    def test_category_switches_accept_plain_and_enabled_object_forms(self) -> None:
        payload = make_payload(
            [
                {"id": "t1", "text": "شاي", "category": "tea_food", "enabled": True},
                {"id": "a1", "text": "نكتة", "category": ADULT_CATEGORY_ID, "enabled": True},
            ],
            {"tea_food": False, ADULT_CATEGORY_ID: {"enabled": True}},
        )
        self.path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        manager = self.fresh(seed=3)
        self.assertFalse(manager.category_enabled("tea_food"))
        self.assertTrue(manager.category_enabled(ADULT_CATEGORY_ID))
        self.assertEqual([m["id"] for m in manager.selectable_messages], ["a1"])
        self.assertIsNone(manager.random_message(categories=["tea_food"]))
        # Loading does not rewrite the file.
        self.assertEqual(
            json.loads(self.path.read_text(encoding="utf-8")), payload
        )

        manager.set_category_enabled("tea_food", True)
        raw = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(list(raw["categories"]), list(DEFAULT_CATEGORY_ORDER))
        self.assertEqual(raw["categories"]["tea_food"], {"enabled": True})
        self.assertEqual(raw["categories"][ADULT_CATEGORY_ID], {"enabled": True})
        self.assertEqual(
            raw["categories"]["royal"], {"enabled": True}
        )  # untouched categories are written with their defaults

    def test_selection_skips_disabled_messages_and_unavailable_categories(self) -> None:
        payload = make_payload(
            [
                {"id": "a1", "text": "A one", "category": "alpha", "enabled": True},
                {"id": "a2", "text": "A two", "category": "alpha", "enabled": True},
                {"id": "b1", "text": "B one", "category": "beta", "enabled": True},
                {"id": "c1", "text": "C one", "category": "gamma", "enabled": False},
                {"id": "d1", "text": "D one", "category": "delta", "enabled": False},
                {"id": "d2", "text": "D two", "category": "delta", "enabled": True},
            ],
            {"alpha": {"enabled": True}, "beta": {"enabled": False}, "gamma": {"enabled": True}, "delta": {"enabled": True}},
        )
        self.path.write_text(json.dumps(payload), encoding="utf-8")
        manager = self.fresh(seed=5)
        self.assertEqual([m["id"] for m in manager.selectable_messages], ["a1", "a2", "d2"])
        self.assertEqual(manager.enabled_count, 4)  # c1 and d1 are switched off
        self.assertEqual(manager.selectable_count, 3)
        picked = {manager.random_message()["id"] for _ in range(150)}
        self.assertEqual(picked, {"a1", "a2", "d2"})
        # Category switched off -> never returned, even when asked for explicitly.
        self.assertIsNone(manager.random_message(categories=["beta"]))
        # Category with only disabled messages -> skipped.
        self.assertIsNone(manager.random_message(categories=["gamma"]))
        self.assertEqual(
            {manager.random_message(categories=["alpha"])["id"] for _ in range(50)}, {"a1", "a2"}
        )
        # Unknown category -> None, not an error.
        self.assertIsNone(manager.random_message(categories=["nope"]))
        # Turning the disabled category on makes it available immediately.
        manager.set_category_enabled("beta", True)
        self.assertEqual(
            {manager.random_message(categories=["beta"])["id"] for _ in range(20)}, {"b1"}
        )

    def test_no_enabled_messages_anywhere_returns_none(self) -> None:
        small = make_payload(
            [
                {"id": "n1", "text": "واحدة", "category": "night_sleep", "enabled": True},
                {"id": "n2", "text": "اتنين", "category": "tea_food", "enabled": True},
            ]
        )
        self.path.write_text(json.dumps(small, ensure_ascii=False), encoding="utf-8")
        manager = self.fresh()
        manager.set_message_enabled("n1", False)
        manager.set_message_enabled("n2", False)
        self.assertEqual(manager.enabled_count, 0)
        self.assertEqual(manager.selectable_count, 0)
        self.assertIsNone(manager.random_message())
        self.assertIsNone(self.fresh().random_message())
        # Enabling one single message again is enough, even when it was the last shown.
        manager.set_message_enabled("n1", True)
        self.assertEqual(
            {manager.random_message(exclude_id="n1")["id"] for _ in range(10)},
            {"n1"},
        )

    def test_adult_messages_never_leak_into_other_categories(self) -> None:
        manager = self.fresh(seed=17)
        self.assertTrue(manager.set_category_enabled(ADULT_CATEGORY_ID, True))
        for category_id in DEFAULT_CATEGORY_ORDER:
            if category_id == ADULT_CATEGORY_ID:
                continue
            for _ in range(40):
                message = manager.random_message(categories=[category_id])
                self.assertEqual(message["category"], category_id)
                self.assertFalse(message["id"].startswith("adult_"))

        # With every other category off, only adult messages remain selectable.
        for category_id in DEFAULT_CATEGORY_ORDER:
            if category_id != ADULT_CATEGORY_ID:
                manager.set_category_enabled(category_id, False)
        self.assertEqual(
            {m["category"] for m in manager.selectable_messages}, {ADULT_CATEGORY_ID}
        )
        for _ in range(60):
            self.assertEqual(manager.random_message()["category"], ADULT_CATEGORY_ID)

        # Turning adult off again leaves nothing at all.
        manager.set_category_enabled(ADULT_CATEGORY_ID, False)
        self.assertIsNone(manager.random_message())
        self.assertEqual(manager.selectable_count, 0)

    def test_no_consecutive_repeats_and_single_message_behaviour(self) -> None:
        manager = self.fresh(seed=42)
        previous = None
        for _ in range(300):
            message = manager.random_message(exclude_id=previous)
            self.assertIsNotNone(message)
            self.assertNotEqual(message["id"], previous)
            previous = message["id"]

        small = make_payload(
            [
                {"id": "x1", "text": "واحد", "category": "tea_food", "enabled": True},
                {"id": "x2", "text": "اتنين", "category": "tea_food", "enabled": True},
            ]
        )
        self.path.write_text(json.dumps(small, ensure_ascii=False), encoding="utf-8")
        two = self.fresh(seed=1)
        previous = None
        for _ in range(30):
            message = two.random_message(exclude_id=previous)
            self.assertNotEqual(message["id"], previous)
            previous = message["id"]

        # Only one selectable message: it is still returned (better than nothing).
        two.set_message_enabled("x2", False)
        for _ in range(10):
            self.assertEqual(two.random_message(exclude_id="x1")["id"], "x1")

    def test_selection_reacts_to_live_changes_without_reload(self) -> None:
        manager = self.fresh(seed=8)
        self.assertFalse(manager.category_enabled(ADULT_CATEGORY_ID))
        before = manager.selectable_count
        manager.set_category_enabled(ADULT_CATEGORY_ID, True)
        self.assertEqual(manager.selectable_count, before + manager.category_counts()[ADULT_CATEGORY_ID]["total"])
        manager.set_message_enabled("tea_001", False)
        self.assertEqual(manager.selectable_count, before + manager.category_counts()[ADULT_CATEGORY_ID]["total"] - 1)
        self.assertNotIn("tea_001", {m["id"] for m in manager.selectable_messages})
        manager.set_message_enabled("tea_001", True)
        self.assertIn("tea_001", {m["id"] for m in manager.selectable_messages})

    def test_saved_file_is_utf8_json_without_leftover_temp_files(self) -> None:
        manager = self.fresh()
        arabic_text = "رسالة عربية جديدة للحفظ"
        manager.add_message(arabic_text, "tea_food")
        raw = self.path.read_text(encoding="utf-8")
        self.assertIn(arabic_text, raw)  # stored as readable Arabic, not \u escapes
        parsed = json.loads(raw)
        self.assertEqual(parsed["version"], 2)
        self.assertEqual(parsed["messages"][-1]["text"], arabic_text)
        self.assertEqual(list(self.temp.glob("*.tmp")), [])
        self.assertEqual(sorted(p.name for p in self.temp.iterdir()), ["messages.json"])


if __name__ == "__main__":
    unittest.main()
