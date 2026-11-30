-- One more event type (30 Nov 2026): competitor_in_trouble, made by ri/competitor_trouble.py when a tracked competitor has a confirmed move
-- that means trouble (ownership change, investigation, cuts, a sudden change at the top, falling demand) and one of our accounts is a known
-- client of it. The extension rule SRC-09 turns it into a signal for 120 days. The list is the one from 0076 plus this type.
ALTER TABLE events DROP CONSTRAINT IF EXISTS events_event_type_check;
ALTER TABLE events ADD CONSTRAINT events_event_type_check CHECK (event_type = ANY (ARRAY[
 'procurement_published','procurement_amended','procurement_awarded','vendor_selected','implementation_launched','programme_announced','programme_completed',
 'integration_release','product_launch','engineering_job_opened','contractor_job_opened','job_closed','technology_leader_appointed','acquisition_announced',
 'funding_announced','supplier_panel_opened','supplier_panel_closed','regulatory_change','deadline_approaching','crm_buyer_response','relationship_changed',
 'negative_cancellation','programme_delayed','supplier_exit','market_launch','licence_granted','cost_programme','job_hard_to_fill','competitor_client_case',
 'competitor_in_trouble']));
