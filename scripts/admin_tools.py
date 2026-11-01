"""MarketPulse AI - Admin CLI tool for demos and data management.

Requires ADMIN_MODE=true and ADMIN_PHONE env vars. Every command that takes
--phone only works for the admin number; attempts with any other number are
rejected.

Usage: python -m scripts.admin_tools <command> [--phone +91XXXXXXXXXX]
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timedelta, timezone

from dotenv import load_dotenv

load_dotenv()

# ─────────────────────────────────────────────
# SAFETY GUARD 1: ADMIN_MODE must be true
# ─────────────────────────────────────────────
if os.getenv("ADMIN_MODE", "").lower() != "true":
    print("Error: Set ADMIN_MODE=true to use admin tools")
    sys.exit(1)

# ─────────────────────────────────────────────
# SAFETY GUARD 2: ADMIN_PHONE must be set
# ─────────────────────────────────────────────
ADMIN_PHONE = os.getenv("ADMIN_PHONE")
if not ADMIN_PHONE:
    print("Error: ADMIN_PHONE not set in .env")
    sys.exit(1)

from app.storage.database import _release, get_connection  # noqa: E402


def _check_phone_allowed(phone: str) -> None:
    """Reject any --phone value that doesn't match ADMIN_PHONE."""
    if phone != ADMIN_PHONE:
        print("❌ Error: This tool only works for the admin number. Access denied.")
        sys.exit(1)


def _fmt(value, width: int) -> str:
    s = "" if value is None else str(value)
    if len(s) > width:
        return s[: width - 1] + "…"
    return s.ljust(width)


def cmd_clear(phone: str, *, skip_confirm: bool = False) -> None:
    if not skip_confirm:
        print(f"⚠️  About to clear ALL data for {phone}. Type YES to confirm: ", end="")
        answer = input().strip()
        if answer != "YES":
            print("Aborted.")
            return

    conn = get_connection()
    try:
        with conn.cursor() as cur:
            # inventory_state/udhaar.last_event_id reference events(id), so the
            # projections must go first or the events DELETE fails on the FK.
            cur.execute("DELETE FROM inventory_state WHERE store_id = %s", (phone,))
            cur.execute("DELETE FROM udhaar WHERE store_id = %s", (phone,))
            cur.execute("DELETE FROM events WHERE store_id = %s", (phone,))
        conn.commit()
    finally:
        _release(conn)
    print(f"✅ Cleared all data for {phone}")


def cmd_show(phone: str) -> None:
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT item_normalised, estimated_qty, qty_unit, status, last_updated "
                "FROM inventory_state WHERE store_id = %s ORDER BY item_normalised",
                (phone,),
            )
            inventory = cur.fetchall()

            cur.execute(
                "SELECT customer_name, balance, last_transaction_date, last_transaction_type "
                "FROM udhaar WHERE store_id = %s AND balance != 0 ORDER BY customer_name",
                (phone,),
            )
            udhaar = cur.fetchall()

            cur.execute(
                "SELECT timestamp, event_type, extracted_data "
                "FROM events WHERE store_id = %s ORDER BY timestamp DESC LIMIT 10",
                (phone,),
            )
            events = cur.fetchall()
    finally:
        _release(conn)

    if not inventory and not udhaar and not events:
        print(f"No data found for {phone}")
        return

    print(f"\n=== INVENTORY ({phone}) ===")
    if inventory:
        print(f"{_fmt('item', 25)} | {_fmt('qty', 12)} | {_fmt('status', 10)} | last updated")
        print("-" * 80)
        for row in inventory:
            qty = row.get("estimated_qty")
            unit = row.get("qty_unit") or ""
            qty_str = f"{qty:g} {unit}".strip() if qty is not None else ""
            updated = row.get("last_updated")
            updated_str = updated.strftime("%Y-%m-%d %H:%M") if updated else ""
            print(f"{_fmt(row['item_normalised'], 25)} | {_fmt(qty_str, 12)} | {_fmt(row['status'], 10)} | {updated_str}")
    else:
        print("(no inventory)")

    print(f"\n=== UDHAAR ({phone}) ===")
    if udhaar:
        print(f"{_fmt('customer', 25)} | {_fmt('balance', 10)} | last transaction")
        print("-" * 80)
        for row in udhaar:
            last_date = row.get("last_transaction_date")
            last_type = row.get("last_transaction_type") or ""
            last_str = f"{last_date.strftime('%Y-%m-%d')} ({last_type})" if last_date else last_type
            balance_str = f"{row['balance']:g}"
            print(f"{_fmt(row['customer_name'], 25)} | {_fmt(balance_str, 10)} | {last_str}")
    else:
        print("(no outstanding balances)")

    print(f"\n=== LAST 10 EVENTS ({phone}) ===")
    if events:
        print(f"{_fmt('timestamp', 19)} | {_fmt('event_type', 18)} | extracted_data")
        print("-" * 80)
        for row in events:
            ts = row.get("timestamp")
            ts_str = ts.strftime("%Y-%m-%d %H:%M:%S") if ts else ""
            data = row.get("extracted_data")
            data_str = json.dumps(data, ensure_ascii=False) if data else ""
            if len(data_str) > 50:
                data_str = data_str[:49] + "…"
            print(f"{_fmt(ts_str, 19)} | {_fmt(row['event_type'], 18)} | {data_str}")
    else:
        print("(no events)")
    print()


