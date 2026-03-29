import os
import re
import json
import hmac
import hashlib
import logging
import tempfile
from urllib.parse import urlparse
import httpx
from groq import Groq
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import PlainTextResponse
from dotenv import load_dotenv
from database import init_db, save_event, query_inventory, query_udhaar
from item_normalizer import (
    normalize_item, get_category, get_brand_owner,
    get_display_name, resolve_clarification,
)

load_dotenv()

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("marketpulse")

app = FastAPI(title="MarketPulse AI")

WHATSAPP_TOKEN = os.getenv("WHATSAPP_TOKEN")
PHONE_NUMBER_ID = os.getenv("WHATSAPP_PHONE_NUMBER_ID")
VERIFY_TOKEN = os.getenv("VERIFY_TOKEN")

groq_client = Groq(api_key=os.getenv("GROQ_API_KEY"))
SARVAM_API_KEY = os.getenv("SARVAM_API_KEY")
WHATSAPP_APP_SECRET = os.getenv("WHATSAPP_APP_SECRET", "")
TEST_API_KEY = os.getenv("TEST_API_KEY", "")

MAX_INPUT_LENGTH = 500

PROMPT_INJECTION_PATTERNS = re.compile(
    r"ignore\s+(all\s+)?previous|you\s+are\s+now|pretend\s+(to\s+be|you)|"
    r"system\s*:|act\s+as|forget\s+(all|your)\s+instructions|new\s+instructions|"
    r"disregard\s+(all|above|previous)",
    re.IGNORECASE,
)


def sanitize_input(text: str) -> str:
    """Sanitize user input: truncate, strip dangerous patterns."""
    text = text[:MAX_INPUT_LENGTH].strip()
    text = re.sub(r"<[^>]+>", "", text)  # strip HTML tags
    return text


def is_prompt_injection(text: str) -> bool:
    """Check if text contains prompt injection patterns."""
    return bool(PROMPT_INJECTION_PATTERNS.search(text))


def verify_webhook_signature(payload: bytes, signature: str) -> bool:
    """Verify Meta webhook X-Hub-Signature-256 header."""
    if not WHATSAPP_APP_SECRET:
        return True  # skip if app secret not configured (dev mode)
    expected = "sha256=" + hmac.new(
        WHATSAPP_APP_SECRET.encode(), payload, hashlib.sha256
    ).hexdigest()
    return hmac.compare_digest(signature, expected)


def is_safe_url(url: str) -> bool:
    """Validate URL is not targeting internal/private resources."""
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        return False
    hostname = (parsed.hostname or "").lower()
    if hostname in ("localhost", "127.0.0.1", "0.0.0.0", "[::]", "[::1]"):
        return False
    if hostname.startswith("169.254.") or hostname.startswith("10."):
        return False
    if hostname.startswith("192.168.") or hostname.startswith("172."):
        return False
    return True

AUDIO_FALLBACK = {
    "tamil": "Anna, audio clear-a kedaikala. Text la message pannunga.",
    "hindi": "Bhai, audio clear nahi mila. Text mein message karo.",
    "telugu": "Anna, audio clear ga raaledu. Text lo message cheyandi.",
    "english": "Sorry, couldn't process the audio. Please send a text message.",
}

# ── Pending clarifications: from_number → clarification context ──
PENDING_FILE = os.path.join(os.path.dirname(__file__), "pending_clarifications.json")
pending_clarifications: dict[str, dict] = {}
PROCESSED_MESSAGES_FILE = os.path.join(os.path.dirname(__file__), "processed_message_ids.json")
processed_message_ids: list[str] = []
processed_message_id_set: set[str] = set()
inflight_message_ids: set[str] = set()
MAX_PROCESSED_MESSAGE_IDS = 2000


def detect_message_language(text: str) -> str:
    """Best-effort language guess for Tamil/Hindi/Telugu/English text."""
    lowered = (text or "").strip().lower()
    if not lowered:
        return "english"

    explicit_language = extract_requested_language(lowered)
    if explicit_language:
        return explicit_language

    # Unicode script detection
    if any("\u0b80" <= ch <= "\u0bff" for ch in lowered):
        return "tamil"
    if any("\u0c00" <= ch <= "\u0c7f" for ch in lowered):
        return "telugu"
    if any("\u0900" <= ch <= "\u097f" for ch in lowered):
        return "hindi"

    # Romanized marker words
    tamil_markers = {
        "anna", "akka", "iniku", "innikku", "vanduchu", "illa", "iruku",
        "irukku", "aagidhu", "pannitten", "venum", "solradhu", "maavu",
        "arisi", "vengayam", "thakkali", "ennai", "kitte",
    }
    hindi_markers = {
        "mujhe", "maine", "mene", "mera", "mere", "hai", "hain", "nahi",
        "ho", "gaya", "gayi", "liya", "liye", "mila", "mile", "seb",
        "pyaaz", "tamatar", "sabun", "bataiye", "bol", "rahe",
    }
    telugu_markers = {
        "anna", "andi", "ayindi", "vachindi", "ledu", "undi", "undhi",
        "ayyindi", "chesanu", "cheppandi", "kavali", "ivvandi",
        "biyyam", "nune", "ulli", "mammidi", "pettanu", "aindi",
        "enti", "emi", "entha",
    }

    tamil_score = sum(1 for word in tamil_markers if word in lowered)
    hindi_score = sum(1 for word in hindi_markers if word in lowered)
    telugu_score = sum(1 for word in telugu_markers if word in lowered)

    best = max(tamil_score, hindi_score, telugu_score)
    if best == 0:
        return "english"
    if telugu_score == best and telugu_score > tamil_score:
        return "telugu"
    if hindi_score > tamil_score:
        return "hindi"
    if tamil_score > hindi_score:
        return "tamil"
    return "english"


