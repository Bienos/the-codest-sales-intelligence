-- An account owner's release from the open-deal block (owner's decision of 4 Dec 2026). A company with an open deal in Pipedrive (any stage,
-- Passive included) gets no cold sequence; its Pipedrive owner may release one account, and only that owner can then run a sequence there.
-- The release names the owner who gave it, so it lapses by itself when Pipedrive moves the company to someone else. Revoking keeps the row.
--
-- A new table and indexes only: nothing existing is rewritten. Safe to re-run. Reversible by dropping the table.

CREATE TABLE IF NOT EXISTS crm_cold_email_releases (
  id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  organization_id  uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
  crm_owner_id     bigint NOT NULL,                        -- the Pipedrive user who owned the company and released it
  released_by      text NOT NULL,                          -- that person's sign-in email
  reason           text,
  created_at       timestamptz NOT NULL DEFAULT now(),
  revoked_at       timestamptz,
  revoked_by       text
);
CREATE UNIQUE INDEX IF NOT EXISTS crm_cold_email_releases_active_uq ON crm_cold_email_releases (organization_id) WHERE revoked_at IS NULL;

DO $$
BEGIN
  EXECUTE 'ALTER TABLE public.crm_cold_email_releases ENABLE ROW LEVEL SECURITY';
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN EXECUTE 'REVOKE ALL ON public.crm_cold_email_releases FROM anon'; END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN EXECUTE 'REVOKE ALL ON public.crm_cold_email_releases FROM authenticated'; END IF;
END $$;
