-- Research and interview log, with a roll-up by audience group (build 3 of docs/playbooks-into-the-platform-2026-12-05.md).
--
-- 1. research_scripts: the questions a seller asks: market research (LG 11's four questions and its message), win and loss interviews
--    (the decision board's questions) and research before a pilot. Sales leadership edits them; each edit raises the version.
-- 2. research_conversations: one conversation with one person (or a company), its script and version, audience group, channel, when it
--    was held and its status. An optional Pipedrive note goes through an ordinary two-person approval.
-- 3. research_answers: one answer per question, with the question as it was asked (so a later script edit never changes an old answer),
--    tags (pain, how they choose, gap in the market, value anchor, objection, trigger, competitor named), an optional short theme for
--    counting, and a sentence kept word for word as a quote.
-- Erasing a person (people.erased_at, or deleting the row) removes their answers and the conversation's notes; the count stays.
--
-- Additive. Re-runnable.
SET LOCAL lock_timeout = '15s';

CREATE TABLE IF NOT EXISTS research_scripts (
  id             text PRIMARY KEY CHECK (id ~ '^[a-z0-9_]{2,40}$'),
  kind           text NOT NULL CHECK (kind IN ('market', 'win', 'loss', 'pilot')),
  audience_group text CHECK (audience_group IN ('banks', 'enterprises', 'scale_ups')),     -- NULL: any group
  title          text NOT NULL CHECK (length(btrim(title)) BETWEEN 1 AND 160),
  intro          text,                          -- the invitation message, when the script has one
  hint           text,                          -- shown on the script, e.g. how to invite in DACH
  questions      jsonb NOT NULL CHECK (jsonb_typeof(questions) = 'array'),   -- [{"key": "...", "text": "..."}]
  version        integer NOT NULL DEFAULT 1 CHECK (version >= 1),
  active         boolean NOT NULL DEFAULT true,
  updated_by     text,
  updated_at     timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS research_conversations (
  id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  script_id       text NOT NULL REFERENCES research_scripts(id),
  script_version  integer NOT NULL,
  person_id       uuid REFERENCES people(id) ON DELETE SET NULL,
  organization_id uuid REFERENCES organizations(id) ON DELETE SET NULL,
  crm_deal_id     bigint,
  audience_group  text NOT NULL CHECK (audience_group IN ('banks', 'enterprises', 'scale_ups')),
  market          text,                         -- the company's country code when it was logged
  channel         text NOT NULL CHECK (channel IN ('linkedin', 'call', 'email', 'meeting')),
  status          text NOT NULL DEFAULT 'held' CHECK (status IN ('planned', 'held', 'declined')),
  held_at         timestamptz,
  interviewer     text NOT NULL,
  meeting_ref     text,                         -- a Bluedot or calendar record, when there is one
  summary         text CHECK (summary IS NULL OR length(summary) <= 4000),
  crm_approval_id uuid,
  created_at      timestamptz NOT NULL DEFAULT now(),
  updated_at      timestamptz NOT NULL DEFAULT now(),
  CHECK (status <> 'held' OR held_at IS NOT NULL)
);
CREATE INDEX IF NOT EXISTS research_conversations_person_idx ON research_conversations (person_id);
CREATE INDEX IF NOT EXISTS research_conversations_org_idx ON research_conversations (organization_id);
CREATE INDEX IF NOT EXISTS research_conversations_group_idx ON research_conversations (audience_group, script_id, held_at);

CREATE TABLE IF NOT EXISTS research_answers (
  conversation_id uuid NOT NULL REFERENCES research_conversations(id) ON DELETE CASCADE,
  question_key    text NOT NULL,
  question        text NOT NULL,                -- as it was asked
  answer          text NOT NULL CHECK (length(answer) <= 4000),
  tags            text[] NOT NULL DEFAULT '{}' CHECK (tags <@ ARRAY['pain', 'choosing', 'gap', 'value_anchor', 'objection', 'trigger', 'competitor']::text[]),
  theme           text CHECK (theme IS NULL OR length(btrim(theme)) BETWEEN 1 AND 80),
  quote           text CHECK (quote IS NULL OR length(quote) <= 600),
  PRIMARY KEY (conversation_id, question_key)
);
CREATE INDEX IF NOT EXISTS research_answers_tags_idx ON research_answers USING gin (tags);

-- erasure: a person's answers and the conversation's notes go; the conversation stays as a count
CREATE OR REPLACE FUNCTION research_erase_person() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  DELETE FROM research_answers WHERE conversation_id IN (SELECT id FROM research_conversations WHERE person_id = OLD.id);
  UPDATE research_conversations SET summary = NULL, meeting_ref = NULL, updated_at = now() WHERE person_id = OLD.id;
  IF TG_OP = 'DELETE' THEN
    RETURN OLD;
  END IF;
  RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS research_erase_on_erasure ON people;
CREATE TRIGGER research_erase_on_erasure AFTER UPDATE OF erased_at ON people
  FOR EACH ROW WHEN (OLD.erased_at IS NULL AND NEW.erased_at IS NOT NULL) EXECUTE FUNCTION research_erase_person();
DROP TRIGGER IF EXISTS research_erase_on_delete ON people;
CREATE TRIGGER research_erase_on_delete BEFORE DELETE ON people FOR EACH ROW EXECUTE FUNCTION research_erase_person();

-- the scripts, from the decks (LG 11) and the decision board; sales leadership edits them in the app
INSERT INTO research_scripts (id, kind, title, intro, hint, questions) VALUES
 ('market_four', 'market', 'Four questions before writing the offer (LG 11)',
  'Hi [Name], I am gathering views from experienced leaders in [industry]. Could I send you three short questions on this? A voice note reply works too.',
  'Ask as a peer seeking expert input, not as a seller. In Germany, Austria and Switzerland, invite on LinkedIn, not by email.',
  '[{"key": "challenges", "text": "What are your biggest challenges in [area] right now?"},
    {"key": "selection", "text": "How do you choose a technology partner, and what do you look at when pricing?"},
    {"key": "gaps", "text": "Is there a service or skill missing from the market in this area?"},
    {"key": "value_anchor", "text": "What would be worth €1,000 to you in this area right now?"}]'::jsonb),
 ('win_interview', 'win', 'Win interview: the clients behind our won deals', NULL,
  'Ask the person who signed, or who brought us in. Business answers only; a quote is used outside only with their permission.',
  '[{"key": "start", "text": "What was happening at your company when you started looking for outside engineering help?"},
    {"key": "decision", "text": "Who was involved in the decision, and who had the final say?"},
    {"key": "first_call", "text": "How did you first hear of us, and why did you take the first call?"},
    {"key": "alternatives", "text": "Who else did you consider, and why did you choose us?"},
    {"key": "nearly_stopped", "text": "What nearly stopped the deal?"},
    {"key": "before_signing", "text": "What did you need before signing: references, security documents, a trial or a price?"},
    {"key": "slowed", "text": "What slowed things down between first contact and signature?"},
    {"key": "next_like_you", "text": "Where would you look for the next company like yours?"}]'::jsonb),
 ('loss_interview', 'loss', 'Loss interview: deals we lost', NULL,
  'Ask without defending our offer. Business answers only.',
  '[{"key": "solve", "text": "What were you trying to solve?"},
    {"key": "outcome", "text": "What did you do in the end: another supplier, an in-house team, or nothing?"},
    {"key": "reason", "text": "What was the main reason?"},
    {"key": "fell_short", "text": "Where did we fall short: price, proof, speed, fit or risk?"},
    {"key": "change_mind", "text": "What would have changed your mind?"},
    {"key": "still_open", "text": "Is the need still open, and may we stay in touch?"}]'::jsonb),
 ('pilot_card1', 'pilot', 'Before the card 1 pilot: hiring is the bottleneck', NULL,
  'Hold 10 to 15 of these with people in the pilot''s pool before it starts.',
  '[{"key": "open_longest", "text": "Which roles have stayed open longest, and what does that delay?"},
    {"key": "cover_gap", "text": "How do you cover the gap today: contractors, agencies or overtime?"},
    {"key": "safe", "text": "What would make an outside team safe to use: security, references or a trial?"},
    {"key": "sign_off", "text": "Who would sign off?"},
    {"key": "first_two_weeks", "text": "What would a good first two weeks look like?"}]'::jsonb)
ON CONFLICT (id) DO NOTHING;
