from __future__ import annotations

from app.core.config import INDIA_TZ, LOAN_WAITLIST_URL, RESTOCK_LOAN_AMOUNT, WORKING_CAPITAL_LOAN_AMOUNT
from app.catalog.item_normalizer import get_display_name, normalize_item
from app.storage.database import restocked_qty


def get_clarification_question(clarification: dict, language: str) -> str:
    if language == "tamil":
        return clarification["question_tamil"]
    if language == "hindi":
        return clarification["question_hindi"]
    if language == "telugu":
        return clarification.get("question_telugu") or clarification.get("question_english", clarification["question_hindi"])
    if language == "kannada":
        return clarification.get("question_kannada") or clarification.get("question_english", clarification["question_hindi"])
    return clarification.get("question_english", clarification["question_hindi"])


_GREETING_REPLIES = {
    "tamil": "வணக்கம் அண்ணா! நான் உங்க கடை சரக்கு உதவியாளர். வந்த சரக்கு, விற்பனை, கடன் விவரம் எல்லாம் மெசேஜ் அல்லது வாய்ஸ்ல அனுப்புங்க. ஸ்டாக் என்ன இருக்குன்னும் கேட்கலாம். உதாரணம்: 'அரிசி 10 கிலோ வந்துச்சு'",
    "hindi": "नमस्ते भाई! मैं आपकी दुकान का स्टॉक सहायक हूँ। आया माल, बिक्री, उधार सब मैसेज या वॉइस में भेजो। स्टॉक भी पूछ सकते हो। उदाहरण: 'चावल 10 किलो आया'",
    "telugu": "నమస్కారం అన్నా! నేను మీ షాప్ స్టాక్ సహాయకుడిని. వచ్చిన సరుకు, అమ్మకాలు, అప్పు వివరాలు మెసేజ్ లేదా వాయిస్‌లో పంపండి. స్టాక్ కూడా అడగవచ్చు. ఉదాహరణ: 'బియ్యం 10 కిలో వచ్చింది'",
    "kannada": "ನಮಸ್ಕಾರ ಅಣ್ಣ! ನಾನು ನಿಮ್ಮ ಅಂಗಡಿಯ ಸ್ಟಾಕ್ ಸಹಾಯಕ. ಬಂದ ಸರಕು, ಮಾರಾಟ, ಸಾಲದ ವಿವರ ಮೆಸೇಜ್ ಅಥವಾ ವಾಯ್ಸ್‌ನಲ್ಲಿ ಕಳಿಸಿ. ಸ್ಟಾಕ್ ಕೂಡ ಕೇಳಬಹುದು. ಉದಾಹರಣೆ: 'ಅಕ್ಕಿ 10 ಕಿಲೋ ಬಂತು'",
    "english": "Hello! I'm MarketPulse AI, your shop stock assistant. Send me stock that arrived, sales, or credit (udhaar) by text or voice. You can also ask what's in stock. Example: 'rice 10 kg arrived'",
}

# Never acknowledges or implies a save: only a confirmed write may do that.
_UNKNOWN_REPLIES = {
    "tamil": "மன்னிக்கவும், இந்த கோரிக்கையை என்னால் புரிந்துகொள்ள முடியவில்லை. இப்படி அனுப்புங்க: 'அரிசி 10 கிலோ வந்துச்சு' அல்லது 'ரவி 200 ரூபாய் கடன் வாங்கினார்'",
    "hindi": "माफ़ करें, यह समझ नहीं आया। ऐसे भेजो: 'चावल 10 किलो आया' या 'रवि ने 200 रुपये उधार लिया'",
    "telugu": "క్షమించండి, ఇది అర్థం కాలేదు. ఇలా పంపండి: 'బియ్యం 10 కిలో వచ్చింది' లేదా 'రవి 200 రూపాయలు అప్పు తీసుకున్నాడు'",
    "kannada": "ಕ್ಷಮಿಸಿ, ಇದು ಅರ್ಥವಾಗಲಿಲ್ಲ. ಹೀಗೆ ಕಳಿಸಿ: 'ಅಕ್ಕಿ 10 ಕಿಲೋ ಬಂತು' ಅಥವಾ 'ರವಿ 200 ರೂಪಾಯಿ ಸಾಲ ತೆಗೆದುಕೊಂಡರು'",
    "english": "Sorry, I didn't understand that. Try something like: 'rice 10 kg arrived' or 'Ravi took 200 rupees on credit'",
}


# Every configured LLM failed. Says plainly that nothing was saved.
_ASSISTANT_TROUBLE_REPLIES = {
    "tamil": "மன்னிக்கவும், உதவியாளருக்கு இப்போது சிக்கல் உள்ளது. உங்கள் மெசேஜ் சேமிக்கப்படவில்லை. சற்று நேரம் கழித்து மீண்டும் அனுப்புங்க.",
    "hindi": "माफ़ करें, सहायक में अभी दिक्कत है। आपका मैसेज सेव नहीं हुआ। थोड़ी देर बाद फिर भेजें।",
    "telugu": "క్షమించండి, సహాయకుడికి ఇప్పుడు సమస్య ఉంది. మీ మెసేజ్ సేవ్ కాలేదు. కాసేపు తర్వాత మళ్ళీ పంపండి.",
    "kannada": "ಕ್ಷಮಿಸಿ, ಸಹಾಯಕನಿಗೆ ಈಗ ತೊಂದರೆ ಇದೆ. ನಿಮ್ಮ ಮೆಸೇಜ್ ಸೇವ್ ಆಗಿಲ್ಲ. ಸ್ವಲ್ಪ ಸಮಯದ ನಂತರ ಮತ್ತೆ ಕಳಿಸಿ.",
    "english": "Sorry, the assistant is having trouble right now. Your message was not saved. Please try again in a few minutes.",
}