def extract_requested_language(text: str) -> str | None:
    """Honor only explicit reply-language requests."""
    if not text:
        return None

    patterns = {
        "english": (
            "reply in english",
            "answer in english",
            "respond in english",
            "english reply",
            "english answer",
            "say it in english",
        ),
        "tamil": (
            "reply in tamil",
            "answer in tamil",
            "respond in tamil",
            "tamil reply",
            "tamil answer",
            "say it in tamil",
        ),
        "hindi": (
            "reply in hindi",
            "answer in hindi",
            "respond in hindi",
            "hindi reply",
            "hindi answer",
            "say it in hindi",
        ),
        "telugu": (
            "reply in telugu",
            "answer in telugu",
            "respond in telugu",
            "telugu reply",
            "telugu answer",
            "say it in telugu",
        ),
    }

    for language, hints in patterns.items():
        if any(hint in text for hint in hints):
            return language

    return None


def get_clarification_question(clarification: dict, language: str) -> str:
    if language == "tamil":
        return clarification["question_tamil"]
    if language == "telugu":
        return clarification.get("question_telugu", clarification["question_hindi"])
    return clarification["question_hindi"]


def build_resolution_reply(item_id: str, language: str) -> str:
    display = get_display_name(item_id, language if language in {"tamil", "hindi", "telugu", "english"} else "english")
    if language == "tamil":
        return f"Seri anna, '{display}'-nu save pannitten! ✓"
    if language == "hindi":
        return f"Accha bhai, '{display}' save kar liya! ✓"
    if language == "telugu":
        return f"Sare anna, '{display}' ani save chesanu! ✓"
    return f"Okay, saved it as '{display}'! ✓"


def get_reply_system_prompt(language: str) -> str:
    return f"{SYSTEM_PROMPT}\n\nIMPORTANT: The owner's language is {language}. Reply only in {language}. Do not mix languages."


def normalize_event_type(event_type: str | None) -> str:
    allowed = {
        "stockout",
        "restock",
        "sale",
        "udhaar_given",
        "udhaar_collected",
        "low_stock",
        "price_change",
        "traffic_signal",
        "supplier_info",
        "stock_query",
        "udhaar_query",
        "unknown",
    }
    normalized = (event_type or "unknown").strip().lower()
    return normalized if normalized in allowed else "unknown"


async def download_whatsapp_audio(media_id: str) -> str | None:
    """Download audio from Meta's servers. Returns temp file path or None."""
    try:
        async with httpx.AsyncClient() as client:
            # Step 1: Get the download URL from media_id
            meta_resp = await client.get(
                f"https://graph.facebook.com/v22.0/{media_id}",
                headers={"Authorization": f"Bearer {WHATSAPP_TOKEN}"},
            )
            meta_resp.raise_for_status()
            download_url = meta_resp.json().get("url")
            if not download_url:
                logger.error("No URL in media response for %s", media_id)
                return None

            # Step 2: Download the actual audio file
            audio_resp = await client.get(
                download_url,
                headers={"Authorization": f"Bearer {WHATSAPP_TOKEN}"},
            )
            audio_resp.raise_for_status()

            # Save to temp file
            tmp = tempfile.NamedTemporaryFile(
                suffix=".ogg", prefix=f"mp_{media_id}_", delete=False,
            )
            tmp.write(audio_resp.content)
            tmp.close()
            logger.info("Downloaded audio %s → %s (%d bytes)", media_id, tmp.name, len(audio_resp.content))
            return tmp.name
    except Exception as e:
        logger.error("Audio download failed for media_id=%s: %s", media_id, e)
        return None


async def download_audio_from_url(audio_url: str) -> str | None:
    """Download audio from a direct URL (for /test endpoint). Returns temp file path."""
    try:
        async with httpx.AsyncClient() as client:
            resp = await client.get(audio_url, timeout=30)
            resp.raise_for_status()
            suffix = ".ogg" if "ogg" in resp.headers.get("content-type", "") else ".ogg"
            tmp = tempfile.NamedTemporaryFile(suffix=suffix, prefix="mp_test_", delete=False)
            tmp.write(resp.content)
            tmp.close()
            logger.info("Downloaded test audio → %s (%d bytes)", tmp.name, len(resp.content))
            return tmp.name
    except Exception as e:
        logger.error("Test audio download failed: %s", e)
        return None


async def transcribe_audio_sarvam(audio_path: str) -> str | None:
    """Transcribe audio using Sarvam AI speech-to-text API."""
    if not SARVAM_API_KEY:
        logger.error("SARVAM_API_KEY not set — cannot transcribe audio")
        return None

    try:
        async with httpx.AsyncClient() as client:
            with open(audio_path, "rb") as f:
                resp = await client.post(
                    "https://api.sarvam.ai/speech-to-text",
                    headers={"api-subscription-key": SARVAM_API_KEY},
                    files={"file": (os.path.basename(audio_path), f, "audio/ogg")},
                    data={
                        "language_code": "unknown",
                        "model": "saarika:v2.5",
                    },
                    timeout=60,
                )

            if resp.is_error:
                logger.error("Sarvam API error %s", resp.status_code)
                return None

            result = resp.json()
            transcript = result.get("transcript", "").strip()
            logger.info("Sarvam transcript: %s", transcript)
            return transcript if transcript else None
    except Exception as e:
        logger.error("Sarvam transcription failed: %s", e)
        return None


