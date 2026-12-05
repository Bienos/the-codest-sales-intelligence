"""Signals made before today's checks existed (hand-check of 5 Dec 2026): undated news, findings the fit check found no work in, and
signals of an earlier CAP-03 or CAP-05 version that the current version no longer matches are superseded, kept, with an audit record.
Company names and job ads are invented."""
from datetime import datetime, timedelta, timezone

import pytest

from ri.db import q1, qa
from ri.events.store import store_event
from ri.signals.baseline import import_baseline
from ri.signals.engine import EvalEvent, evaluate, gate, load_rules
from ri.signals.persist import recheck_active, sync_rule_versions

NOW = datetime(2026, 12, 5, 9, 0, tzinfo=timezone.utc)
RULES = {r["id"]: r for r in load_rules()}


@pytest.fixture()
def org(conn):
    import_baseline(conn); sync_rule_versions(conn)
    oid = str(conn.execute("insert into organizations(display_name, country_code, segment, in_master_list) values ('Synthetic Fjord Bank','NO','Banking',true) "
                           "returning id").fetchone()["id"])
    conn.commit()
    return oid


def event(conn, org, key, etype, attrs, *, days_ago=None):
    when = NOW - timedelta(days=days_ago) if days_ago is not None else None
    eid, _ = store_event(conn, event_type=etype, subject_name="Synthetic Fjord Bank", subject_org_id=org, summary=f"synthetic {key}",
                         attrs={"source_tier": "S2", **attrs}, key_parts=(key,), event_at=when, pub_at=when, claim_ids=[], document_ids=[])
    conn.execute("update events set verification_status='verified' where id=%s", (eid,))
    return eid


def signal(conn, org, eid, rule, version):
    return str(conn.execute(
        "insert into signals(event_id, rule_id, rule_version, organization_id, strength, demand_tier, verification_status, effective_from, reason_code) "
        "values (%s,%s,%s,%s,1,'D3','verified',%s,'synthetic') returning id", (eid, rule, version, org, NOW - timedelta(days=3))).fetchone()["id"])


def status(conn, sid):
    return q1(conn, "select status from signals where id=%s", (sid,))["status"]


# ---------------------------------------------------------------- the gate, in the engine
def _ev(etype, attrs=None, dated=True):
    ts = NOW - timedelta(days=3) if dated else None
    return EvalEvent(event_type=etype, attrs={"source_tier": "S2", **(attrs or {})}, pub_at=ts, event_at=ts)


def test_news_without_a_date_of_its_own_is_never_dated_by_the_day_we_found_it():
    ev = EvalEvent(event_type="vendor_selected", attrs={"source_tier": "S3", "counterparty_selected": True, "programme_status": "implementation"},
                   other_roles=["vendor"])
    m, trace = evaluate(RULES["SRC-05"], ev, NOW)
    assert m is None and trace == "event_date_unknown"
    ev.pub_at = NOW - timedelta(days=4)                     # the article's own date is enough
    assert evaluate(RULES["SRC-05"], ev, NOW)[0] is not None


def test_job_ads_and_tenders_carry_their_own_dates():
    for etype in ("engineering_job_opened", "contractor_job_opened", "job_hard_to_fill", "procurement_published", "procurement_awarded", "deadline_approaching"):
        assert gate(_ev(etype, dated=False)) is None, etype
    m, _ = evaluate(RULES["CAP-05"], _ev("engineering_job_opened", {"title": "Staff AI Engineer", "open_status": "open"}, dated=False), NOW)
    assert m is not None
    for etype in ("product_launch", "funding_announced", "technology_leader_appointed", "programme_announced"):
        assert gate(_ev(etype, dated=False)) == "event_date_unknown", etype


