import json
import math
import os
from datetime import datetime, timedelta, timezone
from typing import Any

from dotenv import load_dotenv
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from app.catalog.item_normalizer import get_brand_owner, get_category
from app.core.config import LOW_STOCK_ALERT_COOLDOWN_HOURS, LOW_STOCK_ALERT_DAYS, LOW_STOCK_THRESHOLD_QTY, PENDING_STATE_TTL_HOURS, STALE_MESSAGE_MAX_AGE_SECONDS, logger, validate_runtime_config

load_dotenv()

_pool: ConnectionPool | None = None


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



def _get_pool() -> ConnectionPool:
    global _pool
    if _pool is None:
        db_url = os.getenv("DATABASE_URL")
        if not db_url:
            raise RuntimeError("DATABASE_URL is not set")
        _pool = ConnectionPool(
            conninfo=db_url,
            min_size=1,
            max_size=int(os.getenv("DB_POOL_MAX_SIZE", "4")),
            # Fail inside the API Gateway 29 s budget instead of psycopg_pool's 30 s default.
            timeout=float(os.getenv("DB_POOL_TIMEOUT_SECONDS", "5")),
            open=True,
            kwargs={
                "connect_timeout": 5,
                "row_factory": dict_row,
                # Single statements commit on their own, so reads no longer leave
                # the connection INTRANS (the pool then had to issue a ROLLBACK
                # and logged a warning on every read). Multi-statement writes use
                # conn.transaction() explicitly.
                "autocommit": True,
                # Supabase's pooler runs in transaction mode: server-side prepared
                # statements break once psycopg auto-prepares a repeated query
                # ("prepared statement ... already exists").
                "prepare_threshold": None,
            },
        )
    return _pool


def get_connection():
    """Borrow a pooled connection. Raises RuntimeError if DATABASE_URL is not set."""
    return _get_pool().getconn()


def _release(conn):
    _get_pool().putconn(conn)


_TABLES = (
    "events", "stores", "inventory_state", "udhaar", "pending_clarifications",
    "pending_confirmations", "processed_messages", "loan_consent_clicks", "rate_limit_log",
)


def init_db():
    """Create the event-sourcing tables on a fresh database.

    Runs on every cold start, so when all tables already exist it only checks
    the event_type constraint. The DDL path takes ACCESS EXCLUSIVE locks
    (ALTER TABLE ... ADD COLUMN IF NOT EXISTS locks even when the column exists),
    which made concurrent cold starts queue behind live inventory writes.
    """
    validate_runtime_config()
    conn = get_connection()
    try:
        with conn.transaction(), conn.cursor() as cur:
            cur.execute(
                "SELECT COUNT(*) AS n FROM pg_tables WHERE schemaname = 'public' AND tablename = ANY(%s)",
                (list(_TABLES),),
            )
            schema_ready = cur.fetchone()["n"] == len(_TABLES)
            _fix_event_type_constraint(cur)
            if schema_ready:
                return

            # gen_random_uuid() is built into PostgreSQL 13+; pgcrypto is not needed
            # (and CREATE EXTENSION needs privileges the app role may not have).
            if _legacy_events_table_present(cur):
                cur.execute("ALTER TABLE events RENAME TO events_legacy;")

            _create_events_table(cur)
            _create_stores_table(cur)
            _create_inventory_state_table(cur)
            _ensure_inventory_state_columns(cur)
            _create_udhaar_table(cur)
            _create_pending_clarifications_table(cur)
            _create_pending_confirmations_table(cur)
            _create_processed_messages_table(cur)
            _create_loan_consent_clicks_table(cur)
            _create_rate_limit_table(cur)
            _create_indexes(cur)

            if _table_exists(cur, "events_legacy"):
                cur.execute("SELECT COUNT(*) AS count FROM events")
                if cur.fetchone()["count"] == 0:
                    _migrate_legacy_events(cur)
    finally:
        _release(conn)


def _insert_event(cur, *, store_id: str, input_type: str, raw_content: str, language: str | None, event_type: str, extracted_data: dict[str, Any] | None, process_now: bool, original_file: str | None = None, confidence: float | None = None, needs_clarification: bool = False, processing_error: str | None = None) -> str:
    """Insert one event and, when process_now, apply its projections in the same
    transaction (event first, then derived state)."""
    normalized_event_type = event_type if event_type in EVENT_TYPES else "unknown"
    apply_now = process_now and not processing_error
    cur.execute(
        """
        INSERT INTO events (
            store_id, input_type, raw_content, original_file, language, event_type,
            confidence, needs_clarification, extracted_data, processed, processing_error
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s, %s)
        RETURNING id, timestamp
        """,
        (
            store_id, input_type, raw_content, original_file, language, normalized_event_type,
            confidence, needs_clarification, _json_dumps(extracted_data), apply_now, processing_error,
        ),
    )
    row = cur.fetchone()
    event_id = str(row["id"])
    if apply_now:
        apply_event_projections(
            cur=cur,
            event_id=event_id,
            store_id=store_id,
            event_type=normalized_event_type,
            extracted_data=extracted_data or {},
            event_timestamp=row["timestamp"],
        )
    return event_id


