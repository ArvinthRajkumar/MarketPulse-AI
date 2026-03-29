import unittest
from unittest.mock import patch

from app.storage.state_store import ProcessedMessageStore


class ProcessedMessageStoreTests(unittest.TestCase):
    def test_reserve_and_mark_processed_prevent_duplicates(self):
        store = ProcessedMessageStore("processed.json", max_items=5)
        with patch.object(store, "save") as mock_save:
            self.assertTrue(store.reserve("wamid-1"))
            self.assertFalse(store.reserve("wamid-1"))

            store.mark_processed("wamid-1")

            self.assertIn("wamid-1", store.id_set)
            self.assertNotIn("wamid-1", store.inflight)
            self.assertFalse(store.reserve("wamid-1"))
            mock_save.assert_called_once()

    def test_mark_processed_appends_ids_in_order(self):
        store = ProcessedMessageStore("processed.json", max_items=5)
        with patch.object(store, "save"):
            store.reserve("wamid-1")
            store.mark_processed("wamid-1")
            store.reserve("wamid-2")
            store.mark_processed("wamid-2")

        self.assertEqual(store.ids, ["wamid-1", "wamid-2"])
        self.assertEqual(store.id_set, {"wamid-1", "wamid-2"})


if __name__ == "__main__":
    unittest.main()
