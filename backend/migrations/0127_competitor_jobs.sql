-- Competitor hiring (docs/implementation/competitive-intelligence-v3-plan.md, Phase 3). A competitor's own job board is read with the same
-- ATS readers as the account scan (sources/ats.py, ats_more.py) and stored in the same job table, one row per advert with its native id,
-- posted date and first/last seen. Two additions:
--
-- * competitor_key: which tracked competitor a row belongs to. Competitor rows carry no organization_id of their own, so the account hiring
--   signals (signals/hiring.py reads organization_id IS NOT NULL) never fire on a rival's board.
-- * missed_scans: complete listings in a row an open advert has been missing from. The account boards close an advert at the first miss
--   (close_after 1, unchanged); competitor boards close it at the second, so one bad listing never closes a firm's adverts. A row seen again
--   goes back to 0.
--
-- Additive: older code ignores both columns (missed_scans defaults to 0), so a code rollback needs no schema change. The foreign key and the
-- check are added NOT VALID and validated afterwards, so the table is not locked against writes while existing rows are checked.
SET LOCAL lock_timeout = '15s';

ALTER TABLE job_postings ADD COLUMN IF NOT EXISTS competitor_key text;
ALTER TABLE job_postings ADD COLUMN IF NOT EXISTS missed_scans smallint NOT NULL DEFAULT 0;

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'job_postings_competitor_key_fkey') THEN
    ALTER TABLE job_postings ADD CONSTRAINT job_postings_competitor_key_fkey
      FOREIGN KEY (competitor_key) REFERENCES competitors(key) ON DELETE SET NULL NOT VALID;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'job_postings_missed_scans_check') THEN
    ALTER TABLE job_postings ADD CONSTRAINT job_postings_missed_scans_check CHECK (missed_scans >= 0) NOT VALID;
  END IF;
END $$;
ALTER TABLE job_postings VALIDATE CONSTRAINT job_postings_competitor_key_fkey;
ALTER TABLE job_postings VALIDATE CONSTRAINT job_postings_missed_scans_check;

CREATE INDEX IF NOT EXISTS job_postings_competitor_idx ON job_postings (competitor_key, open_status) WHERE competitor_key IS NOT NULL;
