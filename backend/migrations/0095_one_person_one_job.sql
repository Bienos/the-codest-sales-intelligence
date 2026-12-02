-- One human, one record; one current job per person per company. Until now only application code (look up, then insert) kept people and
-- their jobs from doubling, and the shared database had (2 Dec 2026) 82 people with two current jobs at the same company and 12 LinkedIn
-- profiles on more than one person record.
--
-- Jobs: the workbook import treated a row with another title as another job (fixed in sheets/reconcile.py). The two rows are folded here
-- into one: the verified one, else the one with a title, else the newest; what the other knew (lane, evidence, source row, start date)
-- fills its gaps. Every folded row is kept, as it was, in employment_merged, so nothing is lost and it can always be found.
--
-- People: folding two person records moves rows in sixteen tables, which ri.people_merge does (and tests). `python -m ri.cli migrate` runs
-- it right after this file (ri.people_merge.one_record_per_profile) and then creates people_linkedin_key_uq. The index is created here
-- already when there is nothing to fold (a new database).

CREATE TABLE IF NOT EXISTS employment_merged (
  id               uuid PRIMARY KEY,                       -- the folded row's own id
  kept_id          uuid,                                   -- the employment row it was folded into; NULL when it went with a folded person record
  person_id        uuid NOT NULL,
  organization_id  uuid NOT NULL,
  title            text,
  buyer_lane       text,
  valid_from       date,
  valid_to         date,
  verification_status text,
  evidence_url     text,
  source_link_id   uuid,
  observed_at      timestamptz,
  merged_at        timestamptz NOT NULL DEFAULT now(),
  reason           text NOT NULL
);
CREATE INDEX IF NOT EXISTS employment_merged_person_idx ON employment_merged (person_id);

WITH ranked AS (
  SELECT e.*, first_value(e.id) OVER w AS keep_id, row_number() OVER w AS rn
  FROM employment e WHERE e.valid_to IS NULL
  WINDOW w AS (PARTITION BY e.person_id, e.organization_id
               ORDER BY (e.verification_status = 'verified') DESC, (btrim(coalesce(e.title, '')) <> '') DESC, e.observed_at DESC, e.id)
), dropped AS (
  SELECT * FROM ranked WHERE rn > 1
), archived AS (
  INSERT INTO employment_merged (id, kept_id, person_id, organization_id, title, buyer_lane, valid_from, valid_to, verification_status, evidence_url,
                                 source_link_id, observed_at, reason)
  SELECT id, keep_id, person_id, organization_id, title, buyer_lane, valid_from, valid_to, verification_status, evidence_url, source_link_id, observed_at,
         'second current job at the same company'
  FROM dropped ON CONFLICT (id) DO NOTHING RETURNING id
), filled AS (
  UPDATE employment k SET
    title          = coalesce(nullif(btrim(k.title), ''), d.title),
    buyer_lane     = coalesce(k.buyer_lane, d.buyer_lane),
    evidence_url   = coalesce(k.evidence_url, d.evidence_url),
    source_link_id = coalesce(k.source_link_id, d.source_link_id),
    valid_from     = least(k.valid_from, d.valid_from)
  FROM (SELECT DISTINCT ON (keep_id) * FROM dropped ORDER BY keep_id, rn) d
  WHERE k.id = d.keep_id
  RETURNING k.id
)
DELETE FROM employment e USING dropped d, archived a WHERE e.id = d.id AND a.id = d.id;

CREATE UNIQUE INDEX IF NOT EXISTS employment_one_current_job_uq ON employment (person_id, organization_id) WHERE valid_to IS NULL;

-- The identity of a LinkedIn profile: '/in/<handle>' in lower case, whatever the scheme, subdomain (uk., de.), trailing slash or tracking
-- parameters. NULL for anything that is not a personal profile (a company page is not a person). Python twin: ri.people.linkedin_key.
CREATE OR REPLACE FUNCTION ri_linkedin_key(url text) RETURNS text LANGUAGE sql IMMUTABLE PARALLEL SAFE AS $$
  SELECT CASE WHEN url ~* '^\s*(https?://)?([a-z0-9-]+\.)*linkedin\.com/in/[^/?#\s]+'
              THEN lower(substring(btrim(url) FROM '(?i)linkedin\.com(/in/[^/?#\s]+)'))
         END
$$;

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM people WHERE erased_at IS NULL AND ri_linkedin_key(linkedin_url) IS NOT NULL
                 GROUP BY ri_linkedin_key(linkedin_url) HAVING count(*) > 1) THEN
    CREATE UNIQUE INDEX IF NOT EXISTS people_linkedin_key_uq ON people (ri_linkedin_key(linkedin_url))
      WHERE erased_at IS NULL AND ri_linkedin_key(linkedin_url) IS NOT NULL;
  ELSE
    RAISE NOTICE 'people share a LinkedIn profile; ri.cli migrate folds them and then creates people_linkedin_key_uq';
  END IF;
END $$;

DO $$
BEGIN
  EXECUTE 'ALTER TABLE public.employment_merged ENABLE ROW LEVEL SECURITY';
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN EXECUTE 'REVOKE ALL ON public.employment_merged FROM anon'; END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN EXECUTE 'REVOKE ALL ON public.employment_merged FROM authenticated'; END IF;
END $$;