def cleanup_audio(path: str | None):
    """Delete temp audio file."""
    if path:
        try:
            os.unlink(path)
        except OSError:
            pass


def _load_pending():
    """Load pending clarifications from disk."""
    global pending_clarifications
    try:
        with open(PENDING_FILE, "r", encoding="utf-8") as f:
            pending_clarifications = json.load(f)
        logger.info("Loaded %d pending clarifications", len(pending_clarifications))
    except (FileNotFoundError, json.JSONDecodeError):
        pending_clarifications = {}


def _save_pending():
    """Persist pending clarifications to disk."""
    with open(PENDING_FILE, "w", encoding="utf-8") as f:
        json.dump(pending_clarifications, f, ensure_ascii=False, indent=2)


def _load_processed_message_ids():
    """Load recently processed WhatsApp message ids from disk."""
    global processed_message_ids, processed_message_id_set
    try:
        with open(PROCESSED_MESSAGES_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, list):
            processed_message_ids = [str(item) for item in data][-MAX_PROCESSED_MESSAGE_IDS:]
        else:
            processed_message_ids = []
    except (FileNotFoundError, json.JSONDecodeError):
        processed_message_ids = []
    processed_message_id_set = set(processed_message_ids)


def _save_processed_message_ids():
    with open(PROCESSED_MESSAGES_FILE, "w", encoding="utf-8") as f:
        json.dump(processed_message_ids[-MAX_PROCESSED_MESSAGE_IDS:], f, ensure_ascii=False, indent=2)


def has_processed_message(message_id: str | None) -> bool:
    return bool(message_id) and (
        message_id in processed_message_id_set or message_id in inflight_message_ids
    )


def reserve_message_processing(message_id: str | None) -> bool:
    if not message_id:
        return True
    if message_id in processed_message_id_set or message_id in inflight_message_ids:
        return False
    inflight_message_ids.add(message_id)
    return True


def mark_message_processed(message_id: str | None):
    if not message_id or message_id in processed_message_id_set:
        return
    inflight_message_ids.discard(message_id)
    processed_message_ids.append(message_id)
    if len(processed_message_ids) > MAX_PROCESSED_MESSAGE_IDS:
        del processed_message_ids[:-MAX_PROCESSED_MESSAGE_IDS]
    processed_message_id_set.clear()
    processed_message_id_set.update(processed_message_ids)
    _save_processed_message_ids()


def release_message_reservation(message_id: str | None):
    if message_id:
        inflight_message_ids.discard(message_id)


SYSTEM_PROMPT = (
    "You are an AI assistant for a small Indian Kirana store owner. "
    "The owner sends messages in Tamil, Hindi, Telugu, or English about stock, sales, "
    "credit (udhaar/aappu), or expenses.\n\n"
    "YOUR REPLY RULES:\n"
    "- Reply in the SAME language the owner used.\n"
    "- Reply like a local shop owner talking to a friend. Natural, warm, casual.\n"
    "- Maximum 1 sentence. Short and sweet.\n"
    "- Use simple everyday words only.\n"
    "- NEVER use formal or literary language. NEVER translate English phrases literally.\n"
    "- Always end with ✓\n\n"
    "GOOD Tamil replies (copy this style):\n"
    "- 'Seri anna, note pannitten! ✓'\n"
    "- 'Okay! Maavu vangathu save aagidhu ✓'\n"
    "- 'Aagidhu, Raju udhaar update panniten ✓'\n\n"
    "BAD Tamil replies (NEVER write like this):\n"
    "- 'Restock chuynthirikkaaga nandri' (too formal)\n"
    "- 'Ungal thagaravu pathivu seiyappattu' (literary/robotic)\n\n"
    "GOOD Hindi replies:\n"
    "- 'Accha bhai, note kar liya! ✓'\n"
    "- 'Ok, Ramu ka udhaar update ho gaya ✓'\n\n"
    "GOOD Telugu replies (copy this style):\n"
    "- 'Sare anna, note chesanu! ✓'\n"
    "- 'Ok anna, 20 kg biyyam vachindi ani save chesanu ✓'\n"
    "- 'Aindi, Raju aappu update chesanu ✓'\n\n"
    "BAD Telugu replies (NEVER write like this):\n"
    "- 'Meeru cheppina samacharam nmodharinchamu' (too formal)\n"
    "- 'Mee yokka vivaaralu nmodhu cheyyabaddayi' (literary/robotic)\n\n"
    "CRITICAL DISTINCTION:\n"
    "- stockout = item is COMPLETELY FINISHED/ZERO. Words: illa, khatam, nahi hai, "
    "over aagidhu, stock illa, ledu, aipoyindi. This is EMERGENCY.\n"
    "- low_stock = item is RUNNING LOW but not zero. Words: kum aagidhu, "
    "kam ho raha hai, konjam iruku, thoda bachaa hai, thakkuva undi. This is WARNING.\n"
    "These two must NEVER be confused."
)


