import asyncio
import hmac
import os
import json
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, PlainTextResponse

from app.core.config import ALERTS_API_KEY, APP_TITLE, ENABLE_TEST_ENDPOINT, LOAN_FEATURE_ENABLED, STALE_MESSAGE_MAX_AGE_SECONDS, TEST_ALLOWED_NUMBERS, TEST_API_KEY, VERIFY_TOKEN, logger
from app.middleware.rate_limiter import is_rate_limited
from app.services.alert_service import (
    LOAN_BUTTON_GET_PREFIX,
    LOAN_BUTTON_LATER_PREFIX,
    WORKING_CAPITAL_CHECK_ID,
    WORKING_CAPITAL_NOT_NOW_ID,
    handle_loan_offer_button,
    handle_working_capital_button,
    send_low_stock_alerts,
    send_working_capital_offer,
)
from app.services.audio_utils import AUDIO_FALLBACK, download_audio_from_url, download_whatsapp_audio, transcribe_audio_sarvam
from app.services import llm
from app.services.formatters import build_unknown_reply
from app.services.voice_jobs import enqueue_voice_note
from app.services.message_processor import BUTTON_CONFIRM_ID, BUTTON_EDIT_ID, cancel_pending_event, confirm_pending_event, process_business_message
from app.services.whatsapp_utils import is_safe_url, send_whatsapp_buttons, send_whatsapp_message, verify_webhook_signature
from app.storage.database import cleanup_stale_pending_states, init_db, ping_db, query_fragmented_inventory_items, query_store_last_language
from app.storage.state_store import processed_store
from app.utils.input_utils import sanitize_input, sanitize_output

_RATE_LIMIT_MESSAGES = {
    "tamil": "சற்று நேரம் கழித்து மீண்டும் முயற்சிக்கவும்.",
    "hindi": "थोड़ी देर बाद फिर कोशिश करो।",
    "telugu": "కాసేపు తర్వాత మళ్ళీ ప్రయత్నించండి.",
    "kannada": "ಸ್ವಲ್ಪ ಸಮಯ ಬಿಟ್ಟು ಮತ್ತೆ ಪ್ರಯತ್ನಿಸಿ.",
    "english": "Please try again in a moment.",
}


@asynccontextmanager
async def lifespan(_: FastAPI):
    try:
        init_db()
        logger.info("Database initialized")
        cleaned = cleanup_stale_pending_states()
        if cleaned:
            logger.info("Cleaned %d stale pending states", cleaned)
    except RuntimeError:
        raise  # Missing env vars or DB connection failure - fail fast
    except Exception as exc:
        logger.warning("Could not initialize database: %s", exc)
    yield


app = FastAPI(title=APP_TITLE, lifespan=lifespan)


@app.get("/webhook")
def verify_webhook(request: Request):
    params = request.query_params
    if (
        VERIFY_TOKEN
        and params.get("hub.mode") == "subscribe"
        and hmac.compare_digest(params.get("hub.verify_token", ""), VERIFY_TOKEN)
    ):
        logger.info("Webhook verified")
        return PlainTextResponse(params.get("hub.challenge"))
    raise HTTPException(status_code=403, detail="Verification failed")


_ERROR_MESSAGES = {
    "tamil": "தகவல் கிடைக்கவில்லை. சற்று நேரம் கழித்து முயற்சிக்கவும்.",
    "hindi": "जानकारी नहीं मिली। कुछ देर बाद कोशिश करें।",
    "telugu": "సమాచారం దొరకలేదు. కాసేపు తర్వాత ప్రయత్నించండి.",
    "kannada": "ಮಾಹಿತಿ ಸಿಗಲಿಲ್ಲ. ಸ್ವಲ್ಪ ಸಮಯ ಬಿಟ್ಟು ಪ್ರಯತ್ನಿಸಿ.",
    "english": "Something went wrong. Please try again shortly.",
}


def _store_language(from_number: str) -> str:
    return query_store_last_language(from_number) or "tamil"


def _extract_messages(body) -> list[dict]:
    """Every message in a webhook payload. Meta may batch several messages (and
    several entries/changes) into one delivery; reading only [0][0][0] dropped
    the rest silently. Status updates have no "messages" and yield nothing."""
    messages = []
    for entry in (body.get("entry") or []) if isinstance(body, dict) else []:
        for change in entry.get("changes") or []:
            for message in (change.get("value") or {}).get("messages") or []:
                if isinstance(message, dict) and message.get("from"):
                    messages.append(message)
    return messages


