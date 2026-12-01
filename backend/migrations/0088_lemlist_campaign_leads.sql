-- Who is in which Lemlist campaign, read from Lemlist (GET only), so a lead that is in a campaign but not yet emailed, or sits in a
-- paused or draft campaign, is visible on the person, the People list and the company. The activity feed only knew people once an
-- email had gone out. One row per campaign and address; refreshed by the hourly Lemlist sync at most every six hours.
--
-- A new table and indexes only: nothing existing is rewritten. Safe to re-run. Reversible by dropping the table.

CREATE TABLE IF NOT EXISTS lemlist_campaign_leads (
  id bigserial PRIMARY KEY,
  campaign_id text NOT NULL,
  campaign_name text,
  campaign_status text,                      -- running | paused | draft | ended | errors, as Lemlist lists the campaign
  email text NOT NULL,
  person_id uuid REFERENCES people(id) ON DELETE SET NULL,
  lemlist_lead_id text,
  lemlist_contact_id text,
  state text,                                -- Lemlist's lastState (imported, scanned, emailsSent, emailsOpened, emailsReplied, emailsBounced, ...)
  status text,                               -- Lemlist's lead status (review, inProgress, paused, done, interested, ...)
  is_paused boolean NOT NULL DEFAULT false,
  first_name text,
  last_name text,
  job_title text,
  company_name text,
  added_at timestamptz,                      -- when the lead was added to the campaign (Lemlist's createdAt), when Lemlist gives it
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  last_seen_at timestamptz NOT NULL DEFAULT now(),  -- the last refresh that still found the lead in the campaign
  removed_at timestamptz                     -- the lead was no longer in the campaign at a full refresh (NULL: still there)
);
CREATE UNIQUE INDEX IF NOT EXISTS lemlist_campaign_leads_uniq ON lemlist_campaign_leads (campaign_id, lower(email));
CREATE INDEX IF NOT EXISTS lemlist_campaign_leads_person_idx ON lemlist_campaign_leads (person_id) WHERE person_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS lemlist_campaign_leads_unlinked_idx ON lemlist_campaign_leads (lower(email)) WHERE person_id IS NULL;
-- relinking activities that arrived before their person: the unlinked rows only
CREATE INDEX IF NOT EXISTS lemlist_activities_unlinked_idx ON lemlist_activities (lower(email)) WHERE person_id IS NULL;

DO $$
BEGIN
  EXECUTE 'ALTER TABLE public.lemlist_campaign_leads ENABLE ROW LEVEL SECURITY';
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN EXECUTE 'REVOKE ALL ON public.lemlist_campaign_leads FROM anon'; END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN EXECUTE 'REVOKE ALL ON public.lemlist_campaign_leads FROM authenticated'; END IF;
END $$;
