"""Regression tests for bugs found in the audit (processor, webhook, WhatsApp send)."""
from __future__ import annotations

import json
import logging
import unittest
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx
from fastapi.testclient import TestClient

from app.server import app
from app.services.message_processor import _parse_classification, confirm_pending_event, process_business_message
from app.services.whatsapp_utils import WhatsAppSendError, send_whatsapp_message
from app.storage.state_store import pending_confirmation_store, pending_store


def _groq(payload: str):
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=payload))])


def _extract(items, event_type="restock"):
    return _groq(json.dumps({"event_type": event_type, "extracted_data": {"items": items}}))


class _MemoryStores(unittest.TestCase):
    def setUp(self):
        self._orig = (pending_store.use_database, pending_confirmation_store.use_database)
        pending_store.use_database = False
        pending_confirmation_store.use_database = False
        pending_store.data = {}
        pending_confirmation_store.data = {}

    def tearDown(self):
        pending_store.data = {}
        pending_confirmation_store.data = {}
        pending_store.use_database, pending_confirmation_store.use_database = self._orig


@patch("app.services.message_processor.query_store_last_language", return_value="english")
@patch("app.storage.state_store.save_event")
@patch("app.services.message_processor.groq_client")
class ProcessorFixTests(_MemoryStores):
    def test_every_unresolved_item_is_asked_before_confirming(self, mock_groq, mock_save, _lang):
        mock_groq.chat.completions.create.side_effect = [
            _groq("restock"),
            _extract([{"name": "biskt", "quantity": 2, "unit": "pkt"}, {"name": "rice", "quantity": 5, "unit": "kg"}, {"name": "cheese", "quantity": 1, "unit": "pkt"}]),
        ]
        first = process_business_message("biskt 2, rice 5, cheese 1 came", "u1")
        self.assertTrue(first["needs_clarification"])
        second = process_business_message("1", "u1")
        self.assertTrue(second.get("needs_clarification"), "the second unresolved item must be asked too")
        third = process_business_message("1", "u1")
        self.assertTrue(third["needs_confirmation"])
        items = pending_confirmation_store.data["u1"]["events"][0]["extracted_data"]["items"]
        self.assertTrue(all(item["canonical_id"] for item in items))
        self.assertFalse(any("clarification" in item for item in items))
        mock_save.assert_not_called()

    def test_compound_items_need_clarification_too(self, mock_groq, mock_save, _lang):
        mock_groq.chat.completions.create.side_effect = [
            _groq("compound"),
            _groq(json.dumps({"events": [
                {"event_type": "restock", "extracted_data": {"items": [{"name": "rice", "quantity": 10, "unit": "kg"}]}},
                {"event_type": "sale", "extracted_data": {"items": [{"name": "biskt", "quantity": 2, "unit": "pkt"}]}},
            ]})),
        ]
        result = process_business_message("rice came, sold biskt", "u2")
        self.assertTrue(result["needs_clarification"])
        self.assertNotIn("u2", pending_confirmation_store.data)
        resolved = process_business_message("1", "u2")
        self.assertTrue(resolved["needs_confirmation"])
        self.assertEqual(resolved["event_type"], "compound")
        self.assertEqual(len(pending_confirmation_store.data["u2"]["events"]), 2)

    def test_double_confirm_saves_once(self, mock_groq, mock_save, _lang):
        pending_confirmation_store.data["u3"] = {"reply_language": "english", "input_language": "english", "raw_content": "x", "input_type": "text",
                                                 "events": [{"event_type": "restock", "extracted_data": {"items": [{"canonical_id": "rice", "quantity": 1}]}}]}
        self.assertTrue(confirm_pending_event("u3").get("trigger_low_stock_scan"))
        second = confirm_pending_event("u3")
        self.assertIn("pending", second["ai_reply"].lower())
        self.assertEqual(mock_save.call_count, 1)

    def test_typed_confirm_and_edit_work_like_buttons(self, mock_groq, mock_save, _lang):
        payload = {"reply_language": "tamil", "input_language": "tamil", "raw_content": "x", "input_type": "text",
                   "events": [{"event_type": "sale", "extracted_data": {"items": [{"canonical_id": "rice", "quantity": 1}]}}]}
        pending_confirmation_store.data["u4"] = dict(payload)
        self.assertIn("சேமி", process_business_message("உறுதி", "u4")["ai_reply"])
        pending_confirmation_store.data["u4"] = dict(payload)
        process_business_message("EDIT", "u4")
        self.assertNotIn("u4", pending_confirmation_store.data)
        self.assertEqual(mock_save.call_count, 1)
        mock_groq.chat.completions.create.assert_not_called()

    def test_extract_cannot_change_classified_event_type(self, mock_groq, mock_save, _lang):
        mock_groq.chat.completions.create.side_effect = [_groq("restock"), _extract([{"name": "rice", "quantity": 5}], event_type="unknown")]
        result = process_business_message("rice 5 kg came", "u5")
        self.assertEqual(result["event_type"], "restock")
        self.assertTrue(result["needs_confirmation"])

    def test_malformed_extraction_shapes_reprompt_instead_of_crashing(self, mock_groq, mock_save, _lang):
        for payload in ('["not", "a", "dict"]', '{"extracted_data": ["x"]}', '{"extracted_data": {"items": "rice"}}', '{"extracted_data": {"items": [1, null]}}'):
            with self.subTest(payload=payload):
                mock_groq.chat.completions.create.side_effect = [_groq("sale"), _groq(payload)]
                result = process_business_message("sold rice", "u6")
                self.assertNotIn("needs_confirmation", result)
                self.assertIn("resend", result["ai_reply"].lower())

    def test_old_single_event_pending_payload_still_confirms(self, mock_groq, mock_save, _lang):
        pending_confirmation_store.data["u7"] = {"reply_language": "english", "input_language": "english", "raw_content": "x", "input_type": "text",
                                                 "event_type": "restock", "extracted_data": {"items": [{"canonical_id": "rice", "quantity": 3}]}}
        result = confirm_pending_event("u7")
        self.assertEqual(result["event_type"], "restock")
        self.assertEqual(mock_save.call_args.kwargs["event_type"], "restock")