def save_event(*, store_id: str, raw_content: str, input_type: str = "text", language: str | None = None, event_type: str = "unknown", extracted_data: dict[str, Any] | None = None, process_now: bool = False, **kwargs) -> str:
    conn = get_connection()
    try:
        with conn.transaction(), conn.cursor() as cur:
            return _insert_event(
                cur, store_id=store_id, input_type=input_type, raw_content=raw_content, language=language,
                event_type=event_type, extracted_data=extracted_data, process_now=process_now, **kwargs,
            )
    finally:
        _release(conn)


def commit_pending_confirmation(store_id: str, events: list[dict[str, Any]], *, raw_content: str, language: str | None, input_type: str) -> bool:
    """Atomically consume the store's pending confirmation and save its events.

    Returns False (and writes nothing) when there is no pending row, e.g. the
    owner tapped Confirm twice. The DELETE row lock serialises concurrent taps:
    the second waits for the first to commit, then deletes nothing. Any failure
    rolls everything back, so the pending row survives and the owner can retry
    instead of ending up with half of a compound message saved.
    """
    conn = get_connection()
    try:
        with conn.transaction(), conn.cursor() as cur:
            cur.execute("DELETE FROM pending_confirmations WHERE store_id = %s", (store_id,))
            if cur.rowcount == 0:
                return False
            for event in events:
                _insert_event(
                    cur, store_id=store_id, input_type=input_type, raw_content=raw_content, language=language,
                    event_type=event["event_type"], extracted_data=event.get("extracted_data") or {},
                    process_now=True, confidence=0.8,
                )
        return True
    finally:
        _release(conn)


def apply_event_projections(*, cur, event_id: str, store_id: str, event_type: str, extracted_data: dict[str, Any], event_timestamp):
    items = _extract_items(extracted_data)

    if event_type in {"stockout", "low_stock", "restock", "sale", "price_change"}:
        for item in items:
            item_id = item.get("item_normalised")
            if item_id:
                _upsert_inventory_state(
                    cur=cur,
                    store_id=store_id,
                    event_id=event_id,
                    event_type=event_type,
                    item=item,
                    event_timestamp=event_timestamp,
                )

    if event_type in {"udhaar_given", "udhaar_collected"}:
        _upsert_udhaar_state(
            cur=cur,
            store_id=store_id,
            event_id=event_id,
            event_type=event_type,
            extracted_data=extracted_data,
            event_timestamp=event_timestamp,
        )


def reserve_processed_message(message_id: str) -> bool:
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO processed_messages (message_id, processed, reserved_at, processed_at)
                VALUES (%s, FALSE, now(), NULL)
                ON CONFLICT (message_id) DO NOTHING
                RETURNING message_id
                """,
                (message_id,),
            )
            reserved = cur.fetchone() is not None
        conn.commit()
        return reserved
    finally:
        _release(conn)


def mark_processed_message(message_id: str):
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE processed_messages
                SET processed = TRUE, processed_at = now()
                WHERE message_id = %s
                """,
                (message_id,),
            )
        conn.commit()
    finally:
        _release(conn)


