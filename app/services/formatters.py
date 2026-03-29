from __future__ import annotations

from app.core.config import INDIA_TZ
from app.catalog.item_normalizer import get_display_name, normalize_item


def get_clarification_question(clarification: dict, language: str) -> str:
    if language == "tamil":
        return clarification["question_tamil"]
    if language == "telugu":
        return clarification.get("question_telugu", clarification["question_hindi"])
    return clarification["question_hindi"]


def build_resolution_reply(item_id: str, language: str) -> str:
    display = get_display_name(item_id, language if language in {"tamil", "hindi", "telugu", "english"} else "english")
    if language == "tamil":
        return f"Seri anna, '{display}'-nu identify pannitten. Confirm pannunga."
    if language == "hindi":
        return f"Accha bhai, '{display}' identify kar liya. Confirm karo."
    if language == "telugu":
        return f"Sare anna, '{display}' ani identify chesanu. Confirm cheyandi."
    return f"Okay, I identified it as '{display}'. Please confirm."


def _format_qty(qty, unit) -> str:
    if qty is None:
        return "?"
    qty_str = f"{qty:g}" if isinstance(qty, float) else str(qty)
    return f"{qty_str} {unit}" if unit else qty_str


def inventory_status_emoji(status: str) -> str:
    if status == "stockout":
        return "Red"
    if status == "low_stock":
        return "Yellow"
    return "Green"


def inventory_updated_label(last, language: str) -> str:
    if not last:
        return ""
    if hasattr(last, "astimezone"):
        last = last.astimezone(INDIA_TZ)
        timestamp = last.strftime("%d %b %I:%M %p")
    else:
        timestamp = str(last)
    labels = {
        "tamil": f"Last update: {timestamp}",
        "hindi": f"Last update: {timestamp}",
        "telugu": f"Last update: {timestamp}",
        "english": f"Last updated: {timestamp}",
    }
    return labels.get(language, labels["english"])


def group_inventory_items(items: list[dict]) -> dict[str, list[dict]]:
    grouped = {"stockout": [], "low_stock": [], "in_stock": [], "unknown": []}
    for item in items:
        grouped.setdefault(item.get("status", "unknown"), []).append(item)
    return grouped


def resolve_inventory_display_name(item_id: str, language: str) -> str:
    normalized = normalize_item(item_id or "")
    canonical_id = normalized if isinstance(normalized, str) else item_id
    return get_display_name(canonical_id, language)


def format_inventory_response(items: list[dict], language: str) -> str:
    if not items:
        empty = {
            "tamil": "Anna, stock records onnum illa. Inniku enna vanginalum sollunga, save panniduven!",
            "hindi": "Bhai, abhi stock mein kuch nahi hai. Aaj kya laye wo batao, save kar dunga!",
            "telugu": "Anna, stock records emi levu. Ee roju emi konnaro cheppandi, save chestanu!",
            "english": "No stock records yet. Tell me what you bought today and I'll start tracking!",
        }
        return empty.get(language, empty["english"])

    headers = {
        "tamil": "Anna, un inventory summary:",
        "hindi": "Bhai, tera inventory summary:",
        "telugu": "Anna, mee inventory summary:",
        "english": "Inventory summary:",
    }
    section_titles = {
        "stockout": {"tamil": "Out of stock", "hindi": "Out of stock", "telugu": "Out of stock", "english": "Out of stock"},
        "low_stock": {"tamil": "Low stock", "hindi": "Low stock", "telugu": "Low stock", "english": "Low stock"},
        "in_stock": {"tamil": "In stock", "hindi": "In stock", "telugu": "In stock", "english": "In stock"},
        "unknown": {"tamil": "Unclear quantity", "hindi": "Unclear quantity", "telugu": "Unclear quantity", "english": "Unclear quantity"},
    }
    total_labels = {language_key: f"Total items: {len(items)}" for language_key in ("tamil", "hindi", "telugu", "english")}

    grouped = group_inventory_items(items)
    lines = [headers.get(language, headers["english"])]
    for status in ("stockout", "low_stock", "in_stock", "unknown"):
        bucket = grouped.get(status) or []
        if not bucket:
            continue
        title = section_titles[status].get(language, section_titles[status]["english"])
        lines.append("")
        lines.append(f"{inventory_status_emoji(status)} {title} ({len(bucket)})")
        for item in bucket:
            name = resolve_inventory_display_name(item["item_normalised"], language)
            qty = _format_qty(item.get("estimated_qty"), item.get("qty_unit"))
            lines.append(f"- {name}: {qty}")

    lines.append("")
    lines.append(total_labels.get(language, total_labels["english"]))
    updated = inventory_updated_label(items[0].get("last_updated"), language)
    if updated:
        lines.append(updated)
    return "\n".join(lines)


