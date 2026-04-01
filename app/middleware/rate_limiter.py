from __future__ import annotations

from app.core.config import RATE_LIMIT_REQUESTS, RATE_LIMIT_WINDOW_SECONDS, logger
from app.storage.database import check_and_increment_rate_limit


def is_rate_limited(phone_number: str) -> bool:
    """Return True if this phone_number has exceeded the rate limit.

    Uses a sliding-window counter stored in PostgreSQL.
    Limit: RATE_LIMIT_REQUESTS requests per RATE_LIMIT_WINDOW_SECONDS seconds.
    Fails open (returns False) on any DB error so an outage never silently
    blocks all user messages.
    """
    allowed = check_and_increment_rate_limit(
        phone_number,
        max_requests=RATE_LIMIT_REQUESTS,
        window_seconds=RATE_LIMIT_WINDOW_SECONDS,
    )
    if not allowed:
        logger.warning(
            "Rate limit exceeded for %s (%d req / %ds window)",
            phone_number,
            RATE_LIMIT_REQUESTS,
            RATE_LIMIT_WINDOW_SECONDS,
        )
    return not allowed
