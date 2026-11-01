-- Migration 002: Security hardening + FK index coverage
--
-- 1. Revoke EXECUTE on rls_auto_enable() from PostgREST roles.
--    The function is a SECURITY DEFINER event-trigger callback. By default
--    Supabase grants EXECUTE to PUBLIC, anon, authenticated, and service_role.
--    Outside of event-trigger context the function is effectively a no-op
--    (pg_event_trigger_ddl_commands() returns empty), but exposing any
--    SECURITY DEFINER function to the anon role is a poor posture.
--
-- 2. Add covering indexes on FK columns that the linter flagged.
--    Zero rows today; cheap to add now and avoids seq-scans on cascading
--    lookups once events table grows.
--
-- Idempotent - safe to re-run.

REVOKE EXECUTE ON FUNCTION public.rls_auto_enable() FROM PUBLIC, anon, authenticated;

CREATE INDEX IF NOT EXISTS idx_inventory_state_last_event_id
  ON public.inventory_state (last_event_id);

CREATE INDEX IF NOT EXISTS idx_udhaar_last_event_id
  ON public.udhaar (last_event_id);
