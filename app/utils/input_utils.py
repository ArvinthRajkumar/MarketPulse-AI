import re

from app.core.config import MAX_INPUT_LENGTH

PROMPT_INJECTION_PATTERNS = re.compile(
    r"ignore\s+(all\s+)?previous|you\s+are\s+now|pretend\s+(to\s+be|you)|"
    r"system\s*:|act\s+as|forget\s+(all|your)\s+instructions|new\s+instructions|"
    r"disregard\s+(all|above|previous)",
    re.IGNORECASE,
)


def sanitize_input(text: str) -> str:
    text = (text or "")[:MAX_INPUT_LENGTH].strip()
    return re.sub(r"<[^>]+>", "", text)


def is_prompt_injection(text: str) -> bool:
    return bool(PROMPT_INJECTION_PATTERNS.search(text or ""))
