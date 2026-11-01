from __future__ import annotations

import json
import re

from app.catalog.item_normalizer import get_brand_owner, get_category, get_display_name, normalize_item, resolve_clarification
from app.core.config import LOAN_FEATURE_ENABLED, groq_client, logger
from app.core.prompts import CLASSIFY_SYSTEM_PROMPT, COMPOUND_EXTRACT_PROMPT, EXTRACT_PROMPT
from app.services import llm
from app.services.forecast_service import get_reorder_suggestions
from app.services.formatters import (
    build_compound_confirmation_text,
    build_confirmation_buttons,
    build_confirmation_edit_reply,
    build_confirmation_footer,
    build_confirmation_saved_reply,
    build_confirmation_text,
    build_assistant_trouble_reply,
    build_extraction_retry_reply,
    build_greeting_reply,
    build_missing_confirmation_reply,
    build_resolution_reply,
    build_unknown_reply,
    format_inventory_response,
    format_reorder_suggestions,
    format_udhaar_response,
    get_clarification_question,
)
from app.services.message_understanding import understand_message
from app.storage.database import query_inventory, query_stock_levels, query_store_last_language, query_udhaar
from app.storage.state_store import pending_confirmation_store, pending_store
from app.utils.greetings import greeting_language
from app.utils.input_utils import is_prompt_injection

QUERY_EVENT_TYPES = {"stock_query", "udhaar_query", "reorder_suggest"}
INVENTORY_MUTATING_EVENT_TYPES = {"stockout", "restock", "sale", "low_stock", "price_change"}
UDHAAR_EVENT_TYPES = {"udhaar_given", "udhaar_collected"}
CONFIRMABLE_EVENT_TYPES = INVENTORY_MUTATING_EVENT_TYPES | UDHAAR_EVENT_TYPES | {"traffic_signal", "supplier_info"}
EVENT_TYPES = CONFIRMABLE_EVENT_TYPES | QUERY_EVENT_TYPES | {"compound", "unknown"}

BUTTON_CONFIRM_ID = "confirm_pending_event"
BUTTON_EDIT_ID = "edit_pending_event"

# Typed equivalents of the Confirm/Edit buttons (the button titles in every
# language). Used when the interactive message could not be delivered and the
# owner got the plain-text fallback instead.
_TYPED_CONFIRM = {"confirm", "உறுதி", "पक्का", "నిర్ధారించు", "ಖಚಿತ"}
_TYPED_EDIT = {"edit", "திருத்து", "बदलें", "సవరించు", "ತಿದ್ದು"}


def normalize_event_type(event_type: str | None) -> str:
    normalized = (event_type or "unknown").strip().lower()
    return normalized if normalized in EVENT_TYPES else "unknown"


def _parse_classification(content: str | None) -> str:
    """First known event_type word in the model output. Tolerates "Sale.",
    "event_type: restock" and similar; "other" and anything else is unknown."""
    for word in re.findall(r"[a-z_]+", (content or "").lower()):
        if word in EVENT_TYPES:
            return word
    return "unknown"


def _has_required_extracted_data(event_type: str, extracted_data: dict) -> bool:
    """Return False when extracted_data is too thin for apply_event_projections to
    change state for this event_type: a Confirm button would lead to a no-op save
    (event row written, inventory/udhaar untouched).

    traffic_signal/supplier_info are not projected into any state table; they are
    raw-text log entries where raw_content is what matters, so always valid here.
    """
    if event_type in INVENTORY_MUTATING_EVENT_TYPES:
        return any(item.get("name") for item in extracted_data.get("items", []))
    if event_type in UDHAAR_EVENT_TYPES:
        party_name = extracted_data.get("party_name") or extracted_data.get("customer_name")
        return bool(party_name) and extracted_data.get("total_amount") is not None
    return True


def _clean_extracted_data(value) -> dict:
    """LLM output is untrusted: force a dict whose items are a list of named dicts."""
    data = value if isinstance(value, dict) else {}
    items = data.get("items")
    data["items"] = [item for item in items if isinstance(item, dict) and item.get("name")] if isinstance(items, list) else []
    return data


def _call_llm(system_prompt: str, user_text: str, max_tokens: int, *, json_mode: bool = False, purpose: str = "llm") -> str:
    """One completion through the model fallback chain. Raises llm.LLMUnavailableError
    when no configured model answers."""
    return llm.complete(groq_client, system_prompt, user_text, max_tokens=max_tokens, json_mode=json_mode, purpose=purpose)


