import unittest
from contextlib import contextmanager
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from app.server import app


@contextmanager
def test_client_context():
    with patch("app.server.processed_store.load"), patch("app.server.init_db"):
        with TestClient(app) as client:
            yield client


class ServerTests(unittest.TestCase):
    def test_health_endpoint_returns_ok(self):
        with test_client_context() as client:
            response = client.get("/health")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok", "message": "MarketPulse running"})

    def test_webhook_verification_succeeds_with_valid_token(self):
        with test_client_context() as client:
            response = client.get(
                "/webhook",
                params={
                    "hub.mode": "subscribe",
                    "hub.verify_token": "marketpulse123",
                    "hub.challenge": "12345",
                },
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.text, "12345")

    def test_webhook_verification_rejects_invalid_token(self):
        with test_client_context() as client:
            response = client.get(
                "/webhook",
                params={
                    "hub.mode": "subscribe",
                    "hub.verify_token": "wrong-token",
                    "hub.challenge": "12345",
                },
            )

        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()["detail"], "Verification failed")

    def test_receive_text_message_processes_and_replies(self):
        payload = {
            "entry": [
                {
                    "changes": [
                        {
                            "value": {
                                "messages": [
                                    {
                                        "id": "wamid-1",
                                        "from": "919999999999",
                                        "type": "text",
                                        "text": {"body": "Rice added"},
                                    }
                                ]
                            }
                        }
                    ]
                }
            ]
        }

        with test_client_context() as client, \
            patch("app.server.verify_webhook_signature", return_value=True), \
            patch("app.server.processed_store.reserve", return_value=True) as mock_reserve, \
            patch("app.server.processed_store.mark_processed") as mock_mark, \
            patch("app.server.processed_store.release") as mock_release, \
            patch("app.server.process_business_message", return_value={"ai_reply": "Okay, noted!"}) as mock_process, \
            patch("app.server.send_whatsapp_message", new=AsyncMock()) as mock_send:
            response = client.post("/webhook", json=payload)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})
        mock_reserve.assert_called_once_with("wamid-1")
        mock_process.assert_called_once_with("Rice added", "919999999999")
        mock_send.assert_awaited_once_with("919999999999", "Okay, noted!")
        mock_mark.assert_called_once_with("wamid-1")
        mock_release.assert_not_called()

    def test_receive_duplicate_message_is_deduplicated(self):
        payload = {
            "entry": [
                {
                    "changes": [
                        {
                            "value": {
                                "messages": [
                                    {
                                        "id": "wamid-2",
                                        "from": "919999999999",
                                        "type": "text",
                                        "text": {"body": "Rice added"},
                                    }
                                ]
                            }
                        }
                    ]
                }
            ]
        }

        with test_client_context() as client, \
            patch("app.server.verify_webhook_signature", return_value=True), \
            patch("app.server.processed_store.reserve", return_value=False) as mock_reserve, \
            patch("app.server.process_business_message") as mock_process, \
            patch("app.server.send_whatsapp_message", new=AsyncMock()) as mock_send:
            response = client.post("/webhook", json=payload)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok", "deduplicated": True})
        mock_reserve.assert_called_once_with("wamid-2")
        mock_process.assert_not_called()
        mock_send.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
