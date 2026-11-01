"""Tests that pin the cost/latency properties of the message pipeline."""
from __future__ import annotations

import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import httpx

from app.core.config import groq_client
from app.services import audio_utils
from app.services.message_processor import process_business_message
from app.storage.state_store import pending_confirmation_store, pending_store


def _groq(payload: str):
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=payload))])


class LlmCallBudgetTests(unittest.TestCase):
    def setUp(self):
        self._orig = (pending_store.use_database, pending_confirmation_store.use_database)
        pending_store.use_database = pending_confirmation_store.use_database = False
        pending_store.data, pending_confirmation_store.data = {}, {}

    def tearDown(self):
        pending_store.use_database, pending_confirmation_store.use_database = self._orig
        pending_store.data, pending_confirmation_store.data = {}, {}

    @patch("app.services.message_processor.groq_client")
    def test_write_message_costs_two_calls_and_extraction_uses_json_mode(self, mock_groq):
        mock_groq.chat.completions.create.side_effect = [
            _groq("restock"),
            _groq(json.dumps({"extracted_data": {"items": [{"name": "rice", "quantity": 10, "unit": "kg"}]}})),
        ]
        result = process_business_message("rice 10 kg came, reply in tamil", "p1")
        self.assertTrue(result["needs_confirmation"])
        calls = mock_groq.chat.completions.create.call_args_list
        self.assertEqual(len(calls), 2)
        self.assertNotIn("response_format", calls[0].kwargs)
        self.assertEqual(calls[1].kwargs["response_format"], {"type": "json_object"})
        self.assertNotIn('"reply"', calls[1].kwargs["messages"][0]["content"])

    @patch("app.services.message_processor.query_inventory", return_value=[])
    @patch("app.services.message_processor.groq_client")
    def test_query_costs_one_call(self, mock_groq, _inv):
        mock_groq.chat.completions.create.return_value = _groq("stock_query")
        process_business_message("enna stock iruku", "p2")
        self.assertEqual(mock_groq.chat.completions.create.call_count, 1)

    def test_groq_client_has_bounded_timeout(self):
        if groq_client is None:
            self.skipTest("GROQ_API_KEY not set")
        self.assertLessEqual(groq_client.timeout, 10)
        self.assertEqual(groq_client.max_retries, 0)  # retries live in app/services/llm.py


class AudioDownloadCapTests(unittest.IsolatedAsyncioTestCase):
    async def _download(self, body: bytes):
        transport = httpx.MockTransport(lambda request: httpx.Response(200, content=body))
        async with httpx.AsyncClient(transport=transport) as client:
            return await audio_utils._download_capped(client, "https://example.com/a.ogg")

    async def test_oversized_audio_is_rejected(self):
        with patch.object(audio_utils, "MAX_AUDIO_BYTES", 10):
            self.assertIsNone(await self._download(b"OggS" + b"x" * 100))

    async def test_valid_audio_is_returned_as_bytes(self):
        self.assertEqual(await self._download(b"OggS1234"), b"OggS1234")

    async def test_non_audio_is_rejected(self):
        self.assertIsNone(await self._download(b"<html>"))


if __name__ == "__main__":
    unittest.main()
