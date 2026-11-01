"""Offline checks on tests/eval/messages.jsonl (the live run is tests/eval/run_eval.py)."""
import json
import unittest
from collections import Counter
from pathlib import Path

from app.catalog.item_normalizer import ITEM_CATALOG

DATASET = Path(__file__).parent / "eval" / "messages.jsonl"
INTENTS = {"sale", "restock", "udhaar_given", "udhaar_collected", "greeting", "unknown", "compound"}


class EvalDatasetTests(unittest.TestCase):
    def setUp(self):
        with DATASET.open(encoding="utf-8") as f:
            self.cases = [json.loads(line) for line in f if line.strip()]

    def test_shape_and_coverage(self):
        self.assertEqual(len(self.cases), 40)
        self.assertEqual(len({c["id"] for c in self.cases}), 40)
        self.assertEqual({c["expected_intent"] for c in self.cases}, INTENTS)
        self.assertEqual(set(Counter(c["language"] for c in self.cases)), {"tamil", "hindi", "telugu", "kannada", "english"})

    def test_expected_entities_are_well_formed(self):
        for case in self.cases:
            with self.subTest(id=case["id"]):
                needs_events = case["expected_intent"] not in {"greeting", "unknown"}
                self.assertEqual(bool(case["expected_events"]), needs_events)
                for event in case["expected_events"]:
                    for item in event.get("items", []):
                        self.assertIn(item["item"], ITEM_CATALOG)
                        self.assertIsInstance(item["quantity"], (int, float))
                    if "party_name" in event:
                        self.assertIsInstance(event["party_name"], list)


if __name__ == "__main__":
    unittest.main()
