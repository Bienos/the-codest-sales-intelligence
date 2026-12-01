-- Job boards guessed from a company's name (ri.sources.account_scan.probe_boards): one row per company, career system and slug tried.
-- A miss is not asked again for 30 days; a hit is also kept as the company's job_board endpoint. Additive: a new table only.
CREATE TABLE IF NOT EXISTS ats_board_guesses (
  organization_id uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
  provider        text NOT NULL,
  slug            text NOT NULL,
  outcome         text NOT NULL CHECK (outcome IN ('hit', 'miss')),
  board_name      text,                                   -- the company name the board states, when it states one
  checked_at      timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (organization_id, provider, slug)
);