def build_assistant_trouble_reply(language: str) -> str:
    return _ASSISTANT_TROUBLE_REPLIES.get(language, _ASSISTANT_TROUBLE_REPLIES["english"])


def build_greeting_reply(language: str) -> str:
    return _GREETING_REPLIES.get(language, _GREETING_REPLIES["english"])


def build_unknown_reply(language: str) -> str:
    return _UNKNOWN_REPLIES.get(language, _UNKNOWN_REPLIES["english"])


def build_resolution_reply(item_id: str, language: str) -> str:
    display = get_display_name(item_id, language if language in {"tamil", "hindi", "telugu", "kannada", "english"} else "english")
    if language == "tamil":
        return f"சரி அண்ணா, '{display}'ன்னு கண்டுபிடிச்சேன். உறுதி செய்யுங்க."
    if language == "hindi":
        return f"अच्छा भाई, '{display}' पहचान लिया। पुष्टि करो।"
    if language == "telugu":
        return f"సరే అన్నా, '{display}' గుర్తించాను. నిర్ధారించండి."
    if language == "kannada":
        return f"ಸರಿ ಅಣ್ಣ, '{display}' ಗುರುತಿಸಿದೆ. ದಯವಿಟ್ಟು ದೃಢೀಕರಿಸಿ."
    return f"Okay, I identified it as '{display}'. Please confirm."


def _format_qty(qty, unit) -> str:
    if qty is None:
        return "?"
    qty_str = _format_number(qty)
    return f"{qty_str} {unit}" if unit else qty_str


def _format_number(value) -> str:
    try:
        return f"{float(value):g}"
    except (TypeError, ValueError):
        return str(value)


# Unit names in each language's own script. The extraction LLM always returns
# English units; unknown units are shown as given.
_UNIT_NAMES = {
    "kg": {"tamil": "கிலோ", "hindi": "किलो", "telugu": "కిలో", "kannada": "ಕಿಲೋ"},
    "g": {"tamil": "கிராம்", "hindi": "ग्राम", "telugu": "గ్రాము", "kannada": "ಗ್ರಾಂ"},
    "litre": {"tamil": "லிட்டர்", "hindi": "लीटर", "telugu": "లీటర్", "kannada": "ಲೀಟರ್"},
    "ml": {"tamil": "மி.லி", "hindi": "मि.ली.", "telugu": "మి.లీ", "kannada": "ಮಿ.ಲೀ"},
    "pkt": {"tamil": "பாக்கெட்", "hindi": "पैकेट", "telugu": "ప్యాకెట్", "kannada": "ಪ್ಯಾಕೆಟ್"},
    "pcs": {"tamil": "பீஸ்", "hindi": "पीस", "telugu": "పీస్", "kannada": "ಪೀಸ್"},
    "bag": {"tamil": "மூட்டை", "hindi": "बोरी", "telugu": "బస్తా", "kannada": "ಚೀಲ"},
    "box": {"tamil": "பெட்டி", "hindi": "डिब्बा", "telugu": "బాక్స్", "kannada": "ಬಾಕ್ಸ್"},
    "bottle": {"tamil": "பாட்டில்", "hindi": "बोतल", "telugu": "సీసా", "kannada": "ಬಾಟಲ್"},
    "dozen": {"tamil": "டஜன்", "hindi": "दर्जन", "telugu": "డజను", "kannada": "ಡಜನ್"},
}
_UNIT_ALIASES = {
    "kgs": "kg", "kilo": "kg", "kilos": "kg", "kilogram": "kg", "kilograms": "kg",
    "gm": "g", "gms": "g", "gram": "g", "grams": "g",
    "l": "litre", "ltr": "litre", "liter": "litre", "liters": "litre", "litres": "litre",
    "packet": "pkt", "packets": "pkt", "pack": "pkt", "pkts": "pkt",
    "pc": "pcs", "piece": "pcs", "pieces": "pcs",
    "bags": "bag", "sack": "bag", "boxes": "box", "bottles": "bottle", "dozens": "dozen",
}


def _unit_name(unit: str | None, language: str) -> str | None:
    if not unit:
        return unit
    key = unit.strip().lower()
    key = _UNIT_ALIASES.get(key, key)
    return _UNIT_NAMES.get(key, {}).get(language, unit)


def inventory_status_emoji(status: str) -> str:
    if status == "stockout":
        return "\U0001f534"
    if status == "low_stock":
        return "\U0001f7e1"
    return "\U0001f7e2"


