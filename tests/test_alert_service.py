import unittest
from unittest.mock import AsyncMock, patch

from app.services.alert_service import (
    WORKING_CAPITAL_CHECK_ID,
    handle_loan_offer_button,
    handle_working_capital_button,
    send_low_stock_alerts,
    send_working_capital_offer,
)


class AlertServiceTests(unittest.IsolatedAsyncioTestCase):
    @patch("app.services.alert_service.LOAN_FEATURE_ENABLED", True)
    @patch("app.services.alert_service.mark_low_stock_alert_sent")
    @patch("app.services.alert_service.send_whatsapp_buttons", new_callable=AsyncMock)
    @patch("app.services.alert_service.query_store_last_language", return_value="english")
    @patch("app.services.alert_service.query_low_stock_alert_candidates")
    async def test_send_low_stock_alerts_sends_button_message(self, mock_candidates, mock_language, mock_buttons, mock_mark):
        mock_candidates.return_value = [
            {
                "store_id": "919999999999",
                "item_normalised": "rice",
                "estimated_qty": 5,
                "qty_unit": "kg",
                "estimated_days_remaining": 1,
            }
        ]
        result = await send_low_stock_alerts("919999999999")
        self.assertEqual(result["sent_count"], 1)
        mock_buttons.assert_awaited_once()
        args = mock_buttons.await_args.args
        self.assertEqual(args[0], "919999999999")
        self.assertIn("running low on Rice", args[1])
        mock_mark.assert_called_once_with("919999999999", "rice", 5)
        mock_language.assert_called_once_with("919999999999")

    @patch("app.services.alert_service.mark_low_stock_alert_sent")
    @patch("app.services.alert_service.send_whatsapp_message", new_callable=AsyncMock)
    @patch("app.services.alert_service.send_whatsapp_buttons", new_callable=AsyncMock)
    @patch("app.services.alert_service.query_store_last_language", return_value="english")
    @patch("app.services.alert_service.query_low_stock_alert_candidates")
    async def test_low_stock_alert_without_loan_feature_is_plain_text(self, mock_candidates, _lang, mock_buttons, mock_text, mock_mark):
        mock_candidates.return_value = [{"store_id": "919999999999", "item_normalised": "rice", "estimated_qty": 2, "qty_unit": "kg", "estimated_days_remaining": None}]
        result = await send_low_stock_alerts("919999999999")
        self.assertEqual(result["sent_count"], 1)
        mock_buttons.assert_not_awaited()
        text = mock_text.await_args.args[1]
        self.assertIn("running low on Rice", text)
        self.assertNotIn("loan", text.lower())
        self.assertNotIn("Rs", text)
        mock_mark.assert_called_once()

    @patch("app.services.alert_service.send_whatsapp_buttons", new_callable=AsyncMock)
    async def test_working_capital_offer_not_sent_without_loan_feature(self, mock_buttons):
        result = await send_working_capital_offer("919999999999", "english")
        self.assertFalse(result["sent"])
        mock_buttons.assert_not_awaited()

    @patch("app.services.alert_service.LOAN_FEATURE_ENABLED", True)
    @patch("app.services.alert_service.send_whatsapp_buttons", new_callable=AsyncMock)
    async def test_send_working_capital_offer_sends_buttons(self, mock_buttons):
        result = await send_working_capital_offer("919999999999", "english")
        self.assertEqual(result["store_id"], "919999999999")
        args = mock_buttons.await_args.args
        self.assertEqual(args[0], "919999999999")
        self.assertIn("festival season", args[1])

    @patch("app.services.alert_service.log_loan_consent_click")
    @patch("app.services.alert_service.query_store_last_language", return_value="english")
    async def test_handle_loan_offer_button_replies_for_get_action(self, mock_language, mock_log):
        result = await handle_loan_offer_button("919999999999", "loan_offer:get:rice")
        self.assertEqual(result["language"], "english")
        self.assertIn("interest", result["ai_reply"].lower())
        mock_language.assert_called_once_with("919999999999")
        mock_log.assert_called_once_with(
            "919999999999",
            source="low_stock_alert",
            button_id="loan_offer:get:rice",
            metadata={"action": "get", "item_id": "rice"},
        )

    @patch("app.services.alert_service.log_loan_consent_click")
    @patch("app.services.alert_service.query_store_last_language", return_value="english")
    async def test_handle_working_capital_button_logs_consent_click(self, mock_language, mock_log):
        result = await handle_working_capital_button("919999999999", WORKING_CAPITAL_CHECK_ID)
        self.assertEqual(result["language"], "english")
        self.assertIn("waitlist", result["ai_reply"].lower())
        mock_log.assert_called_once()
        self.assertEqual(mock_log.call_args.args[0], "919999999999")
        self.assertEqual(mock_log.call_args.kwargs["source"], "working_capital_offer")
        self.assertEqual(mock_log.call_args.kwargs["button_id"], WORKING_CAPITAL_CHECK_ID)
        self.assertEqual(mock_log.call_args.kwargs["metadata"]["status"], "waitlist_demo")


if __name__ == "__main__":
    unittest.main()