def _reply(from_number: str, text: str, input_type: str, language: str, ai_reply: str, event_type: str, **extra) -> dict:
    return {
        "from_number": from_number,
        "message": text,
        "input_type": input_type,
        "language": language,
        "ai_reply": ai_reply,
        "event_type": event_type,
        "extracted_data": {},
        **extra,
    }


def handle_query(event_type: str, from_number: str, text: str, language: str, input_type: str = "text") -> dict:
    if event_type == "stock_query":
        reply = format_inventory_response(query_inventory(from_number), language)
    elif event_type == "reorder_suggest":
        reply = format_reorder_suggestions(get_reorder_suggestions(from_number), language)
    else:
        reply = format_udhaar_response(query_udhaar(from_number), language)
    return _reply(from_number, text, input_type, language, reply, event_type)


def _normalize_items(events: list[dict]) -> None:
    """Resolve every item name to a canonical id, or mark it as needing clarification."""
    for event in events:
        for item in event["extracted_data"]["items"]:
            result = normalize_item(item.get("name", ""))
            if isinstance(result, dict):
                item["canonical_id"] = None
                item["needs_clarification"] = True
                item["clarification"] = result
            else:
                _set_canonical(item, result or item.get("name", ""))


def _set_canonical(item: dict, canonical_id: str) -> None:
    item.pop("needs_clarification", None)
    item.pop("clarification", None)
    item["canonical_id"] = canonical_id
    item["category"] = get_category(canonical_id)
    item["brand_owner"] = get_brand_owner(canonical_id)


def _stage(*, from_number: str, text: str, input_type: str, reply_language: str, input_language: str, events: list[dict]) -> dict:
    """Ask about the next unresolved item, or stage all events for confirmation.

    Every item of every event must resolve before the Confirm button appears.
    Previously only the first clarification was asked; other unresolved items
    (and all of them in compound messages) were saved with canonical_id=None,
    which the projection silently skipped, so "Saved" was shown for stock that
    was never recorded.
    """
    for event in events:
        for item in event["extracted_data"]["items"]:
            if item.get("needs_clarification"):
                clarification = item["clarification"]
                question = get_clarification_question(clarification, reply_language)
                pending_store.set(from_number, {
                    "original_text": clarification["original_text"],
                    "options": clarification["options"],
                    "language": reply_language,
                    "input_language": input_language,
                    "context": {"events": events, "raw_content": text, "input_type": input_type},
                })
                return _reply(
                    from_number, text, input_type, reply_language, question, event["event_type"],
                    extracted_data=event["extracted_data"],
                    needs_clarification=True,
                    clarification_question=question,
                    clarification_options=clarification["options"],
                )

    pending_confirmation_store.set(from_number, {
        "raw_content": text,
        "input_type": input_type,
        "input_language": input_language,
        "reply_language": reply_language,
        "events": events,
    })
    stock_levels = _restock_stock_levels(from_number, events)
    if len(events) == 1:
        event_type, extracted_data = events[0]["event_type"], events[0]["extracted_data"]
        confirmation_text = build_confirmation_text(event_type=event_type, extracted_data=extracted_data, language=reply_language, stock_levels=stock_levels)
    else:
        event_type, extracted_data = "compound", {}
        confirmation_text = build_compound_confirmation_text(events=events, language=reply_language, stock_levels=stock_levels)
    return _reply(
        from_number, text, input_type, reply_language, confirmation_text, event_type,
        extracted_data=extracted_data,
        needs_confirmation=True,
        confirmation_text=confirmation_text,
        confirmation_footer=build_confirmation_footer(reply_language),
        confirmation_buttons=build_confirmation_buttons(reply_language),
    )


def _restock_stock_levels(from_number: str, events: list[dict]) -> dict:
    """Current stock for restocked items, so the confirmation can show the
    resulting total. A lookup failure only loses the preview, never the entry."""
    item_ids = [
        item["canonical_id"]
        for event in events if event["event_type"] == "restock"
        for item in event["extracted_data"]["items"] if item.get("canonical_id")
    ]
    if not item_ids:
        return {}
    try:
        return query_stock_levels(from_number, item_ids)
    except Exception as exc:
        logger.warning("Stock preview lookup failed for %s: %s", from_number, exc)
        return {}


def _pending_events(payload: dict) -> list[dict]:
    """Events from a pending payload. Rows written before the single-shape
    change stored one event as top-level event_type/extracted_data."""
    if payload.get("events") is not None:
        return payload["events"]
    return [{"event_type": payload.get("event_type"), "extracted_data": payload.get("extracted_data") or {}}]


