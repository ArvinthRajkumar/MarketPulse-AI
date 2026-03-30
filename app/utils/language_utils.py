from __future__ import annotations

import re

SUPPORTED_LANGUAGES = {"english", "tamil", "hindi", "telugu"}


def normalize_language(value: str | None, default: str | None = None) -> str | None:
    lowered = (value or "").strip().lower()
    if lowered in SUPPORTED_LANGUAGES:
        return lowered
    return default


def heuristic_detect_language(text: str) -> str:
    lowered = (text or "").strip().lower()
    if not lowered:
        return "english"

    if any("\u0b80" <= ch <= "\u0bff" for ch in lowered):
        return "tamil"
    if any("\u0c00" <= ch <= "\u0c7f" for ch in lowered):
        return "telugu"
    if any("\u0900" <= ch <= "\u097f" for ch in lowered):
        return "hindi"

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

    words = re.findall(r"[a-z]+", lowered)
    word_set = set(words)

    tamil_score = sum(1 for word in tamil_markers if word in word_set)
    hindi_score = sum(1 for word in hindi_markers if word in word_set)
    telugu_score = sum(1 for word in telugu_markers if word in word_set)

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