def inventory_updated_label(last, language: str) -> str:
    if not last:
        return ""
    if hasattr(last, "astimezone"):
        last = last.astimezone(INDIA_TZ)
        timestamp = last.strftime("%d %b %I:%M %p")
    else:
        timestamp = str(last)
    labels = {
        "tamil": f"கடைசியாக புதுப்பித்தது: {timestamp}",
        "hindi": f"आखिरी अपडेट: {timestamp}",
        "telugu": f"చివరి నవీకరణ: {timestamp}",
        "kannada": f"ಕೊನೆಯ ನವೀಕರಣ: {timestamp}",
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
            "tamil": "அண்ணா, இன்னும் ஸ்டாக் பதிவு எதுவும் இல்லை. இன்று என்ன வாங்கினீங்கன்னு சொல்லுங்க, நான் பதிவு பண்ணிடுறேன்!",
            "hindi": "भाई, अभी स्टॉक में कुछ नहीं है। आज क्या लाए वो बताओ, सेव कर दूंगा!",
            "telugu": "అన్నా, ఇంకా స్టాక్ రికార్డులు లేవు. ఈ రోజు ఏమి కొన్నారో చెప్పండి, సేవ్ చేస్తాను!",
            "kannada": "ಅಣ್ಣ, ಇನ್ನೂ ಸ್ಟಾಕ್ ರೆಕಾರ್ಡ್ ಇಲ್ಲ. ಇವತ್ತು ಏನು ತಂದಿದ್ದೀರಿ ಹೇಳಿ, ನಾನು ಸೇವ್ ಮಾಡ್ತೇನೆ!",
            "english": "No stock records yet. Tell me what you bought today and I'll start tracking!",
        }
        return empty.get(language, empty["english"])

    headers = {
        "tamil": "உங்கள் சரக்கு சுருக்கம்:",
        "hindi": "भाई, तेरा इन्वेंटरी सारांश:",
        "telugu": "అన్నా, మీ ఇన్వెంటరీ సారాంశం:",
        "kannada": "ಅಣ್ಣ, ನಿಮ್ಮ ಇನ್ವೆಂಟರಿ ಸಾರಾಂಶ:",
        "english": "Inventory summary:",
    }
    section_titles = {
        "stockout": {"tamil": "ஸ்டாக் இல்லை", "hindi": "स्टॉक खत्म", "telugu": "స్టాక్ అయిపోయింది", "kannada": "ಸ್ಟಾಕ್ ಖಾಲಿಯಾಗಿದೆ", "english": "Out of stock"},
        "low_stock": {"tamil": "ஸ்டாக் குறைவு", "hindi": "कम स्टॉक", "telugu": "తక్కువ స్టాక్", "kannada": "ಕಡಿಮೆ ಸ್ಟಾಕ್", "english": "Low stock"},
        "in_stock": {"tamil": "கையிருப்பில் உள்ளது", "hindi": "स्टॉक में है", "telugu": "స్టాక్ ఉంది", "kannada": "ಸ್ಟಾಕ್ ಇದೆ", "english": "In stock"},
        "unknown": {"tamil": "அளவு தெரியாது", "hindi": "मात्रा अज्ञात", "telugu": "పరిమాణం తెలియదు", "kannada": "ಪ್ರಮಾಣ ತಿಳಿಯದು", "english": "Unclear quantity"},
    }
    total_labels = {
        "tamil": f"மொத்த பொருட்கள்: {len(items)}",
        "hindi": f"कुल आइटम: {len(items)}",
        "telugu": f"మొత్తం వస్తువులు: {len(items)}",
        "kannada": f"ಒಟ್ಟು ವಸ್ತುಗಳು: {len(items)}",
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
            "tamil": "அண்ணா, யாரிடமும் நிலுவை கடன் இல்லை. எல்லாமே கிளியர்!",
            "hindi": "भाई, किसी का भी उधार नहीं है। सब क्लियर है!",
            "telugu": "అన్నా, ఎవరికీ అప్పు లేదు. అన్నీ క్లియర్!",
            "kannada": "ಅಣ್ಣ, ಯಾರಿಗೂ ಸಾಲ ಇಲ್ಲ. ಎಲ್ಲಾ ಕ್ಲಿಯರ್!",
            "english": "No outstanding credit. All clear!",
        }
        return empty.get(language, empty["english"])

    total = sum(record.get("balance", 0) for record in records)
    header = {
        "tamil": f"மொத்த நிலுவை கடன்: Rs {total:,.0f}",
        "hindi": f"भाई, कुल उधार: Rs {total:,.0f}",
        "telugu": f"అన్నా, మొత్తం అప్పు: Rs {total:,.0f}",
        "kannada": f"ಅಣ್ಣ, ಒಟ್ಟು ಸಾಲ: Rs {total:,.0f}",
        "english": f"Total outstanding credit: Rs {total:,.0f}",
    }
    lines = [header.get(language, header["english"])]
    for record in records:
        lines.append(f"- {record.get('customer_name', '?')}: Rs {record.get('balance', 0):,.0f}")
    return "\n".join(lines)


