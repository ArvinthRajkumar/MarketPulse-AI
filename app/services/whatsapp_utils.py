from __future__ import annotations

import hashlib
import hmac
from urllib.parse import urlparse

import httpx

from app.core.config import PHONE_NUMBER_ID, WHATSAPP_API_VERSION, WHATSAPP_APP_SECRET, WHATSAPP_TOKEN, logger


def verify_webhook_signature(payload: bytes, signature: str) -> bool:
    if not WHATSAPP_APP_SECRET:
        logger.critical("WHATSAPP_APP_SECRET is not set — webhook signature verification is DISABLED. Set this in production.")
        return False
    expected = "sha256=" + hmac.new(WHATSAPP_APP_SECRET.encode(), payload, hashlib.sha256).hexdigest()
    return hmac.compare_digest(signature, expected)


def is_safe_url(url: str) -> bool:
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        return False
    hostname = (parsed.hostname or "").lower()
    if hostname in ("localhost", "0.0.0.0", "[::]", "[::1]", "::1"):
        return False
    if hostname.startswith(("127.", "169.254.", "10.", "192.168.")):
        return False
    if hostname.startswith("172."):
        try:
            second_octet = int(hostname.split(".")[1])
            if 16 <= second_octet <= 31:
                return False
        except (IndexError, ValueError):
            return False
    return True


async def send_whatsapp_message(to: str, text: str):
    payload = {
        "messaging_product": "whatsapp",
        "to": to,
        "type": "text",
        "text": {"body": text},
    }
    await _post_whatsapp_payload(to, payload)


async def send_whatsapp_buttons(to: str, body_text: str, buttons: list[dict[str, str]], footer_text: str | None = None, header_text: str | None = None):
    action_buttons = [
        {
            "type": "reply",
            "reply": {"id": button["id"], "title": button["title"]},
        }
        for button in buttons[:3]
    ]
    interactive: dict[str, object] = {
        "type": "button",
        "body": {"text": body_text},
        "action": {"buttons": action_buttons},
    }
    if header_text:
        interactive["header"] = {"type": "text", "text": header_text}
    if footer_text:
        interactive["footer"] = {"text": footer_text}

    payload = {
        "messaging_product": "whatsapp",
        "to": to,
        "type": "interactive",
        "interactive": interactive,
    }
    await _post_whatsapp_payload(to, payload)


async def send_whatsapp_audio(to: str, audio_bytes: bytes, mime_type: str = "audio/wav") -> bool:
    """Upload audio to WhatsApp Media API then send it as a voice note.
    Returns True on success, False on any failure."""
    if not PHONE_NUMBER_ID or not WHATSAPP_TOKEN:
        logger.error("WhatsApp credentials not configured — cannot send audio")
        return False
    try:
        upload_url = f"https://graph.facebook.com/{WHATSAPP_API_VERSION}/{PHONE_NUMBER_ID}/media"
        async with httpx.AsyncClient() as client:
            upload_resp = await client.post(
                upload_url,
                headers={"Authorization": f"Bearer {WHATSAPP_TOKEN}"},
                data={"messaging_product": "whatsapp"},
                files={"file": ("reply.wav", audio_bytes, mime_type)},
                timeout=30,
            )
        if upload_resp.is_error:
            logger.error("WhatsApp media upload failed %s for %s", upload_resp.status_code, to)
            return False

        media_id = upload_resp.json().get("id")
        if not media_id:
            logger.error("WhatsApp media upload returned no id for %s", to)
            return False

        payload = {
            "messaging_product": "whatsapp",
            "to": to,
            "type": "audio",
            "audio": {"id": media_id},
        }
        await _post_whatsapp_payload(to, payload)
        logger.info("Audio reply sent to %s (media_id=%s)", to, media_id)
        return True
    except Exception as exc:
        logger.error("send_whatsapp_audio failed for %s: %s", to, exc)
        return False


async def _post_whatsapp_payload(to: str, payload: dict):
    url = f"https://graph.facebook.com/{WHATSAPP_API_VERSION}/{PHONE_NUMBER_ID}/messages"
    headers = {
        "Authorization": f"Bearer {WHATSAPP_TOKEN}",
        "Content-Type": "application/json",
    }
    async with httpx.AsyncClient() as client:
        resp = await client.post(url, json=payload, headers=headers)
        if resp.is_error:
            logger.error("WhatsApp API error %s for %s", resp.status_code, to)
            resp.raise_for_status()
    logger.info("Reply sent to %s", to)
