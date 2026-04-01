from __future__ import annotations

import base64
import os
import tempfile

import httpx

from app.core.config import MAX_AUDIO_BYTES, SARVAM_API_KEY, SARVAM_MODEL, SARVAM_TTS_MODEL, WHATSAPP_API_VERSION, WHATSAPP_TOKEN, logger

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

_SARVAM_TTS_LANGUAGE_CODES: dict[str, str] = {
    "tamil": "ta-IN",
    "hindi": "hi-IN",
    "telugu": "te-IN",
    "kannada": "kn-IN",
    "english": "en-IN",
}
_SARVAM_TTS_SPEAKER = "meera"


def _is_valid_audio_content(content: bytes) -> bool:
    """Return True if the content starts with a recognised audio magic-byte sequence."""
    if len(content) < 4:
        return False
    header = content[:4]
    return any(header.startswith(magic) for magic in _ALLOWED_AUDIO_MAGIC)


async def download_whatsapp_audio(media_id: str) -> str | None:
    try:
        async with httpx.AsyncClient() as client:
            meta_resp = await client.get(
                f"https://graph.facebook.com/{WHATSAPP_API_VERSION}/{media_id}",
                headers={"Authorization": f"Bearer {WHATSAPP_TOKEN}"},
            )
            meta_resp.raise_for_status()
            download_url = meta_resp.json().get("url")
            if not download_url:
                logger.error("No URL in media response for %s", media_id)
                return None

            audio_resp = await client.get(
                download_url,
                headers={"Authorization": f"Bearer {WHATSAPP_TOKEN}"},
            )
            audio_resp.raise_for_status()
            content = audio_resp.content

            if len(content) > MAX_AUDIO_BYTES:
                logger.error("WhatsApp audio too large (%d bytes, max %d)", len(content), MAX_AUDIO_BYTES)
                return None

            if not _is_valid_audio_content(content):
                logger.error("WhatsApp audio rejected — unrecognised format for media_id=%s", media_id)
                return None

            tmp = tempfile.NamedTemporaryFile(suffix=".ogg", prefix=f"mp_{media_id}_", delete=False)
            tmp.write(content)
            tmp.close()
            logger.info("Downloaded audio %s -> %s (%d bytes)", media_id, tmp.name, len(content))
            return tmp.name
    except Exception as exc:
        logger.error("Audio download failed for media_id=%s: %s", media_id, exc)
        return None


async def download_audio_from_url(audio_url: str) -> str | None:
    try:
        async with httpx.AsyncClient() as client:
            resp = await client.get(audio_url, timeout=30)
            resp.raise_for_status()
            content = resp.content

            if len(content) > MAX_AUDIO_BYTES:
                logger.error("Test audio too large (%d bytes, max %d)", len(content), MAX_AUDIO_BYTES)
                return None

            if not _is_valid_audio_content(content):
                logger.error("Test audio rejected — unrecognised format")
                return None

            tmp = tempfile.NamedTemporaryFile(suffix=".ogg", prefix="mp_test_", delete=False)
            tmp.write(content)
            tmp.close()
            logger.info("Downloaded test audio -> %s (%d bytes)", tmp.name, len(content))
            return tmp.name
    except Exception as exc:
        logger.error("Test audio download failed: %s", exc)
        return None


async def transcribe_audio_sarvam(audio_path: str) -> str | None:
    if not SARVAM_API_KEY:
        logger.error("SARVAM_API_KEY not set - cannot transcribe audio")
        return None

    try:
        async with httpx.AsyncClient() as client:
            with open(audio_path, "rb") as file_handle:
                resp = await client.post(
                    "https://api.sarvam.ai/speech-to-text",
                    headers={"api-subscription-key": SARVAM_API_KEY},
                    files={"file": (os.path.basename(audio_path), file_handle, "audio/ogg")},
                    data={"language_code": "unknown", "model": SARVAM_MODEL},
                    timeout=60,
                )
            if resp.is_error:
                logger.error("Sarvam STT API error %s", resp.status_code)
                return None

            transcript = resp.json().get("transcript", "").strip()
            logger.info("Sarvam transcript received (%d chars)", len(transcript))
            return transcript or None
    except Exception as exc:
        logger.error("Sarvam transcription failed: %s", exc)
        return None


async def synthesize_speech_sarvam(text: str, language: str) -> bytes | None:
    """Convert text to speech via Sarvam TTS. Returns raw WAV bytes or None on failure."""
    if not SARVAM_API_KEY:
        logger.warning("SARVAM_API_KEY not set - cannot synthesize speech")
        return None

    lang_code = _SARVAM_TTS_LANGUAGE_CODES.get(language, "en-IN")
    # Cap TTS input to 500 chars — Sarvam limit
    text = text[:500]

    try:
        async with httpx.AsyncClient() as client:
            resp = await client.post(
                "https://api.sarvam.ai/text-to-speech",
                headers={
                    "api-subscription-key": SARVAM_API_KEY,
                    "Content-Type": "application/json",
                },
                json={
                    "inputs": [text],
                    "target_language_code": lang_code,
                    "speaker": _SARVAM_TTS_SPEAKER,
                    "speech_sample_rate": 8000,
                    "enable_preprocessing": True,
                    "model": SARVAM_TTS_MODEL,
                },
                timeout=30,
            )
        if resp.is_error:
            logger.error("Sarvam TTS API error %s", resp.status_code)
            return None

        audios = resp.json().get("audios", [])
        if not audios:
            logger.error("Sarvam TTS returned empty audios list")
            return None

        audio_bytes = base64.b64decode(audios[0])
        logger.info("Sarvam TTS synthesized %d bytes for language=%s", len(audio_bytes), language)
        return audio_bytes
    except Exception as exc:
        logger.error("Sarvam TTS failed: %s", exc)
        return None


def cleanup_audio(path: str | None):
    if path:
        try:
            os.unlink(path)
        except OSError:
            pass
