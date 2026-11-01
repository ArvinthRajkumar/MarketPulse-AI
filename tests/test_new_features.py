"""
Tests for: sanitize_output, audio magic-byte validation, format_reorder_suggestions,
forecast_service.get_reorder_suggestions, and server rate-limiting.
"""
from __future__ import annotations

import unittest
from datetime import datetime, timezone
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from app.server import app
from app.services.audio_utils import _is_valid_audio_content
from app.services.forecast_service import get_reorder_suggestions
from app.services.formatters import format_reorder_suggestions
from app.utils.input_utils import sanitize_output


# ---------------------------------------------------------------------------
# sanitize_output
# ---------------------------------------------------------------------------

class SanitizeOutputTests(unittest.TestCase):
    def test_passes_clean_text_through_unchanged(self):
        text = "சரி அண்ணா, பதிவு பண்ணிட்டேன்! ✓"
        self.assertEqual(sanitize_output(text), text)

    def test_strips_traceback_header(self):
        text = "Traceback (most recent call last):\n  File \"app.py\", line 42\nOops"
        result = sanitize_output(text)
        self.assertNotIn("Traceback", result)
        self.assertNotIn("line 42", result)

    def test_strips_exception_strings(self):
        text = "There was a ValueError: invalid literal"
        result = sanitize_output(text)
        self.assertNotIn("ValueError", result)

    def test_strips_env_var_leak(self):
        text = "Config: DATABASE_URL=postgres://user:pass@host/db"
        result = sanitize_output(text)
        self.assertNotIn("DATABASE_URL=postgres", result)

    def test_strips_psycopg_reference(self):
        text = "psycopg connection error occurred"
        result = sanitize_output(text)
        self.assertNotIn("psycopg", result)

    def test_truncates_to_max_length(self):
        long_text = "a" * 2000
        self.assertLessEqual(len(sanitize_output(long_text)), 1000)

    def test_empty_string_returns_empty(self):
        self.assertEqual(sanitize_output(""), "")

    def test_none_input_returns_none(self):
        self.assertIsNone(sanitize_output(None))


# ---------------------------------------------------------------------------
# Audio magic-byte validation
# ---------------------------------------------------------------------------

class AudioMagicBytesTests(unittest.TestCase):
    def test_ogg_magic_bytes_accepted(self):
        self.assertTrue(_is_valid_audio_content(b"OggS" + b"\x00" * 100))

    def test_mp3_ff_fb_accepted(self):
        self.assertTrue(_is_valid_audio_content(b"\xff\xfb" + b"\x00" * 100))

    def test_mp3_id3_accepted(self):
        self.assertTrue(_is_valid_audio_content(b"ID3" + b"\x00" * 100))

    def test_wav_riff_accepted(self):
        self.assertTrue(_is_valid_audio_content(b"RIFF" + b"\x00" * 100))

    def test_flac_accepted(self):
        self.assertTrue(_is_valid_audio_content(b"fLaC" + b"\x00" * 100))

    def test_unknown_bytes_rejected(self):
        self.assertFalse(_is_valid_audio_content(b"\x00\x01\x02\x03" + b"\x00" * 100))

    def test_too_short_rejected(self):
        self.assertFalse(_is_valid_audio_content(b"Ogg"))

    def test_empty_bytes_rejected(self):
        self.assertFalse(_is_valid_audio_content(b""))


# ---------------------------------------------------------------------------
# format_reorder_suggestions
# ---------------------------------------------------------------------------