def claim_reserved_message(message_id: str) -> bool:
    """Mark a reserved message processed; False if it already was. Used by the
    async voice worker so a duplicate Lambda delivery does nothing."""
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE processed_messages
                SET processed = TRUE, processed_at = now()
                WHERE message_id = %s AND processed = FALSE
                RETURNING message_id
                """,
                (message_id,),
            )
            return cur.fetchone() is not None
    finally:
        _release(conn)


def release_processed_message(message_id: str):
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM processed_messages WHERE message_id = %s AND processed = FALSE", (message_id,))
        conn.commit()
    finally:
        _release(conn)


def get_pending_clarification(store_id: str) -> dict[str, Any] | None:
    return _get_json_payload("pending_clarifications", store_id)


def set_pending_clarification(store_id: str, payload: dict[str, Any]):
    _upsert_json_payload("pending_clarifications", store_id, payload)


def delete_pending_clarification(store_id: str):
    _delete_json_payload("pending_clarifications", store_id)


def get_pending_confirmation(store_id: str) -> dict[str, Any] | None:
    return _get_json_payload("pending_confirmations", store_id)


def set_pending_confirmation(store_id: str, payload: dict[str, Any]):
    _upsert_json_payload("pending_confirmations", store_id, payload)


def delete_pending_confirmation(store_id: str):
    _delete_json_payload("pending_confirmations", store_id)


def cleanup_stale_pending_states() -> int:
    """Delete stale pending states and expired processed-message records.

    - pending_clarifications / pending_confirmations older than PENDING_STATE_TTL_HOURS
    - processed_messages processed more than 2x STALE_MESSAGE_MAX_AGE_SECONDS ago.
      Older redeliveries are dropped by the stale-timestamp filter before dedup,
      so ids only need to live as long as that window. (This used to be a fixed
      5 minutes, shorter than the 10 minute stale window, so a redelivery
      between minute 5 and 10 was processed twice.)
    - processed_messages that were reserved but never completed (crashed Lambda),
      stuck for more than 5 minutes - release them so retries can proceed

    Returns total row count deleted.
    """
    cutoff = datetime.now(timezone.utc) - timedelta(hours=PENDING_STATE_TTL_HOURS)
    processed_cutoff = datetime.now(timezone.utc) - timedelta(seconds=2 * STALE_MESSAGE_MAX_AGE_SECONDS)
    reservation_cutoff = datetime.now(timezone.utc) - timedelta(minutes=5)
    total = 0
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            for table in ("pending_clarifications", "pending_confirmations"):
                cur.execute(f"DELETE FROM {table} WHERE updated_at < %s", (cutoff,))
                total += cur.rowcount
            cur.execute(
                "DELETE FROM processed_messages WHERE processed = TRUE AND processed_at < %s",
                (processed_cutoff,),
            )
            total += cur.rowcount
            # Release stale reservations (Lambda crashed before marking processed).
            cur.execute(
                "DELETE FROM processed_messages WHERE processed = FALSE AND reserved_at < %s",
                (reservation_cutoff,),
            )
            total += cur.rowcount
        conn.commit()
    except Exception as exc:
        logger.error("Stale pending state cleanup failed: %s", exc)
    finally:
        _release(conn)
    return total


_ALLOWED_PAYLOAD_TABLES = frozenset({"pending_clarifications", "pending_confirmations"})


def _get_json_payload(table_name: str, store_id: str) -> dict[str, Any] | None:
    if table_name not in _ALLOWED_PAYLOAD_TABLES:
        raise ValueError(f"Table '{table_name}' is not permitted")
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(f"SELECT payload FROM {table_name} WHERE store_id = %s", (store_id,))
            row = cur.fetchone()
            return row["payload"] if row else None
    finally:
        _release(conn)


def _upsert_json_payload(table_name: str, store_id: str, payload: dict[str, Any]):
    if table_name not in _ALLOWED_PAYLOAD_TABLES:
        raise ValueError(f"Table '{table_name}' is not permitted")
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                f"""
                INSERT INTO {table_name} (store_id, payload, updated_at)
                VALUES (%s, %s::jsonb, now())
                ON CONFLICT (store_id) DO UPDATE SET
                    payload = EXCLUDED.payload,
                    updated_at = EXCLUDED.updated_at
                """,
                (store_id, _json_dumps(payload)),
            )
        conn.commit()
    finally:
        _release(conn)


def _delete_json_payload(table_name: str, store_id: str):
    if table_name not in _ALLOWED_PAYLOAD_TABLES:
        raise ValueError(f"Table '{table_name}' is not permitted")
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(f"DELETE FROM {table_name} WHERE store_id = %s", (store_id,))
        conn.commit()
    finally:
        _release(conn)


def _legacy_events_table_present(cur) -> bool:
    if not _table_exists(cur, "events"):
        return False
    cur.execute(
        """
        SELECT column_name
        FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = 'events'
        """
    )
    columns = {row["column_name"] for row in cur.fetchall()}
    return "raw_message" in columns and "raw_content" not in columns


def _fix_event_type_constraint(cur):
    """Idempotent migration: ensure the events.event_type CHECK constraint
    includes stock_query and udhaar_query, which were added when query event
    types were introduced but may be absent on databases created before that.
    Called from init_db() on every cold start so production self-heals.
    """
    cur.execute(
        """
        SELECT con.conname, pg_get_constraintdef(con.oid) AS condef
        FROM pg_constraint con
        JOIN pg_class rel ON rel.oid = con.conrelid
        JOIN pg_namespace nsp ON nsp.oid = rel.relnamespace
        WHERE rel.relname = 'events'
          AND nsp.nspname = 'public'
          AND con.contype = 'c'
          AND pg_get_constraintdef(con.oid) LIKE %s
        LIMIT 1
        """,
        ("%event_type%",),
    )
    row = cur.fetchone()
    if row is None:
        # Table does not exist yet; _create_events_table will create it with the
        # correct constraint inline.
        return
    condef = row["condef"]
    if "'stock_query'" in condef and "'udhaar_query'" in condef:
        return  # Already up to date.
    # Drop the outdated constraint.  The name comes from pg_catalog and is
    # always a valid unquoted identifier, but we double-quote it for safety.
    constraint_name = row["conname"]
    cur.execute(f'ALTER TABLE events DROP CONSTRAINT "{constraint_name}"')
    cur.execute(
        """
        ALTER TABLE events ADD CONSTRAINT events_event_type_check CHECK (event_type IN (
            'stockout','restock','sale','udhaar_given','udhaar_collected','low_stock',
            'price_change','traffic_signal','supplier_info','stock_query','udhaar_query','unknown'
        ))
        """
    )
    logger.info("Migrated events.event_type CHECK constraint to include stock_query and udhaar_query")


def _create_stores_table(cur):
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS stores (
            store_id TEXT PRIMARY KEY,
            whatsapp_number TEXT NOT NULL,
            store_name VARCHAR(200),
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            is_active BOOLEAN NOT NULL DEFAULT TRUE,
            CONSTRAINT stores_whatsapp_number_unique UNIQUE (whatsapp_number)
        )
        """
    )


