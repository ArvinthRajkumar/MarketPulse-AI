from __future__ import annotations

import json
import re
from dataclasses import dataclass

from app.core.config import GROQ_MODEL, groq_client, logger
from app.utils.language_utils import SUPPORTED_LANGUAGES, heuristic_detect_language, normalize_language
from app.core.prompts import UNDERSTANDING_SYSTEM_PROMPT


@dataclass
class MessageUnderstanding:
    spoken_language: str
    reply_language_override: str | None
    cleaned_message: str

    @property
    def reply_language(self) -> str:
        return self.reply_language_override or self.spoken_language


def _fallback_override_from_text(text: str) -> str | None:
    languages = "|".join(sorted(SUPPORTED_LANGUAGES))
    patterns = (
        rf"\b(?:reply|answer|respond|say)(?:\s+it)?\s+in\s+({languages})\b",
        rf"\b({languages})\s+(?:reply|answer)\b",
    )
    lowered = (text or "").lower()
    for pattern in patterns:
        match = re.search(pattern, lowered)
        if match:
            return normalize_language(match.group(1))
    return None


def _fallback_cleaned_text(text: str) -> str:
    languages = "|".join(sorted(SUPPORTED_LANGUAGES))
    patterns = (
        rf"[, ]*\b(?:reply|answer|respond|say)(?:\s+it)?\s+in\s+(?:{languages})\b",
        rf"[, ]*\b(?:{languages})\s+(?:reply|answer)\b",
    )
    cleaned = text or ""
    for pattern in patterns:
        cleaned = re.sub(pattern, "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s{2,}", " ", cleaned).strip(" ,")
    return cleaned or (text or "")


def understand_message(text: str) -> MessageUnderstanding:
    fallback_language = heuristic_detect_language(text)
    fallback = MessageUnderstanding(
        spoken_language=fallback_language,
        reply_language_override=_fallback_override_from_text(text),
        cleaned_message=_fallback_cleaned_text(text).strip(),
    )
    if not text:
        return fallback

    try:
        if groq_client is None:
            raise RuntimeError("Groq client unavailable")
        response = groq_client.chat.completions.create(
            model=GROQ_MODEL,
            max_tokens=200,
            messages=[
                {"role": "system", "content": UNDERSTANDING_SYSTEM_PROMPT},
                {"role": "user", "content": text},
            ],
        )
        parsed = json.loads(response.choices[0].message.content)
        override = normalize_language(parsed.get("reply_language_override"))
        cleaned = (parsed.get("cleaned_message") or text).strip()

        # Spoken language should follow the current message, not the previous conversation.
        # We trust the local heuristic for that because it handles English, native scripts,
        # and romanized Tamil/Telugu markers more predictably than the model.
        spoken_language = fallback_language

        return MessageUnderstanding(
            spoken_language=spoken_language,
            reply_language_override=override,
            cleaned_message=cleaned or text.strip(),
        )
    except Exception as exc:
        logger.warning("Message understanding fallback used: %s", exc)
        return fallback
