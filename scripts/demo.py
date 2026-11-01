import os

import httpx
from dotenv import load_dotenv

load_dotenv()

BASE_URL = os.getenv("DEMO_BASE_URL", "http://localhost:8000")
PHONE = "919999999999"
# /test rejects every request without this header.
HEADERS = {"X-API-Key": os.getenv("TEST_API_KEY", "")}


def format_box(lines: list[str]) -> str:
    width = max(len(line) for line in lines) + 2
    top = f"  ┌{'─' * width}┐"
    bot = f"  └{'─' * width}┘"
    rows = [f"  │ {line.ljust(width - 2)} │" for line in lines]
    return "\n".join([top, *rows, bot])


def send_message(text: str) -> dict:
    resp = httpx.post(
        f"{BASE_URL}/test",
        json={"message": text, "from_number": PHONE},
        headers=HEADERS,
        timeout=30,
    )
    resp.raise_for_status()
    return resp.json()


def send_audio(audio_url: str) -> dict:
    resp = httpx.post(
        f"{BASE_URL}/test",
        json={"audio_url": audio_url, "from_number": PHONE},
        headers=HEADERS,
        timeout=60,
    )
    resp.raise_for_status()
    return resp.json()


def display_result(data: dict):
    lines = []

    # Show transcript for voice notes
    if data.get("transcript"):
        lines.append(f"VOICE:    {data['transcript']}")
    lines.append(f"MESSAGE:  {data.get('message', '')}")

    if data.get("clarification_resolved"):
        lines.append(f"RESOLVED: {data['resolved_item']}  ({data['display_name']})")
        lines.append(f"CATEGORY: {data.get('category', '')}")
        lines.append(f"BRAND:    {data.get('brand_owner') or '-'}")
        lines.append(f"LANG:     {data.get('language', '-')}")
        lines.append(f"REPLY:    {data.get('ai_reply', '')}")
        print(format_box(lines))
        return

    if data.get("input_type") == "voice":
        lines.append(f"INPUT:    voice note")
    lines.append(f"EVENT:    {data.get('event_type', '')}")
    lines.append(f"LANG:     {data.get('language', '-')}")

    items = data.get("extracted_data", {}).get("items", [])
    for i, item in enumerate(items):
        tag = "ITEM:" if i == 0 else "     "
        name = item.get("name", "?")
        cid = item.get("canonical_id") or "?"
        qty = item.get("quantity") or "-"
        unit = item.get("unit") or ""
        brand = item.get("brand_owner") or ""
        cat = item.get("category") or ""

        if item.get("needs_clarification"):
            lines.append(f"{tag}     {name}  →  ??? (needs clarification)")
        else:
            detail = f"{name}  →  {cid}"
            if cat:
                detail += f"  [{cat}]"
            if brand:
                detail += f"  ({brand})"
            lines.append(f"{tag}     {detail}")
            lines.append(f"         QTY: {qty} {unit}".rstrip())

    party = data.get("extracted_data", {}).get("party_name")
    if party:
        lines.append(f"PARTY:    {party}")

    total = data.get("extracted_data", {}).get("total_amount")
    if total:
        lines.append(f"TOTAL:    ₹{total}")

    reply = data.get("ai_reply", "")
    if len(reply) > 70:
        words = reply.split()
        chunk = ""
        first = True
        for w in words:
            if len(chunk) + len(w) + 1 > 68:
                tag = "REPLY:" if first else "      "
                lines.append(f"{tag}    {chunk}")
                chunk = w
                first = False
            else:
                chunk = f"{chunk} {w}".strip()
        if chunk:
            tag = "REPLY:" if first else "      "
            lines.append(f"{tag}    {chunk}")
    else:
        lines.append(f"REPLY:    {reply}")

    print(format_box(lines))

    if data.get("needs_clarification"):
        print()
        print(f"  ❓ {data['clarification_question']}")
        print(f"     Options: {data['clarification_options']}")
        print()
        print("  Reply with a number (1/2/3) or 'seri'/'haan' to confirm first option.")


def main():
    print()
    print("  ╔══════════════════════════════════════╗")
    print("  ║     MarketPulse AI - Demo Terminal   ║")
    print("  ║  Type messages like a Kirana owner    ║")
    print("  ║  voice:<url> to test voice notes      ║")
    print("  ║  Type 'quit' to exit                  ║")
    print("  ╚══════════════════════════════════════╝")
    print()

    while True:
        try:
            text = input("  You > ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\n  Bye!")
            break

        if not text:
            continue
        if text.lower() in ("quit", "exit", "q"):
            print("  Bye!")
            break

        try:
            if text.lower().startswith("voice:"):
                audio_url = text[6:].strip()
                if not audio_url:
                    print("  ⚠ Usage: voice:<url>")
                    print()
                    continue
                data = send_audio(audio_url)
            else:
                data = send_message(text)
            print()
            display_result(data)
            print()
        except httpx.ConnectError:
            print("  ⚠ Cannot connect. Is the server running? (uvicorn main:app --port 8000)")
            print()
        except Exception as e:
            print(f"  ⚠ Error: {e}")
            print()


if __name__ == "__main__":
    main()
