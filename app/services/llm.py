"""Groq chat completions over an ordered model fallback chain.

Why: production went silent when Groq retired llama-3.3-70b-versatile. Every
call got a 404 and the pipeline quietly treated that as "unknown".

Per call, models in GROQ_MODELS are tried in order:
- A retired model (404, model_not_found, model_decommissioned) is skipped and
  remembered as dead for the rest of this container's life, so later
  messages do not pay for the 404 again.
- 429, 5xx, timeouts and connection errors get one more attempt on the same
  model if the time budget allows, then the next model is tried.
- An empty reply (e.g. a reasoning model that spent its whole token cap on
  hidden reasoning) is a failure of that model for this call, not "unknown".
- Any other error moves on to the next model.
If no model answers, LLMUnavailableError is raised; callers must not treat
that as a classification result.

All attempts in one message share a time budget (LLM_BUDGET_SECONDS) so the
webhook stays inside the 29 s API Gateway limit.
"""
from __future__ import annotations

import contextvars
import time
from contextlib import contextmanager

from app.core.config import GROQ_MODELS, GROQ_TIMEOUT_SECONDS, LLM_BUDGET_SECONDS, logger

_RETRY_BACKOFF_SECONDS = 0.5
_MIN_ATTEMPT_SECONDS = 1.0

# Settings for models that behave differently. Matched by prefix.
# gpt-oss models reason before answering; a 20-token cap returns empty content.
_MODEL_SETTINGS: tuple[tuple[str, dict], ...] = (
    ("openai/gpt-oss", {"min_max_tokens": 512, "params": {"reasoning_effort": "low"}}),
)

_unavailable_models: set[str] = set()
_deadline: contextvars.ContextVar[float | None] = contextvars.ContextVar("llm_deadline", default=None)


class LLMUnavailableError(RuntimeError):
    """No configured model produced an answer."""


class _ModelGone(Exception):
    pass


class _Transient(Exception):
    pass


def reset_state() -> None:
    """Forget dead models (tests; a new container starts empty anyway)."""
    _unavailable_models.clear()


def unavailable_models() -> set[str]:
    return set(_unavailable_models)


@contextmanager
def message_budget(seconds: float = LLM_BUDGET_SECONDS):
    """Share one LLM time budget across every call made while handling a message."""
    token = _deadline.set(time.monotonic() + seconds)
    try:
        yield
    finally:
        _deadline.reset(token)


def _remaining() -> float:
    deadline = _deadline.get()
    return float("inf") if deadline is None else deadline - time.monotonic()


def _settings(model: str) -> dict:
    for prefix, settings in _MODEL_SETTINGS:
        if model.startswith(prefix):
            return settings
    return {}


def _error_text(exc: Exception) -> str:
    return f"{getattr(exc, 'body', '')} {exc}".lower()


def _classify_error(exc: Exception) -> type[Exception] | None:
    status = getattr(exc, "status_code", None)
    text = _error_text(exc)
    if status == 404 or "model_not_found" in text or "decommissioned" in text:
        return _ModelGone
    if status == 429 or (isinstance(status, int) and status >= 500):
        return _Transient
    name = type(exc).__name__
    if name in {"APITimeoutError", "APIConnectionError", "TimeoutException", "ConnectError"}:
        return _Transient
    return None


def _attempt(client, model: str, system_prompt: str, user_text: str, max_tokens: int, json_mode: bool, timeout: float) -> str:
    settings = _settings(model)
    kwargs = dict(
        model=model,
        max_tokens=max(max_tokens, settings.get("min_max_tokens", 0)),
        messages=[{"role": "system", "content": system_prompt}, {"role": "user", "content": user_text}],
        timeout=timeout,
        **settings.get("params", {}),
    )
    if json_mode:
        kwargs["response_format"] = {"type": "json_object"}
    response = client.chat.completions.create(**kwargs)
    choice = response.choices[0]
    content = (choice.message.content or "").strip()
    if not content:
        raise ValueError(f"empty response (finish_reason={getattr(choice, 'finish_reason', None)})")
    return content


