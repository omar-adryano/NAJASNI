"""Message library loader, editor and random selector (Phase 2).

The library lives in a single local JSON file (``data/messages.json`` by
default) with this envelope::

    {
      "version": 2,
      "categories": {"tea_food": {"enabled": true}, "adult": {"enabled": false}},
      "messages": [
        {"id": "tea_001", "text": "...", "category": "tea_food", "enabled": true, "sound_id": null}
      ]
    }

Phase 1 files (a plain list of messages, or an object with only ``messages``)
are still accepted.  Missing category switches fall back to their documented
defaults (every category on except the optional ``adult`` category).

Selection is intentionally simple: :meth:`MessageManager.random_message`
builds its candidate pool from live in-memory state on every call, so toggling
a message or a whole category takes effect on the very next notification,
even while the scheduler is running.  The scheduler knows nothing about
categories, messages or the adult switch — it only asks for the next message.
"""

from __future__ import annotations

import copy
import json
import logging
import os
import random
import re
import tempfile
from pathlib import Path
from typing import Any, Iterable, Optional

from spidy.core.default_messages import (
    ADULT_CATEGORY_IDS,
    CATEGORY_DEFINITIONS,
    DEFAULT_CATEGORY_ORDER,
    DEFAULT_LIBRARY_VERSION,
    default_category_states,
    default_messages,
)
from spidy.utils import paths

logger = logging.getLogger(__name__)

MAX_MESSAGE_LENGTH = 800
MAX_MESSAGE_ID_LENGTH = 64
MAX_SOUND_ID_LENGTH = 120
AUTO_CATEGORY_FALLBACK = "general"

_MESSAGE_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*$")

# Used only when data/messages.json is missing or unreadable beyond repair.
# These neutral Phase 1 messages keep test notifications working no matter what.
FALLBACK_MESSAGES: list[dict[str, Any]] = [
    {
        "id": "fallback-001",
        "text": "Take a moment to breathe. You're doing better than you think. 🌿",
        "category": "test",
        "enabled": True,
    },
    {
        "id": "fallback-002",
        "text": "خطوة صغيرة كل يوم تصنع فرقًا. تابع بهدوء. ✨",
        "category": "test",
        "enabled": True,
    },
    {
        "id": "fallback-003",
        "text": "Hydration check — drink some water. 💧",
        "category": "test",
        "enabled": True,
    },
    {
        "id": "fallback-004",
        "text": "لحظة واحدة من الهدوء قد تغيّر يومك بالكامل. 🌙",
        "category": "test",
        "enabled": True,
    },
]

_UNSET = object()


class MessageError(RuntimeError):
    """Raised when a message library change is invalid or cannot be saved."""


# ------------------------------------------------------------------ helpers
def is_valid_message_id(value: Any) -> bool:
    """Return True for a safe, unique-key style message id."""
    if not isinstance(value, str):
        return False
    candidate = value.strip()
    return (
        0 < len(candidate) <= MAX_MESSAGE_ID_LENGTH
        and bool(_MESSAGE_ID_PATTERN.match(candidate))
    )


