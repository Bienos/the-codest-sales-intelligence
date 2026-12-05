-- Pilot board with the graduation gate (build 4 of docs/playbooks-into-the-platform-2026-12-05.md).
--
-- 1. pilots: a pilot is registered before it starts: the hypothesis, the play and channel, the linked lemlist campaigns, the pool
--    (accounts and named people), the gate and the stop rule. From the start date the registration is locked: a later change needs a
--    reason and is kept in pilot_changes and the audit log. A manager records the verdict (graduate, rewrite once, drop). Graduating does
--    not switch on automatic sending.
-- 2. pilot_people: people named in the pool (for a warm pilot such as "champion moved", where nobody is in a lemlist campaign).
-- 3. pilot_weeks: one frozen row per Monday with the figures and the gate as they stood then, so the numbers a decision was made on never
--    move later.
-- 4. reply_labels: what a reply asks for (interested, not now, no, wrong person, out of office, unsure), set by a person now and by the
--    reply sorter later. A pilot counts a reply marked "interested" as positive, as well as lemlist's own interested flag.
--
-- Additive. Re-runnable.
SET LOCAL lock_timeout = '15s';

CREATE TABLE IF NOT EXISTS pilots (
  id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  name                text NOT NULL CHECK (length(btrim(name)) BETWEEN 1 AND 120),
  hypothesis          text NOT NULL CHECK (length(btrim(hypothesis)) BETWEEN 1 AND 2000),
  play_id             text,
  channel             text NOT NULL CHECK (channel IN ('email', 'linkedin', 'phone', 'mixed')),
  lemlist_campaign_ids text[] NOT NULL DEFAULT '{}',
  pool_org_ids        uuid[] NOT NULL DEFAULT '{}',
  pool_note           text,                       -- how the pool was chosen (the filter used), in words
  gate_type           text NOT NULL DEFAULT 'rates' CHECK (gate_type IN ('rates', 'meetings')),
  gate                jsonb NOT NULL CHECK (jsonb_typeof(gate) = 'object'),
  stop_rule           text,
  starts_on           date NOT NULL,
  spam_complaints     integer NOT NULL DEFAULT 0 CHECK (spam_complaints >= 0),   -- recorded by hand: lemlist does not report them
  verdict             text CHECK (verdict IN ('graduate', 'rewrite', 'drop')),
  verdict_note        text,
  verdict_by          text,
  verdict_at          timestamptz,
  created_by          text NOT NULL,
  created_at          timestamptz NOT NULL DEFAULT now(),
  updated_at          timestamptz NOT NULL DEFAULT now(),
  CHECK (verdict IS NULL OR (verdict_by IS NOT NULL AND verdict_at IS NOT NULL))
);

CREATE TABLE IF NOT EXISTS pilot_people (
  pilot_id   uuid NOT NULL REFERENCES pilots(id) ON DELETE CASCADE,
  person_id  uuid NOT NULL REFERENCES people(id) ON DELETE CASCADE,
  added_by   text NOT NULL,
  added_at   timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (pilot_id, person_id)
);
CREATE INDEX IF NOT EXISTS pilot_people_person_idx ON pilot_people (person_id);

CREATE TABLE IF NOT EXISTS pilot_changes (     -- changes to a registration after its start date, each with its reason
  id         bigserial PRIMARY KEY,
  pilot_id   uuid NOT NULL REFERENCES pilots(id) ON DELETE CASCADE,
  changed_by text NOT NULL,
  changed_at timestamptz NOT NULL DEFAULT now(),
  reason     text NOT NULL CHECK (length(btrim(reason)) > 0),
  before     jsonb NOT NULL,
  after      jsonb NOT NULL
);
CREATE INDEX IF NOT EXISTS pilot_changes_pilot_idx ON pilot_changes (pilot_id, changed_at);

CREATE TABLE IF NOT EXISTS pilot_weeks (
  pilot_id   uuid NOT NULL REFERENCES pilots(id) ON DELETE CASCADE,
  week_of    date NOT NULL,                      -- the Monday the row was taken (figures up to 00:00 UTC that day)
  figures    jsonb NOT NULL,
  gate       jsonb NOT NULL,
  taken_at   timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (pilot_id, week_of)
);
-- a frozen row is never changed or removed (the pilot's own deletion aside)
CREATE OR REPLACE FUNCTION pilot_weeks_frozen() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION 'pilot_weeks rows are frozen';
END $$;
DROP TRIGGER IF EXISTS pilot_weeks_frozen ON pilot_weeks;
CREATE TRIGGER pilot_weeks_frozen BEFORE UPDATE ON pilot_weeks FOR EACH ROW EXECUTE FUNCTION pilot_weeks_frozen();

CREATE TABLE IF NOT EXISTS reply_labels (
  activity_id text PRIMARY KEY REFERENCES lemlist_activities(id) ON DELETE CASCADE,
  person_id   uuid REFERENCES people(id) ON DELETE SET NULL,
  label       text NOT NULL CHECK (label IN ('interested', 'not_now', 'no', 'wrong_person', 'out_of_office', 'unsure')),
  source      text NOT NULL CHECK (source IN ('person', 'model')),
  set_by      text,
  set_at      timestamptz NOT NULL DEFAULT now(),
  revive_on   date,                              -- "not now": when to try again
  note        text
);
CREATE INDEX IF NOT EXISTS reply_labels_person_idx ON reply_labels (person_id);
CREATE INDEX IF NOT EXISTS lemlist_activities_campaign_type_idx ON lemlist_activities (campaign_id, type, happened_at);