class FormatReorderSuggestionsTests(unittest.TestCase):
    def _make_suggestion(self, item_id="rice", qty=50.0, unit="kg", days_remaining=3):
        return {
            "item_id": item_id,
            "qty_unit": unit,
            "current_qty": 2.0,
            "days_remaining": days_remaining,
            "reorder_qty": qty,
            "method": "avg_consumption",
        }

    def test_empty_suggestions_returns_all_good_message_in_english(self):
        result = format_reorder_suggestions([], "english")
        self.assertIn("Nothing needs to be ordered", result)

    def test_empty_suggestions_in_tamil_returns_tamil_message(self):
        result = format_reorder_suggestions([], "tamil")
        self.assertIn("ஆர்டர் ஏதும் வேண்டாம்", result)

    def test_empty_suggestions_in_hindi_returns_hindi_message(self):
        result = format_reorder_suggestions([], "hindi")
        self.assertIn("ऑर्डर करने की जरूरत नहीं", result)

    def test_suggestions_include_item_name_and_qty_in_english(self):
        suggestions = [self._make_suggestion("rice", qty=50.0, unit="kg")]
        result = format_reorder_suggestions(suggestions, "english")
        self.assertIn("Rice", result)
        self.assertIn("50", result)
        self.assertIn("kg", result)
        self.assertIn("needed", result)

    def test_suggestions_header_is_in_tamil(self):
        suggestions = [self._make_suggestion("rice", qty=20.0, unit="kg")]
        result = format_reorder_suggestions(suggestions, "tamil")
        self.assertIn("இந்த வாரம் ஆர்டர் பண்ணுங்க", result)
        self.assertIn("தேவை", result)

    def test_suggestions_header_is_in_kannada(self):
        suggestions = [self._make_suggestion("rice", qty=20.0, unit="kg")]
        result = format_reorder_suggestions(suggestions, "kannada")
        self.assertIn("ಈ ವಾರ", result)

    def test_footer_shows_total_count_in_english(self):
        suggestions = [self._make_suggestion("rice"), self._make_suggestion("sugar", qty=10.0, unit="kg")]
        result = format_reorder_suggestions(suggestions, "english")
        self.assertIn("Total 2 items", result)


# ---------------------------------------------------------------------------
# forecast_service.get_reorder_suggestions
# ---------------------------------------------------------------------------

class GetReorderSuggestionsTests(unittest.TestCase):
    def test_returns_empty_list_when_no_low_stock_items(self):
        inventory = [
            {"item_normalised": "rice", "status": "in_stock", "estimated_qty": 50.0,
             "qty_unit": "kg", "estimated_days_remaining": 30, "avg_daily_consumption": 1.5}
        ]
        with patch("app.services.forecast_service.query_inventory", return_value=inventory), \
             patch("app.services.forecast_service.query_item_daily_sales", return_value=[]):
            result = get_reorder_suggestions("919999999999")
        self.assertEqual(result, [])

    def test_returns_suggestion_for_low_stock_item(self):
        inventory = [
            {"item_normalised": "rice", "status": "low_stock", "estimated_qty": 2.0,
             "qty_unit": "kg", "estimated_days_remaining": 2, "avg_daily_consumption": 2.0}
        ]
        with patch("app.services.forecast_service.query_inventory", return_value=inventory), \
             patch("app.services.forecast_service.query_item_daily_sales", return_value=[]):
            result = get_reorder_suggestions("919999999999")
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["item_id"], "rice")
        self.assertGreater(result[0]["reorder_qty"], 0)
        self.assertEqual(result[0]["method"], "avg_consumption")

    def test_returns_suggestion_for_stockout_item(self):
        inventory = [
            {"item_normalised": "sugar", "status": "stockout", "estimated_qty": 0.0,
             "qty_unit": "kg", "estimated_days_remaining": 0, "avg_daily_consumption": 1.0}
        ]
        with patch("app.services.forecast_service.query_inventory", return_value=inventory), \
             patch("app.services.forecast_service.query_item_daily_sales", return_value=[]):
            result = get_reorder_suggestions("919999999999")
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["item_id"], "sugar")

    def test_uses_avg_consumption_fallback_when_insufficient_sales_data(self):
        inventory = [
            {"item_normalised": "oil", "status": "low_stock", "estimated_qty": 1.0,
             "qty_unit": "litre", "estimated_days_remaining": 3, "avg_daily_consumption": 3.0}
        ]
        # Only 5 data points — below 14 threshold
        sales = [{"ds": f"2026-03-{i:02d}", "y": 3.0} for i in range(1, 6)]
        with patch("app.services.forecast_service.query_inventory", return_value=inventory), \
             patch("app.services.forecast_service.query_item_daily_sales", return_value=sales):
            result = get_reorder_suggestions("919999999999")
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["method"], "avg_consumption")

    def test_returns_empty_list_on_db_error(self):
        with patch("app.services.forecast_service.query_inventory", side_effect=Exception("DB down")):
            result = get_reorder_suggestions("919999999999")
        self.assertEqual(result, [])

    def test_reorder_qty_rounds_to_one_decimal(self):
        inventory = [
            {"item_normalised": "biscuit", "status": "low_stock", "estimated_qty": 1.0,
             "qty_unit": "pkt", "estimated_days_remaining": 1, "avg_daily_consumption": 1.333}
        ]
        with patch("app.services.forecast_service.query_inventory", return_value=inventory), \
             patch("app.services.forecast_service.query_item_daily_sales", return_value=[]):
            result = get_reorder_suggestions("919999999999")
        # 30 days of need (1.333 * 30 = 39.99) minus the 1.0 already on the shelf
        self.assertEqual(result[0]["reorder_qty"], round(1.333 * 30 - 1.0, 1))


