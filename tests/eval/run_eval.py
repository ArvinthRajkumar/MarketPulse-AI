"""Run tests/eval/messages.jsonl through the real message pipeline (live Groq).

    python tests/eval/run_eval.py [--delay 2.1] [--only restock] [--verbose]

Run it as a script path, not "python -m tests.eval...": importing the tests
package installs the offline DNS resolver used by the unit tests, which
would block the live Groq calls.

Needs GROQ_API_KEY (read from the environment or .env). Nothing is written to
the database: pending state is kept in memory and the read-only DB lookups
the pipeline makes are stubbed to return "no data". Each message costs up to
two Groq calls; --delay spaces messages to stay under free-tier rate limits.

Scoring:
- intent: the pipeline's event_type equals expected_intent.
- entities (only for messages whose intent was right and that have expected
  events): every expected event is staged with the same event type, the same
  set of (canonical item id, quantity), a party name from the accepted list
  (case-insensitive) and the same amount. Units are reported, not scored.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from collections import defaultdict
from pathlib import Path
from unittest.mock import patch

from dotenv import load_dotenv

DATASET = Path(__file__).with_name("messages.jsonl")
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # repo root, for "import app"


def load_cases(path: Path = DATASET) -> list[dict]:
    with path.open(encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def _staged_events(store_id: str, result: dict) -> list[dict]:
    from app.storage.state_store import pending_confirmation_store, pending_store

    payload = pending_confirmation_store.data.get(store_id)
    if payload:
        return payload.get("events") or []
    pending = pending_store.data.get(store_id)
    if pending:  # waiting on an item clarification
        return (pending.get("context") or {}).get("events") or []
    return []


def _items(event: dict) -> set[tuple[str | None, float | None]]:
    out = set()
    for item in (event.get("extracted_data") or {}).get("items") or []:
        qty = item.get("quantity")
        try:
            qty = float(qty) if qty is not None else None
        except (TypeError, ValueError):
            pass
        out.add((item.get("canonical_id"), qty))
    return out


def _event_matches(expected: dict, actual: dict) -> bool:
    if actual.get("event_type") != expected["intent"]:
        return False
    if "items" in expected and _items(actual) != {(i["item"], float(i["quantity"])) for i in expected["items"]}:
        return False
    data = actual.get("extracted_data") or {}
    if "party_name" in expected:
        name = (data.get("party_name") or data.get("customer_name") or "").strip().lower()
        if name not in {n.lower() for n in expected["party_name"]}:
            return False
    if "total_amount" in expected:
        try:
            if float(data.get("total_amount")) != float(expected["total_amount"]):
                return False
        except (TypeError, ValueError):
            return False
    return True


def entities_match(case: dict, staged: list[dict]) -> bool:
    expected = case["expected_events"]
    remaining = list(staged)
    for exp in expected:
        match = next((a for a in remaining if _event_matches(exp, a)), None)
        if match is None:
            return False
        remaining.remove(match)
    return not remaining


def run(cases: list[dict], delay: float, verbose: bool) -> int:
    from app.core.config import groq_client
    from app.services.message_processor import process_business_message
    from app.storage.state_store import pending_confirmation_store, pending_store

    if groq_client is None:
        print("GROQ_API_KEY is not set; this eval needs the live Groq API.", file=sys.stderr)
        return 2

    pending_store.use_database = pending_confirmation_store.use_database = False
    stats = defaultdict(lambda: {"n": 0, "intent_ok": 0, "entity_n": 0, "entity_ok": 0})
    started = time.time()
    with patch("app.services.message_processor.query_store_last_language", return_value=None), \
         patch("app.services.message_processor.query_stock_levels", return_value={}), \
         patch("app.services.message_processor.query_inventory", return_value=[]), \
         patch("app.services.message_processor.query_udhaar", return_value=[]), \
         patch("app.services.message_processor.get_reorder_suggestions", return_value=[]):
        for index, case in enumerate(cases):
            if index and delay:
                time.sleep(delay)
            store_id = f"eval-{case['id']}"
            pending_store.data.pop(store_id, None)
            pending_confirmation_store.data.pop(store_id, None)
            result = process_business_message(case["text"], store_id)
            predicted = result.get("event_type")
            s = stats[case["expected_intent"]]
            s["n"] += 1
            intent_ok = predicted == case["expected_intent"]
            s["intent_ok"] += intent_ok
            entity_ok = None
            staged = _staged_events(store_id, result)
            if intent_ok and case["expected_events"]:
                entity_ok = entities_match(case, staged)
                s["entity_n"] += 1
                s["entity_ok"] += entity_ok
            if verbose or not intent_ok or entity_ok is False:
                mark = "OK " if intent_ok and entity_ok is not False else "BAD"
                print(f"{mark} {case['id']} [{case['language']}] expected={case['expected_intent']} got={predicted} entities={entity_ok}")
                if mark == "BAD":
                    print(f"      text: {case['text']}")
                    print(f"      staged: {json.dumps([{'event_type': e.get('event_type'), 'extracted_data': e.get('extracted_data')} for e in staged], ensure_ascii=False)}")

    print(f"\n{len(cases)} messages in {time.time() - started:.1f}s (model: {os.getenv('GROQ_MODEL', 'llama-3.3-70b-versatile')})\n")
    print(f"{'intent':<18}{'n':>4}{'intent acc':>14}{'entity acc':>16}")
    totals = {"n": 0, "intent_ok": 0, "entity_n": 0, "entity_ok": 0}
    for intent in sorted(stats):
        s = stats[intent]
        for k in totals:
            totals[k] += s[k]
        entity = f"{s['entity_ok']}/{s['entity_n']}" if s["entity_n"] else "-"
        print(f"{intent:<18}{s['n']:>4}{s['intent_ok']:>8}/{s['n']:<5}{entity:>16}")
    print(f"{'ALL':<18}{totals['n']:>4}{totals['intent_ok']:>8}/{totals['n']:<5}{str(totals['entity_ok']) + '/' + str(totals['entity_n']):>16}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--delay", type=float, default=2.1, help="seconds between messages (default 2.1)")
    parser.add_argument("--only", help="run only cases with this expected_intent")
    parser.add_argument("--verbose", action="store_true", help="print every case, not just failures")
    args = parser.parse_args()
    load_dotenv()
    cases = [c for c in load_cases() if not args.only or c["expected_intent"] == args.only]
    return run(cases, args.delay, args.verbose)


if __name__ == "__main__":
    sys.exit(main())