@app.post("/webhook")
async def receive_message(request: Request):
    raw_body = await request.body()
    signature = request.headers.get("X-Hub-Signature-256", "")
    if not verify_webhook_signature(raw_body, signature):
        logger.warning("Webhook signature verification failed")
        raise HTTPException(status_code=403, detail="Invalid signature")

    try:
        messages = _extract_messages(json.loads(raw_body))
    except (ValueError, AttributeError):
        messages = []
    if not messages:
        logger.debug("Webhook payload has no actionable message (status update or malformed)")
        return {"status": "ok"}

    results = [await _process_message(message) for message in messages]
    return results[0] if len(results) == 1 else {"status": "ok", "messages": len(results)}


async def _process_message(message: dict) -> dict:
    msg_type = message.get("type")
    message_id = message.get("id")
    from_number = message["from"]
    request_id = uuid.uuid4().hex[:12]
    message_timestamp = _parse_message_timestamp(message.get("timestamp"))
    logger.info("req=%s msg_type=%s store_id=%s message_id=%s", request_id, msg_type, from_number, message_id)

    if _is_stale_message(message_timestamp):
        logger.info("req=%s Ignoring stale message_id=%s timestamp=%s", request_id, message_id, message_timestamp)
        return {"status": "ok", "stale": True}

    if not processed_store.reserve(message_id):
        logger.info("req=%s Skipping duplicate message_id=%s", request_id, message_id)
        return {"status": "ok", "deduplicated": True}

    return await _respond(message, request_id)


async def _respond(message: dict, request_id: str, *, in_worker: bool = False) -> dict:
    """Handle a reserved message and send the reply. in_worker=True is the async
    voice invocation: rate limiting already happened in the webhook."""
    msg_type = message.get("type")
    message_id = message.get("id")
    from_number = message["from"]
    try:
        if not in_worker:
            if is_rate_limited(from_number):
                lang = _store_language(from_number)
                await _send_best_effort(from_number, _RATE_LIMIT_MESSAGES.get(lang, _RATE_LIMIT_MESSAGES["english"]))
                processed_store.mark_processed(message_id)
                return {"status": "ok", "rate_limited": True}
            # Voice notes leave the request path so the 29 s API Gateway limit
            # cannot be hit; the reservation stays open until the worker runs.
            if msg_type == "audio" and enqueue_voice_note(message, request_id):
                logger.info("req=%s Voice note message_id=%s handed to async worker", request_id, message_id)
                return {"status": "ok", "queued": True}

        if msg_type == "text":
            text = sanitize_input((message.get("text") or {}).get("body"))
            logger.info("req=%s Text from %s (%d chars)", request_id, from_number, len(text))
            result = process_business_message(text, from_number)
        elif msg_type == "interactive":
            result = await _handle_interactive(message, from_number, request_id)
        elif msg_type == "audio":
            result = await _handle_audio(message, from_number, request_id)
        else:
            processed_store.mark_processed(message_id)
            return {"status": "ok"}

        if result.get("needs_confirmation"):
            await _send_buttons(from_number, result["confirmation_text"], result["confirmation_buttons"], footer=result.get("confirmation_footer"))
        else:
            reply = result.get("clarification_question") if result.get("needs_clarification") else result.get("ai_reply")
            await _send_best_effort(from_number, sanitize_output(reply))
            # With loans enabled, a restock gets the working capital offer instead of
            # per-item low-stock alerts, so the owner is not sent several loan messages.
            if result.get("trigger_working_capital_offer"):
                await send_working_capital_offer(from_number, result.get("language"))
            elif result.get("trigger_low_stock_scan"):
                await send_low_stock_alerts(from_number)

        processed_store.mark_processed(message_id)
        return {"status": "ok"}
    except Exception as exc:
        logger.error("req=%s Unhandled error processing message from %s: %s", request_id, from_number, exc, exc_info=True)
        lang = _store_language(from_number)
        await _send_best_effort(from_number, _ERROR_MESSAGES.get(lang, _ERROR_MESSAGES["english"]))
        try:
            processed_store.mark_processed(message_id)
        except Exception:
            # Leave the reservation; cleanup releases it so a Meta retry can run.
            logger.error("req=%s Could not mark message_id=%s processed", request_id, message_id)
        return {"status": "ok", "error": True}