def _store_language(from_number: str) -> str:
    return query_store_last_language(from_number) or "tamil"


def confirm_pending_event(from_number: str) -> dict:
    pending = pending_confirmation_store.get(from_number)
    if not pending:
        language = _store_language(from_number)
        return {"language": language, "ai_reply": build_missing_confirmation_reply(language)}

    language = pending.get("reply_language", "english")
    events = [
        {"event_type": normalize_event_type(event.get("event_type")), "extracted_data": event.get("extracted_data") or {}}
        for event in _pending_events(pending)
    ]
    # One transaction: delete the pending row and write every event. A second
    # tap (or a Meta retry with a new message id) finds no row and saves nothing.
    committed = pending_confirmation_store.commit(
        from_number,
        events,
        raw_content=pending.get("raw_content", ""),
        language=pending.get("input_language", "english"),
        input_type=pending.get("input_type", "text"),
    )
    if not committed:
        return {"language": language, "ai_reply": build_missing_confirmation_reply(language)}

    saved_types = {event["event_type"] for event in events}
    return {
        "language": language,
        "ai_reply": build_confirmation_saved_reply(language),
        "event_type": events[0]["event_type"] if len(events) == 1 else "compound",
        "extracted_data": events[0]["extracted_data"] if len(events) == 1 else {},
        "trigger_low_stock_scan": bool(saved_types & INVENTORY_MUTATING_EVENT_TYPES),
        "trigger_low_stock_scan_store_id": from_number,
        "trigger_working_capital_offer": LOAN_FEATURE_ENABLED and "restock" in saved_types,
        "trigger_working_capital_offer_store_id": from_number,
    }


def cancel_pending_event(from_number: str) -> dict:
    pending = pending_confirmation_store.get(from_number)
    if not pending:
        language = _store_language(from_number)
        return {"language": language, "ai_reply": build_missing_confirmation_reply(language)}
    pending_confirmation_store.delete(from_number)
    language = pending.get("reply_language", "english")
    return {"language": language, "ai_reply": build_confirmation_edit_reply(language)}


def _resolve_pending_clarification(pending: dict, cleaned_message: str, from_number: str, fallback_language: str, fallback_input_language: str) -> dict | None:
    resolved_id = resolve_clarification(cleaned_message, pending.get("options") or [])
    if not resolved_id:
        return None
    pending_store.delete(from_number)
    context = pending.get("context", {})
    events = context.get("events") or [{"event_type": context.get("event_type"), "extracted_data": context.get("extracted_data") or {}}]
    events = [{"event_type": normalize_event_type(e.get("event_type")), "extracted_data": _clean_extracted_data(e.get("extracted_data"))} for e in events]
    original_text = pending.get("original_text", "")
    for event in events:
        for item in event["extracted_data"]["items"]:
            if item.get("needs_clarification") and (item.get("name") or "").strip() == original_text:
                _set_canonical(item, resolved_id)
    reply_lang = pending.get("language", fallback_language)
    response = _stage(
        from_number=from_number,
        text=context.get("raw_content", cleaned_message),
        input_type=context.get("input_type", "text"),
        reply_language=reply_lang,
        input_language=pending.get("input_language", fallback_input_language),
        events=events,
    )
    if response.get("needs_confirmation"):
        response["ai_reply"] = build_resolution_reply(resolved_id, reply_lang)
    response.update({
        "clarification_resolved": True,
        "resolved_item": resolved_id,
        "display_name": get_display_name(resolved_id, reply_lang),
        "category": get_category(resolved_id),
        "brand_owner": get_brand_owner(resolved_id),
    })
    return response


def _extract_events(event_type: str, cleaned_message: str, from_number: str) -> list[dict] | None:
    """Run the extraction LLM call. Returns the usable events, [] when nothing
    usable came back, or None when the call itself failed."""
    try:
        if event_type == "compound":
            parsed = json.loads(_call_llm(COMPOUND_EXTRACT_PROMPT, cleaned_message, 600, json_mode=True, purpose="extract_compound"))
            raw_events = parsed.get("events") if isinstance(parsed, dict) else None
        else:
            parsed = json.loads(_call_llm(EXTRACT_PROMPT.format(event_type=event_type), cleaned_message, 400, json_mode=True, purpose="extract"))
            # The classified type is authoritative; any event_type the model adds is ignored.
            raw_events = [{"event_type": event_type, "extracted_data": parsed.get("extracted_data") if isinstance(parsed, dict) else None}]
    except llm.LLMUnavailableError:
        raise
    except Exception as exc:
        logger.error("Extract returned unusable output (event_type=%s): %s", event_type, exc)
        return None

    events = []
    for raw in raw_events if isinstance(raw_events, list) else []:
        if not isinstance(raw, dict):
            continue
        sub_type = normalize_event_type(raw.get("event_type"))
        data = _clean_extracted_data(raw.get("extracted_data"))
        if sub_type in CONFIRMABLE_EVENT_TYPES and _has_required_extracted_data(sub_type, data):
            events.append({"event_type": sub_type, "extracted_data": data})
    dropped = len(raw_events or []) - len(events) if isinstance(raw_events, list) else 0
    if dropped:
        logger.warning("Dropped %d extracted event(s) with no usable data for %s", dropped, from_number)
    return events


