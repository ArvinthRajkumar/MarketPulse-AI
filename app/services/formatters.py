from __future__ import annotations

from app.core.config import INDIA_TZ, LOAN_WAITLIST_URL, RESTOCK_LOAN_AMOUNT, WORKING_CAPITAL_LOAN_AMOUNT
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
        return f"சரி அண்ணா, '{display}'ன்னு கண்டுபிடிச்சேன். உறுதி செய்யுங்க."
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
        "tamil": f"கடைசியாக புதுப்பித்தது: {timestamp}",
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
            "tamil": "அண்ணா, இன்னும் ஸ்டாக் பதிவு எதுவும் இல்லை. இன்று என்ன வாங்கினீங்கன்னு சொல்லுங்க, நான் பதிவு பண்ணிடுறேன்!",
            "hindi": "Bhai, abhi stock mein kuch nahi hai. Aaj kya laye wo batao, save kar dunga!",
            "telugu": "Anna, stock records emi levu. Ee roju emi konnaro cheppandi, save chestanu!",
            "english": "No stock records yet. Tell me what you bought today and I'll start tracking!",
        }
        return empty.get(language, empty["english"])

    headers = {
        "tamil": "உங்கள் சரக்கு சுருக்கம்:",
        "hindi": "Bhai, tera inventory summary:",
        "telugu": "Anna, mee inventory summary:",
        "english": "Inventory summary:",
    }
    section_titles = {
        "stockout": {"tamil": "ஸ்டாக் இல்லை", "hindi": "Out of stock", "telugu": "Out of stock", "english": "Out of stock"},
        "low_stock": {"tamil": "ஸ்டாக் குறைவு", "hindi": "Low stock", "telugu": "Low stock", "english": "Low stock"},
        "in_stock": {"tamil": "கையிருப்பில் உள்ளது", "hindi": "In stock", "telugu": "In stock", "english": "In stock"},
        "unknown": {"tamil": "அளவு தெளிவில்லை", "hindi": "Unclear quantity", "telugu": "Unclear quantity", "english": "Unclear quantity"},
    }
    total_labels = {
        "tamil": f"மொத்த பொருட்கள்: {len(items)}",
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
            "tamil": "அண்ணா, யாரிடமும் நிலுவை கடன் இல்லை. எல்லாமே கிளியர்!",
            "hindi": "Bhai, kisi ka bhi udhaar nahi hai. Sab clear hai!",
            "telugu": "Anna, evariki appu ledu. Clean ga undi!",
            "english": "No outstanding credit. All clear!",
        }
        return empty.get(language, empty["english"])

    total = sum(record.get("balance", 0) for record in records)
    header = {
        "tamil": f"மொத்த நிலுவை கடன்: Rs {total:,.0f}",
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
        "tamil": "இதை சேமிக்க முன்னாடி உறுதி செய்யுங்க:",
        "hindi": "Save karne se pehle confirm karo:",
        "telugu": "Save cheyyadaniki mundu confirm cheyandi:",
        "english": "Please confirm this entry before I save it:",
    }
    event_labels = {
        "restock": {"tamil": "புதிய சரக்கு", "default": "Restock"},
        "sale": {"tamil": "விற்பனை", "default": "Sale"},
        "stockout": {"tamil": "ஸ்டாக் முடிந்தது", "default": "Stock out"},
        "low_stock": {"tamil": "ஸ்டாக் குறைவு", "default": "Low stock"},
        "price_change": {"tamil": "விலை மாற்றம்", "default": "Price change"},
        "udhaar_given": {"tamil": "கடன் கொடுத்தது", "default": "Udhaar given"},
        "udhaar_collected": {"tamil": "கடன் வசூல்", "default": "Udhaar collected"},
        "traffic_signal": {"tamil": "கடை குறிப்பு", "default": "Traffic note"},
        "supplier_info": {"tamil": "சப்ளையர் தகவல்", "default": "Supplier info"},
        "unknown": {"tamil": "பதிவு", "default": "Entry"},
    }

    label = event_labels.get(event_type, event_labels["unknown"])
    type_label = label["tamil"] if language == "tamil" else label["default"]
    type_prefix = "வகை" if language == "tamil" else "Type"
    lines = [headers.get(language, headers["english"]), f"{type_prefix}: {type_label}"]

    items = extracted_data.get("items") or []
    for item in items:
        item_id = item.get("canonical_id") or item.get("item_normalised") or item.get("name") or "Item"
        name = get_display_name(item_id, language)
        qty = _format_qty(item.get("quantity", item.get("qty")), item.get("unit"))
        price = item.get("price")
        line = f"- {name}: {qty}"
        if price not in (None, ""):
            line += f" {'விலையில்' if language == 'tamil' else 'at Rs'} {price}" if language == "tamil" else f" at Rs {price}"
        lines.append(line)

    party_name = extracted_data.get("party_name") or extracted_data.get("customer_name")
    if party_name:
        lines.append(f"{'பெயர்' if language == 'tamil' else 'Party'}: {party_name}")

    total_amount = extracted_data.get("total_amount")
    if total_amount not in (None, ""):
        lines.append(f"{'தொகை' if language == 'tamil' else 'Amount'}: Rs {total_amount}")

    if event_type == "price_change" and items:
        item = items[0]
        if item.get("price") not in (None, ""):
            lines.append(f"{'புதிய விலை' if language == 'tamil' else 'New price'}: Rs {item.get('price')}")

    return "\n".join(lines)