def build_confirmation_text(*, event_type: str, extracted_data: dict, language: str, stock_levels: dict | None = None) -> str:
    """stock_levels ({item_id: {"estimated_qty", "qty_unit"}}) turns restock
    lines into the resulting total: "- Rice: 5 + 20 = 25 kg"."""
    headers = {
        "tamil": "இதை சேமிக்க முன்னாடி உறுதி செய்யுங்க:",
        "hindi": "सेव करने से पहले पुष्टि करें:",
        "telugu": "సేవ్ చేయడానికి ముందు నిర్ధారించండి:",
        "kannada": "ಸೇವ್ ಮಾಡುವ ಮುಂಚೆ ದೃಢೀಕರಿಸಿ:",
        "english": "Please confirm this entry before I save it:",
    }
    event_labels = {
        "restock": {"tamil": "புதிய சரக்கு", "hindi": "रीस्टॉक", "telugu": "రీస్టాక్", "kannada": "ರೀಸ್ಟಾಕ್", "default": "Restock"},
        "sale": {"tamil": "விற்பனை", "hindi": "बिक्री", "telugu": "అమ్మకం", "kannada": "ಮಾರಾಟ", "default": "Sale"},
        "stockout": {"tamil": "ஸ்டாக் முடிந்தது", "hindi": "स्टॉक खत्म", "telugu": "స్టాక్ అయిపోయింది", "kannada": "ಸ್ಟಾಕ್ ಖಾಲಿ", "default": "Stock out"},
        "low_stock": {"tamil": "ஸ்டாக் குறைவு", "hindi": "कम स्टॉक", "telugu": "తక్కువ స్టాక్", "kannada": "ಕಡಿಮೆ ಸ್ಟಾಕ್", "default": "Low stock"},
        "price_change": {"tamil": "விலை மாற்றம்", "hindi": "कीमत बदली", "telugu": "ధర మారింది", "kannada": "ಬೆಲೆ ಬದಲಾಯಿತು", "default": "Price change"},
        "udhaar_given": {"tamil": "கடன் கொடுத்தது", "hindi": "उधार दिया", "telugu": "అప్పు ఇచ్చారు", "kannada": "ಸಾಲ ಕೊಟ್ಟರು", "default": "Udhaar given"},
        "udhaar_collected": {"tamil": "கடன் வசூல்", "hindi": "उधार वसूल", "telugu": "అప్పు వసూలు", "kannada": "ಸಾಲ ವಸೂಲು", "default": "Udhaar collected"},
        "traffic_signal": {"tamil": "கடை குறிப்பு", "hindi": "दुकान नोट", "telugu": "షాప్ నోట్", "kannada": "ಅಂಗಡಿ ನೋಟ್", "default": "Traffic note"},
        "supplier_info": {"tamil": "சப்ளையர் தகவல்", "hindi": "सप्लायर जानकारी", "telugu": "సప్లయర్ సమాచారం", "kannada": "ಸಪ್ಲಯರ್ ಮಾಹಿತಿ", "default": "Supplier info"},
        "unknown": {"tamil": "பதிவு", "hindi": "एंट्री", "telugu": "నమోదు", "kannada": "ನಮೂದು", "default": "Entry"},
    }
    type_prefixes = {"tamil": "வகை", "hindi": "प्रकार", "telugu": "రకం", "kannada": "ವಿಧ", "english": "Type"}
    party_labels = {"tamil": "பெயர்", "hindi": "पार्टी", "telugu": "పార్టీ", "kannada": "ಹೆಸರು", "english": "Party"}
    amount_labels = {"tamil": "தொகை", "hindi": "राशि", "telugu": "మొత్తం", "kannada": "ಮೊತ್ತ", "english": "Amount"}

    label = event_labels.get(event_type, event_labels["unknown"])
    type_label = label.get(language, label["default"])
    type_prefix = type_prefixes.get(language, "Type")
    lines = [headers.get(language, headers["english"]), f"{type_prefix}: {type_label}"]

    items = extracted_data.get("items") or []
    for item in items:
        item_id = item.get("canonical_id") or item.get("item_normalised") or item.get("name") or "Item"
        name = get_display_name(item_id, language)
        quantity, unit = item.get("quantity", item.get("qty")), item.get("unit")
        line = f"- {name}: {_format_qty(quantity, _unit_name(unit, language))}"
        current = (stock_levels or {}).get(item_id) if event_type == "restock" else None
        if current and current.get("estimated_qty") is not None and quantity is not None:
            try:
                arrived = float(quantity)
            except (TypeError, ValueError):
                arrived = None
            if arrived is not None and arrived >= 0:
                previous_unit = current.get("qty_unit")
                total = restocked_qty(float(current["estimated_qty"]), previous_unit, arrived, unit)
                if total != arrived:
                    shown_unit = _unit_name(unit or previous_unit, language)
                    sum_text = f"{_format_number(current['estimated_qty'])} + {_format_number(arrived)} = {_format_number(total)}"
                    line = f"- {name}: {sum_text} {shown_unit}" if shown_unit else f"- {name}: {sum_text}"
        price = item.get("price")
        if price not in (None, ""):
            line += f" விலையில் {price}" if language == "tamil" else f" at Rs {price}"
        lines.append(line)

    party_name = extracted_data.get("party_name") or extracted_data.get("customer_name")
    if party_name:
        lines.append(f"{party_labels.get(language, 'Party')}: {party_name}")

    total_amount = extracted_data.get("total_amount")
    if total_amount not in (None, ""):
        lines.append(f"{amount_labels.get(language, 'Amount')}: Rs {total_amount}")

    return "\n".join(lines)


_RETRY_ITEM_EXAMPLE = {
    "tamil": "'ஆட்டா 10 பொதி வந்துச்சு' மாதிரி",
    "hindi": "'आटा 10 पैकेट आया' जैसे",
    "telugu": "'ఆటా 10 ప్యాకెట్లు వచ్చింది' లాగా",
    "kannada": "'ಹಿಟ್ಟು 10 ಪ್ಯಾಕೆಟ್ ಬಂತು' ಹಾಗೆ",
    "english": "'restock 10 bags atta'",
}

_RETRY_UDHAAR_EXAMPLE = {
    "tamil": "'ரவி 200 ரூபாய் கடன் வாங்கினார்' மாதிரி",
    "hindi": "'रवि ने 200 रुपये उधार लिया' जैसे",
    "telugu": "'రవి 200 రూపాయలు అప్పు తీసుకున్నాడు' లాగా",
    "kannada": "'ರವಿ 200 ರೂಪಾಯಿ ಸಾಲ ತೆಗೆದುಕೊಂಡರು' ಹಾಗೆ",
    "english": "'Ravi took 200 rupees on credit'",
}

_RETRY_MISSING_UDHAAR = {
    "tamil": "பெயரும் தொகையும்",
    "hindi": "नाम और राशि",
    "telugu": "పేరు మరియు మొత్తం",
    "kannada": "ಹೆಸರು ಮತ್ತು ಮೊತ್ತ",
    "english": "the customer name and amount",
}

