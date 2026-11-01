from __future__ import annotations

import httpx

from app.core.config import MAX_AUDIO_BYTES, SARVAM_API_KEY, SARVAM_MODEL, WHATSAPP_API_VERSION, WHATSAPP_TOKEN, logger

AUDIO_FALLBACK = {
    "tamil": "அண்ணா, ஆடியோ கிளியர்-ஆ கிடைக்கலை. டெக்ஸ்ட்ல மெசேஜ் பண்ணுங்க.",
    "hindi": "भाई, ऑडियो साफ नहीं आया। टेक्स्ट में मेसेज करो।",
    "telugu": "అన్నా, ఆడియో క్లియర్‌గా రాలేదు. టెక్స్ట్‌లో మెసేజ్ చేయండి.",
    "kannada": "ಅಣ್ಣ, ಆಡಿಯೋ ಸ್ಪಷ್ಟವಾಗಿ ಬರಲಿಲ್ಲ. ಟೆಕ್ಸ್ಟ್‌ನಲ್ಲಿ ಮೆಸೇಜ್ ಮಾಡಿ.",
    "english": "Sorry, couldn't process the audio. Please send a text message.",
}

# WhatsApp voice notes are OGG/Opus; also accept MP3, M4A, WAV from the test endpoint
_ALLOWED_AUDIO_MAGIC: tuple[bytes, ...] = (
    b"OggS",          # OGG (WhatsApp voice note)
    b"\xff\xfb",      # MP3
    b"\xff\xf3",      # MP3
    b"\xff\xf2",      # MP3
    b"ID3",           # MP3 with ID3 tag
    b"fLaC",          # FLAC
    b"RIFF",          # WAV/WAVE
)

# Sarvam gets what is left of the 29 s API Gateway budget after download and
# before the two Groq calls.
SARVAM_TIMEOUT_SECONDS = 12


def _is_valid_audio_content(content: bytes) -> bool:
    """Return True if the content starts with a recognised audio magic-byte sequence."""
    if len(content) < 4:
        return False
    header = content[:4]
    return any(header.startswith(magic) for magic in _ALLOWED_AUDIO_MAGIC)


async def _download_capped(client: httpx.AsyncClient, url: str, headers: dict | None = None) -> bytes | None:
    """Stream the body and stop once it exceeds MAX_AUDIO_BYTES instead of
    buffering an arbitrarily large response first."""
    chunks, size = [], 0
    async with client.stream("GET", url, headers=headers) as resp:
        resp.raise_for_status()
        async for chunk in resp.aiter_bytes():
            size += len(chunk)
            if size > MAX_AUDIO_BYTES:
                logger.error("Audio too large (>%d bytes)", MAX_AUDIO_BYTES)
                return None
            chunks.append(chunk)
    content = b"".join(chunks)
    if not _is_valid_audio_content(content):
        logger.error("Audio rejected: unrecognised format")
        return None
    return content


async def download_whatsapp_audio(media_id: str) -> bytes | None:
    headers = {"Authorization": f"Bearer {WHATSAPP_TOKEN}"}
    try:
        async with httpx.AsyncClient(timeout=8) as client:
            meta_resp = await client.get(f"https://graph.facebook.com/{WHATSAPP_API_VERSION}/{media_id}", headers=headers)
            meta_resp.raise_for_status()
            download_url = meta_resp.json().get("url")
            if not download_url:
                logger.error("No URL in media response for %s", media_id)
                return None
            return await _download_capped(client, download_url, headers)
    except Exception as exc:
        logger.error("Audio download failed for media_id=%s: %s", media_id, exc)
        return None


async def download_audio_from_url(audio_url: str) -> bytes | None:
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            return await _download_capped(client, audio_url)
    except Exception as exc:
        logger.error("Test audio download failed: %s", exc)
        return None


async def transcribe_audio_sarvam(audio: bytes) -> str | None:
    """Send the audio bytes straight to Sarvam (no temp file round trip)."""
    if not SARVAM_API_KEY:
        logger.error("SARVAM_API_KEY not set - cannot transcribe audio")
        return None

    try:
        async with httpx.AsyncClient(timeout=SARVAM_TIMEOUT_SECONDS) as client:
            resp = await client.post(
                "https://api.sarvam.ai/speech-to-text",
                headers={"api-subscription-key": SARVAM_API_KEY},
                files={"file": ("voice.ogg", audio, "audio/ogg")},
                data={"language_code": "unknown", "model": SARVAM_MODEL},
            )
        if resp.is_error:
            logger.error("Sarvam STT API error %s", resp.status_code)
            return None
        transcript = (resp.json().get("transcript") or "").strip()
        logger.info("Sarvam transcript received (%d chars)", len(transcript))
        return transcript or None
    except Exception as exc:
        logger.error("Sarvam transcription failed: %s", exc)
        return None