def _create_events_table(cur):
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS events (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            store_id TEXT NOT NULL,
            timestamp TIMESTAMPTZ NOT NULL DEFAULT now(),
            input_type VARCHAR(10) NOT NULL DEFAULT 'text',
            raw_content TEXT NOT NULL,
            original_file TEXT,
            language VARCHAR(20),
            event_type VARCHAR(20) NOT NULL DEFAULT 'unknown',
            confidence DOUBLE PRECISION,
            needs_clarification BOOLEAN NOT NULL DEFAULT FALSE,
            extracted_data JSONB,
            processed BOOLEAN NOT NULL DEFAULT FALSE,
            processing_error TEXT,
            CHECK (event_type IN (
                'stockout','restock','sale','udhaar_given','udhaar_collected','low_stock','price_change','traffic_signal','supplier_info','stock_query','udhaar_query','unknown'
            ))
        )
        """
    )


def _create_inventory_state_table(cur):
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS inventory_state (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            store_id TEXT NOT NULL,
            item_normalised VARCHAR(100) NOT NULL,
            status VARCHAR(20) NOT NULL DEFAULT 'unknown',
            estimated_qty DOUBLE PRECISION,
            qty_unit VARCHAR(20),
            last_restock_date TIMESTAMPTZ,
            last_restock_qty DOUBLE PRECISION,
            last_stockout_date TIMESTAMPTZ,
            last_sale_date TIMESTAMPTZ,
            avg_daily_consumption DOUBLE PRECISION,
            avg_restock_interval INTEGER,
            estimated_days_remaining INTEGER,
            last_purchase_price DOUBLE PRECISION,
            avg_purchase_price DOUBLE PRECISION,
            low_stock_threshold DOUBLE PRECISION NOT NULL DEFAULT 5,
            last_low_stock_alert_at TIMESTAMPTZ,
            last_low_stock_alert_qty DOUBLE PRECISION,
            last_event_id UUID REFERENCES events(id),
            last_updated TIMESTAMPTZ NOT NULL DEFAULT now(),
            UNIQUE(store_id, item_normalised),
            CHECK (status IN ('in_stock', 'low_stock', 'stockout', 'unknown'))
        )
        """
    )


def _ensure_inventory_state_columns(cur):
    statements = [
        "ALTER TABLE inventory_state ADD COLUMN IF NOT EXISTS low_stock_threshold DOUBLE PRECISION NOT NULL DEFAULT 5",
        "ALTER TABLE inventory_state ADD COLUMN IF NOT EXISTS last_low_stock_alert_at TIMESTAMPTZ",
        "ALTER TABLE inventory_state ADD COLUMN IF NOT EXISTS last_low_stock_alert_qty DOUBLE PRECISION",
    ]
    for statement in statements:
        cur.execute(statement)


def _create_udhaar_table(cur):
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS udhaar (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            store_id TEXT NOT NULL,
            customer_name VARCHAR(100) NOT NULL,
            balance DOUBLE PRECISION NOT NULL DEFAULT 0,
            last_transaction_date TIMESTAMPTZ,
            last_transaction_type VARCHAR(20),
            last_transaction_amount DOUBLE PRECISION,
            last_event_id UUID REFERENCES events(id),
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            UNIQUE(store_id, customer_name),
            CHECK (last_transaction_type IS NULL OR last_transaction_type IN ('given', 'collected'))
        )
        """
    )


def _create_pending_clarifications_table(cur):
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS pending_clarifications (
            store_id TEXT PRIMARY KEY,
            payload JSONB NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )


def _create_pending_confirmations_table(cur):
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS pending_confirmations (
            store_id TEXT PRIMARY KEY,
            payload JSONB NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )


def _create_processed_messages_table(cur):
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS processed_messages (
            message_id TEXT PRIMARY KEY,
            processed BOOLEAN NOT NULL DEFAULT FALSE,
            reserved_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            processed_at TIMESTAMPTZ
        )
        """
    )


def _create_loan_consent_clicks_table(cur):
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS loan_consent_clicks (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            store_id TEXT NOT NULL,
            source VARCHAR(50) NOT NULL,
            button_id TEXT NOT NULL,
            metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )


def _create_indexes(cur):
    cur.execute("CREATE INDEX IF NOT EXISTS idx_events_store_time ON events (store_id, timestamp DESC)")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_events_processed ON events (processed, timestamp DESC)")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_events_event_type ON events (event_type)")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_events_extracted_data ON events USING GIN (extracted_data)")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_inventory_store_status ON inventory_state (store_id, status)")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_udhaar_store_customer ON udhaar (store_id, customer_name)")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_pending_clarifications_updated_at ON pending_clarifications (updated_at DESC)")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_pending_confirmations_updated_at ON pending_confirmations (updated_at DESC)")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_processed_messages_processed_reserved ON processed_messages (processed, reserved_at DESC)")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_processed_messages_processed_at ON processed_messages (processed_at) WHERE processed = TRUE")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_loan_consent_clicks_store_created ON loan_consent_clicks (store_id, created_at DESC)")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_stores_whatsapp_number ON stores (whatsapp_number)")


def _migrate_legacy_events(cur):
    cur.execute(
        """
        INSERT INTO events (
            store_id,
            timestamp,
            input_type,
            raw_content,
            language,
            event_type,
            confidence,
            needs_clarification,
            extracted_data,
            processed
        )
        SELECT
            store_id,
            timestamp,
            'text',
            raw_message,
            NULL,
            'unknown',
            NULL,
            FALSE,
            CASE
                WHEN ai_reply IS NULL THEN '{}'::jsonb
                ELSE jsonb_build_object('legacy_ai_reply', ai_reply)
            END,
            COALESCE(processed, FALSE)
        FROM events_legacy
        """
    )


def _table_exists(cur, table_name: str) -> bool:
    cur.execute(
        """
        SELECT EXISTS (
            SELECT 1 FROM information_schema.tables
            WHERE table_schema = 'public' AND table_name = %s
        ) AS exists
        """,
        (table_name,),
    )
    return bool(cur.fetchone()["exists"])


