import unittest
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from app.server import app


@contextmanager
def test_client_context():
    with patch("app.server.init_db"), patch("app.server.cleanup_stale_pending_states", return_value=0), patch("app.server.is_rate_limited", return_value=False), patch("app.server.query_store_last_language", return_value=None):
        with TestClient(app) as client:
            yield client


class ServerTests(unittest.TestCase):
    _LLM_OK = {"configured": ["m1"], "available": ["m1"], "unavailable": [], "error": None, "cached": True}

    def test_health_endpoint_returns_ok_when_db_reachable(self):
        with test_client_context() as client, patch("app.server.ping_db", return_value=True),              patch("app.server.llm.model_health", return_value=self._LLM_OK):
            response = client.get("/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok", "db": True, "llm": self._LLM_OK})

    def test_health_endpoint_returns_degraded_when_db_unreachable(self):
        with test_client_context() as client, patch("app.server.ping_db", return_value=False),              patch("app.server.llm.model_health", return_value=self._LLM_OK):
            response = client.get("/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "degraded")
        self.assertFalse(response.json()["db"])

    def test_webhook_verification_succeeds_with_valid_token(self):
        with test_client_context() as client:
            response = client.get("/webhook", params={"hub.mode": "subscribe", "hub.verify_token": "test-verify-token", "hub.challenge": "12345"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.text, "12345")

    def test_webhook_verification_rejects_invalid_token(self):
        with test_client_context() as client:
            response = client.get("/webhook", params={"hub.mode": "subscribe", "hub.verify_token": "wrong-token", "hub.challenge": "12345"})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()["detail"], "Verification failed")

    def test_receive_text_message_sends_interactive_confirmation_when_needed(self):
        payload = {"entry": [{"changes": [{"value": {"messages": [{"id": "wamid-1", "from": "919999999999", "timestamp": str(int(datetime.now(timezone.utc).timestamp())), "type": "text", "text": {"body": "Rice added"}}]}}]}]}
        result = {
            "needs_confirmation": True,
            "confirmation_text": "Please confirm this entry",
            "confirmation_footer": "Tap a button",
            "confirmation_buttons": [{"id": "confirm_pending_event", "title": "Confirm"}, {"id": "edit_pending_event", "title": "Edit"}],
        }
        with test_client_context() as client, \
            patch("app.server.verify_webhook_signature", return_value=True), \
            patch("app.server.processed_store.reserve", return_value=True) as mock_reserve, \
            patch("app.server.processed_store.mark_processed") as mock_mark, \
            patch("app.server.processed_store.release") as mock_release, \
            patch("app.server.process_business_message", return_value=result) as mock_process, \
            patch("app.server.send_whatsapp_buttons", new=AsyncMock()) as mock_buttons, \
            patch("app.server.send_whatsapp_message", new=AsyncMock()) as mock_send:
            response = client.post("/webhook", json=payload)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})
        mock_reserve.assert_called_once_with("wamid-1")
        mock_process.assert_called_once_with("Rice added", "919999999999")
        mock_buttons.assert_awaited_once_with(
            "919999999999",
            "Please confirm this entry",
            [{"id": "confirm_pending_event", "title": "Confirm"}, {"id": "edit_pending_event", "title": "Edit"}],
            footer_text="Tap a button",
        )
        mock_send.assert_not_awaited()
        mock_mark.assert_called_once_with("wamid-1")
        mock_release.assert_not_called()

    def test_stale_message_is_ignored_before_processing(self):
        stale_timestamp = int((datetime.now(timezone.utc) - timedelta(minutes=20)).timestamp())
        payload = {"entry": [{"changes": [{"value": {"messages": [{"id": "wamid-stale", "from": "919999999999", "timestamp": str(stale_timestamp), "type": "text", "text": {"body": "Old rice message"}}]}}]}]}
        with test_client_context() as client, \
            patch("app.server.verify_webhook_signature", return_value=True), \
            patch("app.server.processed_store.reserve") as mock_reserve, \
            patch("app.server.process_business_message") as mock_process, \
            patch("app.server.send_whatsapp_message", new=AsyncMock()) as mock_send:
            response = client.post("/webhook", json=payload)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok", "stale": True})
        mock_reserve.assert_not_called()
        mock_process.assert_not_called()
        mock_send.assert_not_awaited()

    def test_interactive_confirm_button_commits_pending_event_and_checks_low_stock_and_offer(self):
        payload = {"entry": [{"changes": [{"value": {"messages": [{"id": "wamid-2", "from": "919999999999", "timestamp": str(int(datetime.now(timezone.utc).timestamp())), "type": "interactive", "interactive": {"button_reply": {"id": "confirm_pending_event", "title": "Confirm"}}}]}}]}]}
        with test_client_context() as client, \
            patch("app.server.verify_webhook_signature", return_value=True), \
            patch("app.server.processed_store.reserve", return_value=True), \
            patch("app.server.processed_store.mark_processed") as mock_mark, \
            patch("app.server.confirm_pending_event", return_value={
                "ai_reply": "Confirmed. I saved it.",
                "language": "english",
                "trigger_low_stock_scan": True,
                "trigger_low_stock_scan_store_id": "919999999999",
                "trigger_working_capital_offer": True,
                "trigger_working_capital_offer_store_id": "919999999999",
            }) as mock_confirm, \
            patch("app.server.send_low_stock_alerts", new=AsyncMock()) as mock_alerts, \
            patch("app.server.send_working_capital_offer", new=AsyncMock()) as mock_wc_offer, \
            patch("app.server.send_whatsapp_message", new=AsyncMock()) as mock_send:
            response = client.post("/webhook", json=payload)
        self.assertEqual(response.status_code, 200)
        mock_confirm.assert_called_once_with("919999999999")
        mock_send.assert_awaited_once_with("919999999999", "Confirmed. I saved it.")
        # When working_capital_offer is triggered (restock), low_stock_alerts is skipped
        # to avoid bombarding user with multiple loan messages
        mock_alerts.assert_not_awaited()
        mock_wc_offer.assert_awaited_once_with("919999999999", "english")
        mock_mark.assert_called_once_with("wamid-2")

    def test_interactive_loan_button_is_handled(self):
        payload = {"entry": [{"changes": [{"value": {"messages": [{"id": "wamid-loan", "from": "919999999999", "timestamp": str(int(datetime.now(timezone.utc).timestamp())), "type": "interactive", "interactive": {"button_reply": {"id": "loan_offer:get:rice", "title": "Get loan"}}}]}}]}]}
        with test_client_context() as client, \
            patch("app.server.verify_webhook_signature", return_value=True), \
            patch("app.server.processed_store.reserve", return_value=True), \
            patch("app.server.processed_store.mark_processed") as mock_mark, \
            patch("app.server.LOAN_FEATURE_ENABLED", True), \
            patch("app.server.handle_loan_offer_button", new=AsyncMock(return_value={"ai_reply": "Loan noted.", "language": "english"})) as mock_handler, \
            patch("app.server.send_whatsapp_message", new=AsyncMock()) as mock_send:
            response = client.post("/webhook", json=payload)
        self.assertEqual(response.status_code, 200)
        mock_handler.assert_awaited_once_with("919999999999", "loan_offer:get:rice")
        mock_send.assert_awaited_once_with("919999999999", "Loan noted.")
        mock_mark.assert_called_once_with("wamid-loan")

    def test_interactive_working_capital_button_is_handled(self):
        payload = {"entry": [{"changes": [{"value": {"messages": [{"id": "wamid-wc", "from": "919999999999", "timestamp": str(int(datetime.now(timezone.utc).timestamp())), "type": "interactive", "interactive": {"button_reply": {"id": "working_capital:check_eligibility", "title": "Check eligibility"}}}]}}]}]}
        with test_client_context() as client, \
            patch("app.server.verify_webhook_signature", return_value=True), \
            patch("app.server.processed_store.reserve", return_value=True), \
            patch("app.server.processed_store.mark_processed") as mock_mark, \
            patch("app.server.LOAN_FEATURE_ENABLED", True), \
            patch("app.server.handle_working_capital_button", new=AsyncMock(return_value={"ai_reply": "You are on the waitlist.", "language": "english"})) as mock_handler, \
            patch("app.server.send_whatsapp_message", new=AsyncMock()) as mock_send:
            response = client.post("/webhook", json=payload)
        self.assertEqual(response.status_code, 200)
        mock_handler.assert_awaited_once_with("919999999999", "working_capital:check_eligibility")
        mock_send.assert_awaited_once_with("919999999999", "You are on the waitlist.")
        mock_mark.assert_called_once_with("wamid-wc")

    def test_loan_buttons_are_ignored_when_loan_feature_is_off(self):
        for button_id in ("loan_offer:get:rice", "working_capital:check_eligibility"):
            payload = {"entry": [{"changes": [{"value": {"messages": [{"id": f"wamid-{button_id}", "from": "919999999999", "timestamp": str(int(datetime.now(timezone.utc).timestamp())), "type": "interactive", "interactive": {"button_reply": {"id": button_id}}}]}}]}]}
            with self.subTest(button_id=button_id), test_client_context() as client, \
                patch("app.server.verify_webhook_signature", return_value=True), \
                patch("app.server.processed_store.reserve", return_value=True), \
                patch("app.server.processed_store.mark_processed"), \
                patch("app.server.handle_loan_offer_button", new=AsyncMock()) as mock_loan, \
                patch("app.server.handle_working_capital_button", new=AsyncMock()) as mock_wc, \
                patch("app.server.send_whatsapp_message", new=AsyncMock()) as mock_send:
                client.post("/webhook", json=payload)
            mock_loan.assert_not_awaited()
            mock_wc.assert_not_awaited()
            self.assertNotIn("loan", mock_send.await_args.args[1].lower())

    def test_receive_duplicate_message_is_deduplicated(self):
        payload = {"entry": [{"changes": [{"value": {"messages": [{"id": "wamid-3", "from": "919999999999", "timestamp": str(int(datetime.now(timezone.utc).timestamp())), "type": "text", "text": {"body": "Rice added"}}]}}]}]}
        with test_client_context() as client, \
            patch("app.server.verify_webhook_signature", return_value=True), \
            patch("app.server.processed_store.reserve", return_value=False) as mock_reserve, \
            patch("app.server.process_business_message") as mock_process, \
            patch("app.server.send_whatsapp_message", new=AsyncMock()) as mock_send:
            response = client.post("/webhook", json=payload)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok", "deduplicated": True})
        mock_reserve.assert_called_once_with("wamid-3")
        mock_process.assert_not_called()
        mock_send.assert_not_awaited()

    def test_internal_low_stock_alert_endpoint_requires_api_key(self):
        with test_client_context() as client, patch("app.server.ALERTS_API_KEY", "marketpulse123"):
            response = client.post("/internal/low-stock-alerts", json={})
        self.assertEqual(response.status_code, 403)

    def test_internal_low_stock_alert_endpoint_triggers_service(self):
        with test_client_context() as client, \
            patch("app.server.ALERTS_API_KEY", "marketpulse123"), \
            patch("app.server.send_low_stock_alerts", new=AsyncMock(return_value={"sent_count": 1, "alerts": [{"store_id": "919999999999", "item_normalised": "rice"}]})) as mock_alerts:
            response = client.post("/internal/low-stock-alerts", json={"store_id": "919999999999"}, headers={"X-API-Key": "marketpulse123"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["sent_count"], 1)
        mock_alerts.assert_awaited_once_with("919999999999")


if __name__ == "__main__":
    unittest.main()
