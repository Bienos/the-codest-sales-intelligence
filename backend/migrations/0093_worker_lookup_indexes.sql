-- Two lookups the worker and the pages repeat all day had no index, so each one read its whole table on a small, shared database
-- (pg_stat_statements on 1 Dec 2026):
--
-- * events by tender notice id (ri.events.structured "notices with no event yet", ri.findings and the Buying signals tenders,
--   ri.opportunity.model, ri.identity.account_match): about 1.3 s a call, over a thousand calls;
-- * the newest workbook row (ri.freshness "workbooks"): about 1 s a call, a sequential read of the 26 MB staging table each time.
--
-- Every second spent there is CPU the people using the app do not get. Additive: plain indexes on small tables (about 16,000 events and
-- 20,000 staging rows), built in well under a second. Safe to re-run.

CREATE INDEX IF NOT EXISTS events_notice_id_idx ON events ((attrs->>'notice_id'));
CREATE INDEX IF NOT EXISTS staging_sheet_rows_observed_idx ON staging_sheet_rows (observed_at);
