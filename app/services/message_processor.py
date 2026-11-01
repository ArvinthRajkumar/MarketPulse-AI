from __future__ import annotations

import json

from app.catalog.item_normalizer import get_brand_owner, get_category, get_display_name, normalize_item, resolve_clarification
from app.core.config import GROQ_MODEL, groq_client, logger
from app.core.prompts import CLASSIFY_SYSTEM_PROMPT, COMPOUND_EXTRACT_PROMPT, TEST_EXTRACT_PROMPT, get_reply_system_prompt
from app.services.forecast_service import get_reorder_suggestions
from app.services.formatters import (
    build_confirmation_buttons,
    build_confirmation_edit_reply,
    build_confirmation_footer,
    build_confirmation_saved_reply,
    build_confirmation_text,
    build_extraction_retry_reply,
    build_missing_confirmation_reply,
    build_resolution_reply,
    format_inventory_response,
    format_reorder_suggestions,
    format_udhaar_response,
    get_clarification_question,
)
from app.services.message_understanding import understand_message
from app.storage.database import query_inventory, query_udhaar, save_event
from app.storage.state_store import pending_confirmation_store, pending_store
from app.utils.input_utils import is_prompt_injection

EVENT_TYPES = {
    "stockout",
    "restock",
    "sale",
    "udhaar_given",
    "udhaar_collected",
    "low_stock",
    "price_change",
    "traffic_signal",
    "supplier_info",
    "stock_query",
    "udhaar_query",
    "reorder_suggest",
    "compound",
    "unknown",
}

CONFIRMABLE_EVENT_TYPES = {
    "stockout",
    "restock",
    "sale",
    "udhaar_given",
    "udhaar_collected",
    "low_stock",
    "price_change",
    "traffic_signal",
    "supplier_info",
}

INVENTORY_MUTATING_EVENT_TYPES = {"stockout", "restock", "sale", "low_stock", "price_change"}
UDHAAR_EVENT_TYPES = {"udhaar_given", "udhaar_collected"}

BUTTON_CONFIRM_ID = "confirm_pending_event"
BUTTON_EDIT_ID = "edit_pending_event"


def _has_required_extracted_data(event_type: str, extracted_data: dict) -> bool:
    """Return False when extracted_data is too thin for apply_event_projections to
    actually change state for this event_type — i.e. showing a Confirm button now
    would lead to a no-op save (event row written, inventory/udhaar untouched).

    traffic_signal/supplier_info aren't projected into any state table at all
    (see apply_event_projections in database.py) — they're raw-text log entries
    where raw_content is what matters, so they're always considered valid here.
    """
    if event_type in INVENTORY_MUTATING_EVENT_TYPES:
        items = extracted_data.get("items") or []
        return any(isinstance(item, dict) and item.get("name") for item in items)
    if event_type in UDHAAR_EVENT_TYPES:
        party_name = extracted_data.get("party_name") or extracted_data.get("customer_name")
        return bool(party_name) and extracted_data.get("total_amount") is not None
    return True


def normalize_event_type(event_type: str | None) -> str:
    normalized = (event_type or "unknown").strip().lower()
    return normalized if normalized in EVENT_TYPES else "unknown"


def save_processed_event(*, from_number: str, text: str, input_language: str, event_type: str, extracted_data: dict, input_type: str = "text"):
    save_event(
        store_id=from_number,
        input_type=input_type,
        raw_content=text,
        language=input_language,
        event_type=event_type,
        confidence=0.8,
        needs_clarification=False,
        extracted_data=extracted_data,
        process_now=True,
    )


def build_fallback_reply(text: str, reply_language: str) -> str:
    try:
        if groq_client is None:
            raise RuntimeError("Groq client unavailable")
        response = groq_client.chat.completions.create(
            model=GROQ_MODEL,
            max_tokens=256,
            messages=[
                {"role": "system", "content": get_reply_system_prompt(reply_language)},
                {"role": "user", "content": text},
            ],
        )
        return response.choices[0].message.content
    except Exception as exc:
        logger.error("Groq fallback reply error: %s", exc)
        fallback = {
            "tamil": "சரி அண்ணா, பதிவு பண்ணிட்டேன்!",
            "hindi": "ठीक है भाई, नोट कर लिया!",
            "telugu": "సరే అన్నా, నోట్ చేసాను!",
            "kannada": "ಸರಿ ಅಣ್ಣ, ನೋಂದಾಯಿಸಿದ್ದೇನೆ!",
            "english": "Okay, noted!",
        }
        return fallback.get(reply_language, fallback["english"])