_RETRY_MISSING_ITEM = {
    "tamil": "பொருளும் அளவும்",
    "hindi": "आइटम और मात्रा",
    "telugu": "వస్తువు మరియు పరిమాణం",
    "kannada": "ವಸ್ತು ಮತ್ತು ಪ್ರಮಾಣ",
    "english": "the item and quantity",
}


def build_extraction_retry_reply(event_type: str, language: str) -> str:
    """Ask the owner to resend with clearer details instead of showing a Confirm
    button built from empty extracted_data, which would silently save a no-op
    event (event row written, but no inventory/udhaar state actually changes)."""
    is_udhaar = event_type in {"udhaar_given", "udhaar_collected"}
    example_map = _RETRY_UDHAAR_EXAMPLE if is_udhaar else _RETRY_ITEM_EXAMPLE
    missing_map = _RETRY_MISSING_UDHAAR if is_udhaar else _RETRY_MISSING_ITEM
    example = example_map.get(language, example_map["english"])
    missing = missing_map.get(language, missing_map["english"])
    replies = {
        "tamil": f"அண்ணா, என்ன பதிவு பண்ணனும்னு புரிஞ்சது, ஆனா {missing} தெளிவா கிடைக்கலை. {example} தயவுசெய்து மறுபடியும் அனுப்புங்க.",
        "hindi": f"भाई, क्या दर्ज करना है ये समझ गया, पर {missing} साफ नहीं मिली। {example} दोबारा भेजो।",
        "telugu": f"అన్నా, ఏం నమోదు చేయాలో అర్థమైంది, కానీ {missing} స్పష్టంగా రాలేదు. {example} మళ్ళీ పంపండి.",
        "kannada": f"ಅಣ್ಣ, ಏನು ನಮೂದಿಸಬೇಕು ಅಂತ ಅರ್ಥ ಆಯ್ತು, ಆದರೆ {missing} ಸ್ಪಷ್ಟವಾಗಿ ಸಿಗಲಿಲ್ಲ. {example} ಮತ್ತೆ ಕಳಿಸಿ.",
        "english": f"I understood you want to log something, but couldn't catch {missing} clearly. Could you resend it like: {example}?",
    }
    return replies.get(language, replies["english"])


def build_compound_confirmation_text(*, events: list[dict], language: str, stock_levels: dict | None = None) -> str:
    headers = {
        "tamil": "இந்த பதிவுகளை சேமிக்க முன்னாடி உறுதி செய்யுங்க:",
        "hindi": "इन एंट्री को सेव करने से पहले पुष्टि करें:",
        "telugu": "ఈ నమోదులను సేవ్ చేయడానికి ముందు నిర్ధారించండి:",
        "kannada": "ಈ ನಮೂದುಗಳನ್ನು ಸೇವ್ ಮಾಡುವ ಮುಂಚೆ ದೃಢೀಕರಿಸಿ:",
        "english": "Please confirm these entries before I save them:",
    }
    lines = [headers.get(language, headers["english"])]
    for i, event in enumerate(events, 1):
        lines.append("")
        sub_text = build_confirmation_text(
            event_type=event.get("event_type", "unknown"),
            extracted_data=event.get("extracted_data", {}),
            language=language,
            stock_levels=stock_levels,
        )
        entry_label = {"tamil": "பதிவு", "hindi": "एंट्री", "telugu": "నమోదు", "kannada": "ನಮೂದು", "english": "Entry"}
        lines.append(f"{entry_label.get(language, 'Entry')} {i}:")
        lines.extend(sub_text.split("\n")[1:])
    return "\n".join(lines)


def build_confirmation_footer(language: str) -> str:
    footers = {
        "tamil": "உறுதி செய்ய அல்லது திருத்த ஒரு பொத்தானை அழுத்துங்கள்.",
        "hindi": "पुष्टि करने या बदलने के लिए बटन दबाएं।",
        "telugu": "నిర్ధారించడానికి లేదా సవరించడానికి బటన్ నొక్కండి.",
        "kannada": "ದೃಢೀಕರಿಸಲು ಅಥವಾ ತಿದ್ದಲು ಬಟನ್ ಒತ್ತಿ.",
        "english": "Tap a button to confirm or edit.",
    }
    return footers.get(language, footers["english"])


def build_confirmation_buttons(language: str) -> list[dict[str, str]]:
    labels = {
        "tamil": ("உறுதி", "திருத்து"),
        "hindi": ("पक्का", "बदलें"),
        "telugu": ("నిర్ధారించు", "సవరించు"),
        "kannada": ("ಖಚಿತ", "ತಿದ್ದು"),
        "english": ("Confirm", "Edit"),
    }
    confirm_label, edit_label = labels.get(language, labels["english"])
    return [
        {"id": "confirm_pending_event", "title": confirm_label},
        {"id": "edit_pending_event", "title": edit_label},
    ]


def build_confirmation_saved_reply(language: str) -> str:
    replies = {
        "tamil": "சரி அண்ணா, உறுதி செய்யப்பட்டு சேமிச்சுட்டேன்.",
        "hindi": "ठीक है भाई, पुष्टि हो गई। सेव कर दिया।",
        "telugu": "సరే అన్నా, నిర్ధారించబడింది. సేవ్ చేసాను.",
        "kannada": "ಸರಿ ಅಣ್ಣ, ದೃಢೀಕರಿಸಲಾಗಿದೆ. ಸೇವ್ ಮಾಡಿದ್ದೇನೆ.",
        "english": "Confirmed. I saved it.",
    }
    return replies.get(language, replies["english"])


