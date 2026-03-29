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
        return f"Seri anna, '{display}'-nu save pannitten! ✓"
    if language == "hindi":
        return f"Accha bhai, '{display}' save kar liya! ✓"
    if language == "telugu":
        return f"Sare anna, '{display}' ani save chesanu! ✓"
    return f"Okay, saved it as '{display}'! ✓"


def _format_qty(qty, unit) -> str:
    if qty is None:
        return "?"
    qty_str = f"{qty:g}" if isinstance(qty, float) else str(qty)
    return f"{qty_str} {unit}" if unit else qty_str


def inventory_status_emoji(status: str) -> str:
    if status == "stockout":
        return "🔴"
    if status == "low_stock":
        return "🟡"
    return "🟢"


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
            "tamil": "Anna, stock records onnum illa. Inniku enna vanginalum sollunga, save panniduven! ✓",
            "hindi": "Bhai, abhi stock mein kuch nahi hai. Aaj kya laye wo batao, save kar dunga! ✓",
            "telugu": "Anna, stock records emi levu. Ee roju emi konnaro cheppandi, save chestanu! ✓",
            "english": "No stock records yet. Tell me what you bought today and I'll start tracking! ✓",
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
    total_labels = {
        "tamil": f"Total items: {len(items)}",
        "hindi": f"Total items: {len(items)}",
        "telugu": f"Total items: {len(items)}",
        "english": f"Total items: {len(items)}",
    }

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
            "tamil": "Anna, yaarkitteyum udhaar illa. Clean-a iruku! ✓",
            "hindi": "Bhai, kisi ka bhi udhaar nahi hai. Sab clear hai! ✓",
            "telugu": "Anna, evariki appu ledu. Clean ga undi! ✓",
            "english": "No outstanding credit. All clear! ✓",
        }
        return empty.get(language, empty["english"])

    total = sum(record.get("balance", 0) for record in records)
    header = {
        "tamil": f"Anna, total udhaar: ₹{total:,.0f}",
        "hindi": f"Bhai, total udhaar: ₹{total:,.0f}",
        "telugu": f"Anna, total appu: ₹{total:,.0f}",
        "english": f"Total outstanding credit: ₹{total:,.0f}",
    }
    lines = [header.get(language, header["english"])]
    for record in records:
        lines.append(f"• {record.get('customer_name', '?')}: ₹{record.get('balance', 0):,.0f}")
    return "\n".join(lines)