def handle_query(event_type: str, from_number: str, text: str, language: str, input_type: str = "text") -> dict:
    if event_type == "stock_query":
        reply = format_inventory_response(query_inventory(from_number), language)
    elif event_type == "reorder_suggest":
        reply = format_reorder_suggestions(get_reorder_suggestions(from_number), language)
    else:
        reply = format_udhaar_response(query_udhaar(from_number), language)
    return {
        "from_number": from_number,
        "message": text,
        "input_type": input_type,
        "language": language,
        "ai_reply": reply,
        "event_type": event_type,
        "extracted_data": {},
    }


def build_clarification_response(*, from_number: str, text: str, reply_language: str, input_language: str, event_type: str, ai_reply: str, extracted_data: dict, clarifications_needed: list[dict], input_type: str):
    clarification = clarifications_needed[0]
    pending_store.set(
        from_number,
        {
            "original_text": clarification["original_text"],
            "options": clarification["options"],
            "language": reply_language,
            "input_language": input_language,
            "context": {
                "event_type": event_type,
                "extracted_data": extracted_data,
                "raw_content": text,
                "input_type": input_type,
            },
        },
    )
    return {
        "from_number": from_number,
        "message": text,
        "language": reply_language,
        "ai_reply": ai_reply,
        "event_type": event_type,
        "extracted_data": extracted_data,
        "needs_clarification": True,
        "clarification_question": get_clarification_question(clarification, reply_language),
        "clarification_options": clarification["options"],
    }


def build_confirmation_response(*, from_number: str, text: str, input_type: str, reply_language: str, input_language: str, event_type: str, extracted_data: dict):
    pending_confirmation_store.set(
        from_number,
        {
            "raw_content": text,
            "input_type": input_type,
            "input_language": input_language,
            "reply_language": reply_language,
            "event_type": event_type,
            "extracted_data": extracted_data,
        },
    )
    return {
        "from_number": from_number,
        "message": text,
        "input_type": input_type,
        "language": reply_language,
        "event_type": event_type,
        "extracted_data": extracted_data,
        "needs_confirmation": True,
        "confirmation_text": build_confirmation_text(event_type=event_type, extracted_data=extracted_data, language=reply_language),
        "confirmation_footer": build_confirmation_footer(reply_language),
        "confirmation_buttons": build_confirmation_buttons(reply_language),
    }


def confirm_pending_event(from_number: str) -> dict:
    pending = pending_confirmation_store.get(from_number)
    if not pending:
        return {"language": "english", "ai_reply": build_missing_confirmation_reply("english")}

    language = pending.get("reply_language", "english")

    if pending.get("is_compound"):
        events = pending.get("events") or []
        try:
            for event in events:
                save_processed_event(
                    from_number=from_number,
                    text=pending.get("raw_content", ""),
                    input_language=pending.get("input_language", "english"),
                    event_type=normalize_event_type(event.get("event_type")),
                    extracted_data=event.get("extracted_data", {}),
                    input_type=pending.get("input_type", "text"),
                )
        except Exception as exc:
            logger.error("Database save error (compound): %s", exc)
            raise
        pending_confirmation_store.delete(from_number)
        saved_types = {normalize_event_type(e.get("event_type")) for e in events}
        return {
            "language": language,
            "ai_reply": build_confirmation_saved_reply(language),
            "event_type": "compound",
            "extracted_data": {},
            "trigger_low_stock_scan": bool(saved_types & INVENTORY_MUTATING_EVENT_TYPES),
            "trigger_low_stock_scan_store_id": from_number,
            "trigger_working_capital_offer": "restock" in saved_types,
            "trigger_working_capital_offer_store_id": from_number,
        }

    event_type = normalize_event_type(pending.get("event_type"))
    try:
        save_processed_event(
            from_number=from_number,
            text=pending.get("raw_content", ""),
            input_language=pending.get("input_language", "english"),
            event_type=event_type,
            extracted_data=pending.get("extracted_data", {}),
            input_type=pending.get("input_type", "text"),
        )
    except Exception as exc:
        logger.error("Database save error: %s", exc)
        raise

    pending_confirmation_store.delete(from_number)
    return {
        "language": language,
        "ai_reply": build_confirmation_saved_reply(language),
        "event_type": event_type,
        "extracted_data": pending.get("extracted_data", {}),
        "trigger_low_stock_scan": event_type in INVENTORY_MUTATING_EVENT_TYPES,
        "trigger_low_stock_scan_store_id": from_number,
        "trigger_working_capital_offer": event_type == "restock",
        "trigger_working_capital_offer_store_id": from_number,
    }


