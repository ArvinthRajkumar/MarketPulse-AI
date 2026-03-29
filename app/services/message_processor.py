from __future__ import annotations

import json

from app.core.config import GROQ_MODEL, groq_client, logger
from app.storage.database import query_inventory, query_udhaar, save_event
from app.services.formatters import (
    build_resolution_reply,
    format_inventory_response,
    format_udhaar_response,
    get_clarification_question,
)
from app.utils.input_utils import is_prompt_injection
from app.catalog.item_normalizer import (
    get_brand_owner,
    get_category,
    get_display_name,
    normalize_item,
    resolve_clarification,
)
from app.services.message_understanding import understand_message
from app.core.prompts import CLASSIFY_SYSTEM_PROMPT, TEST_EXTRACT_PROMPT, get_reply_system_prompt
from app.storage.state_store import pending_store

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
    "unknown",
}


def normalize_event_type(event_type: str | None) -> str:
    normalized = (event_type or "unknown").strip().lower()
    return normalized if normalized in EVENT_TYPES else "unknown"


def build_clarification_response(
    *,
    from_number: str,
    text: str,
    reply_language: str,
    input_language: str,
    event_type: str,
    ai_reply: str,
    extracted_data: dict,
    clarifications_needed: list[dict],
):
    clarification = clarifications_needed[0]
    pending_store.set(
        from_number,
        {
            "original_text": clarification["original_text"],
            "options": clarification["options"],
            "language": reply_language,
            "input_language": input_language,
            "context": {"event_type": event_type, "extracted_data": extracted_data},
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


def save_processed_event(
    *,
    from_number: str,
    text: str,
    input_language: str,
    event_type: str,
    extracted_data: dict,
    input_type: str = "text",
):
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
        if reply_language == "tamil":
            return "Seri anna, note pannitten! ✓"
        if reply_language == "hindi":
            return "Theek hai bhai, note kar liya! ✓"
        if reply_language == "telugu":
            return "Sare anna, note chesanu! ✓"
        return "Okay, noted! ✓"


def handle_query(event_type: str, from_number: str, text: str, language: str, input_type: str = "text") -> dict:
    reply = (
        format_inventory_response(query_inventory(from_number), language)
        if event_type == "stock_query"
        else format_udhaar_response(query_udhaar(from_number), language)
    )
    return {
        "from_number": from_number,
        "message": text,
        "input_type": input_type,
        "language": language,
        "ai_reply": reply,
        "event_type": event_type,
        "extracted_data": {},
    }


def process_business_message(text: str, from_number: str, input_type: str = "text") -> dict:
    understanding = understand_message(text)
    reply_language = understanding.reply_language
    input_language = understanding.spoken_language
    cleaned_message = understanding.cleaned_message

    if is_prompt_injection(cleaned_message):
        reject = {
            "tamil": "Anna, idhu puriyala. Stock update-a sollunga!",
            "hindi": "Bhai, yeh samajh nahi aaya. Stock update batao!",
            "telugu": "Anna, idi ardham kaaledu. Stock update cheppandi!",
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
            reply = build_resolution_reply(resolved_id, reply_lang)
            display_name = get_display_name(resolved_id, reply_lang)
            pending_store.delete(from_number)
            try:
                save_event(
                    store_id=from_number,
                    input_type="text",
                    raw_content=text,
                    language=pending.get("input_language", input_language),
                    event_type=normalize_event_type(pending.get("context", {}).get("event_type")),
                    extracted_data={
                        **pending.get("context", {}).get("extracted_data", {}),
                        "clarification_original_text": pending["original_text"],
                        "clarification_response": cleaned_message,
                        "resolved_item": resolved_id,
                    },
                    process_now=True,
                )
            except Exception as exc:
                logger.error("Database save error: %s", exc)
            return {
                "from_number": from_number,
                "message": text,
                "clarification_resolved": True,
                "resolved_item": resolved_id,
                "display_name": display_name,
                "language": reply_lang,
                "ai_reply": reply,
                "category": get_category(resolved_id),
                "brand_owner": get_brand_owner(resolved_id),
            }
        pending_store.delete(from_number)

    try:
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

    if event_type in {"stock_query", "udhaar_query"}:
        return handle_query(event_type, from_number, text, reply_language, input_type)

    try:
        response = groq_client.chat.completions.create(
            model=GROQ_MODEL,
            max_tokens=512,
            messages=[
                {
                    "role": "system",
                    "content": TEST_EXTRACT_PROMPT.format(event_type=event_type, language=reply_language),
                },
                {"role": "user", "content": cleaned_message},
            ],
        )
        parsed = json.loads(response.choices[0].message.content)
        ai_reply = parsed.get("reply") or build_fallback_reply(cleaned_message, reply_language)
        event_type = normalize_event_type(parsed.get("event_type", event_type))
        extracted_data = parsed.get("extracted_data", {})
    except Exception as exc:
        logger.error("Groq extract error: %s", exc)
        ai_reply = build_fallback_reply(cleaned_message, reply_language)
        extracted_data = {}
        event_type = "unknown"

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
        )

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
