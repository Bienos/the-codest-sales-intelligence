"""The weekly market search for companies we do not know yet, and whether every kind of signal is really being found.
Exa is a fake (test_r47's); nothing calls the network, Lemlist or Pipedrive."""
from __future__ import annotations

import logging
from datetime import timedelta

from test_r23_people_campaigns import market, settings  # noqa: F401  (pytest fixtures)
from test_r47_discovery_coverage import NOW, FakeExa, caps, run

from ri import scheduler
from ri.db import jb
from ri.discovery import market_search as ms
from ri.signal_directory import collectors, coverage, quiet_core_rules


def market_plans(exa):
    return [p for p in exa.plans if p.sector == ms.THEME]


def test_forty_searches_one_per_kind_region_and_language_over_the_last_ten_days():
    from collections import Counter
    plans = ms.build_plans()
    assert len(plans) == 40 and len({p.plan_id for p in plans}) == 40
    assert {p.signal_rule_id for p in plans} == {"MAN-01", "COM-01", "PRG-01", "COM-04", "COM-02"}
    # the ICP map's main markets (Poland for banks only), split across its segments by priority, the same 40 a week
    assert {p.geography for p in plans} == {"UK", "DACH", "Nordics", "Poland"}
    assert Counter(ms.segment_of(p) for p in plans) == {"fs": 20, "software": 10, "commerce": 5, "specialist": 5}
    assert all("bank" in p.query for p in plans if p.geography == "Poland")
    assert {p.language for p in plans} == {"en", "de", "sv", "pl"} and all(p.recency_days == 10 for p in plans)
    uk = next(p for p in plans if p.signal_rule_id == "MAN-01" and p.geography == "UK" and ms.segment_of(p) == "fs")
    assert "chief technology officer" in uk.query and "United Kingdom" in uk.query
    assert any("e-commerce" in p.query for p in plans) and any("SaaS" in p.query for p in plans) and any("adtech" in p.query for p in plans)


def test_the_weekly_search_finds_pages_about_any_company_once_a_week_within_its_cap(conn, monkeypatch):
    caps(conn)
    exa = FakeExa()
    out = run(conn, exa, market_search=True, max_new_requests=500)
    assert out["market_searches"] == 40 and len(market_plans(exa)) == 40 and all(p.recency_days == 10 for p in exa.plans)
    reqs = conn.execute("select organization_id, origin, requested_by from verification_requests").fetchall()
    assert len(reqs) == out["market_requests_created"] == 120          # three new pages per search, each queued for the page check
    assert {(r["organization_id"], r["origin"], r["requested_by"]) for r in reqs} == {(None, "exa_discovery", "system:market-search")}
    again = FakeExa()
    assert run(conn, again, market_search=True, now=NOW + timedelta(days=3))["market_searches"] == 0 and again.plans == []
    conn.execute("update discovery_plans set last_run_at = last_run_at - interval '8 days' where theme=%s", (ms.THEME,))
    conn.commit()
    monkeypatch.setenv("RI_MARKET_SEARCH_PER_WEEK", "5")
    later = FakeExa()
    assert run(conn, later, market_search=True)["market_searches"] == 5
    # the general daily run never runs these saved searches itself
    general = FakeExa()
    run(conn, general, coverage_searches=0, watch_searches=0, now=NOW + timedelta(days=30))
    assert market_plans(general) == []


def test_it_stops_at_its_smaller_share_of_the_exa_budget_and_waits_while_our_accounts_come_first(conn):
    caps(conn, exa=20.0, exa_spent=8.5)                       # 42.5% used: above the 40% for new companies, below the 60% for accounts
    exa = FakeExa()
    out = run(conn, exa, market_search=True)
    assert market_plans(exa) == [] and "40%" in (out["stopped"] or "")
    caps(conn)
    conn.execute("insert into scheduler_lanes(lane, last_run_at, last_result) values ('scan_rotation', now(), %s)", (jb({"sprint_left": 500, "queued_today": 0}),))
    conn.commit()
    out = run(conn, FakeExa(), market_search=True)
    assert out["market_searches"] == 0 and out["market_search_waiting_because"] == "the check of our own accounts is behind"


def test_the_lane_queues_one_background_run_a_day_and_is_pausable(conn):
    lane = scheduler.LANE["market_search"]
    assert lane.can_pause and lane.main and lane.queues == "discovery_run"
    assert ms.schedule(conn, NOW)["held_by"] == "exa_not_set_up"
    caps(conn)
    out = ms.schedule(conn, NOW)
    assert out["queued"] == 1 and out["plans_added"] == 0              # the plans were saved by the first call
    job = conn.execute("select payload from jobs where kind='discovery_run'").fetchone()
    assert job["payload"]["market_search"] is True
    assert ms.schedule(conn, NOW)["queued"] == 0                      # one a day


