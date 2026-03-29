from __future__ import annotations

import hashlib
import hmac
from urllib.parse import urlparse

import httpx

from app.core.config import PHONE_NUMBER_ID, WHATSAPP_APP_SECRET, WHATSAPP_TOKEN, logger


def verify_webhook_signature(payload: bytes, signature: str) -> bool:
    if not WHATSAPP_APP_SECRET:
        return True
    expected = "sha256=" + hmac.new(
        WHATSAPP_APP_SECRET.encode(),
        payload,
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(signature, expected)


def is_safe_url(url: str) -> bool:
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        return False
    hostname = (parsed.hostname or "").lower()
    if hostname in ("localhost", "127.0.0.1", "0.0.0.0", "[::]", "[::1]"):
        return False
    if hostname.startswith(("169.254.", "10.", "192.168.", "172.")):
        return False
    return True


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
            logger.error("WhatsApp API error %s for %s", resp.status_code, to)
            resp.raise_for_status()
    logger.info("Reply sent to %s", to)
