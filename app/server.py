import hmac
import json
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import PlainTextResponse

from app.core.config import ALERTS_API_KEY, APP_TITLE, STALE_MESSAGE_MAX_AGE_SECONDS, TEST_API_KEY, VERIFY_TOKEN, logger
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
from app.services.audio_utils import AUDIO_FALLBACK, cleanup_audio, download_audio_from_url, download_whatsapp_audio, synthesize_speech_sarvam, transcribe_audio_sarvam
from app.services.message_processor import BUTTON_CONFIRM_ID, BUTTON_EDIT_ID, cancel_pending_event, confirm_pending_event, process_business_message
from app.services.whatsapp_utils import is_safe_url, send_whatsapp_audio, send_whatsapp_buttons, send_whatsapp_message, verify_webhook_signature
from app.storage.database import init_db
from app.storage.state_store import processed_store
from app.utils.input_utils import sanitize_input, sanitize_output


@asynccontextmanager
async def lifespan(_: FastAPI):
    processed_store.load()
    try:
        init_db()
        logger.info("Database initialized")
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
        and params.get("hub.verify_token") == VERIFY_TOKEN
    ):
        logger.info("Webhook verified")
        return PlainTextResponse(params.get("hub.challenge"))
    raise HTTPException(status_code=403, detail="Verification failed")


@app.post("/webhook")
async def receive_message(request: Request):
    raw_body = await request.body()
    signature = request.headers.get("X-Hub-Signature-256", "")
    if not verify_webhook_signature(raw_body, signature):
        logger.warning("Webhook signature verification failed")
        raise HTTPException(status_code=403, detail="Invalid signature")

    try:
        body = json.loads(raw_body)
        message = body["entry"][0]["changes"][0]["value"]["messages"][0]
    except Exception:
        return {"status": "ok"}

    msg_type = message.get("type")
    message_id = message.get("id")
    from_number = message["from"]
    message_timestamp = _parse_message_timestamp(message.get("timestamp"))
    logger.info("Received msg_type=%s from %s message_id=%s", msg_type, from_number, message_id)

    if _is_stale_message(message_timestamp):
        logger.info("Ignoring stale WhatsApp delivery for message_id=%s timestamp=%s", message_id, message_timestamp)
        return {"status": "ok", "stale": True}

    if not processed_store.reserve(message_id):
        logger.info("Skipping duplicate WhatsApp delivery for message_id=%s", message_id)
        return {"status": "ok", "deduplicated": True}

    if is_rate_limited(from_number):
        await _send_best_effort(from_number, "சற்று நேரம் கழித்து மீண்டும் முயற்சிக்கவும்.")
        processed_store.mark_processed(message_id)
        return {"status": "ok", "rate_limited": True}

    processing_completed = False
    is_voice_input = False
    try:
        trigger_low_stock_scan_store_id = None
        trigger_working_capital_offer_store_id = None

        if msg_type == "text":
            text = sanitize_input(message["text"]["body"])
            logger.info("Text from %s (%d chars)", from_number, len(text))
            result = process_business_message(text, from_number)
        elif msg_type == "interactive":
            button_reply = ((message.get("interactive") or {}).get("button_reply") or {})
            button_id = button_reply.get("id")
            logger.info("Interactive reply from %s button_id=%s", from_number, button_id)
            if button_id == BUTTON_CONFIRM_ID:
                result = confirm_pending_event(from_number)
                trigger_low_stock_scan_store_id = result.get("trigger_low_stock_scan_store_id") if result.get("trigger_low_stock_scan") else None
                trigger_working_capital_offer_store_id = result.get("trigger_working_capital_offer_store_id") if result.get("trigger_working_capital_offer") else None
            elif button_id == BUTTON_EDIT_ID:
                result = cancel_pending_event(from_number)
            elif button_id and (button_id.startswith(LOAN_BUTTON_GET_PREFIX) or button_id.startswith(LOAN_BUTTON_LATER_PREFIX)):
                result = await handle_loan_offer_button(from_number, button_id)
            elif button_id in {WORKING_CAPITAL_CHECK_ID, WORKING_CAPITAL_NOT_NOW_ID}:
                result = await handle_working_capital_button(from_number, button_id)
            else:
                result = {"ai_reply": "Unsupported action.", "language": "english"}
        elif msg_type == "audio":
            media_id = message["audio"].get("id")
            logger.info("Voice note from %s, media_id=%s", from_number, media_id)
            audio_path = await download_whatsapp_audio(media_id)
            if not audio_path:
                await _send_best_effort(from_number, AUDIO_FALLBACK["tamil"])
                processed_store.mark_processed(message_id)
                processing_completed = True
                return {"status": "ok"}

            try:
                transcript = await transcribe_audio_sarvam(audio_path)
            finally:
                cleanup_audio(audio_path)

            if not transcript:
                await _send_best_effort(from_number, AUDIO_FALLBACK["tamil"])
                processed_store.mark_processed(message_id)
                processing_completed = True
                return {"status": "ok"}

            transcript = sanitize_input(transcript)
            logger.info("Voice transcript from %s (%d chars)", from_number, len(transcript))
            is_voice_input = True
            result = process_business_message(transcript, from_number, input_type="voice")
        else:
            processed_store.mark_processed(message_id)
            processing_completed = True
            return {"status": "ok"}

        if result.get("needs_confirmation"):
            await _send_buttons(from_number, result["confirmation_text"], result["confirmation_buttons"], footer=result.get("confirmation_footer"))
        else:
            reply = result.get("clarification_question") if result.get("needs_clarification") else result.get("ai_reply")
            reply = sanitize_output(reply)
            if is_voice_input:
                tts_sent = await _send_voice_reply(from_number, reply, result.get("language", "tamil"))
                if not tts_sent:
                    await _send_best_effort(from_number, reply)
            else:
                await _send_best_effort(from_number, reply)
            if trigger_low_stock_scan_store_id:
                await send_low_stock_alerts(trigger_low_stock_scan_store_id)
            if trigger_working_capital_offer_store_id:
                await send_working_capital_offer(trigger_working_capital_offer_store_id, result.get("language"))

        processed_store.mark_processed(message_id)
        processing_completed = True
        return {"status": "ok"}
    finally:
        if not processing_completed:
            processed_store.release(message_id)


