-- Tender bid/no-bid workflow (phase 2): one team decision per public tender, with its owner, stage, reason and notes, and the deadline
-- reminders the scheduler lane ``tender_reminders`` makes for its owner (ri/tender_decisions.py). Nothing here is written to the CRM.
--
-- Why new tables and not procurement_tracking (0006): that table is a checklist per opportunity card (hypothesis_id NOT NULL, a fixed list
-- of items such as legal_review), read and written by api/r5.py. A tender decision belongs to a procurement notice, not to a card, and
-- reusing the table would mean a nullable hypothesis_id and a second meaning for every column. It stays as it is.
--
-- The trail of every change is the append-only audit log (ri.audit.audit, record_type 'tender_decision'); this table holds the current state.
-- A bid or no-bid made on Today before this migration was a product event (event 'today_item', outcome 'bid' / 'no_bid') with no reason
-- column: the latest such answer per tender is copied in once (via 'backfill'), with the reason the seller gave in the same moment when
-- there is one (signal_feedback), else 'not_stated'. A later answer, an undo or a tender that no longer exists is left alone.
--
-- Additive and safe to re-run: CREATE ... IF NOT EXISTS, the copy only inserts tenders that have no decision yet.
-- Rollback: DROP TABLE IF EXISTS tender_reminders; DROP TABLE IF EXISTS tender_decisions; DROP INDEX IF EXISTS awarded_contracts_buyer_key_idx;
SET LOCAL lock_timeout = '30s';

CREATE TABLE IF NOT EXISTS tender_decisions (
  notice_id    uuid PRIMARY KEY REFERENCES procurement_notices(id) ON DELETE CASCADE,
  stage        text NOT NULL CHECK (stage IN ('considering', 'bidding', 'no_bid', 'submitted', 'won', 'lost')),
  owner_id     uuid REFERENCES users(id) ON DELETE SET NULL,
  -- why not (required for no_bid). The Tenders page offers the first eight; Today's "why no bid?" answers are kept as given;
  -- 'not_stated' only for answers recorded before a reason was asked for (never chosen by a person).
  reason       text CHECK (reason IS NULL OR reason IN ('not_our_work', 'cannot_qualify', 'no_capacity', 'deadline_too_close', 'incumbent_strong',
                                                         'price_only', 'value_too_low', 'other', 'wrong_company', 'out_of_date', 'no_real_need',
                                                         'already_talking', 'not_stated')),
  reason_note  text CHECK (reason_note IS NULL OR char_length(reason_note) <= 500),
  notes        text CHECK (notes IS NULL OR char_length(notes) <= 4000),
  via          text NOT NULL DEFAULT 'tenders' CHECK (via IN ('tenders', 'today', 'backfill')),
  decided_by   text NOT NULL,
  decided_at   timestamptz NOT NULL DEFAULT now(),
  created_at   timestamptz NOT NULL DEFAULT now(),
  CHECK (stage <> 'no_bid' OR reason IS NOT NULL)
);
CREATE INDEX IF NOT EXISTS tender_decisions_owner_idx ON tender_decisions (owner_id, stage);

-- One reminder per tender, owner, step (14, 7 or 2 days before) and deadline: a moved deadline gets its own reminders.
CREATE TABLE IF NOT EXISTS tender_reminders (
  id           bigserial PRIMARY KEY,
  notice_id    uuid NOT NULL REFERENCES procurement_notices(id) ON DELETE CASCADE,
  user_id      uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  days_before  smallint NOT NULL CHECK (days_before IN (14, 7, 2)),
  deadline_at  timestamptz NOT NULL,
  created_at   timestamptz NOT NULL DEFAULT now(),
  UNIQUE (notice_id, user_id, days_before, deadline_at)
);
CREATE INDEX IF NOT EXISTS tender_reminders_user_idx ON tender_reminders (user_id, created_at DESC);

-- "Usual winner" on a tender card: earlier awards from the same buyer matched by normalised name when either side has no account link.
CREATE INDEX IF NOT EXISTS awarded_contracts_buyer_key_idx ON awarded_contracts ((lower(btrim(regexp_replace(buyer_name, '\s+', ' ', 'g'))))) WHERE relevant;

-- Today's earlier bid / no-bid answers, copied once (see the header).
WITH answers AS (
  SELECT DISTINCT ON (pe.detail->>'key')
         CASE WHEN pe.detail->>'key' ~ '^tender:[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$'
              THEN substr(pe.detail->>'key', 8)::uuid END AS notice_id,
         pe.detail->>'key' AS item_key, pe.detail->>'outcome' AS outcome, pe.user_id, pe.at
  FROM product_events pe
  WHERE pe.event = 'today_item' AND pe.detail->>'key' LIKE 'tender:%' AND pe.detail->>'outcome' <> 'opened'
  ORDER BY pe.detail->>'key', pe.at DESC
)
INSERT INTO tender_decisions (notice_id, stage, owner_id, reason, via, decided_by, decided_at)
SELECT a.notice_id, CASE a.outcome WHEN 'bid' THEN 'bidding' ELSE 'no_bid' END, a.user_id,
       CASE WHEN a.outcome = 'no_bid' THEN coalesce(CASE WHEN sf.reason = 'ghost_job' THEN 'other' ELSE sf.reason END, 'not_stated') END,
       'backfill', u.email, a.at
FROM answers a
JOIN procurement_notices n ON n.id = a.notice_id
JOIN users u ON u.id = a.user_id
LEFT JOIN signal_feedback sf ON sf.user_id = a.user_id AND sf.item_key = a.item_key AND NOT sf.useful
WHERE a.notice_id IS NOT NULL AND a.outcome IN ('bid', 'no_bid')
ON CONFLICT (notice_id) DO NOTHING;

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['tender_decisions', 'tender_reminders'] LOOP
    EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY', t);
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN EXECUTE format('REVOKE ALL ON public.%I FROM anon', t); END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN EXECUTE format('REVOKE ALL ON public.%I FROM authenticated', t); END IF;
  END LOOP;
END $$;