def _extract_items(extracted_data: dict[str, Any]) -> list[dict[str, Any]]:
    items = extracted_data.get("items")
    if isinstance(items, list) and items:
        normalized_items = []
        for item in items:
            if not isinstance(item, dict):
                continue
            item_id = item.get("canonical_id") or item.get("item_normalised") or item.get("item_normalized") or item.get("item")
            normalized_items.append(
                {
                    "item_normalised": item_id,
                    "quantity": item.get("quantity", item.get("qty")),
                    "unit": item.get("unit"),
                    "price": item.get("price"),
                }
            )
        return normalized_items

    item_id = extracted_data.get("item_normalised") or extracted_data.get("item_normalized") or extracted_data.get("canonical_id")
    if item_id:
        return [{
            "item_normalised": item_id,
            "quantity": extracted_data.get("quantity", extracted_data.get("qty")),
            "unit": extracted_data.get("unit"),
            "price": extracted_data.get("price"),
        }]
    return []


def _upsert_inventory_state(*, cur, store_id: str, event_id: str, event_type: str, item: dict[str, Any], event_timestamp):
    item_id = item["item_normalised"]
    quantity = _to_positive_float(item.get("quantity"))
    unit = item.get("unit")
    price = _to_positive_float(item.get("price"))
    current = _get_inventory_row(cur, store_id, item_id, for_update=True)

    previous_qty = _to_float(current.get("estimated_qty")) if current else None
    previous_restock_qty = _to_float(current.get("last_restock_qty")) if current else None
    low_stock_threshold = _to_float(current.get("low_stock_threshold")) if current else LOW_STOCK_THRESHOLD_QTY
    low_stock_threshold = low_stock_threshold if low_stock_threshold is not None else LOW_STOCK_THRESHOLD_QTY

    status = current.get("status") if current else "unknown"
    estimated_qty = previous_qty
    qty_unit = unit or (current.get("qty_unit") if current else None)
    last_restock_date = current.get("last_restock_date") if current else None
    last_restock_qty = previous_restock_qty
    last_stockout_date = current.get("last_stockout_date") if current else None
    last_sale_date = current.get("last_sale_date") if current else None
    avg_daily_consumption = _to_float(current.get("avg_daily_consumption")) if current else None
    estimated_days_remaining = current.get("estimated_days_remaining") if current else None
    last_purchase_price = price if price is not None else (current.get("last_purchase_price") if current else None)
    avg_purchase_price = current.get("avg_purchase_price") if current else None
    last_low_stock_alert_at = current.get("last_low_stock_alert_at") if current else None
    last_low_stock_alert_qty = current.get("last_low_stock_alert_qty") if current else None

    if event_type == "stockout":
        status = "stockout"
        estimated_qty = 0.0
        last_stockout_date = event_timestamp
        estimated_days_remaining = 0
    elif event_type == "low_stock":
        estimated_qty = quantity if quantity is not None else estimated_qty
        status = _status_from_qty(estimated_qty, low_stock_threshold)
        estimated_days_remaining = _estimate_days_remaining(estimated_qty, avg_daily_consumption)
    elif event_type == "restock":
        # A restock reports what ARRIVED, so add it to known stock. Overwriting
        # turned "5 kg left, 20 kg came" into 20 kg. With an unknown previous
        # level or a different unit the arrival is the best estimate we have.
        if quantity is not None:
            estimated_qty = restocked_qty(previous_qty, current.get("qty_unit") if current else None, quantity, unit)
        status = _status_from_qty(estimated_qty, low_stock_threshold)
        last_restock_date = event_timestamp
        last_restock_qty = estimated_qty
        estimated_days_remaining = _estimate_days_remaining(estimated_qty, avg_daily_consumption)
        if estimated_qty is None or estimated_qty > low_stock_threshold:
            last_low_stock_alert_at = None
            last_low_stock_alert_qty = None
    elif event_type == "sale":
        last_sale_date = event_timestamp
        if quantity is not None and estimated_qty is not None:
            estimated_qty = max(estimated_qty - quantity, 0.0)
        elif quantity is not None and estimated_qty is None:
            # Sale for an item with no prior stock record - treat as stockout
            estimated_qty = 0.0
        status = _status_from_qty(estimated_qty, low_stock_threshold)
        if estimated_qty == 0:
            last_stockout_date = event_timestamp
        avg_daily_consumption = _calculate_avg_daily_consumption(
            current_qty=estimated_qty,
            last_restock_qty=last_restock_qty,
            last_restock_date=last_restock_date,
            event_timestamp=event_timestamp,
            fallback_avg=avg_daily_consumption,
        )
        estimated_days_remaining = _estimate_days_remaining(estimated_qty, avg_daily_consumption)
    elif event_type == "price_change":
        status = status or "unknown"

    avg_purchase_price = _merge_average_price(avg_purchase_price, price)

    cur.execute(
        """
        INSERT INTO inventory_state (
            store_id, item_normalised, status, estimated_qty, qty_unit, last_restock_date,
            last_restock_qty, last_stockout_date, last_sale_date, avg_daily_consumption,
            estimated_days_remaining, last_purchase_price, avg_purchase_price,
            low_stock_threshold, last_low_stock_alert_at, last_low_stock_alert_qty,
            last_event_id, last_updated
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (store_id, item_normalised) DO UPDATE SET
            status = EXCLUDED.status,
            estimated_qty = EXCLUDED.estimated_qty,
            qty_unit = COALESCE(EXCLUDED.qty_unit, inventory_state.qty_unit),
            last_restock_date = COALESCE(EXCLUDED.last_restock_date, inventory_state.last_restock_date),
            last_restock_qty = COALESCE(EXCLUDED.last_restock_qty, inventory_state.last_restock_qty),
            last_stockout_date = COALESCE(EXCLUDED.last_stockout_date, inventory_state.last_stockout_date),
            last_sale_date = COALESCE(EXCLUDED.last_sale_date, inventory_state.last_sale_date),
            avg_daily_consumption = COALESCE(EXCLUDED.avg_daily_consumption, inventory_state.avg_daily_consumption),
            estimated_days_remaining = COALESCE(EXCLUDED.estimated_days_remaining, inventory_state.estimated_days_remaining),
            last_purchase_price = COALESCE(EXCLUDED.last_purchase_price, inventory_state.last_purchase_price),
            avg_purchase_price = COALESCE(EXCLUDED.avg_purchase_price, inventory_state.avg_purchase_price),
            low_stock_threshold = COALESCE(EXCLUDED.low_stock_threshold, inventory_state.low_stock_threshold),
            last_low_stock_alert_at = EXCLUDED.last_low_stock_alert_at,
            last_low_stock_alert_qty = EXCLUDED.last_low_stock_alert_qty,
            last_event_id = EXCLUDED.last_event_id,
            last_updated = EXCLUDED.last_updated
        """,
        (
            store_id,
            item_id,
            status,
            estimated_qty,
            qty_unit,
            last_restock_date,
            last_restock_qty,
            last_stockout_date,
            last_sale_date,
            avg_daily_consumption,
            estimated_days_remaining,
            last_purchase_price,
            avg_purchase_price,
            low_stock_threshold,
            last_low_stock_alert_at,
            last_low_stock_alert_qty,
            event_id,
            event_timestamp,
        ),
    )