def test_a_no_fit_verdict_is_never_a_buying_signal():
    attrs = {"counterparty_selected": True, "programme_status": "implementation"}
    ev = EvalEvent(event_type="vendor_selected", attrs={"source_tier": "S3", **attrs, "fit": {"level": "none", "reason": "hardware only"}},
                   other_roles=["vendor"], pub_at=NOW - timedelta(days=3), event_at=NOW - timedelta(days=3))
    assert evaluate(RULES["SRC-05"], ev, NOW) == (None, "no_fit")
    ev.attrs["fit"]["level"] = "possible"
    assert evaluate(RULES["SRC-05"], ev, NOW)[0] is not None
    ev.attrs["fit"] = "none"                                # not the fit check's shape: ignored, never an error
    assert evaluate(RULES["SRC-05"], ev, NOW)[0] is not None


def test_negative_rules_are_kept_whatever_the_date_or_fit():
    neg = next(r for r in RULES.values() if r["kind"] == "negative" and r["status"] == "active")
    ev = _ev(neg["required_event_types"][0], {"fit": {"level": "none"}}, dated=False)
    _, trace = evaluate(neg, ev, NOW)
    assert trace not in ("event_date_unknown", "no_fit")


# ---------------------------------------------------------------- the lane, on stored signals
def test_recheck_supersedes_what_todays_checks_would_not_make_and_keeps_the_rest(conn, org):
    com06 = RULES["COM-06"]["version"]
    keep, gone = {}, {}
    gone["undated_news"] = signal(conn, org, event(conn, org, "a", "product_launch", {}), "COM-06", com06)
    keep["dated_news"] = signal(conn, org, event(conn, org, "b", "product_launch", {}, days_ago=5), "COM-06", com06)
    keep["undated_job_ad"] = signal(conn, org, event(conn, org, "c", "engineering_job_opened", {"title": "Test Automation Engineer", "open_status": "open"}),
                                    "CAP-06", RULES["CAP-06"]["version"])
    gone["no_fit"] = signal(conn, org, event(conn, org, "d", "vendor_selected", {"fit": {"level": "none"}}, days_ago=5), "SRC-05", RULES["SRC-05"]["version"])
    job = {"open_status": "open", "tech_keywords": ["llm"]}
    gone["cap05_qa_role"] = signal(conn, org, event(conn, org, "e", "engineering_job_opened", {**job, "title": "QA Engineer"}, days_ago=5), "CAP-05", "1.0.0")
    keep["cap05_ml_role"] = signal(conn, org, event(conn, org, "f", "engineering_job_opened", {**job, "title": "Senior Machine Learning Engineer"}, days_ago=5),
                                   "CAP-05", "1.0.0")
    h2f = {"open_status": "open", "days_open": 45, "reposted": False}
    gone["cap03_bengaluru"] = signal(conn, org, event(conn, org, "g", "job_hard_to_fill", {**h2f, "title": "Site Reliability Engineer", "location": "TCMi - Bengaluru"},
                                                      days_ago=2), "CAP-03", "1.1.0")
    gone["cap03_value_engineer"] = signal(conn, org, event(conn, org, "h", "job_hard_to_fill", {**h2f, "title": "Lead Value Engineer", "location": "London"},
                                                           days_ago=2), "CAP-03", "1.0.0")
    keep["cap03_java_oslo"] = signal(conn, org, event(conn, org, "i", "job_hard_to_fill", {**h2f, "title": "Senior Java Engineer", "location": "Oslo, Norway"},
                                                      days_ago=2), "CAP-03", "1.1.0")
    keep["cap03_us_role"] = signal(conn, org, event(conn, org, "j", "job_hard_to_fill", {**h2f, "title": "Staff Software Engineer", "location": "US - Seattle"},
                                                    days_ago=2), "CAP-03", "1.1.0")
    conn.commit()

    out = recheck_active(conn, NOW)
    conn.commit()
    assert out["signals_superseded_gate"] == 2 and out["signals_superseded_rejudged"] == 3 and out["more"] == 0
    assert out["job_markets_stamped"] == 7 and out["older_versions_judged"] == 6     # every job event gets its market, new ads as well
    assert {k: status(conn, v) for k, v in gone.items()} == {k: "superseded" for k in gone}
    assert {k: status(conn, v) for k, v in keep.items()} == {k: "active" for k in keep}

    audit = {r["record_id"]: r["detail"] for r in qa(conn, "select record_id, detail from audit_events where operation='signal_superseded'")}
    assert set(audit) == set(gone.values())
    assert audit[gone["undated_news"]]["trace"] == "event_date_unknown" and audit[gone["no_fit"]]["trace"] == "no_fit"
    assert audit[gone["cap05_qa_role"]] == {**audit[gone["cap05_qa_role"]], "trace": "positive_pattern_not_matched",
                                            "judged_by": f"CAP-05@{RULES['CAP-05']['version']}", "rule_version": "1.0.0"}
    assert audit[gone["cap03_bengaluru"]]["trace"] == "excluded" and audit[gone["cap03_value_engineer"]]["trace"] == "excluded"
    assert q1(conn, "select attrs->>'job_market' m from events where summary='synthetic g'")["m"] == "other"

    again = recheck_active(conn, NOW)                       # each event is judged once per rule version: nothing is read again
    assert again == {"signals_superseded_gate": 0, "signals_superseded_rejudged": 0, "older_versions_judged": 0, "job_markets_stamped": 0,
                     "job_markets_moved": 0, "more": 0}


