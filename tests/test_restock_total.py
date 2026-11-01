import re
import unittest
from unittest.mock import patch

from app.services.formatters import build_compound_confirmation_text, build_confirmation_text
from app.storage.database import restocked_qty

_RICE_20 = {"items": [{"canonical_id": "rice", "quantity": 20, "unit": "kg"}]}
_LEVELS = {"rice": {"estimated_qty": 5.0, "qty_unit": "kg"}}
_EXPECTED_LINE = {
    "tamil": "- அரிசி: 5 + 20 = 25 கிலோ",
    "hindi": "- चावल: 5 + 20 = 25 किलो",
    "telugu": "- బియ్యం: 5 + 20 = 25 కిలో",
    "kannada": "- ಅಕ್ಕಿ: 5 + 20 = 25 ಕಿಲೋ",
    "english": "- Rice: 5 + 20 = 25 kg",
}


class RestockTotalTextTests(unittest.TestCase):
    def test_restock_line_shows_resulting_total_in_all_languages(self):
        for language, expected in _EXPECTED_LINE.items():
            with self.subTest(language=language):
                text = build_confirmation_text(event_type="restock", extracted_data=_RICE_20, language=language, stock_levels=_LEVELS)
                self.assertIn(expected, text.splitlines())

    def test_indic_confirmations_contain_no_latin_letters(self):
        for language in ("tamil", "hindi", "telugu", "kannada"):
            with self.subTest(language=language):
                text = build_confirmation_text(event_type="restock", extracted_data=_RICE_20, language=language, stock_levels=_LEVELS)
                self.assertIsNone(re.search(r"[A-Za-z]", text), text)

    def test_no_known_stock_shows_arrival_only(self):
        text = build_confirmation_text(event_type="restock", extracted_data=_RICE_20, language="english", stock_levels={})
        self.assertIn("- Rice: 20 kg", text)
        self.assertNotIn("+", text)

    def test_different_unit_shows_arrival_only_like_the_projection(self):
        levels = {"rice": {"estimated_qty": 5.0, "qty_unit": "bag"}}
        text = build_confirmation_text(event_type="restock", extracted_data=_RICE_20, language="english", stock_levels=levels)
        self.assertIn("- Rice: 20 kg", text)
        self.assertEqual(restocked_qty(5.0, "bag", 20, "kg"), 20)

    def test_sales_never_show_a_sum(self):
        text = build_confirmation_text(event_type="sale", extracted_data=_RICE_20, language="english", stock_levels=_LEVELS)
        self.assertNotIn("+", text)

    def test_compound_restock_entry_shows_total(self):
        events = [{"event_type": "restock", "extracted_data": _RICE_20}, {"event_type": "sale", "extracted_data": {"items": [{"canonical_id": "sugar", "quantity": 1, "unit": "kg"}]}}]
        text = build_compound_confirmation_text(events=events, language="tamil", stock_levels=_LEVELS)
        self.assertIn(_EXPECTED_LINE["tamil"], text.splitlines())


class RestockTotalPipelineTests(unittest.TestCase):
    def setUp(self):
        from app.storage.state_store import pending_confirmation_store, pending_store
        self.stores = (pending_store, pending_confirmation_store)
        self._orig = [s.use_database for s in self.stores]
        for s in self.stores:
            s.use_database, s.data = False, {}

    def tearDown(self):
        for s, orig in zip(self.stores, self._orig):
            s.use_database, s.data = orig, {}

    @patch("app.services.message_processor.query_stock_levels", return_value=_LEVELS)
    @patch("app.services.message_processor.groq_client")
    def test_confirmation_looks_up_current_stock_once(self, mock_groq, mock_levels):
        from types import SimpleNamespace

        from app.services.message_processor import process_business_message

        def resp(content):
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])
        mock_groq.chat.completions.create.side_effect = [resp("restock"), resp('{"extracted_data": {"items": [{"name": "rice", "quantity": 20, "unit": "kg"}]}}')]
        result = process_business_message("rice 20 kg came", "919000000001")
        self.assertIn("- Rice: 5 + 20 = 25 kg", result["confirmation_text"])
        mock_levels.assert_called_once_with("919000000001", ["rice"])

    @patch("app.services.message_processor.query_stock_levels", side_effect=RuntimeError("db down"))
    @patch("app.services.message_processor.groq_client")
    def test_lookup_failure_still_stages_confirmation(self, mock_groq, _levels):
        from types import SimpleNamespace

        from app.services.message_processor import process_business_message

        def resp(content):
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])
        mock_groq.chat.completions.create.side_effect = [resp("restock"), resp('{"extracted_data": {"items": [{"name": "rice", "quantity": 20, "unit": "kg"}]}}')]
        result = process_business_message("rice 20 kg came", "919000000001")
        self.assertTrue(result["needs_confirmation"])
        self.assertIn("- Rice: 20 kg", result["confirmation_text"])


if __name__ == "__main__":
    unittest.main()