def restocked_qty(previous_qty: float | None, previous_unit: str | None, quantity: float, unit: str | None) -> float:
    """Stock after a restock. Shared by the projection and the confirmation
    preview so "5 + 20 = 25 kg" always matches what gets saved."""
    same_unit = not unit or not previous_unit or unit == previous_unit
    return previous_qty + quantity if previous_qty is not None and same_unit else quantity


def query_stock_levels(store_id: str, item_ids: list[str]) -> dict[str, dict[str, Any]]:
    """{item_id: {"estimated_qty", "qty_unit"}} for the given items in one query."""
    if not item_ids:
        return {}
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT item_normalised, estimated_qty, qty_unit
                FROM inventory_state
                WHERE store_id = %s AND item_normalised = ANY(%s)
                """,
                (store_id, list(item_ids)),
            )
            return {row["item_normalised"]: row for row in cur.fetchall()}
    finally:
        _release(conn)


def _upsert_udhaar_state(*, cur, store_id: str, event_id: str, event_type: str, extracted_data: dict[str, Any], event_timestamp):
    customer_name = (extracted_data.get("party_name") or extracted_data.get("customer_name") or "").strip()
    amount = _to_float(extracted_data.get("total_amount"))
    if not customer_name or amount is None:
        return
    transaction_type = "given" if event_type == "udhaar_given" else "collected"
    delta = amount if transaction_type == "given" else -amount
    # "Ravi" and "ravi" are the same customer. Reuse the stored spelling so the
    # UNIQUE(store_id, customer_name) upsert hits the existing ledger row
    # instead of opening a second one with a negative balance.
    customer_name = " ".join(customer_name.split())
    cur.execute(
        "SELECT customer_name FROM udhaar WHERE store_id = %s AND lower(customer_name) = lower(%s) LIMIT 1",
        (store_id, customer_name),
    )
    existing = cur.fetchone()
    if existing:
        customer_name = existing["customer_name"]

    cur.execute(
        """
        INSERT INTO udhaar (
            store_id, customer_name, balance, last_transaction_date, last_transaction_type, last_transaction_amount, last_event_id, updated_at
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (store_id, customer_name) DO UPDATE SET
            balance = udhaar.balance + EXCLUDED.balance,
            last_transaction_date = EXCLUDED.last_transaction_date,
            last_transaction_type = EXCLUDED.last_transaction_type,
            last_transaction_amount = EXCLUDED.last_transaction_amount,
            last_event_id = EXCLUDED.last_event_id,
            updated_at = EXCLUDED.updated_at
        """,
        (store_id, customer_name, delta, event_timestamp, transaction_type, amount, event_id, event_timestamp),
    )


def _get_inventory_row(cur, store_id: str, item_id: str, *, for_update: bool = False) -> dict[str, Any] | None:
    sql = """
        SELECT estimated_qty, qty_unit, status, last_restock_date, last_restock_qty, last_stockout_date,
               last_sale_date, avg_daily_consumption, estimated_days_remaining, last_purchase_price,
               avg_purchase_price, low_stock_threshold, last_low_stock_alert_at, last_low_stock_alert_qty
        FROM inventory_state
        WHERE store_id = %s AND item_normalised = %s
    """
    if for_update:
        sql += " FOR UPDATE"
    cur.execute(sql, (store_id, item_id))
    return cur.fetchone()


def _calculate_avg_daily_consumption(*, current_qty: float | None, last_restock_qty: float | None, last_restock_date, event_timestamp, fallback_avg: float | None) -> float | None:
    if current_qty is None or last_restock_qty is None or not last_restock_date:
        return fallback_avg
    consumed_since_restock = max(last_restock_qty - current_qty, 0.0)
    elapsed = event_timestamp - last_restock_date
    elapsed_days = max(elapsed.total_seconds() / 86400, 1 / 24)
    if consumed_since_restock <= 0:
        return fallback_avg
    observed_avg = consumed_since_restock / elapsed_days
    if fallback_avg is None:
        return observed_avg
    return (fallback_avg + observed_avg) / 2


def _estimate_days_remaining(estimated_qty: float | None, avg_daily_consumption: float | None) -> int | None:
    if estimated_qty is None or avg_daily_consumption is None or avg_daily_consumption <= 0:
        return None
    return max(0, math.ceil(estimated_qty / avg_daily_consumption))


def _status_from_qty(estimated_qty: float | None, low_stock_threshold: float) -> str:
    if estimated_qty is None:
        return "unknown"
    if estimated_qty <= 0:
        return "stockout"
    if estimated_qty <= low_stock_threshold:
        return "low_stock"
    return "in_stock"


def _merge_average_price(previous_avg, new_price):
    previous_avg = _to_float(previous_avg)
    new_price = _to_float(new_price)
    if new_price is None:
        return previous_avg
    if previous_avg is None:
        return new_price
    return (previous_avg + new_price) / 2


def _to_float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _to_positive_float(value: Any) -> float | None:
    """Parse value as float, returning None for negatives (invalid business data)."""
    result = _to_float(value)
    if result is not None and result < 0:
        return None
    return result


def query_inventory(store_id: str) -> list[dict[str, Any]]:
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT item_normalised, status, estimated_qty, qty_unit, last_restock_date, last_updated,
                       avg_daily_consumption, estimated_days_remaining, low_stock_threshold
                FROM inventory_state
                WHERE store_id = %s
                ORDER BY CASE status WHEN 'stockout' THEN 1 WHEN 'low_stock' THEN 2 WHEN 'in_stock' THEN 3 ELSE 4 END, last_updated DESC
                """,
                (store_id,),
            )
            return cur.fetchall()
    finally:
        _release(conn)