def build_confirmation_edit_reply(language: str) -> str:
    replies = {
        "tamil": "சரி அண்ணா, சரியான பதிவை மறுபடியும் அனுப்புங்க. நான் மீண்டும் பார்க்கிறேன்.",
        "hindi": "ठीक है भाई, सही एंट्री दोबारा भेजो। मैं फिर से चेक करूंगा।",
        "telugu": "సరే అన్నా, సరైన వివరాలు మళ్ళీ పంపండి. నేను చూస్తాను.",
        "kannada": "ಸರಿ ಅಣ್ಣ, ಸರಿಯಾದ ವಿವರ ಮತ್ತೆ ಕಳಿಸಿ. ನಾನು ನೋಡ್ತೇನೆ.",
        "english": "Okay. Send the corrected entry and I will check it again.",
    }
    return replies.get(language, replies["english"])


def build_missing_confirmation_reply(language: str) -> str:
    replies = {
        "tamil": "இப்போ உறுதி செய்ய வேண்டிய பதிவு எதுவும் இல்லை.",
        "hindi": "अभी पुष्टि करने के लिए कोई पेंडिंग एंट्री नहीं है।",
        "telugu": "ఇప్పుడు నిర్ధారించడానికి పెండింగ్ నమోదు ఏమీ లేదు.",
        "kannada": "ಈಗ ದೃಢೀಕರಿಸಲು ಯಾವ ನಮೂದೂ ಇಲ್ಲ.",
        "english": "There is no pending entry to confirm right now.",
    }
    return replies.get(language, replies["english"])


def build_low_stock_alert_text(*, item_name: str, qty, unit: str | None, language: str, estimated_days_remaining: int | None = None, with_loan_offer: bool = False) -> str:
    qty_text = _format_qty(qty, unit)
    _days_hints = {
        "tamil": f" இன்னும் சுமார் {estimated_days_remaining} நாளுக்கு போதும்." if estimated_days_remaining is not None else "",
        "hindi": f" लगभग {estimated_days_remaining} दिन का स्टॉक बचा है।" if estimated_days_remaining is not None else "",
        "telugu": f" సుమారు {estimated_days_remaining} రోజుల స్టాక్ మిగిలింది." if estimated_days_remaining is not None else "",
        "kannada": f" ಸುಮಾರು {estimated_days_remaining} ದಿನದ ಸ್ಟಾಕ್ ಉಳಿದಿದೆ." if estimated_days_remaining is not None else "",
        "english": f" Approx {estimated_days_remaining} day(s) left." if estimated_days_remaining is not None else "",
    }
    days_hint = _days_hints.get(language, _days_hints["english"])
    replies = {
        "tamil": f"அண்ணா, {item_name} ஸ்டாக் குறைவாக இருக்கு. மீதமுள்ள அளவு: {qty_text}.{days_hint}",
        "hindi": f"भाई, {item_name} का स्टॉक कम है। बचा हुआ स्टॉक: {qty_text}।{days_hint}",
        "telugu": f"అన్నా, {item_name} స్టాక్ తక్కువగా ఉంది. మిగిలిన స్టాక్: {qty_text}.{days_hint}",
        "kannada": f"ಅಣ್ಣ, {item_name} ಕಡಿಮೆ ಸ್ಟಾಕ್ ಇದೆ. ಉಳಿದ ಸ್ಟಾಕ್: {qty_text}.{days_hint}",
        "english": f"You are running low on {item_name}. Remaining stock: {qty_text}.{days_hint}",
    }
    text = replies.get(language, replies["english"])
    if not with_loan_offer:
        return text
    loan_offers = {
        "tamil": f" கீழே அழுத்தி ரீஸ்டாக்குக்கு Rs {RESTOCK_LOAN_AMOUNT:,} கடன் விவரம் பார்க்கலாம்.",
        "hindi": f" नीचे दबाकर रीस्टॉक के लिए Rs {RESTOCK_LOAN_AMOUNT:,} लोन की जानकारी देखें।",
        "telugu": f" కింద నొక్కి రీస్టాక్ కోసం Rs {RESTOCK_LOAN_AMOUNT:,} లోన్ వివరాలు చూడండి.",
        "kannada": f" ರೀಸ್ಟಾಕ್‌ಗಾಗಿ Rs {RESTOCK_LOAN_AMOUNT:,} ಸಾಲದ ವಿವರ ನೋಡಿ.",
        "english": f" Tap below to see a Rs {RESTOCK_LOAN_AMOUNT:,} restock loan option.",
    }
    return text + loan_offers.get(language, loan_offers["english"])


def build_low_stock_alert_footer(language: str) -> str:
    footers = {
        "tamil": "கீழே உள்ள ஒரு தேர்வை அழுத்துங்கள்.",
        "hindi": "रीस्टॉक के लिए मदद चाहिए? नीचे चुनें।",
        "telugu": "రీస్టాక్ సహాయం కావాలా? కింద ఎంచుకోండి.",
        "kannada": "ರೀಸ್ಟಾಕ್ ಸಹಾಯ ಬೇಕಾ? ಕೆಳಗೆ ಆಯ್ಕೆ ಮಾಡಿ.",
        "english": "Choose an option below.",
    }
    return footers.get(language, footers["english"])


def build_low_stock_alert_buttons(language: str, item_id: str) -> list[dict[str, str]]:
    labels = {
        "tamil": ("கடன் பார்க்க", "பிறகு"),
        "hindi": ("Get loan", "Later"),
        "telugu": ("Get loan", "Later"),
        "kannada": ("ಸಾಲ ನೋಡಿ", "ನಂತರ"),
        "english": ("Get loan", "Later"),
    }
    loan_label, later_label = labels.get(language, labels["english"])
    return [
        {"id": f"loan_offer:get:{item_id}", "title": loan_label},
        {"id": f"loan_offer:later:{item_id}", "title": later_label},
    ]


