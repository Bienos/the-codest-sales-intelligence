-- "Check pages now" for a whole list (ri.api.leads, ri.sources.scan_rotation.NOW_KIND) queues up to 2,000 page checks under one
-- correlation id, and the Accounts page reads their progress every few seconds by that id. Without an index each read scans the whole
-- jobs table, which grows by about 1,600 rotation jobs a day now that every watched company is checked daily.
--
-- Additive: one partial index on a small table (about 3,000 rows on 1 Dec 2026, so building it takes milliseconds). Safe to re-run.

CREATE INDEX IF NOT EXISTS jobs_correlation_idx ON jobs (correlation_id, status) WHERE correlation_id IS NOT NULL;
