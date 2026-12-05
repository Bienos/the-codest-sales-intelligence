-- Growth board for clients (build 13 of docs/playbooks-into-the-platform-2026-12-05.md; AI 12, v2 A6).
--
-- The 3x3 matrix: Protect, Expand and Advocacy against Market, Client and Internal. Market and Client are filled from data we hold (our
-- signals at the client; Pipedrive end dates, contact and champions who left). Internal is what only the account owner knows: a short
-- note per row (a delivery gap or a risk to protect against, where we could do more, who is happy with us). One row per client account,
-- kept by its Pipedrive owner or a manager; who changed it and when are kept here and in the audit log. Suggestions go to the owner only,
-- never into outreach.
--
-- Additive: a new table. Re-runnable.
SET LOCAL lock_timeout = '15s';

CREATE TABLE IF NOT EXISTS client_growth_notes (
  organization_id uuid PRIMARY KEY REFERENCES organizations(id) ON DELETE CASCADE,
  protect         text CHECK (protect IS NULL OR length(protect) <= 600),
  expand          text CHECK (expand IS NULL OR length(expand) <= 600),
  advocacy        text CHECK (advocacy IS NULL OR length(advocacy) <= 600),
  updated_by      text NOT NULL,
  updated_at      timestamptz NOT NULL DEFAULT now()
);