def query_udhaar(store_id: str) -> list[dict[str, Any]]:
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT customer_name, balance, last_transaction_date, last_transaction_type, last_transaction_amount
                FROM udhaar
                WHERE store_id = %s AND balance != 0
                ORDER BY balance DESC
                """,
                (store_id,),
            )
            return cur.fetchall()
    finally:
        _release(conn)


def query_low_stock_alert_candidates(store_id: str | None = None) -> list[dict[str, Any]]:
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            sql = """
                SELECT store_id, item_normalised, estimated_qty, qty_unit, avg_daily_consumption,
                       estimated_days_remaining, low_stock_threshold, last_low_stock_alert_at,
                       last_low_stock_alert_qty, last_updated
                FROM inventory_state
                WHERE estimated_qty IS NOT NULL
                  AND status IN ('in_stock', 'low_stock', 'stockout')
                  AND (
                        estimated_qty <= COALESCE(low_stock_threshold, %s)
                        OR (
                            estimated_days_remaining IS NOT NULL
                            AND estimated_days_remaining <= %s
                            AND avg_daily_consumption IS NOT NULL
                            AND avg_daily_consumption > 0
                        )
                  )
            """
            params: list[Any] = [LOW_STOCK_THRESHOLD_QTY, LOW_STOCK_ALERT_DAYS]
            if store_id:
                sql += " AND store_id = %s"
                params.append(store_id)
            sql += " ORDER BY last_updated DESC"
            cur.execute(sql, params)
            rows = cur.fetchall()
            cutoff = timedelta(hours=LOW_STOCK_ALERT_COOLDOWN_HOURS)
            filtered = []
            now = datetime.now(timezone.utc)
            for row in rows:
                last_alert_at = row.get("last_low_stock_alert_at")
                last_alert_qty = _to_float(row.get("last_low_stock_alert_qty"))
                estimated_qty = _to_float(row.get("estimated_qty"))
                if last_alert_at and now - last_alert_at < cutoff:
                    if last_alert_qty is not None and estimated_qty is not None and estimated_qty >= last_alert_qty:
                        continue
                    if last_alert_qty is None:
                        continue
                filtered.append(row)
            return filtered
    finally:
        _release(conn)


def query_fragmented_inventory_items(store_id: str | None = None) -> list[dict[str, Any]]:
    """Flag inventory_state rows whose item_normalised never resolved to a real
    catalog entry - get_category()/get_brand_owner() default to 'other'/None
    for any id absent from ITEM_CATALOG (see item_normalizer.get_category,
    the only place category='other' is ever produced). These are the likely
    artifacts of the pre-fix normalize_item() bug, which minted raw,
    unrecognized text as a fake canonical_id instead of asking for
    clarification - each one is a probable duplicate line item silently
    fragmenting a store owner's real inventory.

    category/brand_owner aren't persisted columns on inventory_state, so this
    filters in Python against the catalog rather than in SQL.
    """
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            sql = """
                SELECT store_id, item_normalised, estimated_qty, qty_unit, status, last_updated
                FROM inventory_state
            """
            params: list[Any] = []
            if store_id:
                sql += " WHERE store_id = %s"
                params.append(store_id)
            sql += " ORDER BY store_id, last_updated DESC"
            cur.execute(sql, params)
            rows = cur.fetchall()
    finally:
        _release(conn)

    return [
        row for row in rows
        if get_category(row["item_normalised"]) == "other" and get_brand_owner(row["item_normalised"]) is None
    ]


def mark_low_stock_alert_sent(store_id: str, item_normalised: str, estimated_qty: float | None):
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE inventory_state
                SET last_low_stock_alert_at = now(),
                    last_low_stock_alert_qty = %s,
                    last_updated = last_updated
                WHERE store_id = %s AND item_normalised = %s
                """,
                (estimated_qty, store_id, item_normalised),
            )
        conn.commit()
    finally:
        _release(conn)