async def process_voice_task(message: dict, request_id: str | None = None) -> dict:
    """Async worker invocation for one voice note queued by the webhook."""
    request_id = request_id or uuid.uuid4().hex[:12]
    message_id = message.get("id")
    # Lambda async delivery is at-least-once; claiming the reservation makes a
    # duplicate delivery a no-op instead of a second reply.
    if not processed_store.claim(message_id):
        logger.info("req=%s Voice task for message_id=%s already handled", request_id, message_id)
        return {"status": "ok", "deduplicated": True}
    logger.info("req=%s Voice worker started message_id=%s store_id=%s", request_id, message_id, message.get("from"))
    return await _respond(message, request_id, in_worker=True)


def run_voice_task(event: dict) -> dict:
    """Sync entry point for lambda_handler. Reuses the thread's event loop
    (asyncio.run would close it and leave Mangum without one on the next
    HTTP invocation in this container)."""
    try:
        loop = asyncio.get_event_loop()
    except RuntimeError:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
    return loop.run_until_complete(process_voice_task(event["message"], event.get("request_id")))


async def _handle_interactive(message: dict, from_number: str, request_id: str) -> dict:
    button_reply = ((message.get("interactive") or {}).get("button_reply") or {})
    button_id = button_reply.get("id")
    logger.info("req=%s Interactive from %s button_id=%s", request_id, from_number, button_id)
    if button_id == BUTTON_CONFIRM_ID:
        return confirm_pending_event(from_number)
    if button_id == BUTTON_EDIT_ID:
        return cancel_pending_event(from_number)
    # Loan buttons (including taps on old messages) only work while the feature is on.
    if LOAN_FEATURE_ENABLED and button_id and (button_id.startswith(LOAN_BUTTON_GET_PREFIX) or button_id.startswith(LOAN_BUTTON_LATER_PREFIX)):
        return await handle_loan_offer_button(from_number, button_id)
    if LOAN_FEATURE_ENABLED and button_id in {WORKING_CAPITAL_CHECK_ID, WORKING_CAPITAL_NOT_NOW_ID}:
        return await handle_working_capital_button(from_number, button_id)
    language = _store_language(from_number)
    return {"ai_reply": build_unknown_reply(language), "language": language}


async def _handle_audio(message: dict, from_number: str, request_id: str) -> dict:
    media_id = (message.get("audio") or {}).get("id")
    logger.info("req=%s Voice note from %s media_id=%s", request_id, from_number, media_id)
    audio = await download_whatsapp_audio(media_id) if media_id else None
    transcript = await transcribe_audio_sarvam(audio) if audio else None

    if not transcript:
        lang = _store_language(from_number)
        return {"ai_reply": AUDIO_FALLBACK.get(lang, AUDIO_FALLBACK["english"]), "language": lang}

    transcript = sanitize_input(transcript)
    logger.info("req=%s Voice transcript from %s (%d chars)", request_id, from_number, len(transcript))
    return process_business_message(transcript, from_number, input_type="voice")


async def _send_best_effort(to: str, text: str | None):
    if not text:
        logger.error("Refusing to send an empty reply to %s", to)
        return
    try:
        await send_whatsapp_message(to, text)
    except Exception as exc:
        # send_whatsapp_message already logged Meta's error code; this keeps the
        # webhook alive so the message is still marked processed.
        logger.error("WhatsApp send error to %s: %s", to, exc)


async def _send_buttons(to: str, text: str, buttons: list[dict[str, str]], footer: str | None = None):
    try:
        await send_whatsapp_buttons(to, text, buttons, footer_text=footer)
    except Exception as exc:
        logger.error("WhatsApp interactive send error to %s: %s", to, exc)
        # The button titles are also accepted as typed replies (see
        # message_processor._TYPED_CONFIRM / _TYPED_EDIT).
        titles = " / ".join(button["title"] for button in buttons)
        await _send_best_effort(to, f"{text}\n\n{titles}")


def _parse_message_timestamp(timestamp_value) -> int | None:
    try:
        return int(str(timestamp_value)) if timestamp_value not in (None, "") else None
    except (TypeError, ValueError):
        return None


def _is_stale_message(message_timestamp: int | None, max_age_seconds: int = STALE_MESSAGE_MAX_AGE_SECONDS) -> bool:
    if not message_timestamp:
        return False
    age_seconds = datetime.now(timezone.utc).timestamp() - float(message_timestamp)
    return age_seconds > max_age_seconds


async def _json_object(request: Request) -> dict:
    """Request body as a JSON object; 400 (not a 500 traceback) for anything else."""
    raw = await request.body()
    if not raw:
        return {}
    try:
        body = json.loads(raw)
    except ValueError:
        raise HTTPException(status_code=400, detail="Body must be JSON")
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail="Body must be a JSON object")
    return body


