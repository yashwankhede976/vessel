"""Conversation memory: bounded, expiring, id-validated (defects D6/D7)."""
import uuid
from unittest import mock

from django.core.cache import cache
from django.test import SimpleTestCase, override_settings

from apps.decisions.services import conversation_store as store


class ConversationStoreTests(SimpleTestCase):
    def setUp(self):
        cache.clear()
        self.cid = str(uuid.uuid4())

    def test_round_trip_and_isolation_between_conversations(self):
        other = str(uuid.uuid4())
        a = store.load(self.cid)
        a["turns"].append({"role": "user", "content": "hi"})
        a["lane"] = {"origin": "Australia"}
        store.save(self.cid, a)
        self.assertEqual(store.load(self.cid)["lane"], {"origin": "Australia"})
        self.assertEqual(store.load(other), {"turns": [], "lane": None})

    def test_turns_are_trimmed_to_the_maximum(self):
        state = store.load(self.cid)
        state["turns"] = [{"role": "user", "content": str(i)} for i in range(store.MAX_TURNS + 15)]
        store.save(self.cid, state)
        turns = store.load(self.cid)["turns"]
        self.assertEqual(len(turns), store.MAX_TURNS)
        self.assertEqual(turns[-1]["content"], str(store.MAX_TURNS + 14))  # newest kept

    @override_settings(CHAT_CONVERSATION_TTL=60)
    def test_conversations_expire_after_the_ttl(self):
        import time as _time

        now = _time.time()
        with mock.patch("time.time", return_value=now):
            store.save(self.cid, {"turns": [{"role": "user", "content": "x"}], "lane": None})
            self.assertEqual(len(store.load(self.cid)["turns"]), 1)
        with mock.patch("time.time", return_value=now + 61):
            self.assertEqual(store.load(self.cid)["turns"], [])

    def test_reset_forgets_the_conversation(self):
        store.save(self.cid, {"turns": [{"role": "user", "content": "x"}], "lane": None})
        store.reset(self.cid)
        self.assertEqual(store.load(self.cid)["turns"], [])

    def test_only_uuids_are_valid_ids(self):
        good = str(uuid.uuid4())
        self.assertEqual(store.normalize_conversation_id(good.upper()), good)
        for bad in ("", "1", "admin", "not-a-uuid", None):
            with self.subTest(bad=bad):
                with self.assertRaises(store.InvalidConversationId):
                    store.normalize_conversation_id(bad)

    def test_state_is_not_kept_in_module_level_dicts(self):
        from apps.decisions.services import chatbot

        self.assertFalse(hasattr(chatbot, "_CONVERSATIONS"))
        self.assertFalse(hasattr(chatbot, "_LANES"))
