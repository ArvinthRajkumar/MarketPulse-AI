from __future__ import annotations

import hashlib
import hmac
import ipaddress
import socket
from urllib.parse import urlparse

import httpx

from app.core.config import PHONE_NUMBER_ID, WHATSAPP_API_VERSION, WHATSAPP_APP_SECRET, WHATSAPP_TOKEN, logger


_TEXT_BODY_LIMIT = 4096
_BUTTON_BODY_LIMIT = 1024


def verify_webhook_signature(payload: bytes, signature: str) -> bool:
    if not WHATSAPP_APP_SECRET:
        logger.error(
            "WHATSAPP_APP_SECRET is not set - rejecting webhook to prevent unauthorized access. "
            "Set WHATSAPP_APP_SECRET in environment variables."
        )
        return False
    if not signature:
        return False
    expected = "sha256=" + hmac.new(WHATSAPP_APP_SECRET.encode(), payload, hashlib.sha256).hexdigest()
    return hmac.compare_digest(signature, expected)


def is_safe_url(url: str) -> bool:
    """Allow only http(s) URLs whose host resolves exclusively to public addresses.

    The old check compared hostname prefixes as strings, so 2130706433,
    0x7f.0.0.1, [::ffff:127.0.0.1], [fd00::1], 100.64.0.1 and any DNS name
    pointing at 127.0.0.1 or 169.254.169.254 all passed. Resolving and checking
    every address closes those. A DNS rebind between this check and the fetch
    is still possible; the only caller is the API-key protected /test endpoint
    and httpx does not follow redirects.
    """
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return False
    try:
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
        infos = socket.getaddrinfo(parsed.hostname, port, proto=socket.IPPROTO_TCP)
    except (OSError, ValueError, UnicodeError):
        return False
    for info in infos:
        address = ipaddress.ip_address(info[4][0].split("%")[0])
        if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped:
            address = address.ipv4_mapped
        if not address.is_global or address.is_multicast:
            return False
    return bool(infos)


async def send_whatsapp_message(to: str, text: str):
    payload = {
        "messaging_product": "whatsapp",
        "to": to,
        "type": "text",
        "text": {"body": text[:_TEXT_BODY_LIMIT]},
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
        # Meta rejects interactive bodies over 1024 chars; a long compound
        # confirmation used to fail here and fall back to plain text.
        "body": {"text": body_text[:_BUTTON_BODY_LIMIT]},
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



# Meta error codes that mean no message will go out to anyone until a human
# fixes the account: billing/payment, account restrictions, expired token.
_ACCOUNT_BLOCKING_CODES = {
    131042: "payment/billing issue on the WhatsApp Business account",
    131031: "WhatsApp Business account locked",
    368: "account temporarily blocked for policy violations",
    190: "access token expired or invalid",
    10: "permission denied for this phone number id",
    200: "permission denied for this phone number id",
}


class WhatsAppSendError(RuntimeError):
    def __init__(self, status: int, code: int | None, title: str, details: str):
        self.status, self.code, self.title, self.details = status, code, title, details
        super().__init__(f"WhatsApp send failed: http={status} code={code} title={title}")


async def _post_whatsapp_payload(to: str, payload: dict):
    url = f"https://graph.facebook.com/{WHATSAPP_API_VERSION}/{PHONE_NUMBER_ID}/messages"
    headers = {
        "Authorization": f"Bearer {WHATSAPP_TOKEN}",
        "Content-Type": "application/json",
    }
    async with httpx.AsyncClient(timeout=10) as client:
        resp = await client.post(url, json=payload, headers=headers)
    if resp.is_error:
        raise _send_error(resp, to)
    logger.info("Reply sent to %s", to)


def _send_error(resp: httpx.Response, to: str) -> WhatsAppSendError:
    """Log Meta's error code and reason (never the message body) and build the
    exception. Billing and account errors are CRITICAL: they silence every store."""
    try:
        error = resp.json().get("error") or {}
    except ValueError:
        error = {}
    code = error.get("code")
    title = str(error.get("error_user_title") or error.get("title") or error.get("message") or "")[:200]
    details = str((error.get("error_data") or {}).get("details") or error.get("error_user_msg") or "")[:300]
    if code in _ACCOUNT_BLOCKING_CODES:
        logger.critical(
            "WhatsApp send BLOCKED (%s) http=%s code=%s subcode=%s title=%r details=%r to=%s fbtrace_id=%s",
            _ACCOUNT_BLOCKING_CODES[code], resp.status_code, code, error.get("error_subcode"), title, details, to, error.get("fbtrace_id"),
        )
    else:
        logger.error(
            "WhatsApp send failed http=%s code=%s subcode=%s title=%r details=%r to=%s fbtrace_id=%s",
            resp.status_code, code, error.get("error_subcode"), title, details, to, error.get("fbtrace_id"),
        )
    return WhatsAppSendError(resp.status_code, code, title, details)
