"""Model fallback chain, loud failure, honest outage reply and /health LLM status."""
from __future__ import annotations

import importlib
import re
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import groq
import httpx
from fastapi.testclient import TestClient

from app.services import llm

_REQ = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
CHAIN = ["model-a", "model-b"]


def _resp(content, finish_reason="stop"):
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content), finish_reason=finish_reason)])


def _not_found(model="model-a"):
    return groq.NotFoundError(
        f"Error code: 404 - The model `{model}` does not exist",
        response=httpx.Response(404, request=_REQ),
        body={"error": {"code": "model_not_found", "message": f"The model `{model}` does not exist"}},
    )


def _decommissioned():
    return groq.BadRequestError(
        "Error code: 400 - model has been decommissioned",
        response=httpx.Response(400, request=_REQ),
        body={"error": {"code": "model_decommissioned"}},
    )


def _rate_limited():
    return groq.RateLimitError("Error code: 429", response=httpx.Response(429, request=_REQ), body={"error": {"code": "rate_limit_exceeded"}})


def _server_error():
    return groq.InternalServerError("Error code: 503", response=httpx.Response(503, request=_REQ), body=None)


def _client(*side_effect):
    client = MagicMock()
    client.chat.completions.create.side_effect = list(side_effect)
    return client


def _models_called(client):
    return [c.kwargs["model"] for c in client.chat.completions.create.call_args_list]


class _ChainTest(unittest.TestCase):
    def setUp(self):
        llm.reset_state()
        llm.reset_health_cache()
        self._models = patch("app.services.llm.GROQ_MODELS", CHAIN)
        self._models.start()
        self._sleep = patch("app.services.llm.time.sleep")
        self._sleep.start()

    def tearDown(self):
        self._models.stop()
        self._sleep.stop()
        llm.reset_state()
        llm.reset_health_cache()

    def complete(self, client, **kwargs):
        return llm.complete(client, "system", "user", max_tokens=kwargs.pop("max_tokens", 20), **kwargs)


class FallbackChainTests(_ChainTest):
    def test_404_moves_to_next_model_and_logs_critical(self):
        client = _client(_not_found(), _resp("restock"))
        with self.assertLogs("marketpulse", level="CRITICAL") as logs:
            self.assertEqual(self.complete(client), "restock")
        self.assertEqual(_models_called(client), ["model-a", "model-b"])
        self.assertTrue(any("LLM_MODEL_UNAVAILABLE" in line and "model=model-a" in line for line in logs.output))

    def test_decommissioned_error_counts_as_retired(self):
        client = _client(_decommissioned(), _resp("sale"))
        self.assertEqual(self.complete(client), "sale")
        self.assertIn("model-a", llm.unavailable_models())

    def test_dead_model_is_remembered_for_the_container(self):
        first = _client(_not_found(), _resp("restock"))
        self.complete(first)
        second = _client(_resp("sale"))
        with self.assertLogs("marketpulse", level="CRITICAL") as logs:
            self.assertEqual(self.complete(second), "sale")
        self.assertEqual(_models_called(second), ["model-b"])  # no second 404 round trip
        self.assertTrue(any("LLM_MODEL_UNAVAILABLE" in line and "skipped" in line for line in logs.output))

    def test_all_models_fail_raises_and_logs_critical(self):
        client = _client(_not_found("model-a"), _not_found("model-b"))
        with self.assertLogs("marketpulse", level="CRITICAL") as logs, self.assertRaises(llm.LLMUnavailableError):
            self.complete(client)
        self.assertTrue(any("LLM_ALL_MODELS_FAILED" in line for line in logs.output))
        self.assertEqual(llm.unavailable_models(), {"model-a", "model-b"})

    def test_empty_response_is_a_model_failure_not_unknown(self):
        # A reasoning model under a low token cap: empty content, finish_reason=length.
        client = _client(_resp("", "length"), _resp("restock"))
        self.assertEqual(self.complete(client), "restock")
        self.assertEqual(_models_called(client), ["model-a", "model-b"])
        self.assertNotIn("model-a", llm.unavailable_models())  # transient, not retired

    def test_empty_responses_everywhere_raise_unavailable(self):
        client = _client(_resp(None, "length"), _resp("   ", "length"))
        with self.assertRaises(llm.LLMUnavailableError):
            self.complete(client)

    def test_429_and_5xx_get_one_retry_on_the_same_model(self):
        client = _client(_rate_limited(), _resp("sale"))
        self.assertEqual(self.complete(client), "sale")
        self.assertEqual(_models_called(client), ["model-a", "model-a"])
        client = _client(_server_error(), _server_error(), _resp("sale"))
        self.assertEqual(self.complete(client), "sale")
        self.assertEqual(_models_called(client), ["model-a", "model-a", "model-b"])

    def test_timeout_is_retried_then_falls_through(self):
        client = _client(groq.APITimeoutError(request=_REQ), groq.APITimeoutError(request=_REQ), _resp("sale"))
        self.assertEqual(self.complete(client), "sale")
        self.assertEqual(_models_called(client), ["model-a", "model-a", "model-b"])

    def test_budget_bounds_total_llm_time(self):
        client = _client(_resp("sale"))
        with llm.message_budget(0.5), self.assertRaises(llm.LLMUnavailableError):
            self.complete(client)
        client.chat.completions.create.assert_not_called()

    def test_attempt_timeout_never_exceeds_remaining_budget(self):
        client = _client(_resp("sale"))
        with llm.message_budget(3):
            self.complete(client)
        self.assertLessEqual(client.chat.completions.create.call_args.kwargs["timeout"], 3)

    def test_json_mode_rejection_retries_without_it(self):
        rejected = groq.BadRequestError("response_format json_object is not supported", response=httpx.Response(400, request=_REQ), body={"error": {"message": "response_format not supported"}})
        client = _client(rejected, _resp('{"ok": 1}'))
        self.assertEqual(self.complete(client, json_mode=True, max_tokens=400), '{"ok": 1}')
        calls = client.chat.completions.create.call_args_list
        self.assertIn("response_format", calls[0].kwargs)
        self.assertNotIn("response_format", calls[1].kwargs)
        self.assertEqual(_models_called(client), ["model-a", "model-a"])

    def test_reasoning_models_get_their_own_settings(self):
        with patch("app.services.llm.GROQ_MODELS", ["openai/gpt-oss-120b"]):
            client = _client(_resp("restock"))
            self.complete(client, max_tokens=20)
        kwargs = client.chat.completions.create.call_args.kwargs
        self.assertGreaterEqual(kwargs["max_tokens"], 512)
        self.assertEqual(kwargs["reasoning_effort"], "low")

    def test_missing_client_is_an_outage(self):
        with self.assertLogs("marketpulse", level="CRITICAL") as logs, self.assertRaises(llm.LLMUnavailableError):
            self.complete(None)
        self.assertTrue(any("LLM_ALL_MODELS_FAILED" in line for line in logs.output))


