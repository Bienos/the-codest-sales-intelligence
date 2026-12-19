-- Awarded public contracts: when a buyer name was last put to the shared company matcher (ri/renewals.link_buyers), so a name that matched no account
-- is not tried again every day (it is retried after 30 days: new accounts and aliases appear). Nothing else changes; links are made only
-- when the matcher says "auto_link" (never a fuzzy guess).
-- Re-runnable. Rollback: ALTER TABLE awarded_contracts DROP COLUMN IF EXISTS buyer_checked_at;
ALTER TABLE awarded_contracts ADD COLUMN IF NOT EXISTS buyer_checked_at timestamptz;
CREATE INDEX IF NOT EXISTS awarded_contracts_unlinked_idx ON awarded_contracts (buyer_name) WHERE relevant AND buyer_org_id IS NULL;
