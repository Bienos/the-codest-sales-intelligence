-- CI v3 Phase 6.1: is a competitor's case study still listed on its site?
-- last_listed_at: the last sitemap read that listed the page. delisted_at: the first complete sitemap read that no longer listed it
-- (cleared when it is listed again). A page that is no longer listed does NOT mean the work or the client relationship ended; it only
-- says the firm stopped showing it. NULL in both: not checked since this migration (unknown).
-- Rollback: ALTER TABLE competitor_cases DROP COLUMN IF EXISTS last_listed_at, DROP COLUMN IF EXISTS delisted_at;

ALTER TABLE competitor_cases ADD COLUMN IF NOT EXISTS last_listed_at timestamptz;
ALTER TABLE competitor_cases ADD COLUMN IF NOT EXISTS delisted_at timestamptz;
