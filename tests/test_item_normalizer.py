import unittest

from app.catalog.item_normalizer import normalize_item


class NormalizeItemGarbledInputTests(unittest.TestCase):
    def test_garbled_name_below_clarify_score_triggers_reentry_not_silent_canonical_id(self):
        """'xqzwbjklp' scores under CLARIFY_SCORE (50) against every catalog key
        (verified empirically: best fuzz.ratio match tops out around 33). Before
        the fix this fell through to `return text.strip()`, silently minting the
        garbled text itself as a canonical_id — the item-normalization equivalent
        of the earlier no-op-save bug, except here it *does* write something: a
        brand-new, permanent duplicate line item in inventory_state that never
        merges with the real item."""
        result = normalize_item("xqzwbjklp")

        # Never a plain string (which _normalize_extracted_items would treat as
        # a ready-to-use canonical_id) — must be a clarification dict instead.
        self.assertIsInstance(result, dict)
        self.assertTrue(result.get("needs_clarification"))

        # No confident candidate exists for pure noise, so there must be
        # nothing to silently confirm into a canonical_id.
        self.assertEqual(result["options"], [])
        self.assertEqual(result["original_text"], "xqzwbjklp")

        # A resend/re-entry prompt must be present in all 5 supported languages.
        for lang in ("tamil", "hindi", "telugu", "kannada", "english"):
            question = result.get(f"question_{lang}")
            self.assertTrue(question, f"missing question_{lang}")
            self.assertIn("xqzwbjklp", question)

    def test_garbled_name_clarification_is_unresolvable_to_any_canonical_id(self):
        """Downstream, resolve_clarification() must never turn this dict's empty
        options into a canonical_id — confirms the non-negotiable constraint
        holds even if a caller blindly tries to resolve a numeric/affirmative
        reply against it."""
        from app.catalog.item_normalizer import resolve_clarification

        result = normalize_item("xqzwbjklp")
        for reply in ("1", "2", "yes", "ok", "xqzwbjklp"):
            self.assertIsNone(resolve_clarification(reply, result["options"]))

    def test_garbled_name_through_normalize_extracted_items_sets_no_canonical_id(self):
        """Integration check through the actual consumer in message_processor:
        an item with a garbled name must come back with canonical_id=None and
        be surfaced in clarifications_needed, never silently normalized."""
        from app.services.message_processor import _normalize_extracted_items

        extracted_data = {"items": [{"name": "xqzwbjklp", "quantity": 5, "unit": "kg"}]}
        clarifications_needed = _normalize_extracted_items(extracted_data)

        self.assertEqual(len(clarifications_needed), 1)
        item = extracted_data["items"][0]
        self.assertIsNone(item["canonical_id"])
        self.assertTrue(item["needs_clarification"])


if __name__ == "__main__":
    unittest.main()
