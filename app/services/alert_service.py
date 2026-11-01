from __future__ import annotations

from app.catalog.item_normalizer import get_display_name
from app.core.config import LOAN_FEATURE_ENABLED, logger
from app.services.formatters import (
    build_loan_offer_button_reply,
    build_low_stock_alert_buttons,
    build_low_stock_alert_footer,
    build_low_stock_alert_text,
    build_working_capital_not_now_reply,
    build_working_capital_offer_buttons,
    build_working_capital_offer_footer,
    build_working_capital_offer_text,
    build_working_capital_waitlist_reply,
)
from app.services.whatsapp_utils import send_whatsapp_buttons, send_whatsapp_message
from app.storage.database import (
    log_loan_consent_click,
    mark_low_stock_alert_sent,
    query_low_stock_alert_candidates,
    query_store_last_language,
)

LOAN_BUTTON_GET_PREFIX = "loan_offer:get:"
LOAN_BUTTON_LATER_PREFIX = "loan_offer:later:"
WORKING_CAPITAL_CHECK_ID = "working_capital:check_eligibility"
WORKING_CAPITAL_NOT_NOW_ID = "working_capital:not_now"


async def send_low_stock_alerts(store_id: str | None = None) -> dict[str, object]:
    sent_alerts: list[dict[str, object]] = []
    languages: dict[str, str] = {}
    for candidate in query_low_stock_alert_candidates(store_id):
        candidate_store_id = candidate["store_id"]
        item_id = candidate["item_normalised"]
        if candidate_store_id not in languages:  # one lookup per store, not per item
            languages[candidate_store_id] = query_store_last_language(candidate_store_id) or "english"
        language = languages[candidate_store_id]
        item_name = get_display_name(item_id, language)
        text = build_low_stock_alert_text(
            item_name=item_name,
            qty=candidate.get("estimated_qty"),
            unit=candidate.get("qty_unit"),
            language=language,
            estimated_days_remaining=candidate.get("estimated_days_remaining"),
            with_loan_offer=LOAN_FEATURE_ENABLED,
        )
        try:
            if LOAN_FEATURE_ENABLED:
                buttons = build_low_stock_alert_buttons(language, item_id)
                await send_whatsapp_buttons(candidate_store_id, text, buttons, footer_text=build_low_stock_alert_footer(language))
            else:
                await send_whatsapp_message(candidate_store_id, text)
            mark_low_stock_alert_sent(candidate_store_id, item_id, candidate.get("estimated_qty"))
            sent_alerts.append({"store_id": candidate_store_id, "item_normalised": item_id})
        except Exception as exc:
            logger.error("Low-stock alert send failed for %s/%s: %s", candidate_store_id, item_id, exc)
    return {"sent_count": len(sent_alerts), "alerts": sent_alerts}


async def send_working_capital_offer(store_id: str, language: str | None = None) -> dict[str, object]:
    if not LOAN_FEATURE_ENABLED:
        return {"store_id": store_id, "sent": False}
    language = language or query_store_last_language(store_id) or "english"
    text = build_working_capital_offer_text(language)
    buttons = build_working_capital_offer_buttons(language)
    footer = build_working_capital_offer_footer(language)
    try:
        await send_whatsapp_buttons(store_id, text, buttons, footer_text=footer)
    except Exception as exc:
        logger.error("Working capital offer send failed for %s: %s", store_id, exc)
    return {"store_id": store_id, "language": language}


async def handle_loan_offer_button(from_number: str, button_id: str) -> dict[str, str]:
    if button_id.startswith(LOAN_BUTTON_GET_PREFIX):
        action = "get"
        item_id = button_id.removeprefix(LOAN_BUTTON_GET_PREFIX)
    else:
        action = "later"
        item_id = button_id.removeprefix(LOAN_BUTTON_LATER_PREFIX)

    language = query_store_last_language(from_number) or "english"
    item_name = get_display_name(item_id, language)
    reply = build_loan_offer_button_reply(action=action, item_name=item_name, language=language)

    # Always log the tap - this is the core LSP signal regardless of action
    log_loan_consent_click(
        from_number,
        source="low_stock_alert",
        button_id=button_id,
        metadata={"action": action, "item_id": item_id},
    )

    return {"language": language, "ai_reply": reply}


async def handle_working_capital_button(from_number: str, button_id: str) -> dict[str, str]:
    language = query_store_last_language(from_number) or "english"
    if button_id == WORKING_CAPITAL_CHECK_ID:
        reply = build_working_capital_waitlist_reply(language)
        log_loan_consent_click(
            from_number,
            source="working_capital_offer",
            button_id=button_id,
            metadata={"status": "waitlist_demo"},
        )
    else:
        reply = build_working_capital_not_now_reply(language)
    return {"language": language, "ai_reply": reply}
