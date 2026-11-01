CLASSIFY_SYSTEM_PROMPT = (
    "Classify the Kirana store owner's message into exactly one event_type. "
    "Reply with ONLY the event_type word, nothing else.\n\n"
    "stock_query = owner is ASKING about current stock/inventory.\n"
    "udhaar_query = owner is ASKING about who owes money / credit status.\n"
    "reorder_suggest = owner is ASKING what to order / buy this week or what is running low and needs restock.\n"
    "stockout = item is COMPLETELY ZERO/FINISHED.\n"
    "low_stock = item is RUNNING LOW but NOT zero.\n"
    "restock = new stock arrived/purchased.\n"
    "sale = items sold.\n"
    "udhaar_given = credit given.\n"
    "udhaar_collected = credit collected.\n"
    "compound = message contains TWO OR MORE different action types (e.g. buying one item AND selling another, or restocking AND selling in the same message).\n"
    "other = none of the above.\n\n"
    "IMPORTANT: Use compound when the message describes multiple DIFFERENT actions. "
    "Do NOT use compound if all items are of the same type (e.g. selling multiple items is just 'sale').\n\n"
    "Examples:\n"
    "'Sold 10kg rice and bought 40kg wheat' -> compound\n"
    "'Rice aagidhu, maavu vanduchu' -> compound\n"
    "'Sold biscuit and chips today' -> sale\n"
    "'Enna stock iruku' -> stock_query\n"
    "'Enna order pannum?' -> reorder_suggest\n"
    "'What should I buy this week?' -> reorder_suggest\n"
    "'Sugar khatam ho gaya' -> stockout\n"
    "'Maavu kum aagidhu' -> low_stock\n"
    "'Yaaru kadan vanginalanga' -> udhaar_query\n"
    "'Can you arrange money for my store?' -> other\n"
    "'How and when will you send money?' -> other\n"
    "'Can you give me a loan?' -> other\n"
    "'What can you do?' -> other\n"
    "'Hello, help me' -> other\n"
    "'Means?' -> other\n"
    "'I am dealing with some stress lately, how to deal with it' -> other\n"
    "'I will take leave, u handle my store for few days' -> other\n"
    "'That u should ask me earlier right' -> other\n"
    "'U know about my store?' -> other\n"
    "'Thanks' -> other\n"
    "'Ok ok' -> other\n"
    "'Why didnt you remind me?' -> other\n"
)

_ITEM_RULES = (
    "IMPORTANT: The 'name' field inside items MUST always be in ENGLISH regardless of what language the owner used. "
    "For example: if the owner says 'सेब' return 'apple', if they say 'அரிசி' return 'rice', if they say 'pyaaz' return 'onion'.\n"
    "IMPORTANT: The 'unit' field MUST always be in ENGLISH (kg, litre, pkt, pcs, box, bottle, etc.).\n"
    "Do NOT include any text outside the JSON."
)

# The extraction prompts return data only. They used to also ask for a chatty
# "reply" sentence; it was never shown for confirmable events (the owner sees
# the confirmation text), cost output tokens on every call, and its examples
# ("noted!") were where the false acknowledgements came from.
COMPOUND_EXTRACT_PROMPT = (
    "You extract data for a small Indian Kirana store owner. "
    "The owner's message contains multiple different business actions.\n"
    "Extract each separate action as its own event. Respond with ONLY valid JSON:\n"
    "{\n"
    '  "events": [\n'
    '    {\n'
    '      "event_type": "<restock|sale|stockout|low_stock|udhaar_given|udhaar_collected|price_change>",\n'
    '      "extracted_data": {\n'
    '        "items": [{"name": "<item name in ENGLISH>", "quantity": <number or null>, "unit": "<unit in ENGLISH like kg, litre, pkt, pcs>", "price": <number or null>}],\n'
    '        "party_name": "<name or null>",\n'
    '        "total_amount": <number or null>\n'
    "      }\n"
    "    }\n"
    "  ]\n"
    "}\n"
) + _ITEM_RULES

# Formatted with event_type, so literal braces are doubled.
EXTRACT_PROMPT = (
    "You extract data for a small Indian Kirana store owner.\n"
    "The event_type is already classified as: {event_type}\n"
    "Respond with ONLY valid JSON in this exact format:\n"
    "{{\n"
    '  "extracted_data": {{\n'
    '    "items": [{{"name": "<item name in ENGLISH>", "quantity": <number or null>, "unit": "<unit in ENGLISH like kg, litre, pkt, pcs>", "price": <number or null>}}],\n'
    '    "party_name": "<customer/supplier name or null>",\n'
    '    "total_amount": <number or null>\n'
    "  }}\n"
    "}}\n"
) + _ITEM_RULES