def cancel_pending_event(from_number: str) -> dict:
    pending = pending_confirmation_store.get(from_number)
    if not pending:
        return {"language": "english", "ai_reply": build_missing_confirmation_reply("english")}
    pending_confirmation_store.delete(from_number)
    language = pending.get("reply_language", "english")
    return {"language": language, "ai_reply": build_confirmation_edit_reply(language)}


def _normalize_extracted_items(extracted_data: dict) -> list[dict]:
    clarifications_needed = []
    for item in extracted_data.get("items", []):
        raw_name = item.get("name", "")
        result = normalize_item(raw_name)
        if isinstance(result, dict) and result.get("needs_clarification"):
            item["canonical_id"] = None
            item["needs_clarification"] = True
            item["clarification"] = result
            clarifications_needed.append(result)
        else:
            canonical_id = result if isinstance(result, str) else raw_name
            item["canonical_id"] = canonical_id
            item["category"] = get_category(canonical_id)
            item["brand_owner"] = get_brand_owner(canonical_id)
    return clarifications_needed


def _handle_compound_message(text: str, from_number: str, input_type: str, reply_language: str, input_language: str) -> dict:
    """Extract and confirm multiple events from a single compound message."""
    try:
        if groq_client is None:
            raise RuntimeError("Groq client unavailable")
        response = groq_client.chat.completions.create(
            model=GROQ_MODEL,
            max_tokens=700,
            messages=[
                {"role": "system", "content": COMPOUND_EXTRACT_PROMPT.format(language=reply_language)},
                {"role": "user", "content": text},
            ],
        )
        parsed = json.loads(response.choices[0].message.content)
    except Exception as exc:
        logger.error("Groq compound extract error: %s", exc)
        return {
            "from_number": from_number,
            "message": text,
            "input_type": input_type,
            "language": reply_language,
            "ai_reply": build_fallback_reply(text, reply_language),
            "event_type": "unknown",
            "extracted_data": {},
        }

    events = parsed.get("events") or []
    ai_reply = parsed.get("reply") or build_fallback_reply(text, reply_language)

    # Normalize items in all events
    for event in events:
        _normalize_extracted_items(event.get("extracted_data", {}))

    valid_events = [e for e in events if normalize_event_type(e.get("event_type")) in CONFIRMABLE_EVENT_TYPES]

    # Drop any sub-event whose extracted_data is too thin to change state — same
    # no-op-save risk as the single-event extract path (_has_required_extracted_data),
    # just applied per sub-event here instead of all-or-nothing for the message.
    events_with_data = [
        e for e in valid_events
        if _has_required_extracted_data(normalize_event_type(e.get("event_type")), e.get("extracted_data") or {})
    ]
    if len(events_with_data) < len(valid_events):
        logger.warning(
            "Dropped %d/%d compound sub-event(s) with no usable extracted_data for %s",
            len(valid_events) - len(events_with_data), len(valid_events), from_number,
        )

    if not events_with_data:
        return {
            "from_number": from_number,
            "message": text,
            "input_type": input_type,
            "language": reply_language,
            "ai_reply": ai_reply,
            "event_type": "unknown",
            "extracted_data": {},
        }

    # Build combined confirmation text
    from app.services.formatters import build_compound_confirmation_text, build_confirmation_footer, build_confirmation_buttons
    confirmation_text = build_compound_confirmation_text(events=events_with_data, language=reply_language)

    pending_confirmation_store.set(
        from_number,
        {
            "raw_content": text,
            "input_type": input_type,
            "input_language": input_language,
            "reply_language": reply_language,
            "is_compound": True,
            "events": events_with_data,
        },
    )
    return {
        "from_number": from_number,
        "message": text,
        "input_type": input_type,
        "language": reply_language,
        "event_type": "compound",
        "extracted_data": {},
        "ai_reply": ai_reply,
        "needs_confirmation": True,
        "confirmation_text": confirmation_text,
        "confirmation_footer": build_confirmation_footer(reply_language),
        "confirmation_buttons": build_confirmation_buttons(reply_language),
    }