async def _send_best_effort(to: str, text: str):
    try:
        await send_whatsapp_message(to, text)
    except Exception as exc:
        logger.error("WhatsApp send error: %s", exc)


async def _send_buttons(to: str, text: str, buttons: list[dict[str, str]], footer: str | None = None):
    try:
        await send_whatsapp_buttons(to, text, buttons, footer_text=footer)
    except Exception as exc:
        logger.error("WhatsApp interactive send error: %s", exc)
        fallback_text = f"{text}\n\nReply with CONFIRM or EDIT."
        await _send_best_effort(to, fallback_text)


async def _send_voice_reply(to: str, text: str, language: str) -> bool:
    """Synthesize TTS and send as WhatsApp audio. Returns True on success, False to fall back to text."""
    try:
        audio_bytes = await synthesize_speech_sarvam(text, language)
        if not audio_bytes:
            return False
        return await send_whatsapp_audio(to, audio_bytes)
    except Exception as exc:
        logger.error("TTS voice reply failed for %s: %s", to, exc)
        return False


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


@app.post("/test")
async def test_message(request: Request):
    if not TEST_API_KEY:
        raise HTTPException(status_code=403, detail="Test endpoint is disabled")
    provided_key = request.headers.get("X-API-Key", "")
    if not hmac.compare_digest(provided_key, TEST_API_KEY):
        raise HTTPException(status_code=403, detail="Invalid API key")

    body = await request.json()
    text = body.get("message", "")
    audio_url = body.get("audio_url", "")
    raw_from = str(body.get("from_number", "")).strip()
    if not raw_from or not raw_from.lstrip("+").isdigit() or not (7 <= len(raw_from.lstrip("+")) <= 15):
        raise HTTPException(status_code=400, detail="from_number must be a valid phone number")
    from_number = raw_from

    if audio_url:
        if not is_safe_url(audio_url):
            raise HTTPException(status_code=400, detail="Invalid audio URL")
        logger.info("Test audio from %s", from_number)
        audio_path = await download_audio_from_url(audio_url)
        if not audio_path:
            raise HTTPException(status_code=400, detail="Could not download audio from URL")
        try:
            transcript = await transcribe_audio_sarvam(audio_path)
        finally:
            cleanup_audio(audio_path)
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

    body = await request.json() if request.headers.get("content-type", "").startswith("application/json") else {}
    store_id = body.get("store_id") if isinstance(body, dict) else None
    return await send_low_stock_alerts(store_id)


@app.get("/health")
def health():
    return {"status": "ok", "message": "MarketPulse running"}