class ModelConfigTests(unittest.TestCase):
    def _reload(self, env):
        from app.core import config
        with patch.dict("os.environ", env):
            for key in ("GROQ_MODELS", "GROQ_MODEL"):
                if key not in env:
                    import os
                    os.environ.pop(key, None)
            reloaded = importlib.reload(config)
            result = (list(reloaded.GROQ_MODELS), reloaded.GROQ_MODEL)
        importlib.reload(config)
        return result

    def test_groq_models_list_is_parsed_in_order(self):
        self.assertEqual(self._reload({"GROQ_MODELS": " a , b,,c "}), (["a", "b", "c"], "a"))

    def test_single_groq_model_still_accepted(self):
        self.assertEqual(self._reload({"GROQ_MODEL": "legacy"}), (["legacy"], "legacy"))

    def test_groq_models_wins_over_groq_model(self):
        self.assertEqual(self._reload({"GROQ_MODELS": "x,y", "GROQ_MODEL": "legacy"}), (["x", "y"], "x"))

    def test_default_chain_has_a_fallback(self):
        models, first = self._reload({})
        self.assertEqual(first, "qwen/qwen3.8-27b")
        self.assertGreaterEqual(len(models), 2)


class HonestOutageReplyTests(_ChainTest):
    def setUp(self):
        super().setUp()
        from app.storage.state_store import pending_confirmation_store, pending_store
        self.stores = (pending_store, pending_confirmation_store)
        self._orig = [s.use_database for s in self.stores]
        for s in self.stores:
            s.use_database = True  # real DB-backed path; every DB call is patched below

    def tearDown(self):
        for s, orig in zip(self.stores, self._orig):
            s.use_database = orig
        super().tearDown()

    def _run(self, text, client, pending_confirmation=None):
        db = {name: MagicMock(name=name) for name in (
            "set_pending_clarification", "delete_pending_clarification", "set_pending_confirmation",
            "delete_pending_confirmation", "commit_pending_confirmation", "save_event",
        )}
        patches = [patch(f"app.storage.state_store.{name}", mock) for name, mock in db.items()]
        patches += [
            patch("app.storage.state_store.get_pending_clarification", return_value=None),
            patch("app.storage.state_store.get_pending_confirmation", return_value=pending_confirmation),
            patch("app.services.message_processor.groq_client", client),
            patch("app.services.message_processor.query_stock_levels") ,
            patch("app.services.message_processor.query_store_last_language", return_value=None),
        ]
        for p in patches:
            p.start()
        try:
            from app.services.message_processor import process_business_message
            result = process_business_message(text, "919000000001")
        finally:
            for p in reversed(patches):
                p.stop()
        return result, db

    def test_all_models_failing_gives_honest_reply_and_writes_nothing(self):
        client = _client(_not_found("model-a"), _not_found("model-b"))
        with self.assertLogs("marketpulse", level="CRITICAL"):
            result, db = self._run("rice 20 kg came", client, pending_confirmation={"events": []})
        self.assertEqual(result["event_type"], "llm_unavailable")
        self.assertIn("not saved", result["ai_reply"])
        self.assertNotIn("needs_confirmation", result)
        for name, mock in db.items():
            mock.assert_not_called()  # pending entry kept, nothing staged or saved

    def test_extract_outage_after_successful_classify_also_writes_nothing(self):
        client = _client(_resp("restock"), _not_found("model-a"), _not_found("model-b"))
        with self.assertLogs("marketpulse", level="CRITICAL"):
            result, db = self._run("rice 20 kg came", client)
        self.assertEqual(result["event_type"], "llm_unavailable")
        for mock in db.values():
            mock.assert_not_called()

    def test_outage_reply_is_in_the_owners_language_and_script(self):
        from app.services.formatters import build_assistant_trouble_reply
        scripts = {"tamil": "஀-௿", "hindi": "ऀ-ॿ", "telugu": "ఀ-౿", "kannada": "ಀ-೿"}
        for language, rng in scripts.items():
            with self.subTest(language=language):
                reply = build_assistant_trouble_reply(language)
                self.assertRegex(reply, f"[{rng}]")
                self.assertIsNone(re.search(r"[A-Za-z]", reply), reply)
        client = _client(_not_found("model-a"), _not_found("model-b"))
        with self.assertLogs("marketpulse", level="CRITICAL"):
            result, _ = self._run("இன்று 3 கிலோ சர்க்கரை வித்துச்சு", client)
        self.assertEqual(result["language"], "tamil")
        self.assertEqual(result["ai_reply"], build_assistant_trouble_reply("tamil"))

    def test_greeting_still_works_during_an_outage(self):
        client = _client()
        result, _ = self._run("vanakkam", client)
        self.assertEqual(result["event_type"], "greeting")
        client.chat.completions.create.assert_not_called()


