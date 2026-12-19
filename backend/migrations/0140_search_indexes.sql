-- One search across everything (GET /api/search, ri/api/search.py). Search now also finds public tenders, relevant awarded contracts,
-- confirmed competitor moves and people by name (and offers close names when nothing matches). Each is matched the way accounts already are:
-- every word must appear, ignoring case and accents (ri_fold + LIKE), which a trigram index serves when it covers EXACTLY the expression the
-- query uses (TENDER_SEARCH_TEXT, MOVE_SEARCH_TEXT, AWARD_SEARCH_TEXT, PERSON_SEARCH_TEXT in search.py: change them together).
-- Accounts reuse organizations_search_fold_trgm (0094). pg_trgm lives in "public" locally and in "extensions" on Supabase (0008), so the
-- operator class is named with its schema, as in 0094.
-- Plain CREATE INDEX: migrations run inside one transaction (ri/migrate.py), so CONCURRENTLY is not possible. The tables are small next to
-- events and source_documents; lock_timeout stops the migration cleanly instead of queueing writers behind a long worker transaction.
-- Re-runnable (IF NOT EXISTS everywhere). No data changes.
-- Rollback: DROP INDEX IF EXISTS procurement_notices_search_fold_trgm; DROP INDEX IF EXISTS competitor_moves_search_fold_trgm;
--   DROP INDEX IF EXISTS awarded_contracts_search_fold_trgm; DROP INDEX IF EXISTS people_name_fold_trgm;
SET LOCAL lock_timeout = '30s';

CREATE EXTENSION IF NOT EXISTS pg_trgm;

DO $$
DECLARE ns text;
BEGIN
  SELECT n.nspname INTO ns FROM pg_extension e JOIN pg_namespace n ON n.oid = e.extnamespace WHERE e.extname = 'pg_trgm';
  IF ns IS NULL THEN
    RAISE NOTICE 'pg_trgm not installed; skipping trigram search indexes';
    RETURN;
  END IF;
  EXECUTE format('CREATE INDEX IF NOT EXISTS procurement_notices_search_fold_trgm ON public.procurement_notices USING gin '
                 '(public.ri_fold(coalesce(title, '''') || '' '' || coalesce(buyer_name, '''') || '' '' || coalesce(notice_id, '''') || '' '' '
                 '|| coalesce(summary->>''title_en'', '''') || '' '' || coalesce(summary->>''title_pl'', '''')) %I.gin_trgm_ops)', ns);
  EXECUTE format('CREATE INDEX IF NOT EXISTS competitor_moves_search_fold_trgm ON public.competitor_moves USING gin '
                 '(public.ri_fold(headline || '' '' || coalesce(detail, '''') || '' '' || coalesce(so_what, '''')) %I.gin_trgm_ops)', ns);
  EXECUTE format('CREATE INDEX IF NOT EXISTS awarded_contracts_search_fold_trgm ON public.awarded_contracts USING gin '
                 '(public.ri_fold(coalesce(title, '''') || '' '' || coalesce(buyer_name, '''')) %I.gin_trgm_ops) WHERE relevant', ns);
  EXECUTE format('CREATE INDEX IF NOT EXISTS people_name_fold_trgm ON public.people USING gin '
                 '(public.ri_fold(coalesce(full_name, '''')) %I.gin_trgm_ops)', ns);
END $$;