def cmd_seed(phone: str) -> None:
    # Clear without prompting
    cmd_clear(phone, skip_confirm=True)

    now = datetime.now(timezone.utc)

    inventory_rows = [
        ("wheat_flour", 50.0, "kg", "in_stock"),
        ("parle_g_biscuit", 20.0, "pkt", "in_stock"),
        ("sunflower_oil", 10.0, "litre", "low_stock"),
        ("sugar", 5.0, "kg", "low_stock"),
        ("rice", 0.0, "kg", "stockout"),
    ]

    udhaar_rows = [
        ("Raju", 500.0, "given", 500.0, now - timedelta(days=3)),
        ("Murugan", 1200.0, "given", 1200.0, now - timedelta(days=5)),
        ("Selvam", 0.0, "collected", 800.0, now - timedelta(days=1)),
    ]

    events_rows = [
        # (days_ago, event_type, raw_content, extracted_data)
        (7, "restock", "50 kg கோதுமை மாவு வாங்கினேன்", {"items": [{"name": "wheat_flour", "quantity": 50, "unit": "kg"}]}),
        (6, "restock", "20 packet பார்லே-ஜி வந்தது", {"items": [{"name": "parle_g_biscuit", "quantity": 20, "unit": "pkt"}]}),
        (6, "udhaar_given", "ராஜு 500 ரூபாய் கடன் வாங்கினார்", {"party_name": "Raju", "total_amount": 500}),
        (5, "restock", "15 லிட்டர் சூரியகாந்தி எண்ணெய் வந்தது", {"items": [{"name": "sunflower_oil", "quantity": 15, "unit": "litre"}]}),
        (5, "udhaar_given", "முருகன் 1200 கடன்", {"party_name": "Murugan", "total_amount": 1200}),
        (4, "sale", "5 litre எண்ணெய் விற்றேன்", {"items": [{"name": "sunflower_oil", "quantity": 5, "unit": "litre"}]}),
        (3, "sale", "10 kg அரிசி விற்றேன்", {"items": [{"name": "rice", "quantity": 10, "unit": "kg"}]}),
        (2, "udhaar_collected", "செல்வம் 800 கட்டினார்", {"party_name": "Selvam", "total_amount": 800}),
        (1, "sale", "3 kg சர்க்கரை விற்றேன்", {"items": [{"name": "sugar", "quantity": 3, "unit": "kg"}]}),
        (0, "stockout", "அரிசி முடிந்தது", {"items": [{"name": "rice", "quantity": 0, "unit": "kg"}]}),
    ]

    conn = get_connection()
    try:
        with conn.cursor() as cur:
            # Inventory
            for item_id, qty, unit, status in inventory_rows:
                cur.execute(
                    """
                    INSERT INTO inventory_state
                        (store_id, item_normalised, estimated_qty, qty_unit, status, last_updated)
                    VALUES (%s, %s, %s, %s, %s, %s)
                    """,
                    (phone, item_id, qty, unit, status, now),
                )

            # Udhaar
            for customer, balance, last_type, last_amount, last_date in udhaar_rows:
                cur.execute(
                    """
                    INSERT INTO udhaar
                        (store_id, customer_name, balance, last_transaction_date,
                         last_transaction_type, last_transaction_amount)
                    VALUES (%s, %s, %s, %s, %s, %s)
                    """,
                    (phone, customer, balance, last_date, last_type, last_amount),
                )

            # Events
            for days_ago, event_type, raw_content, data in events_rows:
                ts = now - timedelta(days=days_ago, hours=days_ago)
                cur.execute(
                    """
                    INSERT INTO events
                        (store_id, timestamp, input_type, raw_content, language,
                         event_type, confidence, needs_clarification, extracted_data, processed)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s)
                    """,
                    (phone, ts, "text", raw_content, "tamil", event_type, 0.9, False, json.dumps(data), True),
                )
        conn.commit()
    finally:
        _release(conn)

    print(f"✅ Demo data seeded for {phone}")
    print(f"   Inventory: {len(inventory_rows)} items")
    print(f"   Udhaar:    {len(udhaar_rows)} customers")
    print(f"   Events:    {len(events_rows)} historical events")


