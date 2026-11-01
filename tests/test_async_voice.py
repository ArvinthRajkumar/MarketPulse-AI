"""Voice notes are handed to an async self-invocation instead of running in the webhook."""
from __future__ import annotations

import asyncio
import json
import sys
import types
import unittest
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

from fastapi.testclient import TestClient

from app.server import app, process_voice_task, run_voice_task
from app.services import voice_jobs
from app.storage.state_store import ProcessedMessageStore

ON_LAMBDA = {"AWS_LAMBDA_FUNCTION_NAME": "marketpulse-ai"}


def _audio_message(message_id="wamid-voice"):
    return {"id": message_id, "from": "919999999999", "timestamp": str(int(datetime.now(timezone.utc).timestamp())), "type": "audio", "audio": {"id": "media-1"}}


def _fake_boto3(invoke=None):
    client = MagicMock()
    if invoke is not None:
        client.invoke.side_effect = invoke
    module = types.ModuleType("boto3")
    module.client = MagicMock(return_value=client)
    return module, client


class EnqueueTests(unittest.TestCase):
    def test_inline_when_not_on_lambda(self):
        with patch.dict("os.environ", {}, clear=False) as env:
            env.pop("AWS_LAMBDA_FUNCTION_NAME", None)
            self.assertFalse(voice_jobs.enqueue_voice_note(_audio_message(), "r1"))

    def test_inline_when_explicitly_disabled(self):
        with patch.dict("os.environ", {**ON_LAMBDA, "VOICE_PROCESSING": "inline"}):
            self.assertFalse(voice_jobs.enqueue_voice_note(_audio_message(), "r1"))

    def test_invokes_itself_asynchronously(self):
        boto3, client = _fake_boto3()
        with patch.dict("os.environ", ON_LAMBDA), patch.dict(sys.modules, {"boto3": boto3}):
            self.assertTrue(voice_jobs.enqueue_voice_note(_audio_message(), "r1"))
        kwargs = client.invoke.call_args.kwargs
        self.assertEqual(kwargs["FunctionName"], "marketpulse-ai")
        self.assertEqual(kwargs["InvocationType"], "Event")
        payload = json.loads(kwargs["Payload"])
        self.assertEqual(payload["task"], voice_jobs.VOICE_TASK)
        self.assertEqual(payload["message"]["id"], "wamid-voice")

    def test_invoke_failure_falls_back_to_inline(self):
        boto3, _ = _fake_boto3(invoke=RuntimeError("AccessDenied"))
        with patch.dict("os.environ", ON_LAMBDA), patch.dict(sys.modules, {"boto3": boto3}):
            self.assertFalse(voice_jobs.enqueue_voice_note(_audio_message(), "r1"))


class WebhookQueueTests(unittest.TestCase):
    def _post(self, enqueue_result):
        with patch("app.server.init_db"), patch("app.server.cleanup_stale_pending_states", return_value=0), \
             patch("app.server.is_rate_limited", return_value=False), patch("app.server.query_store_last_language", return_value=None), \
             patch("app.server.verify_webhook_signature", return_value=True), \
             patch("app.server.processed_store.reserve", return_value=True), \
             patch("app.server.processed_store.mark_processed") as mock_mark, \
             patch("app.server.enqueue_voice_note", return_value=enqueue_result) as mock_enqueue, \
             patch("app.server.download_whatsapp_audio", new=AsyncMock(return_value=None)) as mock_download, \
             patch("app.server.send_whatsapp_message", new=AsyncMock()) as mock_send:
            with TestClient(app) as client:
                response = client.post("/webhook", json={"entry": [{"changes": [{"value": {"messages": [_audio_message()]}}]}]})
        return response, mock_mark, mock_enqueue, mock_download, mock_send

    def test_queued_voice_note_returns_without_downloading_or_replying(self):
        response, mock_mark, mock_enqueue, mock_download, mock_send = self._post(True)
        self.assertEqual(response.json(), {"status": "ok", "queued": True})
        mock_enqueue.assert_called_once()
        mock_download.assert_not_awaited()
        mock_send.assert_not_awaited()
        mock_mark.assert_not_called()  # the worker marks it processed

    def test_failed_enqueue_processes_inline(self):
        response, mock_mark, _, mock_download, mock_send = self._post(False)
        self.assertEqual(response.json(), {"status": "ok"})
        mock_download.assert_awaited_once()
        mock_send.assert_awaited_once()  # audio fallback reply
        mock_mark.assert_called_once_with("wamid-voice")


class WorkerTests(unittest.TestCase):
    def setUp(self):
        self.store = ProcessedMessageStore(use_database=False)
        self.store.reserve("wamid-voice")

    def _run(self, message=None):
        with patch("app.server.processed_store", self.store), \
             patch("app.server.query_store_last_language", return_value=None), \
             patch("app.server.download_whatsapp_audio", new=AsyncMock(return_value=b"OggS-audio")), \
             patch("app.server.transcribe_audio_sarvam", new=AsyncMock(return_value="20 kg rice came")), \
             patch("app.server.process_business_message", return_value={"ai_reply": "staged"}) as mock_process, \
             patch("app.server.is_rate_limited") as mock_rate, \
             patch("app.server.send_whatsapp_message", new=AsyncMock()) as mock_send:
            result = asyncio.run(process_voice_task(message or _audio_message(), "r1"))
        return result, mock_process, mock_rate, mock_send

    def test_worker_transcribes_processes_and_replies(self):
        result, mock_process, mock_rate, mock_send = self._run()
        self.assertEqual(result, {"status": "ok"})
        mock_process.assert_called_once_with("20 kg rice came", "919999999999", input_type="voice")
        mock_send.assert_awaited_once_with("919999999999", "staged")
        mock_rate.assert_not_called()  # already counted by the webhook
        self.assertIn("wamid-voice", self.store.processed)

    def test_duplicate_delivery_does_nothing(self):
        self._run()
        result, mock_process, _, mock_send = self._run()
        self.assertEqual(result, {"status": "ok", "deduplicated": True})
        mock_process.assert_not_called()
        mock_send.assert_not_awaited()


class LambdaHandlerRoutingTests(unittest.TestCase):
    def test_voice_task_events_go_to_the_worker(self):
        import lambda_handler
        event = {"task": voice_jobs.VOICE_TASK, "message": _audio_message(), "request_id": "r9"}
        with patch("lambda_handler.run_voice_task", return_value={"status": "ok"}) as mock_run, \
             patch.object(lambda_handler, "_http_handler") as mock_http:
            self.assertEqual(lambda_handler.handler(event, None), {"status": "ok"})
        mock_run.assert_called_once_with(event)
        mock_http.assert_not_called()

    def test_api_gateway_events_go_to_mangum(self):
        import lambda_handler
        with patch.object(lambda_handler, "_http_handler", return_value={"statusCode": 200}) as mock_http:
            self.assertEqual(lambda_handler.handler({"resource": "/{proxy+}", "requestContext": {}}, None), {"statusCode": 200})
        mock_http.assert_called_once()

    def test_run_voice_task_leaves_an_event_loop_for_mangum(self):
        with patch("app.server.process_voice_task", new=AsyncMock(return_value={"status": "ok"})):
            self.assertEqual(run_voice_task({"message": _audio_message()}), {"status": "ok"})
            self.assertEqual(run_voice_task({"message": _audio_message()}), {"status": "ok"})
        loop = asyncio.get_event_loop()
        self.assertFalse(loop.is_closed())


if __name__ == "__main__":
    unittest.main()