def test_recheck_judges_every_job_rule_clusters_included(conn, org):
    """The other job rules, after the same hand-check: CAP-06 1.0.0 fired on a keyword in the ad's text, a CAP-01 cluster was completed by
    an ad in India, a CAP-02 contract was legal work. A cluster is judged on the ad that completed it, as if the cluster were still complete."""
    ad = {"open_status": "open", "location": "London"}
    gone, keep = {}, {}
    gone["cap06_keyword_only"] = signal(conn, org, event(conn, org, "a", "engineering_job_opened",
                                                        {**ad, "title": "Senior Java Software Engineer", "tech_keywords": ["java", "selenium"]}, days_ago=5), "CAP-06", "1.0.0")
    keep["cap06_sdet"] = signal(conn, org, event(conn, org, "b", "engineering_job_opened", {**ad, "title": "SDET", "tech_keywords": ["selenium"]}, days_ago=5),
                                "CAP-06", "1.0.0")
    gone["cap01_cluster_in_india"] = signal(conn, org, event(conn, org, "c", "engineering_job_opened",
                                                            {**ad, "title": "Backend Engineer", "team": "Payments", "location": "Hyderabad, India"}, days_ago=5),
                                            "CAP-01", "1.0.0")
    keep["cap04_cluster_in_berlin"] = signal(conn, org, event(conn, org, "d", "engineering_job_opened",
                                                             {**ad, "title": "Senior Python Engineer", "tech_keywords": ["python"], "location": "Berlin, Germany"},
                                                             days_ago=5), "CAP-04", "1.0.0")
    gone["cap02_legal_engineer"] = signal(conn, org, event(conn, org, "e", "contractor_job_opened",
                                                          {**ad, "title": "Legal Engineer (contract)", "employment_type": "contract", "tech_keywords": ["python"]},
                                                          days_ago=5), "CAP-02", "1.0.0")
    conn.commit()

    out = recheck_active(conn, NOW)
    conn.commit()
    assert out["job_markets_stamped"] == 5 and out["older_versions_judged"] == 5 and out["signals_superseded_rejudged"] == 3
    assert {k: status(conn, v) for k, v in gone.items()} == {k: "superseded" for k in gone}
    assert {k: status(conn, v) for k, v in keep.items()} == {k: "active" for k in keep}
    trace = {r["record_id"]: r["detail"]["trace"] for r in qa(conn, "select record_id, detail from audit_events where operation='signal_superseded'")}
    assert trace == {gone["cap06_keyword_only"]: "positive_pattern_not_matched", gone["cap01_cluster_in_india"]: "excluded",
                     gone["cap02_legal_engineer"]: "excluded"}