def format_udhaar_response(records: list[dict], language: str) -> str:
    if not records:
        empty = {
            "tamil": "Anna, yaarkitteyum udhaar illa. Clean-a iruku!",
            "hindi": "Bhai, kisi ka bhi udhaar nahi hai. Sab clear hai!",
            "telugu": "Anna, evariki appu ledu. Clean ga undi!",
            "english": "No outstanding credit. All clear!",
        }
        return empty.get(language, empty["english"])

    total = sum(record.get("balance", 0) for record in records)
    header = {
        "tamil": f"Anna, total udhaar: Rs {total:,.0f}",
        "hindi": f"Bhai, total udhaar: Rs {total:,.0f}",
        "telugu": f"Anna, total appu: Rs {total:,.0f}",
        "english": f"Total outstanding credit: Rs {total:,.0f}",
    }
    lines = [header.get(language, header["english"])]
    for record in records:
        lines.append(f"- {record.get('customer_name', '?')}: Rs {record.get('balance', 0):,.0f}")
    return "\n".join(lines)


def build_confirmation_text(*, event_type: str, extracted_data: dict, language: str) -> str:
    headers = {
        "tamil": "Confirm pannunga before I save this:",
        "hindi": "Save karne se pehle confirm karo:",
        "telugu": "Save cheyyadaniki mundu confirm cheyandi:",
        "english": "Please confirm this entry before I save it:",
    }
    event_labels = {
        "restock": "Restock",
        "sale": "Sale",
        "stockout": "Stock out",
        "low_stock": "Low stock",
        "price_change": "Price change",
        "udhaar_given": "Udhaar given",
        "udhaar_collected": "Udhaar collected",
        "traffic_signal": "Traffic note",
        "supplier_info": "Supplier info",
        "unknown": "Entry",
    }

    lines = [headers.get(language, headers["english"]), f"Type: {event_labels.get(event_type, 'Entry')}"]

    items = extracted_data.get("items") or []
    for item in items:
        item_id = item.get("canonical_id") or item.get("item_normalised") or item.get("name") or "Item"
        name = get_display_name(item_id, language)
        qty = _format_qty(item.get("quantity", item.get("qty")), item.get("unit"))
        price = item.get("price")
        line = f"- {name}: {qty}"
        if price not in (None, ""):
            line += f" at Rs {price}"
        lines.append(line)

    party_name = extracted_data.get("party_name") or extracted_data.get("customer_name")
    if party_name:
        lines.append(f"Party: {party_name}")

    total_amount = extracted_data.get("total_amount")
    if total_amount not in (None, ""):
        lines.append(f"Amount: Rs {total_amount}")

    if event_type == "price_change" and items:
        item = items[0]
        if item.get("price") not in (None, ""):
            lines.append(f"New price: Rs {item.get('price')}")

    return "\n".join(lines)


def build_confirmation_footer(language: str) -> str:
    footers = {
        "tamil": "Tap a button to confirm or edit.",
        "hindi": "Confirm ya edit ke liye button dabao.",
        "telugu": "Confirm leka edit kosam button tap cheyandi.",
        "english": "Tap a button to confirm or edit.",
    }
    return footers.get(language, footers["english"])


def build_confirmation_buttons(language: str) -> list[dict[str, str]]:
    labels = {
        "tamil": ("?????", "????????"),
        "hindi": ("?????", "?????"),
        "telugu": ("???????????", "???????"),
        "english": ("Confirm", "Edit"),
    }
    confirm_label, edit_label = labels.get(language, labels["english"])
    return [
        {"id": "confirm_pending_event", "title": confirm_label},
        {"id": "edit_pending_event", "title": edit_label},
    ]


def build_confirmation_saved_reply(language: str) -> str:
    replies = {
        "tamil": "Seri anna, confirm pannitinga. Save pannitten.",
        "hindi": "Theek hai bhai, confirm ho gaya. Save kar diya.",
        "telugu": "Sare anna, confirm ayyindi. Save chesanu.",
        "english": "Confirmed. I saved it.",
    }
    return replies.get(language, replies["english"])


def build_confirmation_edit_reply(language: str) -> str:
    replies = {
        "tamil": "Seri anna, corrected update anuppunga. Naan marubadiyum check panren.",
        "hindi": "Theek hai bhai, sahi entry dobara bhejo. Main phir check karunga.",
        "telugu": "Sare anna, correct update malli pampandi. Nenu malli check chestanu.",
        "english": "Okay. Send the corrected entry and I will check it again.",
    }
    return replies.get(language, replies["english"])


def build_missing_confirmation_reply(language: str) -> str:
    replies = {
        "tamil": "Confirm panna pending entry edhuvum illa.",
        "hindi": "Confirm karne ke liye koi pending entry nahi hai.",
        "telugu": "Confirm cheyyadaniki pending entry emi ledu.",
        "english": "There is no pending entry to confirm right now.",
    }
    return replies.get(language, replies["english"])