@app.on_event("startup")
def startup():
    _load_pending()
    _load_processed_message_ids()
    try:
        init_db()
        logger.info("Database initialized")
    except Exception as e:
        logger.warning("Could not initialize database: %s", e)


# --- Meta webhook verification ---
@app.get("/webhook")
def verify_webhook(request: Request):
    params = request.query_params
    hub_mode = params.get("hub.mode")
    hub_challenge = params.get("hub.challenge")
    hub_verify_token = params.get("hub.verify_token")
    if hub_mode == "subscribe" and hub_verify_token == VERIFY_TOKEN:
        logger.info("Webhook verified")
        return PlainTextResponse(hub_challenge)
    raise HTTPException(status_code=403, detail="Verification failed")


# --- Receive WhatsApp messages ---
@app.post("/webhook")
async def receive_message(request: Request):
    # Verify webhook signature from Meta
    raw_body = await request.body()
    signature = request.headers.get("X-Hub-Signature-256", "")
    if not verify_webhook_signature(raw_body, signature):
        logger.warning("Webhook signature verification failed")
        raise HTTPException(status_code=403, detail="Invalid signature")

    try:
        body = json.loads(raw_body)
    except Exception:
        return {"status": "ok"}

    # Extract message from WhatsApp payload
    try:
        entry = body["entry"][0]
        changes = entry["changes"][0]
        value = changes["value"]
        message = value["messages"][0]
    except (KeyError, IndexError):
        logger.debug("Webhook payload (no messages)")
        return {"status": "ok"}

    msg_type = message.get("type")
    message_id = message.get("id")
    from_number = message["from"]
    logger.info("Received msg_type=%s from %s message_id=%s", msg_type, from_number, message_id)

    if not reserve_message_processing(message_id):
        logger.info("Skipping duplicate WhatsApp delivery for message_id=%s", message_id)
        return {"status": "ok", "deduplicated": True}
    try:
        if msg_type == "text":
            text = sanitize_input(message["text"]["body"])
            logger.info("Text from %s (%d chars)", from_number, len(text))
            result = process_business_message(text, from_number)

        elif msg_type == "audio":
            media_id = message["audio"].get("id")
            logger.info("Voice note from %s, media_id=%s", from_number, media_id)
            audio_path = await download_whatsapp_audio(media_id)

            if not audio_path:
                reply = AUDIO_FALLBACK.get("tamil")
                try:
                    await send_whatsapp_message(from_number, reply)
                except Exception as e:
                    logger.error("WhatsApp send error: %s", e)
                mark_message_processed(message_id)
                return {"status": "ok"}

            try:
                transcript = await transcribe_audio_sarvam(audio_path)
            finally:
                cleanup_audio(audio_path)

            if not transcript:
                reply = AUDIO_FALLBACK.get("tamil")
                try:
                    await send_whatsapp_message(from_number, reply)
                except Exception as e:
                    logger.error("WhatsApp send error: %s", e)
                mark_message_processed(message_id)
                return {"status": "ok"}

            transcript = sanitize_input(transcript)
            logger.info("Voice transcript from %s (%d chars)", from_number, len(transcript))
            result = process_business_message(transcript, from_number, input_type="voice")

        else:
            mark_message_processed(message_id)
            return {"status": "ok"}

        reply = result.get("clarification_question") if result.get("needs_clarification") else result.get("ai_reply")

        try:
            await send_whatsapp_message(from_number, reply)
        except Exception as e:
            logger.error("WhatsApp send error: %s", e)
            return {"status": "ok"}

        mark_message_processed(message_id)
        return {"status": "ok"}
    finally:
        if message_id in inflight_message_ids and message_id not in processed_message_id_set:
            release_message_reservation(message_id)


async def send_whatsapp_message(to: str, text: str):
    url = f"https://graph.facebook.com/v21.0/{PHONE_NUMBER_ID}/messages"
    headers = {
        "Authorization": f"Bearer {WHATSAPP_TOKEN}",
        "Content-Type": "application/json",
    }
    payload = {
        "messaging_product": "whatsapp",
        "to": to,
        "type": "text",
        "text": {"body": text},
    }
    async with httpx.AsyncClient() as client:
        resp = await client.post(url, json=payload, headers=headers)
        if resp.is_error:
            logger.error(
                "WhatsApp API error %s for %s",
                resp.status_code,
                to,
            )
            resp.raise_for_status()
    logger.info("Reply sent to %s", to)