def build_loan_offer_button_reply(*, action: str, item_name: str, language: str) -> str:
    if action == "get":
        replies = {
            "tamil": f"சரி அண்ணா. {item_name} ரீஸ்டாக்குக்கான கடன் விருப்பத்தை பதிவு பண்ணிட்டேன். எங்கள் குழு விரைவில் தொடர்பு கொள்கும்.",
            "hindi": f"ठीक है भाई. {item_name} रीस्टॉक के लिए लोन इंटरेस्ट नोट कर लिया। टीम जल्दी संपर्क करेगी।",
            "telugu": f"సరే అన్నా. {item_name} రీస్టాక్ లోన్ ఆసక్తి నోట్ చేసాను. టీమ్ త్వరలో కాంటాక్ట్ చేస్తుంది.",
            "kannada": f"ಸರಿ ಅಣ್ಣ. {item_name} ರೀಸ್ಟಾಕ್ ಸಾಲ ಆಸಕ್ತಿ ನೋಂದಾಯಿಸಿದ್ದೇನೆ. ತಂಡ ಶೀಘ್ರದಲ್ಲೇ ಸಂಪರ್ಕಿಸುತ್ತದೆ.",
            "english": f"Got it. I noted your interest in a restock loan for {item_name}. Our team will reach out soon.",
        }
    else:
        replies = {
            "tamil": f"சரி அண்ணா. {item_name} கடன் அறிவிப்பை இப்போதைக்கு நிறுத்திட்டேன். தேவைப்பட்டால் மீண்டும் சொல்லுங்க.",
            "hindi": f"ठीक है भाई. {item_name} अलर्ट को अभी स्किप कर दिया। जरूरत हो तो बताना।",
            "telugu": f"సరే అన్నా. {item_name} అలర్ట్‌ని ఇప్పటికి స్కిప్ చేసాను. అవసరమైతే చెప్పండి.",
            "kannada": f"ಸರಿ ಅಣ್ಣ. {item_name} ಅಲರ್ಟ್ ಅನ್ನು ಈಗ ಸ್ಕಿಪ್ ಮಾಡಿದ್ದೇನೆ. ಬೇಕಾದರೆ ಹೇಳಿ.",
            "english": f"Okay. I dismissed the {item_name} loan prompt for now. Ask anytime if you want it again.",
        }
    return replies.get(language, replies["english"])


def build_working_capital_offer_text(language: str) -> str:
    replies = {
        "tamil": f"உங்கள் ஸ்டாக் நல்லா இருக்கு. வரவிருக்கும் பண்டிகை சீசனுக்கு கூடுதல் பணம் வேணுமா? உடனடி Rs {WORKING_CAPITAL_LOAN_AMOUNT:,} வேலை மூலதன கடன் கிடைக்கும்.",
        "hindi": f"आपका स्टॉक अच्छा दिख रहा है। त्योहारी सीज़न के लिए अतिरिक्त पैसे चाहिए? तुरंत Rs {WORKING_CAPITAL_LOAN_AMOUNT:,} का वर्किंग कैपिटल लोन मिल सकता है।",
        "telugu": f"మీ స్టాక్ బాగుంది. పండుగ సీజన్ కోసం అదనపు డబ్బు కావాలా? వెంటనే Rs {WORKING_CAPITAL_LOAN_AMOUNT:,} వర్కింగ్ క్యాపిటల్ లోన్ పొందవచ్చు.",
        "kannada": f"ನಿಮ್ಮ ಸ್ಟಾಕ್ ಚೆನ್ನಾಗಿದೆ. ಹಬ್ಬದ ಸೀಸನ್‌ಗಾಗಿ ಹೆಚ್ಚಿನ ಹಣ ಬೇಕಾ? ತಕ್ಷಣ Rs {WORKING_CAPITAL_LOAN_AMOUNT:,} ವರ್ಕಿಂಗ್ ಕ್ಯಾಪಿಟಲ್ ಸಾಲ ಪಡೆಯಬಹುದು.",
        "english": f"Your stock is looking good. Need extra cash for the upcoming festival season? Get an instant Rs {WORKING_CAPITAL_LOAN_AMOUNT:,} working capital loan.",
    }
    return replies.get(language, replies["english"])


def build_working_capital_offer_footer(language: str) -> str:
    footers = {
        "tamil": "கீழே உள்ள ஒரு தேர்வை அழுத்துங்கள்.",
        "hindi": "नीचे एक विकल्प चुनें।",
        "telugu": "కింద ఒక ఆప్షన్ ఎంచుకోండి.",
        "kannada": "ಕೆಳಗೆ ಒಂದು ಆಯ್ಕೆ ಮಾಡಿ.",
        "english": "Choose an option below.",
    }
    return footers.get(language, footers["english"])


def build_working_capital_offer_buttons(language: str) -> list[dict[str, str]]:
    labels = {
        "tamil": ("தகுதி பார்க்க", "இப்போது வேண்டாம்"),
        "hindi": ("Check eligibility", "Not now"),
        "telugu": ("Check eligibility", "Not now"),
        "kannada": ("ಅರ್ಹತೆ ಪರೀಕ್ಷಿಸಿ", "ಈಗ ಬೇಡ"),
        "english": ("Check eligibility", "Not now"),
    }
    eligibility_label, not_now_label = labels.get(language, labels["english"])
    return [
        {"id": "working_capital:check_eligibility", "title": eligibility_label},
        {"id": "working_capital:not_now", "title": not_now_label},
    ]