# ------------------------------------------------------------------ coverage
def _signal(conn, rule, days_ago):
    org = conn.execute("insert into organizations(display_name) values (%s) returning id", (f"Org {rule} {days_ago}",)).fetchone()["id"]
    ev = conn.execute("insert into events(event_key, event_type, subject_org_id, summary, extraction_model_version) values (%s,'funding_announced',%s,'x','t') returning id",
                      (f"k-{rule}-{days_ago}", org)).fetchone()["id"]
    conn.execute("insert into signals(event_id, rule_id, rule_version, organization_id, strength, demand_tier, verification_status, effective_from, reason_code, created_at) "
                 "values (%s,%s,'1',%s,2,'D3','verified',now(),'r', now() - make_interval(days => %s))", (ev, rule, org, days_ago))


def test_each_kind_says_how_often_it_was_found_by_which_collectors_and_warns_when_a_core_kind_goes_quiet(conn, caplog):
    _signal(conn, "COM-01", 5)
    _signal(conn, "COM-01", 10)
    _signal(conn, "COM-02", 90)
    conn.execute("insert into sources(source_id, display_name, source_tier, source_type, source_family, provider, signal_rule_ids, collection_method, status) "
                 "values ('reg-x','Register','S1','registry','registry','X','{MAN-01}','official_api','active')")
    ms.sync_plans(conn)
    cov = coverage(conn)
    assert cov["COM-01"]["found_30"] == 2 and cov["COM-01"]["last_found"] is not None and not cov["COM-01"]["quiet"]
    assert cov["COM-02"]["found_30"] == 0 and cov["COM-02"]["quiet"]                      # core, active, last found 90 days ago
    assert cov["MAN-01"]["quiet"] and cov["MAN-01"]["last_found"] is None                  # core, never found
    assert not cov["CAP-01"]["quiet"]                                                      # a test rule never warns
    cols = collectors(conn)
    assert cols["MAN-01"] == ["scan", "search", "registry"] and "sources" in cols["SRC-01"]
    with caplog.at_level(logging.WARNING):
        out = quiet_core_rules(conn)
    assert out["quiet"] >= 2 and "MAN-01" in out["quiet_rules"] and "COM-01" not in out["quiet_rules"]
    assert "found nothing in 60 days" in caplog.text
    assert scheduler.LANE["signal_coverage"].every_s == 86400


def test_the_signal_library_shows_coverage_on_each_tile(conn, market):  # noqa: F811
    c, h = market["c"], market["h"]
    by = {i["rule_id"]: i for i in c.get("/api/library/signals", headers=h("bdm")).json()["items"]}
    com = by["COM-01"]["coverage"]
    assert com["found_30"] >= 1 and com["last_found"] and "scan" in com["collectors"] and com["quiet"] is False
    assert by["NEG-05"]["coverage"] is None


# ------------------------------------------------------------------ nothing here reaches out
NEW_MODULES = ("ri/geo.py", "ri/identity/account_match.py", "ri/identity/discovery.py", "ri/discovery/market_search.py", "ri/signal_directory.py")
FORBIDDEN = ("lemlist", "pipedrive", "gmail", "smtp", "send_", "enrol", "reveal", "crm.")


def test_discovery_code_never_imports_email_lemlist_or_pipedrive_writers():
    import ast
    from pathlib import Path
    root = Path(__file__).resolve().parents[1] / "src"
    for rel in NEW_MODULES:
        tree = ast.parse((root / rel).read_text(encoding="utf-8"))
        names = [a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names]
        names += [(n.module or "") for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)]
        names += [a.name for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) for a in n.names]
        bad = [x for x in names if any(f in x.lower() for f in FORBIDDEN)]
        assert bad == [], (rel, bad)


def test_the_discovery_lanes_queue_no_outbound_work(conn):
    from test_r92_discovery import _finding

    from ri.identity.account_match import run as match_run
    from ri.identity.discovery import promote_candidates, qualify_candidates
    caps(conn)
    _finding(conn, "Nordlys Bank ASA", "Nordlys Bank ASA appointed a new CTO", etype="technology_leader_appointed")
    match_run(conn)
    promote_candidates(conn)
    qualify_candidates(conn)
    ms.schedule(conn, NOW)
    run(conn, FakeExa(), market_search=True)
    kinds = {r["kind"] for r in conn.execute("select distinct kind from jobs").fetchall()}
    assert not [k for k in kinds if any(f in k for f in ("lemlist", "pipedrive", "crm", "gmail", "email", "enrol", "reveal", "send", "outbound"))], kinds
    assert not conn.execute("select 1 from outbound_enrolments limit 1").fetchone()