def build_confirmation_footer(language: str) -> str:
    footers = {
        "tamil": "உறுதி செய்ய அல்லது திருத்த ஒரு பொத்தானை அழுத்துங்கள்.",
        "hindi": "Confirm ya edit ke liye button dabao.",
        "telugu": "Confirm leka edit kosam button tap cheyandi.",
        "english": "Tap a button to confirm or edit.",
    }
    return footers.get(language, footers["english"])


def build_confirmation_buttons(language: str) -> list[dict[str, str]]:
    labels = {
        "tamil": ("உறுதி", "திருத்து"),
        "hindi": ("Pakka", "Badlein"),
        "telugu": ("Nirdharinchu", "Savarinchu"),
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
        "hindi": "Theek hai bhai, confirm ho gaya. Save kar diya.",
        "telugu": "Sare anna, confirm ayyindi. Save chesanu.",
        "english": "Confirmed. I saved it.",
    }
    return replies.get(language, replies["english"])


def build_confirmation_edit_reply(language: str) -> str:
    replies = {
        "tamil": "சரி அண்ணா, சரியான பதிவை மறுபடியும் அனுப்புங்க. நான் மீண்டும் பார்க்கிறேன்.",
        "hindi": "Theek hai bhai, sahi entry dobara bhejo. Main phir check karunga.",
        "telugu": "Sare anna, correct update malli pampandi. Nenu malli check chestanu.",
        "english": "Okay. Send the corrected entry and I will check it again.",
    }
    return replies.get(language, replies["english"])


def build_missing_confirmation_reply(language: str) -> str:
    replies = {
        "tamil": "இப்போ உறுதி செய்ய வேண்டிய பதிவு எதுவும் இல்லை.",
        "hindi": "Confirm karne ke liye koi pending entry nahi hai.",
        "telugu": "Confirm cheyyadaniki pending entry emi ledu.",
        "english": "There is no pending entry to confirm right now.",
    }
    return replies.get(language, replies["english"])


def build_low_stock_alert_text(*, item_name: str, qty, unit: str | None, language: str, estimated_days_remaining: int | None = None) -> str:
    qty_text = _format_qty(qty, unit)
    days_hint = f" இன்னும் சுமார் {estimated_days_remaining} நாளுக்கு போதும்." if language == "tamil" and estimated_days_remaining is not None else (f" Approx {estimated_days_remaining} day(s) left." if estimated_days_remaining is not None else "")
    replies = {
        "tamil": f"அண்ணா, {item_name} ஸ்டாக் குறைவாக இருக்கு. மீதமுள்ள அளவு: {qty_text}.{days_hint} கீழே அழுத்தி ரீஸ்டாக்குக்கு Rs {RESTOCK_LOAN_AMOUNT:,} உடனடி கடன் பார்க்கலாம்.",
        "hindi": f"Bhai, {item_name} low stock mein hai. Bacha hua stock {qty_text}.{days_hint} Tap karke restock ke liye Rs {RESTOCK_LOAN_AMOUNT:,} instant loan dekh lo.",
        "telugu": f"Anna, {item_name} low stock lo undi. Migilina stock {qty_text}.{days_hint} Tap chesi restock kosam Rs {RESTOCK_LOAN_AMOUNT:,} instant loan chudandi.",
        "english": f"You are running low on {item_name}. Remaining stock: {qty_text}.{days_hint} Tap below to get a Rs {RESTOCK_LOAN_AMOUNT:,} instant loan to restock.",
    }
    return replies.get(language, replies["english"])