def build_working_capital_waitlist_reply(language: str) -> str:
    replies = {
        "tamil": f"சூப்பர். கடனை உடனே அங்கீகரிக்க எங்கள் lending partner உங்க சமீபத்திய bank statement-களை சரிபார்க்க secure digital consent வேணும். இந்த பாதுகாப்பான link-ஐ திறக்கவும்: {LOAN_WAITLIST_URL}\n\nஇது ஒரு டம்மி flow. நீங்க தற்போது waitlist-ல இருக்கிறீங்க; உண்மையான consent இப்போ சேகரிக்கப்படாது.",
        "hindi": f"Great! Instant approval ke liye hamare lending partner ko aapke recent bank statements verify karne ke liye secure digital consent chahiye. Secure link: {LOAN_WAITLIST_URL}\n\nDemo note: aap abhi waitlist par ho, isliye real consent abhi collect nahi ho raha.",
        "telugu": f"Great! Instant approval kosam maa lending partner mee recent bank statements verify cheyyadaniki secure digital consent kavali. Secure link: {LOAN_WAITLIST_URL}\n\nDemo note: meeru ippudu waitlist lo unnaru, kabatti real consent ippudu collect cheyyadam ledu.",
        "kannada": f"ಅದ್ಭುತ! ತಕ್ಷಣ ಅನುಮೋದನೆಗಾಗಿ ನಮ್ಮ lending partner ನಿಮ್ಮ ಇತ್ತೀಚಿನ bank statements ಪರಿಶೀಲಿಸಲು secure digital consent ಬೇಕು. Secure link: {LOAN_WAITLIST_URL}\n\nDemo note: ನೀವು ಈಗ waitlist ಲ್ಲಿ ಇದ್ದೀರಿ, ಹಾಗಾಗಿ real consent ಈಗ ಸಂಗ್ರಹಿಸಲಾಗುತ್ತಿಲ್ಲ.",
        "english": f"Great! To approve your loan instantly, our lending partner needs to verify your recent bank statements. Please use the secure link below to give your digital consent: {LOAN_WAITLIST_URL}\n\nDemo note: you are currently on the waitlist, so no real consent is being collected yet.",
    }
    return replies.get(language, replies["english"])


def build_working_capital_not_now_reply(language: str) -> str:
    replies = {
        "tamil": "சரி அண்ணா, இப்போதைக்கு இதை நிறுத்திட்டேன். பிறகு தேவையானால் சொல்லுங்க.",
        "hindi": "ठीक है भाई, अभी स्किप कर दिया। लोन चाहिए हो तो कभी भी बताना।",
        "telugu": "సరే అన్నా, ఇప్పటికి స్కిప్ చేసాను. లోన్ కావాలంటే ఎప్పుడైనా చెప్పండి.",
        "kannada": "ಸರಿ ಅಣ್ಣ, ಈಗ ಸ್ಕಿಪ್ ಮಾಡಿದ್ದೇನೆ. ಸಾಲ ಬೇಕಾದರೆ ಯಾವಾಗ ಬೇಕಾದರೂ ಹೇಳಿ.",
        "english": "Okay, I skipped it for now. Ask anytime if you want to check loan eligibility later.",
    }
    return replies.get(language, replies["english"])


def format_reorder_suggestions(suggestions: list[dict], language: str) -> str:
    if not suggestions:
        empty = {
            "tamil": "அண்ணா, இப்போ எல்லா சரக்கும் போதுமான அளவு இருக்கு. ஆர்டர் ஏதும் வேண்டாம்!",
            "hindi": "भाई, अभी सब स्टॉक ठीक है। कुछ ऑर्डर करने की जरूरत नहीं!",
            "telugu": "అన్నా, ఇప్పుడు అన్ని స్టాక్ బాగా ఉంది. ఆర్డర్ అవసరం లేదు!",
            "kannada": "ಅಣ್ಣ, ಈಗ ಎಲ್ಲಾ ಸ್ಟಾಕ್ ಸರಿಯಾಗಿದೆ. ಆರ್ಡರ್ ಅಗತ್ಯವಿಲ್ಲ!",
            "english": "All stock levels are fine. Nothing needs to be ordered right now!",
        }
        return empty.get(language, empty["english"])

    headers = {
        "tamil": "இந்த வாரம் ஆர்டர் பண்ணுங்க:",
        "hindi": "इस हफ्ते यह ऑर्डर करें:",
        "telugu": "ఈ వారం ఆర్డర్ చేయండి:",
        "kannada": "ಈ ವಾರ ಆರ್ಡರ್ ಮಾಡಿ:",
        "english": "Order these this week:",
    }

    unit_labels = {
        "tamil": "தேவை",
        "hindi": "चाहिए",
        "telugu": "కావాలి",
        "kannada": "ಬೇಕು",
        "english": "needed",
    }
    lines = [headers.get(language, headers["english"])]
    for s in suggestions:
        name = resolve_inventory_display_name(s["item_id"], language)
        qty_str = _format_qty(s["reorder_qty"], s.get("qty_unit"))
        unit_label = unit_labels.get(language, unit_labels["english"])
        lines.append(f"- {name}: {qty_str} {unit_label}")

    footer = {
        "tamil": f"மொத்தம் {len(suggestions)} பொருட்கள்",
        "hindi": f"कुल {len(suggestions)} आइटम",
        "telugu": f"మొత్తం {len(suggestions)} వస్తువులు",
        "kannada": f"ಒಟ್ಟು {len(suggestions)} ವಸ್ತುಗಳು",
        "english": f"Total {len(suggestions)} items",
    }
    lines.append("")
    lines.append(footer.get(language, footer["english"]))
    return "\n".join(lines)