class ItemNormalizerWordMatchTests(unittest.TestCase):
    def test_short_keys_do_not_match_inside_other_words(self):
        from app.catalog.item_normalizer import normalize_item
        for text, wrong in (("toilet cleaner", "sunflower_oil"), ("mosquito coil", "sunflower_oil"), ("raisins", "mustard_seeds"), ("grains", "mustard_seeds"), ("brush", "bru_coffee")):
            with self.subTest(text=text):
                self.assertNotEqual(normalize_item(text), wrong)

    def test_whole_words_inside_phrases_still_match(self):
        from app.catalog.item_normalizer import normalize_item
        for text, expected in (("50 kilo maavu", "wheat_flour"), ("sunflower oil 1 litre", "sunflower_oil"), ("10 kg அரிசி", "rice"), ("Parle G biscuit", "parle_g_biscuit")):
            with self.subTest(text=text):
                self.assertEqual(normalize_item(text), expected)


class ClassificationParseTests(unittest.TestCase):
    def test_tolerates_punctuation_and_prefixes(self):
        self.assertEqual(_parse_classification("Sale."), "sale")
        self.assertEqual(_parse_classification("event_type: restock"), "restock")
        self.assertEqual(_parse_classification("  UDHAAR_GIVEN\n"), "udhaar_given")

    def test_other_and_garbage_are_unknown(self):
        for content in ("other", "", None, "I think this is a greeting"):
            self.assertEqual(_parse_classification(content), "unknown")


def _payload(*messages):
    return {"entry": [{"changes": [{"value": {"messages": list(messages)}}]}]}


def _text(message_id, body="rice", **extra):
    return {"id": message_id, "from": "919999999999", "timestamp": str(int(datetime.now(timezone.utc).timestamp())), "type": "text", "text": {"body": body}, **extra}