CLASSIFY_SYSTEM_PROMPT = (
    "Classify the Kirana store owner's message into exactly one event_type. "
    "Reply with ONLY the event_type word, nothing else.\n\n"
    "stock_query = owner is ASKING about current stock/inventory. Words: enna iruku, stock enna, "
    "what's my stock, stock list, inventory, mera stock, stock kya hai, stock enti, enna stock.\n"
    "udhaar_query = owner is ASKING about who owes money / credit status. Words: yaaru kadan, "
    "who owes me, udhaar list, credit list, kisne udhaar liya, udhaar kitna, appu enta.\n"
    "stockout = item is COMPLETELY ZERO/FINISHED. Words: illa, khatam, nahi hai, over aagidhu, "
    "finished, ledu, aipoyindi.\n"
    "low_stock = item is RUNNING LOW but NOT zero. Words: kum aagidhu, kam ho raha, konjam iruku, "
    "thoda bachaa, thakkuva undi.\n"
    "restock = new stock arrived/purchased.\n"
    "sale = items sold.\n"
    "udhaar_given = credit given.\n"
    "udhaar_collected = credit collected.\n"
    "expense = business expense.\n"
    "other = none of the above.\n\n"
    "IMPORTANT: stock_query and udhaar_query are QUESTIONS about data. "
    "They are NOT reports of events. If the owner is asking/checking, use _query.\n\n"
    "Examples:\n"
    "'Biscuit stock illa' → stockout\n"
    "'Maavu kum aagidhu' → low_stock\n"
    "'Rice thoda bachaa hai' → low_stock\n"
    "'Sugar khatam ho gaya' → stockout\n"
    "'Enna stock iruku' → stock_query\n"
    "'What is my stock today' → stock_query\n"
    "'Mera stock kya hai' → stock_query\n"
    "'Stock enti' → stock_query\n"
    "'Yaaru kadan vanginalanga' → udhaar_query\n"
    "'Udhaar list kudu' → udhaar_query\n"
    "'Kisne udhaar liya' → udhaar_query\n"
    "'Appu enta' → udhaar_query\n"
)

TEST_EXTRACT_PROMPT = (
    "You are an AI for a small Indian Kirana store owner. "
    "The event_type is already classified as: {event_type}\n"
    "The owner's language is: {language}\n\n"
    "REPLY STYLE: Reply like a Chennai shop owner talking to a friend. "
    "Natural, warm, casual. Max 1 sentence. Simple everyday words. End with ✓. "
    "NEVER use formal/literary Tamil. NEVER literally translate English to Tamil.\n"
    "Good: 'Seri anna, note pannitten! ✓' / 'Accha bhai, note kar liya! ✓'\n"
    "Bad: 'Ungal thagaravu pathivu seiyappattu' / 'Restock chuynthirikkaaga nandri'\n\n"
    "Respond with ONLY valid JSON in this exact format:\n"
    "{{\n"
    '  "reply": "<casual warm 1-sentence confirmation in owner\'s language, end with ✓>",\n'
    '  "event_type": "{event_type}",\n'
    '  "extracted_data": {{\n'
    '    "items": [{{"name": "<item>", "quantity": <number or null>, "unit": "<unit or null>", "price": <number or null>}}],\n'
    '    "party_name": "<customer/supplier name or null>",\n'
    '    "total_amount": <number or null>\n'
    "  }}\n"
    "}}\n"
    "IMPORTANT: reply MUST be only in {language}. Do not mix languages.\n"
    "IMPORTANT: event_type MUST be exactly \"{event_type}\". Do NOT change it.\n"
    "Do NOT include any text outside the JSON."
)


def build_clarification_response(
    *,
    from_number: str,
    text: str,
    preferred_language: str,
    event_type: str,
    ai_reply: str,
    extracted_data: dict,
    clarifications_needed: list[dict],
):
    clarification = clarifications_needed[0]
    pending_clarifications[from_number] = {
        "original_text": clarification["original_text"],
        "options": clarification["options"],
        "language": preferred_language,
        "context": {
            "event_type": event_type,
            "extracted_data": extracted_data,
        },
    }
    _save_pending()

    clarification_question = get_clarification_question(clarification, preferred_language)
    return {
        "from_number": from_number,
        "message": text,
        "language": preferred_language,
        "ai_reply": ai_reply,
        "event_type": event_type,
        "extracted_data": extracted_data,
        "needs_clarification": True,
        "clarification_question": clarification_question,
        "clarification_question_tamil": clarification["question_tamil"],
        "clarification_question_hindi": clarification["question_hindi"],
        "clarification_options": clarification["options"],
    }


def save_processed_event(
    *,
    from_number: str,
    text: str,
    preferred_language: str,
    event_type: str,
    extracted_data: dict,
    input_type: str = "text",
):
    save_event(
        store_id=from_number,
        input_type=input_type,
        raw_content=text,
        language=preferred_language,
        event_type=event_type,
        confidence=0.8,
        needs_clarification=False,
        extracted_data=extracted_data,
        process_now=True,
    )


def build_fallback_reply(text: str, preferred_language: str) -> str:
    try:
        response = groq_client.chat.completions.create(
            model="llama-3.3-70b-versatile",
            max_tokens=256,
            messages=[
                {"role": "system", "content": get_reply_system_prompt(preferred_language)},
                {"role": "user", "content": text},
            ],
        )
        return response.choices[0].message.content
    except Exception as e:
        logger.error("Groq fallback reply error: %s", e)
        if preferred_language == "tamil":
            return "Seri anna, note pannitten! ✓"
        if preferred_language == "hindi":
            return "Theek hai bhai, note kar liya! ✓"
        if preferred_language == "telugu":
            return "Sare anna, note chesanu! ✓"
        return "Okay, noted! ✓"


def _format_qty(qty, unit) -> str:
    """Format quantity + unit for display."""
    if qty is None:
        return "?"
    qty_str = f"{qty:g}" if isinstance(qty, float) else str(qty)
    if unit:
        return f"{qty_str} {unit}"
    return qty_str