def query_store_last_language(store_id: str) -> str | None:
    conn = None
    try:
        conn = get_connection()
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT language
                FROM events
                WHERE store_id = %s AND language IS NOT NULL AND language != ''
                ORDER BY timestamp DESC
                LIMIT 1
                """,
                (store_id,),
            )
            row = cur.fetchone()
            return row["language"] if row else None
    except Exception as exc:
        logger.error("Last-language lookup failed for %s: %s", store_id, exc)
        return None
    finally:
        if conn is not None:
            _release(conn)



def log_loan_consent_click(store_id: str, source: str, button_id: str, metadata: dict[str, Any] | None = None):
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO loan_consent_clicks (store_id, source, button_id, metadata)
                VALUES (%s, %s, %s, %s::jsonb)
                """,
                (store_id, source, button_id, _json_dumps(metadata)),
            )
        conn.commit()
    finally:
        _release(conn)


def _create_rate_limit_table(cur):
    cur.execute("""
        CREATE TABLE IF NOT EXISTS rate_limit_log (
            id BIGSERIAL PRIMARY KEY,
            phone_number TEXT NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        );
        CREATE INDEX IF NOT EXISTS idx_rate_limit_phone_time
            ON rate_limit_log (phone_number, created_at);
    """)


def check_and_increment_rate_limit(phone_number: str, max_requests: int, window_seconds: int) -> bool:
    """Return True if the request is allowed (under limit), False if rate-limited.

    One statement: record this request, prune this phone's expired rows and
    count the window. The CTE's INSERT is not visible to the outer SELECT
    (same snapshot), hence the + 1.

    Fails open on DB error: if the database is down the message cannot be
    processed anyway, and failing closed would answer every owner with a
    rate-limit message during a transient blip.
    """
    conn = None
    try:
        conn = get_connection()
        with conn.cursor() as cur:
            cur.execute(
                """
                WITH cutoff AS (SELECT now() - make_interval(secs => %(window)s) AS at),
                     ins AS (INSERT INTO rate_limit_log (phone_number) VALUES (%(phone)s)),
                     del AS (DELETE FROM rate_limit_log WHERE phone_number = %(phone)s AND created_at < (SELECT at FROM cutoff))
                SELECT COUNT(*) + 1 AS cnt FROM rate_limit_log
                WHERE phone_number = %(phone)s AND created_at >= (SELECT at FROM cutoff)
                """,
                {"phone": phone_number, "window": window_seconds},
            )
            return cur.fetchone()["cnt"] <= max_requests
    except Exception as exc:
        logger.error("Rate limit DB error (failing open): %s", exc)
        return True
    finally:
        if conn is not None:
            _release(conn)


def query_daily_sales(store_id: str, item_ids: list[str], days_back: int = 90) -> dict[str, list[dict]]:
    """Daily sold quantity per item: {item_id: [{ds: date-str, y: float}, ...]}."""
    if not item_ids:
        return {}
    cutoff = datetime.now(timezone.utc) - timedelta(days=days_back)
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    COALESCE(item->>'canonical_id', item->>'item_normalised', item->>'name') AS item_id,
                    ("timestamp" AT TIME ZONE 'Asia/Kolkata')::date AS sale_date,
                    SUM(
                        CASE
                            WHEN (item->>'quantity') ~ '^[0-9]+(\\.[0-9]+)?$'
                            THEN (item->>'quantity')::float
                            ELSE 0
                        END
                    ) AS total_qty
                FROM events,
                     jsonb_array_elements(extracted_data->'items') AS item
                WHERE store_id = %s
                  AND event_type = 'sale'
                  AND "timestamp" >= %s
                  AND COALESCE(item->>'canonical_id', item->>'item_normalised', item->>'name') = ANY(%s)
                GROUP BY 1, 2
                ORDER BY 1, 2
                """,
                (store_id, cutoff, list(item_ids)),
            )
            sales: dict[str, list[dict]] = {}
            for row in cur.fetchall():
                sales.setdefault(row["item_id"], []).append({"ds": str(row["sale_date"]), "y": float(row["total_qty"])})
            return sales
    finally:
        _release(conn)


def ping_db() -> bool:
    """Return True if the database is reachable, False otherwise."""
    conn = None
    try:
        conn = get_connection()
        with conn.cursor() as cur:
            cur.execute("SELECT 1")
        return True
    except Exception:
        return False
    finally:
        if conn is not None:
            _release(conn)


def _json_dumps(value: dict[str, Any] | None) -> str:
    return json.dumps(value or {}, ensure_ascii=False)

