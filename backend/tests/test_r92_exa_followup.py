"""Exa as a follow-up, not a sweep: one targeted search for a target account whose free signal just fired and that has no core signal yet,
once per company in 30 days, at most 15 a day, inside the automatic share of the Exa budget; what it finds goes through the normal page check.
Exa is a fake (test_r47's): nothing leaves the machine. Names are invented."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from test_r47_discovery_coverage import FakeExa, caps, mk_target

from ri.db import q1, qa
from ri.discovery import followup
from ri.events.store import add_claim, store_event
from ri.scheduler import LANE, run_maintenance
from ri.signals.baseline import import_baseline
from ri.signals.persist import sync_rule_versions

NOW = datetime.now(timezone.utc)
READY = SimpleNamespace(exa_followup_per_day=15, discovery_auto_budget_share=0.6, exa_est_cost_per_search=None)


@pytest.fixture(autouse=True)
def rules(conn):
    import_baseline(conn); sync_rule_versions(conn)
    conn.commit()


def signal(conn, org, rule="CAP-01", *, age=timedelta(hours=3)):
    claim = add_claim(conn, subject="x", predicate="p", obj={}, doc_id=None, anchor=None)
    eid, _ = store_event(conn, event_type="engineering_job_opened", subject_name="x", subject_org_id=org, summary=f"{rule} at {org} {age}", attrs={},
                         key_parts=(rule, org, str(age)), event_at=NOW, pub_at=NOW, claim_ids=[claim], document_ids=[])
    conn.execute("insert into signals(event_id, rule_id, rule_version, organization_id, strength, demand_tier, status, verification_status, effective_from, reason_code, created_at) "
                 "values (%s,%s,'1.0.0',%s,2,'D4','active','verified',%s,'r',%s)", (eid, rule, org, NOW - age, NOW - age))


def queued(conn):
    return sorted(r["display_name"] for r in qa(conn, "select o.display_name from jobs j join organizations o on o.id::text = j.payload->>'organization_id' "
                                                      "where j.kind='exa_followup'"))


def test_only_warm_accounts_without_a_core_signal_get_one_search(conn):
    caps(conn)
    signal(conn, mk_target(conn, "Kestrel Bank"))                             # a hiring signal just fired: one search
    has_core = mk_target(conn, "Osprey Bank")
    signal(conn, has_core)
    signal(conn, has_core, "MAN-01")                                          # already has a core signal: nothing to add
    signal(conn, mk_target(conn, "Heron Bank"), age=timedelta(days=10))       # its free signal is not new
    signal(conn, mk_target(conn, "Plover Bank", eligibility="Out of scope"))  # not a target account
    conn.commit()
    out = followup.schedule(conn, NOW, READY)
    assert out["queued"] == 1 and queued(conn) == ["Kestrel Bank"]
    assert followup.schedule(conn, NOW + timedelta(hours=1), READY)["queued"] == 0       # queued once: never twice in 30 days
    job = q1(conn, "select payload from jobs where kind='exa_followup'")["payload"]
    assert job["rule_id"] == "CAP-01"


def test_the_search_goes_through_the_page_check_and_is_remembered_for_30_days(conn):
    caps(conn)
    oid = mk_target(conn, "Kestrel Bank")
    signal(conn, oid)
    conn.commit()
    exa = FakeExa()
    out = followup.run(conn, exa, {"organization_id": oid})
    assert out["searched"] and out["pages_to_check"] == followup.PAGES_PER_SEARCH and len(exa.plans) == 1
    plan = exa.plans[0]
    assert plan.recency_days == 30 and '"Kestrel Bank"' in plan.query and "funding" in plan.query and "CTO" in plan.query and "vendor" in plan.query
    reqs = qa(conn, "select origin, organization_id::text o, requested_by, job_id from verification_requests")
    assert len(reqs) == 3 and all(r["origin"] == "exa_discovery" and r["o"] == oid and r["requested_by"] == followup.REQUESTED_BY and r["job_id"] for r in reqs)
    p = q1(conn, "select theme, enabled, last_run_at from discovery_plans where organization_id=%s", (oid,))
    assert p["theme"] == followup.THEME and p["enabled"] is False and p["last_run_at"]          # switched off: the daily general run never repeats it
    assert followup.run(conn, FakeExa(), {"organization_id": oid})["skipped"] == "searched in the last 30 days"
    assert followup.searched_recently(conn, oid, NOW)
    assert usage_rows(conn) == 1


def usage_rows(conn):
    return q1(conn, "select count(*) n from provider_usage where provider='exa' and operation='search'")["n"]


def test_it_skips_a_company_that_got_a_core_signal_meanwhile_and_respects_budget_and_limits(conn, monkeypatch):
    oid = mk_target(conn, "Kestrel Bank")
    signal(conn, oid)
    assert followup.schedule(conn, NOW, READY)["held_by"] == "not_set_up"                 # no Exa budget saved this month
    caps(conn, exa=20.0, exa_spent=11.999)                                                  # 60% of $20 is $12
    assert followup.schedule(conn, NOW, READY)["held_by"] == "exa_budget"
    caps(conn)
    assert followup.schedule(conn, NOW, SimpleNamespace(**{**READY.__dict__, "exa_followup_per_day": 0}))["held_by"] == "off"
    for i in range(7):
        signal(conn, mk_target(conn, f"Bank {i}"))
    assert followup.schedule(conn, NOW, SimpleNamespace(**{**READY.__dict__, "exa_followup_per_day": 3}))["queued"] == 3
    assert followup.schedule(conn, NOW, SimpleNamespace(**{**READY.__dict__, "exa_followup_per_day": 3}))["held_by"] == "daily_limit"
    signal(conn, oid, "MAN-01")
    exa = FakeExa()
    assert followup.run(conn, exa, {"organization_id": oid})["skipped"] == "it has a core signal now" and exa.plans == []


def test_the_lane_is_hourly_pausable_and_in_the_scheduler(conn, monkeypatch):
    lane = LANE["exa_followup"]
    assert lane.every_s == 3600 and lane.can_pause and lane.main and lane.queues == "exa_followup"
    caps(conn)
    signal(conn, mk_target(conn, "Kestrel Bank"))
    conn.commit()
    monkeypatch.setenv("RI_EXA_FOLLOWUP_PER_DAY", "15")
    out = run_maintenance(conn, NOW)
    assert out["exa_followup_queued"] == 1 and queued(conn) == ["Kestrel Bank"]


def test_the_job_handler_needs_exa():
    from ri.jobs.handlers import build_handlers
    h = build_handlers(connector_factory=lambda sid: None)
    assert h["exa_followup"](None, {"payload": {"organization_id": "x"}})["skipped"].startswith("Exa is not configured")