class HealthLlmTests(_ChainTest):
    def _models_response(self, ids):
        return httpx.Response(200, json={"data": [{"id": i, "active": True} for i in ids]}, request=httpx.Request("GET", llm._MODELS_URL))

    def _get_health(self, models_response=None, side_effect=None, pings=1):
        get = MagicMock(return_value=models_response, side_effect=side_effect)
        with patch("app.server.init_db"), patch("app.server.cleanup_stale_pending_states", return_value=0), \
             patch("app.server.ping_db", return_value=True), patch("httpx.get", get), \
             patch.dict("os.environ", {"GROQ_API_KEY": "k"}):
            with TestClient(app_module().app) as client:
                responses = [client.get("/health") for _ in range(pings)]
        return responses, get

    def test_non_200_when_no_configured_model_is_available(self):
        with self.assertLogs("marketpulse", level="CRITICAL"):
            (response,), _ = self._get_health(self._models_response(["some-other-model"]))
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["llm"]["available"], [])
        self.assertEqual(response.json()["llm"]["unavailable"], CHAIN)

    def test_200_when_one_model_is_available(self):
        (response,), _ = self._get_health(self._models_response(["model-b", "x"]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["llm"]["available"], ["model-b"])

    def test_model_retired_in_this_container_counts_as_unavailable(self):
        llm._unavailable_models.update({"model-a", "model-b"})
        with self.assertLogs("marketpulse", level="CRITICAL"):
            (response,), _ = self._get_health(self._models_response(CHAIN))
        self.assertEqual(response.status_code, 503)

    def test_groq_unreachable_is_non_200(self):
        with self.assertLogs("marketpulse", level="CRITICAL"):
            (response,), _ = self._get_health(side_effect=httpx.ConnectError("down"))
        self.assertEqual(response.status_code, 503)
        self.assertIn("model list failed", response.json()["llm"]["error"])

    def test_check_is_cached_between_pings(self):
        responses, get = self._get_health(self._models_response(CHAIN), pings=3)
        self.assertEqual([r.status_code for r in responses], [200, 200, 200])
        self.assertEqual(get.call_count, 1)
        self.assertEqual([r.json()["llm"]["cached"] for r in responses], [False, True, True])

    def test_cache_expires_after_five_minutes(self):
        get = MagicMock(return_value=self._models_response(CHAIN))
        with patch("httpx.get", get):
            llm.model_health("k", now=1000)
            llm.model_health("k", now=1000 + 299)
            llm.model_health("k", now=1000 + 301)
        self.assertEqual(get.call_count, 2)

    def test_no_external_call_without_api_key(self):
        get = MagicMock()
        with patch("httpx.get", get), self.assertLogs("marketpulse", level="CRITICAL"):
            result = llm.model_health(None)
        get.assert_not_called()
        self.assertEqual(result["available"], [])


def app_module():
    import app.server
    return app.server


if __name__ == "__main__":
    unittest.main()