class WebhookFixTests(unittest.TestCase):
    def _client(self):
        return patch.multiple(
            "app.server",
            init_db=lambda: None,
            cleanup_stale_pending_states=lambda: 0,
            is_rate_limited=lambda _n: False,
            query_store_last_language=lambda _n: None,
            verify_webhook_signature=lambda _b, _s: True,
        )

    def test_batched_messages_are_all_processed(self):
        with self._client(), \
             patch("app.server.processed_store.reserve", return_value=True), \
             patch("app.server.processed_store.mark_processed") as mock_mark, \
             patch("app.server.process_business_message", return_value={"ai_reply": "ok"}) as mock_process, \
             patch("app.server.send_whatsapp_message", new=AsyncMock()):
            with TestClient(app) as client:
                response = client.post("/webhook", json=_payload(_text("w1", "rice"), _text("w2", "sugar")))
        self.assertEqual(response.status_code, 200)
        self.assertEqual([c.args[0] for c in mock_process.call_args_list], ["rice", "sugar"])
        self.assertEqual(mock_mark.call_count, 2)

    def test_message_without_sender_or_body_does_not_500(self):
        with self._client(), \
             patch("app.server.processed_store.reserve", return_value=True), \
             patch("app.server.processed_store.mark_processed"), \
             patch("app.server.process_business_message", return_value={"ai_reply": "ok"}) as mock_process, \
             patch("app.server.send_whatsapp_message", new=AsyncMock()):
            with TestClient(app) as client:
                no_from = client.post("/webhook", json=_payload({"id": "w3", "type": "text", "text": {"body": "x"}}))
                no_body = client.post("/webhook", json=_payload({"id": "w4", "from": "919999999999", "type": "text"}))
                not_json = client.post("/webhook", content=b"not json")
        self.assertEqual((no_from.status_code, no_body.status_code, not_json.status_code), (200, 200, 200))
        mock_process.assert_called_once_with("", "919999999999")

    def test_button_send_failure_falls_back_to_typed_titles(self):
        result = {"needs_confirmation": True, "confirmation_text": "Confirm this", "confirmation_buttons": [{"id": "a", "title": "உறுதி"}, {"id": "b", "title": "திருத்து"}]}
        with self._client(), \
             patch("app.server.processed_store.reserve", return_value=True), \
             patch("app.server.processed_store.mark_processed"), \
             patch("app.server.process_business_message", return_value=result), \
             patch("app.server.send_whatsapp_buttons", new=AsyncMock(side_effect=RuntimeError("boom"))), \
             patch("app.server.send_whatsapp_message", new=AsyncMock()) as mock_send:
            with TestClient(app) as client:
                client.post("/webhook", json=_payload(_text("w5")))
        self.assertIn("உறுதி / திருத்து", mock_send.call_args.args[1])

    def test_unknown_button_gets_localized_reply(self):
        message = {"id": "w6", "from": "919999999999", "timestamp": str(int(datetime.now(timezone.utc).timestamp())), "type": "interactive", "interactive": {"button_reply": {"id": "bogus"}}}
        with self._client(), \
             patch("app.server.processed_store.reserve", return_value=True), \
             patch("app.server.processed_store.mark_processed"), \
             patch("app.server.send_whatsapp_message", new=AsyncMock()) as mock_send:
            with TestClient(app) as client:
                client.post("/webhook", json=_payload(message))
        self.assertTrue(mock_send.call_args.args[1].startswith("மன்னிக்கவும்"))


class EndpointHardeningTests(unittest.TestCase):
    def test_non_object_json_bodies_get_400_not_500(self):
        with patch("app.server.init_db"), patch("app.server.cleanup_stale_pending_states", return_value=0), \
             patch("app.server.TEST_API_KEY", "k"), patch("app.server.ALERTS_API_KEY", "k"), patch("app.server.ENABLE_TEST_ENDPOINT", True):
            with TestClient(app) as client:
                for path in ("/test", "/internal/low-stock-alerts", "/internal/inventory-fragments"):
                    for body in (b"not json", b"[1, 2]"):
                        with self.subTest(path=path, body=body):
                            response = client.post(path, content=body, headers={"X-API-Key": "k", "Content-Type": "application/json"})
                            self.assertEqual(response.status_code, 400)


class WhatsAppSendErrorTests(unittest.IsolatedAsyncioTestCase):
    async def _send_with_response(self, status, body):
        response = httpx.Response(status, json=body, request=httpx.Request("POST", "https://graph.facebook.com"))
        with patch("httpx.AsyncClient.post", new=AsyncMock(return_value=response)):
            await send_whatsapp_message("919999999999", "hi")

    async def test_billing_error_is_critical_and_raised_with_code(self):
        body = {"error": {"code": 131042, "title": "Business eligibility payment issue", "error_data": {"details": "Message failed to send because there were one or more errors related to your payment method."}, "fbtrace_id": "abc"}}
        with self.assertLogs("marketpulse", level="CRITICAL") as logs, self.assertRaises(WhatsAppSendError) as ctx:
            await self._send_with_response(400, body)
        self.assertEqual(ctx.exception.code, 131042)
        self.assertIn("payment", logs.output[0])
        self.assertIn("131042", logs.output[0])

    async def test_other_errors_log_code_and_title(self):
        body = {"error": {"code": 131047, "title": "Re-engagement message"}}
        with self.assertLogs("marketpulse", level="ERROR") as logs, self.assertRaises(WhatsAppSendError):
            await self._send_with_response(400, body)
        self.assertTrue(any("131047" in line and "Re-engagement" in line for line in logs.output))
        self.assertFalse(any(line.startswith("CRITICAL") for line in logs.output))

    async def test_non_json_error_body_still_raises(self):
        response = httpx.Response(502, text="Bad gateway", request=httpx.Request("POST", "https://graph.facebook.com"))
        with patch("httpx.AsyncClient.post", new=AsyncMock(return_value=response)), self.assertRaises(WhatsAppSendError):
            await send_whatsapp_message("919999999999", "hi")


if __name__ == "__main__":
    logging.disable(logging.NOTSET)
    unittest.main()