@app.post("/test")
async def test_message(request: Request):
    if not ENABLE_TEST_ENDPOINT or not TEST_API_KEY:
        raise HTTPException(status_code=403, detail="Test endpoint is disabled")
    provided_key = request.headers.get("X-API-Key", "")
    if not hmac.compare_digest(provided_key, TEST_API_KEY):
        raise HTTPException(status_code=403, detail="Invalid API key")

    body = await _json_object(request)
    text = str(body.get("message") or "")
    audio_url = str(body.get("audio_url") or "")
    raw_from = str(body.get("from_number", "")).strip()
    if not raw_from or not raw_from.lstrip("+").isdigit() or not (7 <= len(raw_from.lstrip("+")) <= 15):
        raise HTTPException(status_code=400, detail="from_number must be a valid phone number")
    if raw_from.lstrip("+") not in TEST_ALLOWED_NUMBERS:
        logger.warning("/test rejected a number outside TEST_ALLOWED_NUMBERS")
        raise HTTPException(status_code=403, detail="from_number is not allowed")
    from_number = raw_from

    if audio_url:
        if not is_safe_url(audio_url):
            raise HTTPException(status_code=400, detail="Invalid audio URL")
        logger.info("Test audio from %s", from_number)
        audio = await download_audio_from_url(audio_url)
        if not audio:
            raise HTTPException(status_code=400, detail="Could not download audio from URL")
        transcript = await transcribe_audio_sarvam(audio)
        if not transcript:
            raise HTTPException(status_code=422, detail="Could not transcribe audio. Send text instead.")
        transcript = sanitize_input(transcript)
        result = process_business_message(transcript, from_number, input_type="voice")
        result["transcript"] = transcript
        return result

    if not text:
        raise HTTPException(status_code=400, detail="message or audio_url field is required")

    return process_business_message(sanitize_input(text), from_number)


@app.post("/internal/low-stock-alerts")
async def trigger_low_stock_alerts(request: Request):
    if not ALERTS_API_KEY:
        raise HTTPException(status_code=403, detail="Internal endpoint is disabled")
    provided_key = request.headers.get("X-API-Key", "")
    if not hmac.compare_digest(provided_key, ALERTS_API_KEY):
        raise HTTPException(status_code=403, detail="Invalid API key")

    store_id = (await _json_object(request)).get("store_id")
    return await send_low_stock_alerts(store_id)


@app.post("/internal/inventory-fragments")
async def trigger_inventory_fragment_report(request: Request):
    """Admin-facing report (not sent to store owners): inventory_state rows
    that never resolved to a real catalog item (category='other',
    brand_owner=None) - likely duplicate line items created by the pre-fix
    normalize_item() bug in app/catalog/item_normalizer.py. Meant to be polled
    by an external scheduler or curled on demand; same auth pattern as
    /internal/low-stock-alerts.
    """
    if not ALERTS_API_KEY:
        raise HTTPException(status_code=403, detail="Internal endpoint is disabled")
    provided_key = request.headers.get("X-API-Key", "")
    if not hmac.compare_digest(provided_key, ALERTS_API_KEY):
        raise HTTPException(status_code=403, detail="Invalid API key")

    store_id = (await _json_object(request)).get("store_id")
    flagged = query_fragmented_inventory_items(store_id)
    return {
        "status": "ok",
        "flagged_count": len(flagged),
        "items": [
            {
                "store_id": row["store_id"],
                "item_normalised": row["item_normalised"],
                "estimated_qty": row.get("estimated_qty"),
                "qty_unit": row.get("qty_unit"),
                "status": row.get("status"),
                "last_updated": row["last_updated"].isoformat() if row.get("last_updated") else None,
            }
            for row in flagged
        ],
    }


@app.get("/health")
def health():
    """503 when no configured LLM model is available: the bot cannot understand
    any business message then, so the deploy smoke test and uptime checks must
    see it. A DB outage stays 200 "degraded", as before. The LLM part is
    cached (see llm.model_health), so most pings make no external call."""
    db_ok = ping_db()
    llm_health = llm.model_health(os.getenv("GROQ_API_KEY"))
    body = {
        "status": "ok" if db_ok and llm_health["available"] else "degraded",
        "db": db_ok,
        "llm": {k: llm_health[k] for k in ("configured", "available", "unavailable", "error", "cached")},
    }
    if not llm_health["available"]:
        return JSONResponse(status_code=503, content={**body, "status": "unavailable"})
    return body
