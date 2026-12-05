-- Competitor tracker: a fourth origin, US, for firms headquartered in the US that deliver from Central and Eastern Europe (Vention,
-- Itransition, Intellectsoft, Softjourn, Grid Dynamics; docs/competitor-tab-research-2026-12-05.md, section 6). Widens the check only.
SET LOCAL lock_timeout = '15s';

ALTER TABLE competitors DROP CONSTRAINT IF EXISTS competitors_origin_check;
ALTER TABLE competitors ADD CONSTRAINT competitors_origin_check CHECK (origin IN ('PL', 'UA', 'EU', 'US'));