def validate_message_id(value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        raise MessageError("Message id cannot be empty.")
    candidate = value.strip()
    if not is_valid_message_id(candidate):
        raise MessageError(
            "Message id must start with a letter or number and use only letters, "
            "numbers, dashes or underscores (up to 64 characters)."
        )
    return candidate


def default_category_enabled(category_id: str) -> bool:
    """Documented default switch for a category (adult is off by default)."""
    if category_id in ADULT_CATEGORY_IDS:
        return False
    return True


def _definition_map() -> dict[str, dict[str, Any]]:
    return {
        item[0]: {
            "id": item[0],
            "title": item[1],
            "title_ar": item[2],
            "description": item[3],
            "adult": bool(item[4]),
            "default_enabled": bool(item[5]),
        }
        for item in CATEGORY_DEFINITIONS
    }


_CATEGORY_DEFINITIONS = _definition_map()


class MessageManager:
    """Loads, edits and persists the local message library."""

    def __init__(
        self,
        path: Optional[str | Path] = None,
        *,
        rng: Optional[random.Random] = None,
    ) -> None:
        self._path = Path(path) if path is not None else paths.messages_file()
        self._rng = rng or random.Random()
        self._messages: list[dict[str, Any]] = []
        self._category_enabled: dict[str, bool] = {}
        self._load_error: Optional[str] = None
        self.load()

    # ------------------------------------------------------------------ io
    @property
    def path(self) -> Path:
        return self._path

    @property
    def load_error(self) -> Optional[str]:
        return self._load_error

    def load(self) -> None:
        """Load the library, falling back safely on missing or broken files."""
        self._load_error = None
        if not self._path.exists():
            self._load_error = f"Message file not found: {self._path}"
            logger.warning("%s; using built-in fallback messages.", self._load_error)
            self._use_fallback()
            return

        try:
            payload = json.loads(self._path.read_text(encoding="utf-8"))
            parsed, category_states, had_items = self._parse_payload(payload)
        except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
            self._load_error = str(exc)
            logger.warning("Message library is unreadable; using built-in fallback messages: %s", exc)
            self._backup_corrupt_file()
            self._use_fallback()
            return

        if not parsed and had_items:
            self._load_error = "Message library contains no valid entries."
            logger.warning("%s; using built-in fallback messages.", self._load_error)
            self._backup_corrupt_file()
            self._use_fallback()
            return

        # An explicitly empty list is a valid (if unusual) library: the user
        # deleted every message.  It must survive a restart as-is.
        self._messages = parsed
        self._category_enabled = category_states

    def _use_fallback(self) -> None:
        self._messages = copy.deepcopy(FALLBACK_MESSAGES)
        self._category_enabled = {}

    def _backup_corrupt_file(self) -> None:
        """Keep a copy of an unreadable library so a later save cannot destroy it."""
        backup = self._path.with_name(self._path.stem + ".corrupt.json")
        try:
            if self._path.exists():
                os.replace(self._path, backup)
        except OSError:
            try:
                backup.write_bytes(self._path.read_bytes())
            except OSError:
                pass

    def _parse_payload(
        self, payload: Any
    ) -> tuple[list[dict[str, Any]], dict[str, bool], bool]:
        """Return ``(messages, category_states, had_raw_items)``."""
        category_states: dict[str, bool] = {}
        if isinstance(payload, list):
            raw_items = payload
        elif isinstance(payload, dict) and isinstance(payload.get("messages"), list):
            raw_items = payload["messages"]
            raw_categories = payload.get("categories")
            if isinstance(raw_categories, dict):
                for key, value in raw_categories.items():
                    if not isinstance(key, str) or not key.strip():
                        continue
                    if isinstance(value, bool):
                        category_states[key.strip()] = value
                    elif isinstance(value, dict) and isinstance(value.get("enabled"), bool):
                        category_states[key.strip()] = value["enabled"]
        else:
            raise ValueError("Expected a list or an object with a 'messages' list.")

        result: list[dict[str, Any]] = []
        used_ids: set[str] = set()
        auto_index = 0
        had_items = bool(raw_items)

        for item in raw_items:
            if isinstance(item, str):
                raw: dict[str, Any] = {"text": item}
            elif isinstance(item, dict):
                raw = item
            else:
                continue

            text = raw.get("text")
            if not isinstance(text, str):
                continue
            text = text.strip()
            if not text:
                continue
            if len(text) > MAX_MESSAGE_LENGTH:
                text = text[: MAX_MESSAGE_LENGTH - 1].rstrip() + "…"

            auto_index += 1
            category = raw.get("category")
            if not isinstance(category, str) or not category.strip():
                category = AUTO_CATEGORY_FALLBACK
            enabled = raw.get("enabled", True)
            if not isinstance(enabled, bool):
                enabled = True

            raw_id = raw.get("id")
            if is_valid_message_id(raw_id):
                message_id = raw_id.strip()
            else:
                message_id = f"message-{auto_index:03d}"
            base_id = message_id
            suffix = 2
            while message_id in used_ids:
                message_id = f"{base_id}-{suffix}"
                suffix += 1
            used_ids.add(message_id)

            raw_sound = raw.get("sound_id")
            if isinstance(raw_sound, str) and raw_sound.strip():
                sound_id: Optional[str] = raw_sound.strip()[:MAX_SOUND_ID_LENGTH]
            else:
                sound_id = None

            # Preserve extra fields (for example future audio metadata).
            entry = copy.deepcopy(raw)
            entry.update(
                {
                    "id": message_id,
                    "text": text,
                    "category": category.strip(),
                    "enabled": enabled,
                    "sound_id": sound_id,
                }
            )
            result.append(entry)

        return result, category_states, had_items

    def _all_category_ids(self, messages: Iterable[dict[str, Any]]) -> list[str]:
        ordered = list(DEFAULT_CATEGORY_ORDER)
        for message in messages:
            category = message.get("category", AUTO_CATEGORY_FALLBACK)
            if category not in ordered:
                ordered.append(category)
        return ordered

    def _build_payload(
        self, messages: list[dict[str, Any]], category_states: dict[str, bool]
    ) -> dict[str, Any]:
        category_ids = self._all_category_ids(messages)
        return {
            "version": DEFAULT_LIBRARY_VERSION,
            "categories": {
                category_id: {
                    "enabled": category_states.get(
                        category_id, default_category_enabled(category_id)
                    )
                }
                for category_id in category_ids
            },
            "messages": copy.deepcopy(messages),
        }

    def _write_to_disk(self, payload: dict[str, Any]) -> None:
        """Atomically write the library; raises MessageError on failure."""
        tmp_name: Optional[str] = None
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp_name = tempfile.mkstemp(
                prefix=self._path.name + ".", suffix=".tmp", dir=str(self._path.parent)
            )
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
                json.dump(payload, handle, ensure_ascii=False, indent=2)
                handle.write("\n")
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp_name, self._path)
            tmp_name = None
        except OSError as exc:
            raise MessageError(f"Could not save the message library: {exc}") from exc
        finally:
            if tmp_name:
                try:
                    os.unlink(tmp_name)
                except OSError:
                    pass

    def _commit(
        self, messages: list[dict[str, Any]], category_states: dict[str, bool]
    ) -> None:
        """Persist a candidate state first; only then make it the live state."""
        payload = self._build_payload(messages, category_states)
        self._write_to_disk(payload)
        self._messages = messages
        self._category_enabled = category_states
        self._load_error = None

    # -------------------------------------------------------------- queries
    @property
    def messages(self) -> list[dict[str, Any]]:
        """All valid messages, including disabled ones."""
        return copy.deepcopy(self._messages)

    @property
    def enabled_messages(self) -> list[dict[str, Any]]:
        """Messages switched on individually (regardless of their category)."""
        return [copy.deepcopy(m) for m in self._messages if m.get("enabled", True)]

    @property
    def selectable_messages(self) -> list[dict[str, Any]]:
        """Messages that can actually be shown right now."""
        return [copy.deepcopy(m) for m in self._messages if self._is_selectable(m)]

    @property
    def total_count(self) -> int:
        return len(self._messages)

    @property
    def enabled_count(self) -> int:
        return sum(1 for m in self._messages if m.get("enabled", True))

    @property
    def selectable_count(self) -> int:
        return sum(1 for m in self._messages if self._is_selectable(m))

    def _is_selectable(self, message: dict[str, Any]) -> bool:
        return bool(message.get("enabled", True)) and self.category_enabled(
            message.get("category", AUTO_CATEGORY_FALLBACK)
        )

    def categories(self) -> list[str]:
        """Categories that currently have at least one message, in file order."""
        seen: list[str] = []
        for message in self._messages:
            category = message.get("category", AUTO_CATEGORY_FALLBACK)
            if category not in seen:
                seen.append(category)
        return seen

    def category_ids(self) -> list[str]:
        """Every built-in category plus any custom category present in the file."""
        return self._all_category_ids(self._messages)

    def category_default_enabled(self, category_id: str) -> bool:
        if category_id in _CATEGORY_DEFINITIONS:
            return bool(_CATEGORY_DEFINITIONS[category_id]["default_enabled"])
        return default_category_enabled(category_id)

    def category_enabled(self, category_id: str) -> bool:
        """True when the category switch is on (adult is off unless enabled)."""
        if category_id in self._category_enabled:
            return bool(self._category_enabled[category_id])
        return self.category_default_enabled(category_id)

    def category_states(self) -> dict[str, bool]:
        """Current on/off state of every known category, in display order."""
        return {category_id: self.category_enabled(category_id) for category_id in self.category_ids()}

    def category_counts(self) -> dict[str, dict[str, int]]:
        """Per-category total and individually-enabled message counts."""
        counts: dict[str, dict[str, int]] = {
            category_id: {"total": 0, "enabled": 0} for category_id in self.category_ids()
        }
        for message in self._messages:
            bucket = counts.setdefault(
                message.get("category", AUTO_CATEGORY_FALLBACK), {"total": 0, "enabled": 0}
            )
            bucket["total"] += 1
            if message.get("enabled", True):
                bucket["enabled"] += 1
        return counts

    def category_summaries(self) -> list[dict[str, Any]]:
        """Ordered display metadata + counts + switch state for every category."""
        counts = self.category_counts()
        summaries: list[dict[str, Any]] = []
        for category_id in self.category_ids():
            definition = _CATEGORY_DEFINITIONS.get(category_id)
            if definition is None:
                title = category_id.replace("_", " ").replace("-", " ").strip().title()
                title_ar = ""
                description = "Custom category from your library file."
                adult = category_id in ADULT_CATEGORY_IDS
            else:
                title = definition["title"]
                title_ar = definition["title_ar"]
                description = definition["description"]
                adult = bool(definition["adult"])
            bucket = counts.get(category_id, {"total": 0, "enabled": 0})
            summaries.append(
                {
                    "id": category_id,
                    "title": title,
                    "title_ar": title_ar,
                    "description": description,
                    "adult": adult,
                    "enabled": self.category_enabled(category_id),
                    "default_enabled": self.category_default_enabled(category_id),
                    "total": int(bucket["total"]),
                    "enabled_count": int(bucket["enabled"]),
                }
            )
        return summaries

    def get_message(self, message_id: str) -> Optional[dict[str, Any]]:
        for message in self._messages:
            if message.get("id") == message_id:
                return copy.deepcopy(message)
        return None

    def find_message(self, message_id: str) -> Optional[dict[str, Any]]:
        """Alias kept explicit for readers: returns a copy or ``None``."""
        return self.get_message(message_id)

    # ------------------------------------------------------------ selection
    def random_message(
        self,
        *,
        exclude_id: Optional[str] = None,
        categories: Optional[Iterable[str]] = None,
        rng: Optional[random.Random] = None,
    ) -> Optional[dict[str, Any]]:
        """Return a random selectable message, avoiding ``exclude_id`` when possible.

        A message is selectable only when it is enabled individually *and* its
        category switch is on.  The pool is rebuilt on every call, so library
        edits apply immediately even while the scheduler is running.
        """
        generator = rng or self._rng
        pool = [m for m in self._messages if self._is_selectable(m)]
        if categories is not None:
            allowed = set(categories)
            pool = [m for m in pool if m.get("category") in allowed]
        if not pool:
            return None

        if exclude_id is not None:
            without_previous = [m for m in pool if m.get("id") != exclude_id]
            if without_previous:
                pool = without_previous

        return copy.deepcopy(generator.choice(pool))

    # -------------------------------------------------------------- editing
    @staticmethod
    def _validated_text(text: Any) -> str:
        if not isinstance(text, str):
            raise MessageError("Message text must be text.")
        cleaned = " ".join(text.split())
        if not cleaned:
            raise MessageError("Message text cannot be empty.")
        if len(cleaned) > MAX_MESSAGE_LENGTH:
            raise MessageError(
                f"Message text cannot be longer than {MAX_MESSAGE_LENGTH} characters."
            )
        return cleaned

    def _validated_category(self, category: Any) -> str:
        if not isinstance(category, str) or not category.strip():
            raise MessageError("Choose a category for the message.")
        cleaned = category.strip()
        if cleaned not in self.category_ids():
            raise MessageError("Choose a valid category for the message.")
        return cleaned

    @staticmethod
    def _validated_bool(value: Any, name: str) -> bool:
        if not isinstance(value, bool):
            raise MessageError(f"{name} must be enabled or disabled.")
        return value

    @staticmethod
    def _validated_sound_id(value: Any) -> Optional[str]:
        if value is None:
            return None
        if not isinstance(value, str):
            raise MessageError("Sound id must be text or empty.")
        cleaned = value.strip()
        if not cleaned:
            return None
        if len(cleaned) > MAX_SOUND_ID_LENGTH:
            raise MessageError(f"Sound id cannot be longer than {MAX_SOUND_ID_LENGTH} characters.")
        return cleaned

    def _next_custom_id(self, existing_ids: set[str]) -> str:
        index = 1
        while True:
            candidate = f"custom_{index:03d}"
            if candidate not in existing_ids:
                return candidate
            index += 1

    def _index_of(self, message_id: str) -> int:
        for index, message in enumerate(self._messages):
            if message.get("id") == message_id:
                return index
        raise MessageError(f"Message not found: {message_id}")

    def add_message(
        self,
        text: str,
        category: str,
        *,
        enabled: bool = True,
        message_id: Optional[str] = None,
        sound_id: Optional[str] = None,
    ) -> dict[str, Any]:
        """Validate, persist and return a new custom message."""
        cleaned_text = self._validated_text(text)
        cleaned_category = self._validated_category(category)
        flag = self._validated_bool(enabled, "Message")
        cleaned_sound = self._validated_sound_id(sound_id)

        existing_ids = {str(m.get("id")) for m in self._messages}
        if message_id is None:
            new_id = self._next_custom_id(existing_ids)
        else:
            new_id = validate_message_id(message_id)
            if new_id in existing_ids:
                raise MessageError(f"A message with id '{new_id}' already exists.")

        entry: dict[str, Any] = {
            "id": new_id,
            "text": cleaned_text,
            "category": cleaned_category,
            "enabled": flag,
            "sound_id": cleaned_sound,
        }
        self._commit(copy.deepcopy(self._messages) + [entry], dict(self._category_enabled))
        return copy.deepcopy(entry)

    def update_message(
        self,
        message_id: str,
        text: Any = None,
        category: Any = None,
        enabled: Any = None,
        *,
        sound_id: Any = _UNSET,
    ) -> dict[str, Any]:
        """Edit an existing message. Unspecified fields keep their value."""
        index = self._index_of(message_id)
        messages = copy.deepcopy(self._messages)
        entry = messages[index]
        if text is not None:
            entry["text"] = self._validated_text(text)
        if category is not None:
            entry["category"] = self._validated_category(category)
        if enabled is not None:
            entry["enabled"] = self._validated_bool(enabled, "Message")
        if sound_id is not _UNSET:
            entry["sound_id"] = self._validated_sound_id(sound_id)
        self._commit(messages, dict(self._category_enabled))
        return copy.deepcopy(entry)

    def set_message_enabled(self, message_id: str, enabled: bool) -> dict[str, Any]:
        return self.update_message(message_id, enabled=self._validated_bool(enabled, "Message"))

    def delete_message(self, message_id: str) -> dict[str, Any]:
        """Remove a message and persist. Returns the removed entry."""
        index = self._index_of(message_id)
        messages = copy.deepcopy(self._messages)
        removed = messages.pop(index)
        self._commit(messages, dict(self._category_enabled))
        return removed

    def set_category_enabled(self, category_id: str, enabled: bool) -> bool:
        """Turn a whole category on or off and persist the preference."""
        if not isinstance(category_id, str) or category_id.strip() not in self.category_ids():
            raise MessageError(f"Unknown category: {category_id}")
        category_id = category_id.strip()
        flag = self._validated_bool(enabled, "Category")
        if self.category_enabled(category_id) == flag:
            return flag
        states = dict(self._category_enabled)
        states[category_id] = flag
        self._commit(copy.deepcopy(self._messages), states)
        return flag

    def restore_defaults(self) -> None:
        """Replace the library (and category switches) with the built-in defaults.

        Callers must ask the user for explicit confirmation first: this removes
        custom messages, edits and toggles.
        """
        self._commit(default_messages(), default_category_states())