def complete(client, system_prompt: str, user_text: str, *, max_tokens: int, json_mode: bool = False, purpose: str = "llm") -> str:
    """Return the first non-empty completion from the model chain."""
    if client is None:
        logger.critical("%s purpose=%s reason=GROQ_API_KEY not set", ALL_MODELS_FAILED_TOKEN, purpose)
        raise LLMUnavailableError("Groq client unavailable")

    for model in GROQ_MODELS:
        if model in _unavailable_models:
            _log_model_unavailable(model, purpose, "skipped: retired earlier in this container")
            continue
        attempts = 0
        use_json = json_mode
        while True:
            remaining = _remaining()
            if remaining < _MIN_ATTEMPT_SECONDS:
                logger.error("LLM time budget exhausted purpose=%s model=%s", purpose, model)
                return _all_failed(purpose)
            attempts += 1
            try:
                return _attempt(client, model, system_prompt, user_text, max_tokens, use_json, min(GROQ_TIMEOUT_SECONDS, remaining))
            except Exception as exc:  # noqa: BLE001 - every failure is classified below
                kind = _classify_error(exc)
                if kind is _ModelGone:
                    _unavailable_models.add(model)
                    _log_model_unavailable(model, purpose, f"retired: {str(exc)[:200]}")
                    break
                if use_json and getattr(exc, "status_code", None) == 400 and ("response_format" in _error_text(exc) or "json" in _error_text(exc)):
                    logger.warning("LLM model=%s rejected JSON mode, retrying without it purpose=%s", model, purpose)
                    use_json = False
                    continue
                if kind is _Transient and attempts < 2 and _remaining() > _MIN_ATTEMPT_SECONDS + _RETRY_BACKOFF_SECONDS:
                    logger.warning("LLM transient error model=%s purpose=%s attempt=%d: %s", model, purpose, attempts, str(exc)[:200])
                    time.sleep(_RETRY_BACKOFF_SECONDS)
                    continue
                logger.error("LLM call failed model=%s purpose=%s: %s", model, purpose, str(exc)[:200])
                break
    return _all_failed(purpose)


# Stable tokens for CloudWatch metric filters (scripts/setup_alarms.sh).
MODEL_UNAVAILABLE_TOKEN = "LLM_MODEL_UNAVAILABLE"
ALL_MODELS_FAILED_TOKEN = "LLM_ALL_MODELS_FAILED"


def _log_model_unavailable(model: str, purpose: str, reason: str) -> None:
    logger.critical("%s model=%s purpose=%s %s", MODEL_UNAVAILABLE_TOKEN, model, purpose, reason)


def _all_failed(purpose: str):
    logger.critical(
        "%s purpose=%s models=%s dead=%s", ALL_MODELS_FAILED_TOKEN, purpose,
        ",".join(GROQ_MODELS) or "(none configured)", ",".join(sorted(_unavailable_models)) or "-",
    )
    raise LLMUnavailableError(f"all models failed for {purpose}")


# ── /health support ─────────────────────────────────────────────────────
# Groq's model list is free (no tokens) and fast. Cached per container so a
# /health ping costs nothing most of the time: 5 minutes after a successful
# check, 1 minute after a failed one so recovery shows up sooner.
_MODELS_URL = "https://api.groq.com/openai/v1/models"
_HEALTH_TTL_SECONDS = 300
_HEALTH_ERROR_TTL_SECONDS = 60
_health_cache: dict = {}


def model_health(api_key: str | None, *, now: float | None = None) -> dict:
    """{"configured", "available", "unavailable", "error", "cached"} for GROQ_MODELS."""
    now = time.monotonic() if now is None else now
    if _health_cache and now < _health_cache["expires"]:
        return {**_health_cache["result"], "cached": True}

    error = None
    listed: set[str] = set()
    if not api_key:
        error = "GROQ_API_KEY not set"
    else:
        try:
            import httpx

            resp = httpx.get(_MODELS_URL, headers={"Authorization": f"Bearer {api_key}"}, timeout=3)
            resp.raise_for_status()
            listed = {m.get("id") for m in resp.json().get("data", []) if m.get("active", True)}
        except Exception as exc:  # noqa: BLE001 - reported, never raised from /health
            error = f"model list failed: {type(exc).__name__}"
    available = [m for m in GROQ_MODELS if m in listed and m not in _unavailable_models]
    result = {
        "configured": list(GROQ_MODELS),
        "available": available,
        "unavailable": [m for m in GROQ_MODELS if m not in available],
        "error": error,
    }
    if not available:
        logger.critical("%s health check: no configured model available configured=%s error=%s", MODEL_UNAVAILABLE_TOKEN, ",".join(GROQ_MODELS) or "(none)", error)
    _health_cache.clear()
    _health_cache.update(result=result, expires=now + (_HEALTH_TTL_SECONDS if not error else _HEALTH_ERROR_TTL_SECONDS))
    return {**result, "cached": False}


def reset_health_cache() -> None:
    _health_cache.clear()