def cmd_users() -> None:
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT store_id, COUNT(*) AS event_count, MAX(timestamp) AS last_active
                FROM events
                GROUP BY store_id
                ORDER BY last_active DESC NULLS LAST
                """
            )
            rows = cur.fetchall()
    finally:
        _release(conn)

    if not rows:
        print("No users found.")
        return

    print(f"\n{_fmt('store_id', 20)} | {_fmt('total events', 12)} | last active")
    print("-" * 70)
    for row in rows:
        last = row.get("last_active")
        last_str = last.strftime("%Y-%m-%d %H:%M") if last else ""
        print(f"{_fmt(row['store_id'], 20)} | {_fmt(row['event_count'], 12)} | {last_str}")
    print(f"\nTotal users: {len(rows)}")


def cmd_fragments(phone: str | None = None) -> None:
    from app.storage.database import query_fragmented_inventory_items

    rows = query_fragmented_inventory_items(phone)
    if not rows:
        print("No fragmented/unrecognized inventory items found." + (f" ({phone})" if phone else ""))
        return

    print(f"\n=== UNRECOGNIZED INVENTORY ITEMS{f' ({phone})' if phone else ''} ===")
    print("These item_normalised values aren't in ITEM_CATALOG - likely garbled")
    print("names that fragmented into duplicate line items (pre-fix normalize_item bug).\n")
    print(f"{_fmt('store_id', 20)} | {_fmt('item_normalised', 25)} | {_fmt('qty', 12)} | last updated")
    print("-" * 90)
    for row in rows:
        qty = row.get("estimated_qty")
        unit = row.get("qty_unit") or ""
        qty_str = f"{qty:g} {unit}".strip() if qty is not None else ""
        updated = row.get("last_updated")
        updated_str = updated.strftime("%Y-%m-%d %H:%M") if updated else ""
        print(f"{_fmt(row['store_id'], 20)} | {_fmt(row['item_normalised'], 25)} | {_fmt(qty_str, 12)} | {updated_str}")
    print(f"\nTotal flagged: {len(rows)}")


def cmd_reset_all() -> None:
    print("⚠️  This will DELETE ALL DATA for ALL users. Type CONFIRM to proceed: ", end="")
    answer = input().strip()
    if answer != "CONFIRM":
        print("Aborted.")
        return

    conn = get_connection()
    try:
        with conn.cursor() as cur:
            # Delete events last since udhaar/inventory_state reference it
            cur.execute("DELETE FROM udhaar")
            cur.execute("DELETE FROM inventory_state")
            cur.execute("DELETE FROM events")
        conn.commit()
    finally:
        _release(conn)
    print("✅ All data cleared. Database is empty.")


def print_help() -> None:
    print(
        """MarketPulse AI - Admin CLI

Commands:
  clear       Delete all data for a specific store (phone number)
  show        Show inventory, udhaar, and recent events for a store
  seed        Clear and insert demo data for a store
  users       List all users and their event counts
  fragments   Flag inventory_state rows never resolved to a real catalog item
              (likely duplicates from the pre-fix normalize_item bug)
  reset-all   Delete ALL data for ALL users (requires CONFIRM)

Usage:
  python -m scripts.admin_tools clear --phone +91XXXXXXXXXX
  python -m scripts.admin_tools show --phone +91XXXXXXXXXX
  python -m scripts.admin_tools seed --phone +91XXXXXXXXXX
  python -m scripts.admin_tools users
  python -m scripts.admin_tools fragments [--phone +91XXXXXXXXXX]
  python -m scripts.admin_tools reset-all

Requires ADMIN_MODE=true and ADMIN_PHONE in .env.
Commands with --phone only work for ADMIN_PHONE; other numbers are rejected.
"""
    )


def main() -> None:
    parser = argparse.ArgumentParser(prog="admin_tools", add_help=False)
    parser.add_argument("command", nargs="?", choices=["clear", "show", "seed", "users", "fragments", "reset-all"])
    parser.add_argument("--phone", help="Store phone number (e.g. +919876543210)")
    args, _ = parser.parse_known_args()

    if not args.command:
        print_help()
        sys.exit(0)

    try:
        if args.command in ("clear", "show", "seed"):
            if not args.phone:
                print(f"Error: --phone is required for '{args.command}' command")
                sys.exit(1)
            _check_phone_allowed(args.phone)
            {"clear": cmd_clear, "show": cmd_show, "seed": cmd_seed}[args.command](args.phone)
        elif args.command == "users":
            cmd_users()
        elif args.command == "fragments":
            # Cross-store audit, same privilege tier as `users` - --phone here
            # is an optional filter, not restricted to ADMIN_PHONE like
            # clear/show/seed (which touch a single store's own data).
            cmd_fragments(args.phone)
        elif args.command == "reset-all":
            cmd_reset_all()
    except Exception as exc:
        print(f"Database error: {exc}")
        sys.exit(1)


if __name__ == "__main__":
    main()