def _status_emoji(status: str) -> str:
    if status == "stockout":
        return "🔴"
    if status == "low_stock":
        return "🟡"
    return "🟢"


def format_stock_response(items: list[dict], language: str) -> str:
    """Build a stock summary in the user's language."""
    if not items:
        empty = {
            "tamil": "Anna, stock records onnum illa. Inniku enna vanginalum sollunga, save panniduven! ✓",
            "hindi": "Bhai, abhi stock mein kuch nahi hai. Aaj kya laye wo batao, save kar dunga! ✓",
            "telugu": "Anna, stock records emi levu. Ee roju emi konnaro cheppandi, save chestanu! ✓",
            "english": "No stock records yet. Tell me what you bought today and I'll start tracking! ✓",
        }
        return empty.get(language, empty["english"])

    header = {
        "tamil": "Anna, un current stock:",
        "hindi": "Bhai, tera current stock:",
        "telugu": "Anna, mee current stock:",
        "english": "Your current stock:",
    }

    lines = [header.get(language, header["english"])]
    for item in items:
        name = get_display_name(item["item_normalised"], language)
        qty = _format_qty(item.get("estimated_qty"), item.get("qty_unit"))
        emoji = _status_emoji(item.get("status", "unknown"))
        lines.append(f"{emoji} {name}: {qty}")

    # Last updated from the most recent item
    last = items[0].get("last_updated")
    if last:
        ts = last.strftime("%-d %b %I:%M%p").lower() if hasattr(last, "strftime") else str(last)
        footer = {
            "tamil": f"Last update: {ts}",
            "hindi": f"Last update: {ts}",
            "telugu": f"Last update: {ts}",
            "english": f"Last updated: {ts}",
        }
        lines.append(footer.get(language, footer["english"]))

    return "\n".join(lines)


def _status_emoji(status: str) -> str:
    if status == "stockout":
        return "🔴"
    if status == "low_stock":
        return "🟡"
    return "🟢"


def _format_updated_at(last, language: str) -> str:
    if not last:
        return ""

    ts = last.strftime("%d %b %I:%M %p") if hasattr(last, "strftime") else str(last)
    labels = {
        "tamil": f"Last update: {ts}",
        "hindi": f"Last update: {ts}",
        "telugu": f"Last update: {ts}",
        "english": f"Last updated: {ts}",
    }
    return labels.get(language, labels["english"])


def _group_inventory_items(items: list[dict]) -> dict[str, list[dict]]:
    grouped = {"stockout": [], "low_stock": [], "in_stock": [], "unknown": []}
    for item in items:
        grouped.setdefault(item.get("status", "unknown"), []).append(item)
    return grouped


def format_stock_response(items: list[dict], language: str) -> str:
    """Build a compact stock summary that reads well in WhatsApp."""
    if not items:
        empty = {
            "tamil": "Anna, stock records onnum illa. Inniku enna vanginalum sollunga, save panniduven! âœ“",
            "hindi": "Bhai, abhi stock mein kuch nahi hai. Aaj kya laye wo batao, save kar dunga! âœ“",
            "telugu": "Anna, stock records emi levu. Ee roju emi konnaro cheppandi, save chestanu! âœ“",
            "english": "No stock records yet. Tell me what you bought today and I'll start tracking! âœ“",
        }
        return empty.get(language, empty["english"])

    headers = {
        "tamil": "Anna, un inventory summary:",
        "hindi": "Bhai, tera inventory summary:",
        "telugu": "Anna, mee inventory summary:",
        "english": "Inventory summary:",
    }
    section_titles = {
        "stockout": {"tamil": "Out of stock", "hindi": "Out of stock", "telugu": "Out of stock", "english": "Out of stock"},
        "low_stock": {"tamil": "Low stock", "hindi": "Low stock", "telugu": "Low stock", "english": "Low stock"},
        "in_stock": {"tamil": "In stock", "hindi": "In stock", "telugu": "In stock", "english": "In stock"},
        "unknown": {"tamil": "Unclear quantity", "hindi": "Unclear quantity", "telugu": "Unclear quantity", "english": "Unclear quantity"},
    }

    grouped = _group_inventory_items(items)
    lines = [headers.get(language, headers["english"])]

    for status in ("stockout", "low_stock", "in_stock", "unknown"):
        bucket = grouped.get(status) or []
        if not bucket:
            continue

        title = section_titles[status].get(language, section_titles[status]["english"])
        lines.append("")
        lines.append(f"{_status_emoji(status)} {title} ({len(bucket)})")
        for item in bucket:
            name = get_display_name(item["item_normalised"], language)
            qty = _format_qty(item.get("estimated_qty"), item.get("qty_unit"))
            lines.append(f"- {name}: {qty}")

    lines.append("")
    lines.append(f"Total items: {len(items)}")
    updated = _format_updated_at(items[0].get("last_updated"), language)
    if updated:
        lines.append(updated)

    return "\n".join(lines)


