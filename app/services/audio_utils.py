from __future__ import annotations

import os
import tempfile

import httpx

from app.core.config import SARVAM_API_KEY, WHATSAPP_TOKEN, logger

AUDIO_FALLBACK = {
    "tamil": "Anna, audio clear-a kedaikala. Text la message pannunga.",
    "hindi": "Bhai, audio clear nahi mila. Text mein message karo.",
    "telugu": "Anna, audio clear ga raaledu. Text lo message cheyandi.",
    "english": "Sorry, couldn't process the audio. Please send a text message.",
}


async def download_whatsapp_audio(media_id: str) -> str | None:
    try:
        async with httpx.AsyncClient() as client:
            meta_resp = await client.get(
                f"https://graph.facebook.com/v22.0/{media_id}",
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

            tmp = tempfile.NamedTemporaryFile(suffix=".ogg", prefix=f"mp_{media_id}_", delete=False)
            tmp.write(audio_resp.content)
            tmp.close()
            logger.info("Downloaded audio %s -> %s (%d bytes)", media_id, tmp.name, len(audio_resp.content))
            return tmp.name
    except Exception as exc:
        logger.error("Audio download failed for media_id=%s: %s", media_id, exc)
        return None


async def download_audio_from_url(audio_url: str) -> str | None:
    try:
        async with httpx.AsyncClient() as client:
            resp = await client.get(audio_url, timeout=30)
            resp.raise_for_status()
            tmp = tempfile.NamedTemporaryFile(suffix=".ogg", prefix="mp_test_", delete=False)
            tmp.write(resp.content)
            tmp.close()
            logger.info("Downloaded test audio -> %s (%d bytes)", tmp.name, len(resp.content))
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
                    data={"language_code": "unknown", "model": "saarika:v2.5"},
                    timeout=60,
                )
            if resp.is_error:
                logger.error("Sarvam API error %s", resp.status_code)
                return None

            transcript = resp.json().get("transcript", "").strip()
            logger.info("Sarvam transcript received (%d chars)", len(transcript))
            return transcript or None
    except Exception as exc:
        logger.error("Sarvam transcription failed: %s", exc)
        return None


def cleanup_audio(path: str | None):
    if path:
        try:
            os.unlink(path)
        except OSError:
            pass
