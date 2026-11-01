import unittest
from unittest.mock import patch

from app.storage.state_store import PendingClarificationStore, PendingConfirmationStore, ProcessedMessageStore


class PendingClarificationStoreTests(unittest.TestCase):
    def test_memory_store_round_trip(self):
        store = PendingClarificationStore(use_database=False)
        store.set("user-1", {"language": "english"})
        self.assertEqual(store.get("user-1"), {"language": "english"})
        store.delete("user-1")
        self.assertIsNone(store.get("user-1"))

    @patch("app.storage.state_store.delete_pending_clarification")
    @patch("app.storage.state_store.get_pending_clarification")
    @patch("app.storage.state_store.set_pending_clarification")
    def test_database_store_delegates_to_database_helpers(self, mock_set, mock_get, mock_delete):
        store = PendingClarificationStore(use_database=True)
        mock_get.return_value = {"language": "tamil"}
        store.set("user-2", {"language": "tamil"})
        result = store.get("user-2")
        store.delete("user-2")
        mock_set.assert_called_once_with("user-2", {"language": "tamil"})
        mock_get.assert_called_once_with("user-2")
        mock_delete.assert_called_once_with("user-2")
        self.assertEqual(result, {"language": "tamil"})


class PendingConfirmationStoreTests(unittest.TestCase):
    def test_memory_store_round_trip(self):
        store = PendingConfirmationStore(use_database=False)
        store.set("user-1", {"event_type": "restock"})
        self.assertEqual(store.get("user-1"), {"event_type": "restock"})
        store.delete("user-1")
        self.assertIsNone(store.get("user-1"))

    @patch("app.storage.state_store.delete_pending_confirmation")
    @patch("app.storage.state_store.get_pending_confirmation")
    @patch("app.storage.state_store.set_pending_confirmation")
    def test_database_store_delegates_to_database_helpers(self, mock_set, mock_get, mock_delete):
        store = PendingConfirmationStore(use_database=True)
        mock_get.return_value = {"event_type": "restock"}
        store.set("user-3", {"event_type": "restock"})
        result = store.get("user-3")
        store.delete("user-3")
        mock_set.assert_called_once_with("user-3", {"event_type": "restock"})
        mock_get.assert_called_once_with("user-3")
        mock_delete.assert_called_once_with("user-3")
        self.assertEqual(result, {"event_type": "restock"})


class ProcessedMessageStoreTests(unittest.TestCase):
    def test_reserve_and_mark_processed_prevent_duplicates_in_memory(self):
        store = ProcessedMessageStore(max_items=5, use_database=False)
        self.assertTrue(store.reserve("wamid-1"))
        self.assertFalse(store.reserve("wamid-1"))
        store.mark_processed("wamid-1")
        self.assertIn("wamid-1", store.processed)
        self.assertNotIn("wamid-1", store.inflight)
        self.assertFalse(store.reserve("wamid-1"))

    def test_mark_processed_appends_ids_in_order(self):
        store = ProcessedMessageStore(max_items=5, use_database=False)
        store.reserve("wamid-1")
        store.mark_processed("wamid-1")
        store.reserve("wamid-2")
        store.mark_processed("wamid-2")
        self.assertEqual(list(store.processed), ["wamid-1", "wamid-2"])

    def test_memory_store_evicts_oldest_beyond_max_items(self):
        store = ProcessedMessageStore(max_items=2, use_database=False)
        for message_id in ("a", "b", "c"):
            store.reserve(message_id)
            store.mark_processed(message_id)
        self.assertEqual(list(store.processed), ["b", "c"])
        self.assertTrue(store.reserve("a"))

    @patch("app.storage.state_store.release_processed_message")
    @patch("app.storage.state_store.mark_processed_message")
    @patch("app.storage.state_store.reserve_processed_message")
    def test_database_store_uses_shared_reservations(self, mock_reserve, mock_mark, mock_release):
        store = ProcessedMessageStore(use_database=True)
        mock_reserve.side_effect = [True, False]
        self.assertTrue(store.reserve("wamid-9"))
        self.assertFalse(store.reserve("wamid-9"))
        store.mark_processed("wamid-9")
        store.release("wamid-9")
        mock_reserve.assert_any_call("wamid-9")
        mock_mark.assert_called_once_with("wamid-9")
        mock_release.assert_called_once_with("wamid-9")


if __name__ == "__main__":
    unittest.main()