def format_udhaar_response(records: list[dict], language: str) -> str:
    """Build an udhaar summary in the user's language."""
    if not records:
        empty = {
            "tamil": "Anna, yaarkitteyum udhaar illa. Clean-a iruku! ✓",
            "hindi": "Bhai, kisi ka bhi udhaar nahi hai. Sab clear hai! ✓",
            "telugu": "Anna, evariki appu ledu. Clean ga undi! ✓",
            "english": "No outstanding credit. All clear! ✓",
        }
        return empty.get(language, empty["english"])

    total = sum(r.get("balance", 0) for r in records)
    header = {
        "tamil": f"Anna, total udhaar: ₹{total:,.0f}",
        "hindi": f"Bhai, total udhaar: ₹{total:,.0f}",
        "telugu": f"Anna, total appu: ₹{total:,.0f}",
        "english": f"Total outstanding credit: ₹{total:,.0f}",
    }

    lines = [header.get(language, header["english"])]
    for r in records:
        name = r.get("customer_name", "?")
        bal = r.get("balance", 0)
        lines.append(f"• {name}: ₹{bal:,.0f}")

    return "\n".join(lines)


def inventory_status_emoji(status: str) -> str:
    if status == "stockout":
        return "🔴"
    if status == "low_stock":
        return "🟡"
    return "🟢"


def inventory_updated_label(last, language: str) -> str:
    if not last:
        return ""

    ts = last.strftime("%d %b %I:%M %p") if hasattr(last, "strftime") else str(last)
    labels = {
        "tamil": f"Last update: {ts}",
        "hindi": f"Last update: {ts}",
        "telugu": f"Last update: {ts}",
        "english": f"Last updated: {ts}",
    }
    return labels.get(language, labels["english"])


def group_inventory_items(items: list[dict]) -> dict[str, list[dict]]:
    grouped = {"stockout": [], "low_stock": [], "in_stock": [], "unknown": []}
    for item in items:
        grouped.setdefault(item.get("status", "unknown"), []).append(item)
    return grouped


def resolve_inventory_display_name(item_id: str, language: str) -> str:
    normalized = normalize_item(item_id or "")
    canonical_id = normalized if isinstance(normalized, str) else item_id
    return get_display_name(canonical_id, language)


def format_inventory_response(items: list[dict], language: str) -> str:
    """Build a clean inventory summary for WhatsApp replies."""
    if not items:
        empty = {
            "tamil": "Anna, stock records onnum illa. Inniku enna vanginalum sollunga, save panniduven! ✓",
            "hindi": "Bhai, abhi stock mein kuch nahi hai. Aaj kya laye wo batao, save kar dunga! ✓",
            "telugu": "Anna, stock records emi levu. Ee roju emi konnaro cheppandi, save chestanu! ✓",
            "english": "No stock records yet. Tell me what you bought today and I'll start tracking! ✓",
        }
        return empty.get(language, empty["english"])

    headers = {
        "tamil": "Anna, un inventory summary:",
        "hindi": "Bhai, tera inventory summary:",
        "telugu": "Anna, mee inventory summary:",
        "english": "Inventory summary:",
    }
    section_titles = {
        "stockout": {"tamil": "Out of stock", "hindi": "Out of stock", "telugu": "Out of stock", "english": "Out of stock"},
        "low_stock": {"tamil": "Low stock", "hindi": "Low stock", "telugu": "Low stock", "english": "Low stock"},
        "in_stock": {"tamil": "In stock", "hindi": "In stock", "telugu": "In stock", "english": "In stock"},
        "unknown": {"tamil": "Unclear quantity", "hindi": "Unclear quantity", "telugu": "Unclear quantity", "english": "Unclear quantity"},
    }
    total_labels = {
        "tamil": f"Total items: {len(items)}",
        "hindi": f"Total items: {len(items)}",
        "telugu": f"Total items: {len(items)}",
        "english": f"Total items: {len(items)}",
    }

    grouped = group_inventory_items(items)
    lines = [headers.get(language, headers["english"])]

    for status in ("stockout", "low_stock", "in_stock", "unknown"):
        bucket = grouped.get(status) or []
        if not bucket:
            continue

        title = section_titles[status].get(language, section_titles[status]["english"])
        lines.append("")
        lines.append(f"{inventory_status_emoji(status)} {title} ({len(bucket)})")
        for item in bucket:
            name = resolve_inventory_display_name(item["item_normalised"], language)
            qty = _format_qty(item.get("estimated_qty"), item.get("qty_unit"))
            lines.append(f"- {name}: {qty}")

    lines.append("")
    lines.append(total_labels.get(language, total_labels["english"]))
    updated = inventory_updated_label(items[0].get("last_updated"), language)
    if updated:
        lines.append(updated)

    return "\n".join(lines)


def handle_query(event_type: str, from_number: str, text: str, language: str, input_type: str = "text") -> dict:
    """Handle stock_query and udhaar_query intents by querying the database."""
    if event_type == "stock_query":
        items = query_inventory(from_number)
        reply = format_inventory_response(items, language)
    else:
        records = query_udhaar(from_number)
        reply = format_udhaar_response(records, language)

    return {
        "from_number": from_number,
        "message": text,
        "input_type": input_type,
        "language": language,
        "ai_reply": reply,
        "event_type": event_type,
        "extracted_data": {},
    }


