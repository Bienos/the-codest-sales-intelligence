-- One more event type (30 Nov 2026): competitor_client_case, made by the case-study reader (ri/competitor_cases.py) when a competitor's own case
-- study names one of our accounts as its client (exact name match only). The extension rule SRC-08 turns it into a low-strength "known
-- outsourcer" signal for two years from the page's date. The list below is the one from 0062 plus this type; no row is rewritten.
ALTER TABLE events DROP CONSTRAINT IF EXISTS events_event_type_check;
ALTER TABLE events ADD CONSTRAINT events_event_type_check CHECK (event_type = ANY (ARRAY[
 'procurement_published','procurement_amended','procurement_awarded','vendor_selected','implementation_launched','programme_announced','programme_completed',
 'integration_release','product_launch','engineering_job_opened','contractor_job_opened','job_closed','technology_leader_appointed','acquisition_announced',
 'funding_announced','supplier_panel_opened','supplier_panel_closed','regulatory_change','deadline_approaching','crm_buyer_response','relationship_changed',
 'negative_cancellation','programme_delayed','supplier_exit','market_launch','licence_granted','cost_programme','job_hard_to_fill','competitor_client_case']));