def process_business_message(text: str, from_number: str, input_type: str = "text") -> dict:
    understanding = understand_message(text)
    reply_language = understanding.reply_language
    input_language = understanding.spoken_language
    cleaned_message = understanding.cleaned_message

    if is_prompt_injection(cleaned_message):
        reject = {
            "tamil": "மன்னிக்கவும், இந்த கோரிக்கையை என்னால் புரிந்துகொள்ள முடியவில்லை.",
            "hindi": "माफ़ करें, यह समझ नहीं आया। स्टॉक अपडेट बताएं।",
            "telugu": "క్షమించండి, ఇది అర్థం కాలేదు. స్టాక్ అప్‌డేట్ చెప్పండి.",
            "kannada": "ಕ್ಷಮಿಸಿ, ಇದು ಅರ್ಥವಾಗಲಿಲ್ಲ. ಸ್ಟಾಕ್ ಅಪ್‌ಡೇಟ್ ಕಳಿಸಿ.",
            "english": "Sorry, I didn't understand. Please send a stock update!",
        }
        return {
            "from_number": from_number,
            "message": text,
            "input_type": input_type,
            "language": reply_language,
            "ai_reply": reject.get(reply_language, reject["english"]),
            "event_type": "unknown",
            "extracted_data": {},
        }

    pending = pending_store.get(from_number)
    if pending:
        resolved_id = resolve_clarification(cleaned_message, pending["options"])
        if resolved_id:
            reply_lang = pending.get("language", reply_language)
            display_name = get_display_name(resolved_id, reply_lang)
            pending_store.delete(from_number)
            updated_extracted = {**pending.get("context", {}).get("extracted_data", {})}
            for item in updated_extracted.get("items", []):
                if item.get("name") == pending.get("original_text"):
                    item["canonical_id"] = resolved_id
                    item["category"] = get_category(resolved_id)
                    item["brand_owner"] = get_brand_owner(resolved_id)
            updated_extracted["clarification_original_text"] = pending["original_text"]
            updated_extracted["clarification_response"] = cleaned_message
            updated_extracted["resolved_item"] = resolved_id
            response = build_confirmation_response(
                from_number=from_number,
                text=pending.get("context", {}).get("raw_content", text),
                input_type=pending.get("context", {}).get("input_type", "text"),
                reply_language=reply_lang,
                input_language=pending.get("input_language", input_language),
                event_type=normalize_event_type(pending.get("context", {}).get("event_type")),
                extracted_data=updated_extracted,
            )
            response.update({
                "clarification_resolved": True,
                "resolved_item": resolved_id,
                "display_name": display_name,
                "ai_reply": build_resolution_reply(resolved_id, reply_lang),
                "category": get_category(resolved_id),
                "brand_owner": get_brand_owner(resolved_id),
            })
            return response
        pending_store.delete(from_number)

    pending_confirmation = pending_confirmation_store.get(from_number)
    if pending_confirmation:
        pending_confirmation_store.delete(from_number)

    try:
        if groq_client is None:
            raise RuntimeError("Groq client unavailable")
        classify_resp = groq_client.chat.completions.create(
            model=GROQ_MODEL,
            max_tokens=20,
            messages=[
                {"role": "system", "content": CLASSIFY_SYSTEM_PROMPT},
                {"role": "user", "content": cleaned_message},
            ],
        )
        event_type = normalize_event_type(classify_resp.choices[0].message.content.strip().lower())
    except Exception as exc:
        logger.error("Groq classify error: %s", exc)
        event_type = "unknown"

    if event_type in {"stock_query", "udhaar_query", "reorder_suggest"}:
        return handle_query(event_type, from_number, text, reply_language, input_type)

    if event_type == "compound":
        return _handle_compound_message(text, from_number, input_type, reply_language, input_language)

    # For unknown/out-of-scope messages, skip extraction entirely.
    # TEST_EXTRACT_PROMPT gives Groq too much freedom and causes hallucinated replies
    # (e.g. promising to arrange money). build_fallback_reply uses SYSTEM_PROMPT which
    # now has hard limits on what the bot can and cannot promise.
    if event_type == "unknown":
        return {
            "from_number": from_number,
            "message": text,
            "input_type": input_type,
            "language": reply_language,
            "ai_reply": build_fallback_reply(cleaned_message, reply_language),
            "event_type": "unknown",
            "extracted_data": {},
        }

    try:
        if groq_client is None:
            raise RuntimeError("Groq client unavailable")
        response = groq_client.chat.completions.create(
            model=GROQ_MODEL,
            max_tokens=512,
            messages=[
                {"role": "system", "content": TEST_EXTRACT_PROMPT.format(event_type=event_type, language=reply_language)},
                {"role": "user", "content": cleaned_message},
            ],
        )
        parsed = json.loads(response.choices[0].message.content)
        event_type = normalize_event_type(parsed.get("event_type", event_type))
        extracted_data = parsed.get("extracted_data", {})
        ai_reply = parsed.get("reply")
    except Exception as exc:
        logger.error("Groq extract error: %s", exc)
        extracted_data = {}
        ai_reply = None
        # Keep the classified event_type — don't downgrade to unknown just
        # because JSON extraction failed. A restock is still a restock even
        # if we couldn't parse the quantity.

    if event_type in CONFIRMABLE_EVENT_TYPES and not _has_required_extracted_data(event_type, extracted_data):
        # Extraction gave us nothing usable (timeout, malformed JSON, or a hallucinated
        # empty payload) for a type that requires items/party+amount to change state.
        # Showing a Confirm button here would let the owner tap "Saved!" on a write
        # that silently touches nothing. Re-prompt instead of staging a confirmation,
        # and never call save_processed_event for this turn.
        logger.warning(
            "Extract yielded no usable data for event_type=%s; re-prompting instead of a no-op confirmation",
            event_type,
        )
        return {
            "from_number": from_number,
            "message": text,
            "input_type": input_type,
            "language": reply_language,
            "ai_reply": build_extraction_retry_reply(event_type, reply_language),
            "event_type": event_type,
            "extracted_data": {},
        }

    ai_reply = ai_reply or build_fallback_reply(cleaned_message, reply_language)

    clarifications_needed = _normalize_extracted_items(extracted_data)
    if clarifications_needed:
        return build_clarification_response(
            from_number=from_number,
            text=text,
            reply_language=reply_language,
            input_language=input_language,
            event_type=event_type,
            ai_reply=ai_reply,
            extracted_data=extracted_data,
            clarifications_needed=clarifications_needed,
            input_type=input_type,
        )

    if event_type in CONFIRMABLE_EVENT_TYPES:
        response = build_confirmation_response(
            from_number=from_number,
            text=text,
            input_type=input_type,
            reply_language=reply_language,
            input_language=input_language,
            event_type=event_type,
            extracted_data=extracted_data,
        )
        response["ai_reply"] = ai_reply
        return response

    try:
        save_processed_event(
            from_number=from_number,
            text=text,
            input_language=input_language,
            event_type=event_type,
            extracted_data=extracted_data,
            input_type=input_type,
        )
    except Exception as exc:
        logger.error("Database save error: %s", exc)

    return {
        "from_number": from_number,
        "message": text,
        "input_type": input_type,
        "language": reply_language,
        "ai_reply": ai_reply,
        "event_type": event_type,
        "extracted_data": extracted_data,
    }
