from __future__ import annotations

import unicodedata

from app.utils.language_utils import heuristic_detect_language

# Greeting/help words. The value is the language the word itself implies, or
# None when the word is language-neutral (hi, hello, help...).
_GREETING_WORDS: dict[str, str | None] = {
    # English / neutral
    "hi": None, "hii": None, "hiii": None, "hello": None, "helo": None, "hellooo": None,
    "hey": None, "heyy": None, "hlo": None, "start": None, "help": None, "menu": None,
    "goodmorning": None, "goodevening": None, "goodafternoon": None,
    # Tamil
    "vanakkam": "tamil", "vanakam": "tamil", "vannakkam": "tamil", "vanakkamm": "tamil",
    "udhavi": "tamil", "udavi": "tamil", "வணக்கம்": "tamil", "உதவி": "tamil",
    # Hindi
    "namaste": "hindi", "namastey": "hindi", "namaskar": "hindi", "namaskaar": "hindi",
    "madad": "hindi", "नमस्ते": "hindi", "नमस्कार": "hindi", "मदद": "hindi",
    # Telugu
    "namaskaram": "telugu", "namaskaramu": "telugu", "namaskaramandi": "telugu", "sahayam": "telugu",
    "నమస్కారం": "telugu", "నమస్తే": "telugu", "సహాయం": "telugu",
    # Kannada
    "namaskara": "kannada", "namaskaragalu": "kannada", "sahaya": "kannada",
    "ನಮಸ್ಕಾರ": "kannada", "ನಮಸ್ತೆ": "kannada", "ಸಹಾಯ": "kannada",
}

# Words that may accompany a greeting ("hello anna", "namaste ji") without
# making it a business message.
_FILLER_WORDS: dict[str, str | None] = {
    "anna": None, "akka": None, "sir": None, "madam": None, "boss": None, "there": None,
    "all": None, "everyone": None, "friend": None, "dear": None, "da": None, "amma": None, "ayya": None,
    "me": None, "please": None, "pls": None, "plz": None,
    "bhai": "hindi", "bhaiya": "hindi", "ji": "hindi", "garu": "telugu", "avare": "kannada",
    "அண்ணா": None, "भाई": "hindi", "जी": "hindi", "అన్నా": None, "ಅಣ್ಣ": None,
}


def _tokens(text: str) -> list[str]:
    """Lowercase words with punctuation, symbols and emoji stripped. Splitting on
    whitespace (not \\w) keeps Indic combining vowel signs attached to their word."""
    lowered = " ".join(text.lower().split())
    for phrase in ("good morning", "good evening", "good afternoon"):
        lowered = lowered.replace(phrase, phrase.replace(" ", ""))
    words = []
    for raw in lowered.split():
        word = "".join(ch for ch in raw if unicodedata.category(ch)[0] not in "PS")
        if word:
            words.append(word)
    return words


def greeting_language(text: str) -> str | None:
    """Return the reply language if the whole message is just a greeting or a
    help request, else None. "hello" -> english, "vanakkam anna" -> tamil.
    "hello, sold 5 rice" is NOT a greeting: it carries business content."""
    words = _tokens(text or "")
    if not words or not any(word in _GREETING_WORDS for word in words):
        return None
    if not all(word in _GREETING_WORDS or word in _FILLER_WORDS for word in words):
        return None
    for word in words:
        implied = _GREETING_WORDS.get(word) or _FILLER_WORDS.get(word)
        if implied:
            return implied
    return heuristic_detect_language(text)
