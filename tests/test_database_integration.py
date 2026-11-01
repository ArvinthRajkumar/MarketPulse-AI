"""Integration tests against a real PostgreSQL.

Skipped unless TEST_DATABASE_URL points at a disposable database (CI starts
one as a service container). Every test truncates all tables first.
"""
from __future__ import annotations

import os
import threading
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from app.storage import database as db

TEST_DATABASE_URL = os.getenv("TEST_DATABASE_URL", "")
STORE = "919000000001"
_TABLES = "events, inventory_state, udhaar, stores, pending_clarifications, pending_confirmations, processed_messages, loan_consent_clicks, rate_limit_log"


@unittest.skipUnless(TEST_DATABASE_URL, "TEST_DATABASE_URL not set")
class DatabaseIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._old_url = os.environ.get("DATABASE_URL")
        os.environ["DATABASE_URL"] = TEST_DATABASE_URL
        db._pool = None
        with patch("app.storage.database.validate_runtime_config"):
            db.init_db()
            db.init_db()  # must be idempotent: runs on every cold start

    @classmethod
    def tearDownClass(cls):
        if db._pool is not None:
            db._pool.close()
        db._pool = None
        if cls._old_url is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = cls._old_url

    def setUp(self):
        conn = db.get_connection()
        try:
            with conn.cursor() as cur:
                cur.execute(f"TRUNCATE {_TABLES}")
            conn.commit()
        finally:
            db._release(conn)

    def _restock(self, qty, unit="kg", item="rice"):
        db.save_event(store_id=STORE, raw_content="r", event_type="restock", process_now=True,
                      extracted_data={"items": [{"canonical_id": item, "quantity": qty, "unit": unit}]})

    def _inventory(self):
        return {row["item_normalised"]: row for row in db.query_inventory(STORE)}

    def _count(self, sql, params=()):
        conn = db.get_connection()
        try:
            with conn.cursor() as cur:
                cur.execute(sql, params)
                return list(cur.fetchone().values())[0]
        finally:
            db._release(conn)

    # ── inventory projection ──────────────────────────────────────────────

    def test_restock_adds_to_existing_stock(self):
        self._restock(5)
        self._restock(20)
        self.assertEqual(self._inventory()["rice"]["estimated_qty"], 25)

    def test_restock_preview_matches_saved_total(self):
        self._restock(5)
        levels = db.query_stock_levels(STORE, ["rice", "sugar"])
        self.assertEqual(set(levels), {"rice"})
        preview = db.restocked_qty(levels["rice"]["estimated_qty"], levels["rice"]["qty_unit"], 20, "kg")
        self._restock(20)
        self.assertEqual(self._inventory()["rice"]["estimated_qty"], preview)
        self.assertEqual(db.query_stock_levels("919000000002", ["rice"]), {})

    def test_restock_with_different_unit_replaces_estimate(self):
        self._restock(5, unit="kg")
        self._restock(2, unit="bag")
        row = self._inventory()["rice"]
        self.assertEqual((row["estimated_qty"], row["qty_unit"]), (2, "bag"))

    def test_sale_reduces_stock_and_tracks_status(self):
        self._restock(10)
        db.save_event(store_id=STORE, raw_content="s", event_type="sale", process_now=True,
                      extracted_data={"items": [{"canonical_id": "rice", "quantity": 7}]})
        row = self._inventory()["rice"]
        self.assertEqual((row["estimated_qty"], row["status"]), (3, "low_stock"))

    def test_store_isolation(self):
        self._restock(10)
        self.assertEqual(db.query_inventory("919000000002"), [])

    # ── udhaar ────────────────────────────────────────────────────────────

    def test_udhaar_names_match_case_insensitively(self):
        for event_type, name, amount in (("udhaar_given", "Ravi", 200), ("udhaar_collected", "ravi ", 50)):
            db.save_event(store_id=STORE, raw_content="u", event_type=event_type, process_now=True,
                          extracted_data={"party_name": name, "total_amount": amount})
        rows = db.query_udhaar(STORE)
        self.assertEqual([(r["customer_name"], r["balance"]) for r in rows], [("Ravi", 150)])

    # ── confirmation commit ───────────────────────────────────────────────

    def _stage_pending(self):
        db.set_pending_confirmation(STORE, {"events": []})

    def _events(self, *qtys):
        return [{"event_type": "restock", "extracted_data": {"items": [{"canonical_id": "rice", "quantity": q, "unit": "kg"}]}} for q in qtys]

    def test_commit_saves_all_events_and_clears_pending(self):
        self._stage_pending()
        self.assertTrue(db.commit_pending_confirmation(STORE, self._events(5, 7), raw_content="x", language="tamil", input_type="text"))
        self.assertIsNone(db.get_pending_confirmation(STORE))
        self.assertEqual(self._count("SELECT COUNT(*) FROM events WHERE store_id = %s AND processed", (STORE,)), 2)
        self.assertEqual(self._inventory()["rice"]["estimated_qty"], 12)

    def test_second_commit_is_a_no_op(self):
        self._stage_pending()
        db.commit_pending_confirmation(STORE, self._events(5), raw_content="x", language="tamil", input_type="text")
        self.assertFalse(db.commit_pending_confirmation(STORE, self._events(5), raw_content="x", language="tamil", input_type="text"))
        self.assertEqual(self._inventory()["rice"]["estimated_qty"], 5)

    def test_failed_commit_rolls_back_everything(self):
        self._stage_pending()
        events = self._events(5)
        # item_normalised is VARCHAR(100): the second event's projection fails.
        events.append({"event_type": "restock", "extracted_data": {"items": [{"canonical_id": "x" * 150, "quantity": 1}]}})
        with self.assertRaises(Exception):
            db.commit_pending_confirmation(STORE, events, raw_content="x", language="tamil", input_type="text")
        self.assertIsNotNone(db.get_pending_confirmation(STORE))
        self.assertEqual(self._count("SELECT COUNT(*) FROM events"), 0)
        self.assertEqual(self._inventory(), {})

    def test_concurrent_confirm_taps_save_once(self):
        self._stage_pending()
        results = []
        barrier = threading.Barrier(2)

        def tap():
            barrier.wait()
            results.append(db.commit_pending_confirmation(STORE, self._events(5), raw_content="x", language="tamil", input_type="text"))

        threads = [threading.Thread(target=tap) for _ in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(sorted(results), [False, True])
        self.assertEqual(self._inventory()["rice"]["estimated_qty"], 5)

    # ── dedup, rate limit, cleanup ────────────────────────────────────────

    def test_reserve_is_exclusive(self):
        self.assertTrue(db.reserve_processed_message("wamid-1"))
        self.assertFalse(db.reserve_processed_message("wamid-1"))

    def test_claim_reserved_message_once(self):
        self.assertTrue(db.reserve_processed_message("wamid-voice"))
        self.assertTrue(db.claim_reserved_message("wamid-voice"))
        self.assertFalse(db.claim_reserved_message("wamid-voice"))
        self.assertFalse(db.reserve_processed_message("wamid-voice"))

    def test_rate_limit_counts_per_phone(self):
        allowed = [db.check_and_increment_rate_limit("p1", 3, 60) for _ in range(5)]
        self.assertEqual(allowed, [True, True, True, False, False])
        self.assertTrue(db.check_and_increment_rate_limit("p2", 3, 60))

    def test_cleanup_keeps_ids_for_the_whole_stale_window(self):
        db.reserve_processed_message("recent")
        db.mark_processed_message("recent")
        db.reserve_processed_message("old")
        db.mark_processed_message("old")
        conn = db.get_connection()
        try:
            with conn.cursor() as cur:
                # 8 minutes: inside the 10 minute stale window, so still needed.
                cur.execute("UPDATE processed_messages SET processed_at = %s WHERE message_id = 'recent'", (datetime.now(timezone.utc) - timedelta(minutes=8),))
                cur.execute("UPDATE processed_messages SET processed_at = %s WHERE message_id = 'old'", (datetime.now(timezone.utc) - timedelta(hours=1),))
            conn.commit()
        finally:
            db._release(conn)
        db.cleanup_stale_pending_states()
        self.assertFalse(db.reserve_processed_message("recent"))
        self.assertTrue(db.reserve_processed_message("old"))

    def test_daily_sales_for_several_items_in_one_query(self):
        for item, qty in (("rice", 2), ("rice", 3), ("sugar", 1)):
            db.save_event(store_id=STORE, raw_content="s", event_type="sale", process_now=True,
                          extracted_data={"items": [{"canonical_id": item, "quantity": qty}]})
        sales = db.query_daily_sales(STORE, ["rice", "sugar", "oil"])
        self.assertEqual([p["y"] for p in sales["rice"]], [5.0])
        self.assertEqual([p["y"] for p in sales["sugar"]], [1.0])
        self.assertNotIn("oil", sales)

    def test_reads_return_connections_idle(self):
        from psycopg.pq import TransactionStatus
        db.query_inventory(STORE)
        conn = db.get_connection()
        try:
            self.assertEqual(conn.info.transaction_status, TransactionStatus.IDLE)
        finally:
            db._release(conn)

    def test_last_language_and_ping(self):
        db.save_event(store_id=STORE, raw_content="r", event_type="restock", language="hindi",
                      extracted_data={"items": [{"canonical_id": "rice", "quantity": 1}]}, process_now=True)
        self.assertEqual(db.query_store_last_language(STORE), "hindi")
        self.assertTrue(db.ping_db())


if __name__ == "__main__":
    unittest.main()