# ---------------------------------------------------------------------------
# Server: rate limiting
# ---------------------------------------------------------------------------

def _webhook_payload(message_id="wamid-rl", body="test message"):
    return {
        "entry": [{
            "changes": [{
                "value": {
                    "messages": [{
                        "id": message_id,
                        "from": "919999999999",
                        "timestamp": str(int(datetime.now(timezone.utc).timestamp())),
                        "type": "text",
                        "text": {"body": body},
                    }]
                }
            }]
        }]
    }


class ServerRateLimitTests(unittest.TestCase):
    def test_rate_limited_request_sends_tamil_rejection_and_does_not_process(self):
        payload = _webhook_payload()
        with patch("app.server.processed_store.load"), patch("app.server.init_db"), patch("app.server.cleanup_stale_pending_states", return_value=0):
            with TestClient(app) as client:
                with patch("app.server.verify_webhook_signature", return_value=True), \
                     patch("app.server.processed_store.reserve", return_value=True), \
                     patch("app.server.processed_store.mark_processed") as mock_mark, \
                     patch("app.server.is_rate_limited", return_value=True) as mock_rl, \
                     patch("app.server.query_store_last_language", return_value=None), \
                     patch("app.server.process_business_message") as mock_process, \
                     patch("app.server.send_whatsapp_message", new=AsyncMock()) as mock_send:
                    response = client.post("/webhook", json=payload)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok", "rate_limited": True})
        mock_rl.assert_called_once_with("919999999999")
        mock_process.assert_not_called()
        mock_mark.assert_called_once_with("wamid-rl")
        # Tamil rate-limit message must be sent
        args = mock_send.call_args
        self.assertIn("சற்று நேரம்", args[0][1])

    def test_non_rate_limited_request_proceeds_normally(self):
        payload = _webhook_payload(message_id="wamid-ok")
        result = {"ai_reply": "சரி!", "language": "tamil"}
        with patch("app.server.processed_store.load"), patch("app.server.init_db"), patch("app.server.cleanup_stale_pending_states", return_value=0):
            with TestClient(app) as client:
                with patch("app.server.verify_webhook_signature", return_value=True), \
                     patch("app.server.processed_store.reserve", return_value=True), \
                     patch("app.server.processed_store.mark_processed"), \
                     patch("app.server.is_rate_limited", return_value=False), \
                     patch("app.server.process_business_message", return_value=result), \
                     patch("app.server.send_whatsapp_message", new=AsyncMock()) as mock_send:
                    response = client.post("/webhook", json=payload)
        self.assertEqual(response.status_code, 200)
        mock_send.assert_awaited_once()


if __name__ == "__main__":
    unittest.main()
