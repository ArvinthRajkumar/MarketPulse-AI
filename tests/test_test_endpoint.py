import unittest
from contextlib import contextmanager
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.server import app

ALLOWED = "919000000001"


@contextmanager
def _client(enabled=True, key="k", allowed=frozenset({ALLOWED})):
    with patch("app.server.init_db"), patch("app.server.cleanup_stale_pending_states", return_value=0), \
         patch("app.server.ENABLE_TEST_ENDPOINT", enabled), patch("app.server.TEST_API_KEY", key), \
         patch("app.server.TEST_ALLOWED_NUMBERS", allowed), \
         patch("app.server.process_business_message", return_value={"ai_reply": "ok"}) as mock_process:
        with TestClient(app) as client:
            yield client, mock_process


def _post(client, number=ALLOWED, key="k"):
    return client.post("/test", json={"message": "rice 10 kg", "from_number": number}, headers={"X-API-Key": key})


class TestEndpointGateTests(unittest.TestCase):
    def test_disabled_without_enable_flag_even_with_valid_key(self):
        with _client(enabled=False) as (client, mock_process):
            self.assertEqual(_post(client).status_code, 403)
        mock_process.assert_not_called()

    def test_disabled_without_api_key(self):
        with _client(key="") as (client, mock_process):
            self.assertEqual(_post(client, key="").status_code, 403)
        mock_process.assert_not_called()

    def test_number_outside_allowlist_is_rejected(self):
        with _client() as (client, mock_process):
            self.assertEqual(_post(client, number="919000000002").status_code, 403)
        mock_process.assert_not_called()

    def test_empty_allowlist_rejects_everyone(self):
        with _client(allowed=frozenset()) as (client, mock_process):
            self.assertEqual(_post(client).status_code, 403)
        mock_process.assert_not_called()

    def test_allowed_number_runs_pipeline_with_or_without_plus(self):
        with _client() as (client, mock_process):
            self.assertEqual(_post(client).status_code, 200)
            self.assertEqual(_post(client, number="+" + ALLOWED).status_code, 200)
        self.assertEqual(mock_process.call_count, 2)

    def test_wrong_key_rejected_before_allowlist(self):
        with _client() as (client, mock_process):
            self.assertEqual(_post(client, key="wrong").status_code, 403)
        mock_process.assert_not_called()


class TestEndpointConfigParsingTests(unittest.TestCase):
    def test_env_parsing(self):
        import importlib

        from app.core import config
        env = {"ENABLE_TEST_ENDPOINT": "True", "TEST_ALLOWED_NUMBERS": " +919000000001, 919000000002 ,,"}
        with patch.dict("os.environ", env):
            reloaded = importlib.reload(config)
            self.assertTrue(reloaded.ENABLE_TEST_ENDPOINT)
            self.assertEqual(reloaded.TEST_ALLOWED_NUMBERS, frozenset({"919000000001", "919000000002"}))
        with patch.dict("os.environ", {"ENABLE_TEST_ENDPOINT": "", "TEST_ALLOWED_NUMBERS": ""}):
            reloaded = importlib.reload(config)
            self.assertFalse(reloaded.ENABLE_TEST_ENDPOINT)
            self.assertEqual(reloaded.TEST_ALLOWED_NUMBERS, frozenset())
        importlib.reload(config)


class LoanConfigTests(unittest.TestCase):
    def test_loan_feature_requires_waitlist_url(self):
        from app.core import config
        required = {k: "x" for k in ("DATABASE_URL", "GROQ_API_KEY", "WHATSAPP_TOKEN", "WHATSAPP_PHONE_NUMBER_ID", "WHATSAPP_APP_SECRET", "VERIFY_TOKEN")}
        with patch.object(config, "LOAN_FEATURE_ENABLED", True), patch.object(config, "LOAN_WAITLIST_URL", ""), patch.dict("os.environ", required):
            with self.assertRaisesRegex(RuntimeError, "LOAN_WAITLIST_URL"):
                config.validate_runtime_config()

    def test_loan_feature_off_by_default(self):
        import importlib

        from app.core import config
        with patch.dict("os.environ", {"LOAN_FEATURE_ENABLED": "", "LOAN_WAITLIST_URL": ""}):
            reloaded = importlib.reload(config)
            self.assertFalse(reloaded.LOAN_FEATURE_ENABLED)
            self.assertEqual(reloaded.LOAN_WAITLIST_URL, "")
        importlib.reload(config)


if __name__ == "__main__":
    unittest.main()
