-- Other addresses a person writes from. A prospect may answer a campaign from a different address than the one we wrote to (a formal-name
-- alias, a personal address, a nickname); Lemlist still tags the reply with the same contact id. The app records the address here when it
-- links such an activity to the person, so later mail from that address resolves straight to them instead of creating a second, empty person.
--
-- A new table and indexes only: nothing existing is rewritten. Safe to re-run. Reversible by dropping the table and the indexes.
-- people.work_email stays the one address we write to; this table never replaces it.

CREATE TABLE IF NOT EXISTS person_emails (
  person_id uuid NOT NULL REFERENCES people(id) ON DELETE CASCADE,
  email text NOT NULL,
  source text NOT NULL DEFAULT 'lemlist',          -- where the address was seen: lemlist | merge
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (person_id, email)
);
-- one address belongs to one person
CREATE UNIQUE INDEX IF NOT EXISTS person_emails_email_uniq ON person_emails (lower(email));

-- finding the person an activity belongs to by Lemlist's contact id or lead id
CREATE INDEX IF NOT EXISTS lemlist_activities_contact_idx ON lemlist_activities (lemlist_contact_id) WHERE lemlist_contact_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS lemlist_activities_lead_idx ON lemlist_activities (lemlist_lead_id) WHERE lemlist_lead_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS lemlist_campaign_leads_contact_idx ON lemlist_campaign_leads (lemlist_contact_id) WHERE lemlist_contact_id IS NOT NULL;

DO $$
BEGIN
  EXECUTE 'ALTER TABLE public.person_emails ENABLE ROW LEVEL SECURITY';
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN EXECUTE 'REVOKE ALL ON public.person_emails FROM anon'; END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN EXECUTE 'REVOKE ALL ON public.person_emails FROM authenticated'; END IF;
END $$;
