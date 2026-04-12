-- Migration 001: Fix event_type CHECK constraint and add stores table
-- Run once against your Supabase PostgreSQL database.
-- Safe to inspect before running; not idempotent on the ADD CONSTRAINT step,
-- but the DO block makes it safe to run on databases that already have
-- any variant of the constraint.

-- ─────────────────────────────────────────────────────────────────────────────
-- STEP 1: Fix the events.event_type CHECK constraint.
--
-- Databases created before stock_query and udhaar_query were added to
-- EVENT_TYPES will have an outdated constraint that rejects inserts with
-- those values, causing silent crashes.  This DO block finds the constraint
-- by content (not by name, since auto-generated names vary), drops it,
-- then re-adds it with all current valid values.
-- ─────────────────────────────────────────────────────────────────────────────

DO $$
DECLARE
    v_constraint_name text;
BEGIN
    SELECT con.conname INTO v_constraint_name
    FROM pg_constraint con
    JOIN pg_class rel ON rel.oid = con.conrelid
    JOIN pg_namespace nsp ON nsp.oid = rel.relnamespace
    WHERE rel.relname = 'events'
      AND nsp.nspname = 'public'
      AND con.contype = 'c'
      AND pg_get_constraintdef(con.oid) LIKE '%event_type%'
    LIMIT 1;

    IF v_constraint_name IS NOT NULL THEN
        EXECUTE format('ALTER TABLE events DROP CONSTRAINT %I', v_constraint_name);
        RAISE NOTICE 'Dropped old constraint: %', v_constraint_name;
    END IF;

    ALTER TABLE events ADD CONSTRAINT events_event_type_check CHECK (event_type IN (
        'stockout',
        'restock',
        'sale',
        'udhaar_given',
        'udhaar_collected',
        'low_stock',
        'price_change',
        'traffic_signal',
        'supplier_info',
        'stock_query',
        'udhaar_query',
        'unknown'
    ));

    RAISE NOTICE 'Added updated constraint: events_event_type_check';
END $$;

-- ─────────────────────────────────────────────────────────────────────────────
-- STEP 2: Create the stores table (Phase 1).
--
-- store_id = whatsapp_number (phone number) for Phase 1.
-- No FK constraints back from events/inventory_state/udhaar intentionally —
-- this avoids breaking existing rows and keeps Phase 1 simple.
-- ─────────────────────────────────────────────────────────────────────────────

CREATE TABLE IF NOT EXISTS stores (
    store_id       TEXT PRIMARY KEY,
    whatsapp_number TEXT NOT NULL,
    store_name     VARCHAR(200),
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    is_active      BOOLEAN     NOT NULL DEFAULT TRUE,
    CONSTRAINT stores_whatsapp_number_unique UNIQUE (whatsapp_number)
);

CREATE INDEX IF NOT EXISTS idx_stores_whatsapp_number ON stores (whatsapp_number);