def build_low_stock_alert_footer(language: str) -> str:
    footers = {
        "tamil": "கீழே உள்ள ஒரு தேர்வை அழுத்துங்கள்.",
        "hindi": "Restock ke liye madad chahiye? Neeche choose karo.",
        "telugu": "Restock help kavala? Kinda option choose cheyandi.",
        "english": "Choose an option below.",
    }
    return footers.get(language, footers["english"])


def build_low_stock_alert_buttons(language: str, item_id: str) -> list[dict[str, str]]:
    labels = {
        "tamil": ("கடன் பார்க்க", "பிறகு"),
        "hindi": ("Get loan", "Later"),
        "telugu": ("Get loan", "Later"),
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
            "hindi": f"Theek hai bhai. {item_name} restock ke loan interest ko note kar liya. Team jaldi touch karegi.",
            "telugu": f"Sare anna. {item_name} restock loan interest note chesanu. Team tondaralo mimmalni contact chestundi.",
            "english": f"Got it. I noted your interest in a restock loan for {item_name}. Our team will reach out soon.",
        }
    else:
        replies = {
            "tamil": f"சரி அண்ணா. {item_name} கடன் அறிவிப்பை இப்போதைக்கு நிறுத்திட்டேன். தேவைப்பட்டால் மீண்டும் சொல்லுங்க.",
            "hindi": f"Theek hai bhai. {item_name} alert ko abhi skip kar diya. Zarurat ho to bata dena.",
            "telugu": f"Sare anna. {item_name} alert ni ippatiki skip chesanu. Avsaram unte cheppandi.",
            "english": f"Okay. I dismissed the {item_name} loan prompt for now. Ask anytime if you want it again.",
        }
    return replies.get(language, replies["english"])


def build_working_capital_offer_text(language: str) -> str:
    replies = {
        "tamil": f"50 கிலோ அரிசி சேர்க்கப்பட்டது. உங்கள் ஸ்டாக் நல்லா இருக்கு. வரவிருக்கும் பண்டிகை சீசனுக்கு கூடுதல் பணம் வேணுமா? உடனடி Rs {WORKING_CAPITAL_LOAN_AMOUNT:,} வேலை மூலதன கடன் கிடைக்கும்.",
        "hindi": f"50 kilo rice add ho gaya. Aapka stock accha lag raha hai. Festival season ke liye extra cash chahiye? Instant Rs {WORKING_CAPITAL_LOAN_AMOUNT:,} working capital loan mil sakta hai.",
        "telugu": f"50 kilo rice add ayyindi. Mee stock bagundi. Festival season kosam extra cash kavala? Instant Rs {WORKING_CAPITAL_LOAN_AMOUNT:,} working capital loan pondavachu.",
        "english": f"50 kilo rice added. Your stock is looking good. Need extra cash for the upcoming festival season? Get an instant Rs {WORKING_CAPITAL_LOAN_AMOUNT:,} working capital loan.",
    }
    return replies.get(language, replies["english"])


def build_working_capital_offer_footer(language: str) -> str:
    footers = {
        "tamil": "கீழே உள்ள ஒரு தேர்வை அழுத்துங்கள்.",
        "hindi": "Neeche ek option choose karo.",
        "telugu": "Kinda option choose cheyandi.",
        "english": "Choose an option below.",
    }
    return footers.get(language, footers["english"])


def build_working_capital_offer_buttons(language: str) -> list[dict[str, str]]:
    labels = {
        "tamil": ("தகுதி பார்க்க", "இப்போது வேண்டாம்"),
        "hindi": ("Check eligibility", "Not now"),
        "telugu": ("Check eligibility", "Not now"),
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
        "english": f"Great! To approve your loan instantly, our lending partner needs to verify your recent bank statements. Please use the secure link below to give your digital consent: {LOAN_WAITLIST_URL}\n\nDemo note: you are currently on the waitlist, so no real consent is being collected yet.",
    }
    return replies.get(language, replies["english"])


def build_working_capital_not_now_reply(language: str) -> str:
    replies = {
        "tamil": "சரி அண்ணா, இப்போதைக்கு இதை நிறுத்திட்டேன். பிறகு தேவையானால் சொல்லுங்க.",
        "hindi": "Theek hai bhai, abhi skip kar diya. Loan chahiye ho to kabhi bhi bata dena.",
        "telugu": "Sare anna, ippatiki skip chesanu. Loan kavali ante eppudaina cheppandi.",
        "english": "Okay, I skipped it for now. Ask anytime if you want to check loan eligibility later.",
    }
    return replies.get(language, replies["english"])
