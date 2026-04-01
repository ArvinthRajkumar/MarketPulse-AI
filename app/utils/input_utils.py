import re

from app.core.config import MAX_INPUT_LENGTH

PROMPT_INJECTION_PATTERNS = re.compile(
    r"ignore\s+(all\s+)?previous|you\s+are\s+now|pretend\s+(to\s+be|you)|"
    r"system\s*:|act\s+as|forget\s+(all|your)\s+instructions|new\s+instructions|"
    r"disregard\s+(all|above|previous)",
    re.IGNORECASE,
)

# Patterns that indicate AI/server internals leaked into a reply
_INTERNAL_LEAK_PATTERNS = re.compile(
    r"Traceback \(most recent call last\)|"
    r"File \"[^\"]+\", line \d+|"
    r"\b\w+(Error|Exception|Warning):\s+\S+|"  # e.g. ValueError: ..., AttributeError: ...
    r"psycopg\b|sqlalchemy\b|DATABASE_URL|"
    r"\b[A-Z][A-Z0-9_]{4,}=[^\s]+",            # ENV_VAR=value patterns
    re.MULTILINE,
)

# WhatsApp text message hard limit is 4096 chars; we cap AI replies at 1000
_MAX_OUTPUT_LENGTH = 1000


def sanitize_input(text: str) -> str:
    text = (text or "")[:MAX_INPUT_LENGTH].strip()
    return re.sub(r"<[^>]+>", "", text)


def sanitize_output(text: str) -> str:
    """Strip any server-internal content that should never reach the user."""
    if not text:
        return text
    text = _INTERNAL_LEAK_PATTERNS.sub("", text)
    text = text[:_MAX_OUTPUT_LENGTH]
    return text.strip()


def is_prompt_injection(text: str) -> bool:
    return bool(PROMPT_INJECTION_PATTERNS.search(text or ""))
