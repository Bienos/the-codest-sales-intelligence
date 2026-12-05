-- Meeting kit (build 9 of docs/playbooks-into-the-platform-2026-12-05.md; AI 10–11, GP 24).
--
-- One kit per planned meeting with a prospect: the readiness check before the technical team is booked (the problem, the buyer, the
-- attendees, an agenda shared in advance), the invite text with the agenda and the recording-consent note, the consent the attendees gave
-- for this meeting (asked each time, never assumed), and after the call two drafts from the meeting summary: a follow-up email and a
-- proposal outline, checked by the brand rules. Nothing here sends anything.
--
-- Erasing (or deleting) a person who attended removes what was said: the summary, the drafts and the consent note. The kit stays.
--
-- Additive. Re-runnable.
SET LOCAL lock_timeout = '15s';

CREATE TABLE IF NOT EXISTS meeting_kits (
  id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  organization_id  uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
  kind             text NOT NULL DEFAULT 'discovery' CHECK (kind IN ('discovery', 'technical', 'follow_up')),
  title            text NOT NULL CHECK (length(btrim(title)) BETWEEN 1 AND 160),
  planned_at       timestamptz,
  status           text NOT NULL DEFAULT 'planned' CHECK (status IN ('planned', 'held', 'cancelled')),
  owner            text NOT NULL,                                  -- who planned it (email)
  language         text NOT NULL DEFAULT 'en' CHECK (language IN ('en', 'de', 'pl')),
  problem          text CHECK (problem IS NULL OR length(problem) <= 1000),
  agenda           text CHECK (agenda IS NULL OR length(agenda) <= 2000),     -- one point a line
  agenda_shared_at timestamptz,                                    -- when the agenda went to the attendees
  consent          text NOT NULL DEFAULT 'not_asked' CHECK (consent IN ('not_asked', 'asked', 'agreed', 'declined')),
  consent_at       timestamptz,
  consent_by       text,
  consent_note     text CHECK (consent_note IS NULL OR length(consent_note) <= 500),
  meeting_key      text CHECK (meeting_key IS NULL OR length(meeting_key) <= 300),   -- the Bluedot meeting (contact_interactions.external_id without ':<person>')
  meeting_user_id  uuid REFERENCES users(id) ON DELETE SET NULL,  -- whose Bluedot connection delivered it
  summary          text CHECK (summary IS NULL OR length(summary) <= 20000),        -- what was said: from Bluedot, or pasted by the owner
  drafts_status    text NOT NULL DEFAULT 'none' CHECK (drafts_status IN ('none', 'queued', 'running', 'ready', 'failed')),
  drafts_error     text,
  extracted        jsonb,                                          -- challenge, outcome, solution, scope, USP, next steps, open questions
  follow_up        jsonb,                                          -- {subject, body}
  outline          jsonb,                                          -- {title, sections: [{heading, points}]}
  review           jsonb,                                          -- the brand check of both drafts
  drafts_model     text,
  drafted_at       timestamptz,
  created_at       timestamptz NOT NULL DEFAULT now(),
  updated_at       timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS meeting_kits_org_idx ON meeting_kits (organization_id);
CREATE INDEX IF NOT EXISTS meeting_kits_planned_idx ON meeting_kits (planned_at DESC NULLS LAST);

CREATE TABLE IF NOT EXISTS meeting_kit_people (
  kit_id     uuid NOT NULL REFERENCES meeting_kits(id) ON DELETE CASCADE,
  person_id  uuid NOT NULL REFERENCES people(id) ON DELETE CASCADE,
  is_buyer   boolean NOT NULL DEFAULT false,                       -- holds the budget or owns the problem: the person the technical team needs
  PRIMARY KEY (kit_id, person_id)
);
CREATE INDEX IF NOT EXISTS meeting_kit_people_person_idx ON meeting_kit_people (person_id);

-- erasure: what was said in a meeting the person attended goes; the kit stays, without them
CREATE OR REPLACE FUNCTION meeting_kit_erase_person() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  UPDATE meeting_kits SET summary = NULL, extracted = NULL, follow_up = NULL, outline = NULL, review = NULL, consent_note = NULL,
         meeting_key = NULL, meeting_user_id = NULL, drafts_status = 'none', drafts_error = NULL, updated_at = now()
   WHERE id IN (SELECT kit_id FROM meeting_kit_people WHERE person_id = OLD.id);
  DELETE FROM meeting_kit_people WHERE person_id = OLD.id;
  IF TG_OP = 'DELETE' THEN
    RETURN OLD;
  END IF;
  RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS meeting_kit_erase_on_erasure ON people;
CREATE TRIGGER meeting_kit_erase_on_erasure AFTER UPDATE OF erased_at ON people
  FOR EACH ROW WHEN (OLD.erased_at IS NULL AND NEW.erased_at IS NOT NULL) EXECUTE FUNCTION meeting_kit_erase_person();
DROP TRIGGER IF EXISTS meeting_kit_erase_on_delete ON people;
CREATE TRIGGER meeting_kit_erase_on_delete BEFORE DELETE ON people FOR EACH ROW EXECUTE FUNCTION meeting_kit_erase_person();