def test_a_corrected_place_list_moves_stored_markets_and_rejudges_their_signals(conn, org):
    """5 Dec 2026: "Wales" matched "New South Wales", so an Australian ad was stored as one in the UK and kept its signals, even after the
    clean-up step had judged them. Markets stored by an older version of the place lists are worked out again, and every live signal on an
    event whose market moved is judged by the active rule, whatever version made it and whether or not it was judged before."""
    from ri.sources.jobs_market import PLACES_VERSION
    old = {"open_status": "open", "job_market": "core", "job_market_v": "1"}
    sre = {**old, "title": "Senior Site Reliability Engineer", "location": "AU: New South Wales Remote Worker"}
    gone, keep = {}, {}
    gone["cap06_current_version"] = signal(conn, org, event(conn, org, "a", "engineering_job_opened", sre, days_ago=5), "CAP-06", RULES["CAP-06"]["version"])
    h2f = {**sre, "days_open": 45, "reposted": False, "rules_judged": [f"CAP-03@{RULES['CAP-03']['version']}"]}
    gone["cap03_judged_before"] = signal(conn, org, event(conn, org, "b", "job_hard_to_fill", h2f, days_ago=2), "CAP-03", "1.1.0")
    keep["cap06_cardiff"] = signal(conn, org, event(conn, org, "c", "engineering_job_opened", {**sre, "location": "Cardiff, Wales"}, days_ago=5),
                                   "CAP-06", RULES["CAP-06"]["version"])
    conn.commit()

    out = recheck_active(conn, NOW)
    conn.commit()
    assert out["job_markets_stamped"] == 3 and out["job_markets_moved"] == 2
    assert out["signals_superseded_rejudged"] == 2 and out["older_versions_judged"] == 0 and out["more"] == 0
    assert {k: status(conn, v) for k, v in gone.items()} == {k: "superseded" for k in gone}
    assert {k: status(conn, v) for k, v in keep.items()} == {k: "active" for k in keep}
    markets = {r["summary"]: (r["attrs"]["job_market"], r["attrs"]["job_market_v"]) for r in qa(conn, "select summary, attrs from events")}
    assert markets == {"synthetic a": ("other", PLACES_VERSION), "synthetic b": ("other", PLACES_VERSION), "synthetic c": ("core", PLACES_VERSION)}
    audit = {r["record_id"]: r["detail"] for r in qa(conn, "select record_id, detail from audit_events where operation='signal_superseded'")}
    assert {k: (audit[v]["trace"], audit[v]["judged_by"]) for k, v in gone.items()} == {
        "cap06_current_version": ("excluded", f"CAP-06@{RULES['CAP-06']['version']}"),
        "cap03_judged_before": ("excluded", f"CAP-03@{RULES['CAP-03']['version']}")}

    again = recheck_active(conn, NOW)                       # every market is now from today's lists: nothing is read again
    assert again["job_markets_stamped"] == 0 and again["job_markets_moved"] == 0 and again["signals_superseded_rejudged"] == 0


def test_recheck_stops_at_its_batch_and_says_there_is_more(conn, org):
    job = {"open_status": "open", "tech_keywords": ["llm"]}
    for k in ("a", "b", "c"):
        signal(conn, org, event(conn, org, k, "engineering_job_opened", {**job, "title": f"Backend Engineer {k}"}, days_ago=5), "CAP-05", "1.0.0")
    conn.commit()
    first = recheck_active(conn, NOW, limit=2)
    assert first["older_versions_judged"] == 2 and first["more"] == 1
    second = recheck_active(conn, NOW, limit=2)
    assert second["older_versions_judged"] == 1 and second["more"] == 0
    assert q1(conn, "select count(*) n from signals where status='superseded'")["n"] == 3


def test_the_lane_runs_from_the_scheduler(conn, org):
    from ri.scheduler import run_maintenance
    sid = signal(conn, org, event(conn, org, "a", "product_launch", {}), "COM-06", RULES["COM-06"]["version"])
    conn.commit()
    out = run_maintenance(conn, NOW)
    assert "signals_rechecked_error" not in out and out["signals_rechecked_signals_superseded_gate"] == 1
    assert status(conn, sid) == "superseded"