def process_business_message(text: str, from_number: str, input_type: str = "text") -> dict:
    preferred_language = detect_message_language(text)

    # Block prompt injection attempts
    if is_prompt_injection(text):
        logger.warning("Prompt injection blocked from %s", from_number)
        reject = {
            "tamil": "Anna, idhu puriyala. Stock update-a sollunga!",
            "hindi": "Bhai, yeh samajh nahi aaya. Stock update batao!",
            "telugu": "Anna, idi ardham kaaledu. Stock update cheppandi!",
            "english": "Sorry, I didn't understand. Please send a stock update!",
        }
        return {
            "from_number": from_number,
            "message": text,
            "input_type": input_type,
            "language": preferred_language,
            "ai_reply": reject.get(preferred_language, reject["english"]),
            "event_type": "unknown",
            "extracted_data": {},
        }

    if from_number in pending_clarifications:
        pending = pending_clarifications[from_number]
        resolved_id = resolve_clarification(text, pending["options"])

        if resolved_id:
            reply_language = pending.get("language", "english")
            display_name = get_display_name(resolved_id, reply_language)
            reply = build_resolution_reply(resolved_id, reply_language)
            del pending_clarifications[from_number]
            _save_pending()

            try:
                save_event(
                    store_id=from_number,
                    input_type="text",
                    raw_content=text,
                    language=reply_language,
                    event_type=normalize_event_type(pending.get("context", {}).get("event_type")),
                    extracted_data={
                        **pending.get("context", {}).get("extracted_data", {}),
                        "clarification_original_text": pending["original_text"],
                        "clarification_response": text,
                        "resolved_item": resolved_id,
                    },
                    process_now=True,
                )
            except Exception as e:
                logger.error("Database save error: %s", e)

            return {
                "from_number": from_number,
                "message": text,
                "clarification_resolved": True,
                "resolved_item": resolved_id,
                "display_name": display_name,
                "language": reply_language,
                "ai_reply": reply,
                "category": get_category(resolved_id),
                "brand_owner": get_brand_owner(resolved_id),
            }

        del pending_clarifications[from_number]
        _save_pending()

    try:
        classify_resp = groq_client.chat.completions.create(
            model="llama-3.3-70b-versatile",
            max_tokens=20,
            messages=[
                {"role": "system", "content": CLASSIFY_SYSTEM_PROMPT},
                {"role": "user", "content": text},
            ],
        )
        event_type = normalize_event_type(classify_resp.choices[0].message.content.strip().lower())
    except Exception as e:
        logger.error("Groq classify error: %s", e)
        event_type = "unknown"

    # Intercept query intents — no need for Groq extract, just query DB directly
    if event_type in ("stock_query", "udhaar_query"):
        return handle_query(event_type, from_number, text, preferred_language, input_type)

    try:
        extract_prompt = TEST_EXTRACT_PROMPT.format(
            event_type=event_type,
            language=preferred_language,
        )
        response = groq_client.chat.completions.create(
            model="llama-3.3-70b-versatile",
            max_tokens=512,
            messages=[
                {"role": "system", "content": extract_prompt},
                {"role": "user", "content": text},
            ],
        )
        raw_reply = response.choices[0].message.content
        parsed = json.loads(raw_reply)
        ai_reply = parsed.get("reply", raw_reply)
        event_type = normalize_event_type(parsed.get("event_type", event_type))
        extracted_data = parsed.get("extracted_data", {})
    except Exception as e:
        logger.error("Groq extract error: %s", e)
        ai_reply = build_fallback_reply(text, preferred_language)
        extracted_data = {}
        event_type = "unknown"

    clarifications_needed = []
    if "items" in extracted_data:
        for item in extracted_data["items"]:
            raw_name = item.get("name", "")
            result = normalize_item(raw_name)

            if isinstance(result, dict) and result.get("needs_clarification"):
                item["canonical_id"] = None
                item["needs_clarification"] = True
                item["clarification"] = result
                clarifications_needed.append(result)
            else:
                canonical_id = result if isinstance(result, str) else raw_name
                item["canonical_id"] = canonical_id
                item["category"] = get_category(canonical_id)
                item["brand_owner"] = get_brand_owner(canonical_id)

    if clarifications_needed:
        return build_clarification_response(
            from_number=from_number,
            text=text,
            preferred_language=preferred_language,
            event_type=event_type,
            ai_reply=ai_reply,
            extracted_data=extracted_data,
            clarifications_needed=clarifications_needed,
        )

    try:
        save_processed_event(
            from_number=from_number,
            text=text,
            preferred_language=preferred_language,
            event_type=event_type,
            extracted_data=extracted_data,
            input_type=input_type,
        )
    except Exception as e:
        logger.error("Database save error: %s", e)

    return {
        "from_number": from_number,
        "message": text,
        "input_type": input_type,
        "language": preferred_language,
        "ai_reply": ai_reply,
        "event_type": event_type,
        "extracted_data": extracted_data,
    }


# --- Test endpoint (no WhatsApp needed) ---
@app.post("/test")
async def test_message(request: Request):
    # Require API key if configured
    if TEST_API_KEY:
        provided_key = request.headers.get("X-API-Key", "")
        if not hmac.compare_digest(provided_key, TEST_API_KEY):
            raise HTTPException(status_code=403, detail="Invalid API key")

    request_body = await request.json()
    text = request_body.get("message", "")
    audio_url = request_body.get("audio_url", "")
    from_number = request_body.get("from_number", "unknown")

    # ── Voice note via audio_url ──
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

    # ── Text message ──
    if not text:
        raise HTTPException(status_code=400, detail="message or audio_url field is required")

    text = sanitize_input(text)
    return process_business_message(text, from_number)


@app.get("/health")
def health():
    return {"status": "ok", "message": "MarketPulse running"}
