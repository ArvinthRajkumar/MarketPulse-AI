from __future__ import annotations

import re

SUPPORTED_LANGUAGES = {"english", "tamil", "hindi", "telugu", "kannada"}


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
    if any("\u0c80" <= ch <= "\u0cff" for ch in lowered):
        return "kannada"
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
        "andi", "ayindi", "vachindi", "ledu", "undi", "undhi",
        "ayyindi", "chesanu", "cheppandi", "kavali", "ivvandi",
        "biyyam", "nune", "ulli", "mammidi", "pettanu", "aindi",
        "enti", "emi", "entha",
    }
    kannada_markers = {
        "illi", "hogi", "hoguttane", "bekku", "agide", "thumba",
        "hellu", "nimma", "akki", "sakkare", "eerulli", "halu",
        "madi", "beda", "yenu", "yelli", "irutte", "baruttene",
    }

    words = re.findall(r"[a-z]+", lowered)
    word_set = set(words)

    tamil_score = sum(1 for word in tamil_markers if word in word_set)
    hindi_score = sum(1 for word in hindi_markers if word in word_set)
    telugu_score = sum(1 for word in telugu_markers if word in word_set)
    kannada_score = sum(1 for word in kannada_markers if word in word_set)

    best = max(tamil_score, hindi_score, telugu_score, kannada_score)
    if best == 0:
        return "english"
    if kannada_score == best and kannada_score > telugu_score and kannada_score > tamil_score:
        return "kannada"
    if telugu_score == best and telugu_score > tamil_score:
        return "telugu"
    if hindi_score > tamil_score:
        return "hindi"
    if tamil_score > hindi_score:
        return "tamil"
    return "english"