def process_business_message(text: str, from_number: str, input_type: str = "text") -> dict:
    with llm.message_budget():
        return _process_business_message(text, from_number, input_type)


def _process_business_message(text: str, from_number: str, input_type: str) -> dict:
    understanding = understand_message(text)
    reply_language = understanding.reply_language
    input_language = understanding.spoken_language
    cleaned_message = understanding.cleaned_message

    if is_prompt_injection(cleaned_message):
        return _reply(from_number, text, input_type, reply_language, build_unknown_reply(reply_language), "unknown")

    pending = pending_store.get(from_number)
    if pending:
        response = _resolve_pending_clarification(pending, cleaned_message, from_number, reply_language, input_language)
        if response:
            return response

    typed = cleaned_message.strip(" .!").lower()
    if typed in _TYPED_CONFIRM:
        return confirm_pending_event(from_number)
    if typed in _TYPED_EDIT:
        return cancel_pending_event(from_number)

    # Greetings and help requests never reach the LLM. Without this, "Hello"
    # fell through to unknown and the LLM wrote "Okay, noted!", implying a save.
    greeting_lang = greeting_language(cleaned_message)
    if greeting_lang:
        _abandon_pending(from_number, pending)
        language = understanding.reply_language_override or greeting_lang
        return _reply(from_number, text, input_type, language, build_greeting_reply(language), "greeting")

    try:
        return _handle_with_llm(text, cleaned_message, from_number, input_type, reply_language, input_language, pending)
    except llm.LLMUnavailableError:
        # Every model failed (already logged CRITICAL by llm.py). Tell the owner
        # plainly, and write nothing: pending entries stay as they were.
        return _reply(from_number, text, input_type, reply_language, build_assistant_trouble_reply(reply_language), "llm_unavailable")


def _abandon_pending(from_number: str, pending: dict | None) -> None:
    """A new message replaces any pending clarification or confirmation.
    Only called once the message has been understood, so an LLM outage never
    deletes the owner's unconfirmed entry. DELETE is a no-op when none exists."""
    if pending:
        pending_store.delete(from_number)
    pending_confirmation_store.delete(from_number)


def _handle_with_llm(text: str, cleaned_message: str, from_number: str, input_type: str, reply_language: str, input_language: str, pending: dict | None) -> dict:
    event_type = _parse_classification(_call_llm(CLASSIFY_SYSTEM_PROMPT, cleaned_message, 20, purpose="classify"))

    if event_type != "compound" and event_type not in CONFIRMABLE_EVENT_TYPES:
        _abandon_pending(from_number, pending)

    if event_type in QUERY_EVENT_TYPES:
        return handle_query(event_type, from_number, text, reply_language, input_type)

    # Unknown/out-of-scope: a fixed "did not understand" reply with examples. No
    # LLM-written text here, so nothing can acknowledge a save that never happened.
    if event_type == "unknown":
        return _reply(from_number, text, input_type, reply_language, build_unknown_reply(reply_language), "unknown")

    events = _extract_events(event_type, cleaned_message, from_number)
    _abandon_pending(from_number, pending)
    if not events:
        # Extraction failed or gave nothing usable (timeout, malformed JSON, or an
        # empty payload). A Confirm button now would save a no-op, so re-prompt.
        logger.warning("Extract yielded no usable data for event_type=%s; re-prompting", event_type)
        if event_type == "compound":
            return _reply(from_number, text, input_type, reply_language, build_extraction_retry_reply("restock", reply_language), "unknown")
        return _reply(from_number, text, input_type, reply_language, build_extraction_retry_reply(event_type, reply_language), event_type)

    _normalize_items(events)
    return _stage(
        from_number=from_number,
        text=text,
        input_type=input_type,
        reply_language=reply_language,
        input_language=input_language,
        events=events,
    )
