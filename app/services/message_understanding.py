from __future__ import annotations

import re
from dataclasses import dataclass

from app.utils.language_utils import SUPPORTED_LANGUAGES, heuristic_detect_language, normalize_language

_LANGUAGES = "|".join(sorted(SUPPORTED_LANGUAGES))
_VERBS = r"(?:reply|answer|respond|say|speak|talk|write|tell(?:\s+me)?)"
_OVERRIDE_PATTERNS = (
    re.compile(rf"\b{_VERBS}(?:\s+it)?\s+in\s+({_LANGUAGES})\b", re.IGNORECASE),
    re.compile(rf"\b({_LANGUAGES})\s+(?:reply|answer)\b", re.IGNORECASE),
)


@dataclass
class MessageUnderstanding:
    spoken_language: str
    reply_language_override: str | None
    cleaned_message: str

    @property
    def reply_language(self) -> str:
        return self.reply_language_override or self.spoken_language


def understand_message(text: str) -> MessageUnderstanding:
    """Detect the spoken language, an explicit "reply in X" instruction, and the
    message with that instruction removed. Pure regex: no LLM call."""
    text = text or ""
    override = None
    cleaned = text
    for pattern in _OVERRIDE_PATTERNS:
        match = pattern.search(cleaned)
        if match:
            override = override or normalize_language(match.group(1))
            cleaned = cleaned[: match.start()] + cleaned[match.end():]
    cleaned = re.sub(r"\s{2,}", " ", cleaned).strip(" ,.")
    return MessageUnderstanding(
        spoken_language=heuristic_detect_language(text),
        reply_language_override=override,
        cleaned_message=cleaned or text.strip(),
    )
