"""Competitor discovery by web search (ri/competitor_discovery.py, Phase 5.2): a fixed matrix of query families asked through Exa in its
low-cost mode, only with a budget of its own, a few a day, outside transactions; each company site found becomes a candidate checked for
free like any other. All names and sites are made up."""
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from ri import competitor_discovery as cd
from ri import competitor_watch as cw
from ri import competitors as ct
from ri.api.app import create_app
from ri.api.auth import make_dev_token
from ri.config import Settings
from ri.db import Database
from ri.sources.base import BudgetExceeded

NOW = datetime(2026, 12, 9, 9, 0, tzinfo=timezone.utc)
SECRET = "x" * 32


def _pages(tracked_url):
    return [
        {"url": "https://www.brightforge.example.ro/", "title": "Brightforge | Custom software development", "text": "We build software."},
        {"url": "https://brightforge.example.ro/about", "title": "About Brightforge", "text": "again the same firm"},          # same host once
        {"url": "https://clutch.co/profile/someone", "title": "Someone - Clutch", "text": "directory"},                     # a directory
        {"url": tracked_url, "title": "A firm we track", "text": "tracked"},                                               # already tracked
        {"url": "https://sava-dev.example.rs/", "title": "Home", "text": "Sava Dev"},                                       # name from the site
        {"url": "ftp://odd.example.com/", "title": "odd", "text": ""},
    ]


class FakeSearch:
    def __init__(self, conn, pages=None, fail=None):
        self.conn, self.pages, self.fail, self.calls = conn, pages or [], fail, []

    def __call__(self, purpose, body):
        assert self.conn.info.transaction_status.name == "IDLE"          # the guarded caller committed: nothing is held open during the call
        self.calls.append(body)
        if self.fail:
            raise self.fail
        return self.pages if len(self.calls) == 1 else []


def _ledger(conn):
    return conn.execute("SELECT entry, amount FROM budget_ledger WHERE provider='exa' AND kind='competitor_discovery' ORDER BY id").fetchall()


def test_the_matrix_is_fixed_fingerprinted_and_low_cost():
    m = cd.matrix()
    assert len(m) == len(cd.FAMILIES) * len(cd.COUNTRIES) + len(cd.LOCAL) and len({q["fingerprint"] for q in m}) == len(m)
    b = m[0]["body"]
    assert b["type"] == "lite" and b["category"] == "company" and b["numResults"] <= 10
    assert not {"startPublishedDate", "endPublishedDate", "includeText", "excludeText", "livecrawl"} & set(b)   # not allowed with company / deprecated
    assert "clutch.co" in b["excludeDomains"] and len(b["excludeDomains"]) <= 1200
    assert cd.fingerprint(dict(b)) == m[0]["fingerprint"]                                                      # the same request, the same key


def test_search_stays_off_without_a_budget_of_its_own(conn, monkeypatch):
    ct.load_seed(conn)
    monkeypatch.delenv("RI_COMPETITOR_DISCOVERY_SEARCH_USD", raising=False)
    s = FakeSearch(conn)
    assert cd.search_new(conn, cw.guarded(conn, s), NOW) == {"search": "off"}
    assert s.calls == [] and _ledger(conn) == []
    assert conn.execute("SELECT count(*) AS n FROM competitor_discovery_queries").fetchone()["n"] == len(cd.matrix())
    assert cd.search_new(conn, None, NOW) == {"search": "no_client"}                                          # Exa not set up at all


def test_a_budgeted_run_asks_a_few_queries_and_records_company_sites(conn, monkeypatch):
    ct.load_seed(conn)
    tracked = next(c for c in cw.tracked(conn) if c.get("url"))
    monkeypatch.setenv("RI_COMPETITOR_DISCOVERY_SEARCH_USD", "1")
    monkeypatch.setenv("RI_COMPETITOR_DISCOVERY_SEARCHES", "2")
    s = FakeSearch(conn, _pages(tracked["url"]))
    out = cd.search_new(conn, cw.guarded(conn, s), NOW)
    assert out == {"searches": 2, "search_results": 3, "search_new": 2} and len(s.calls) == 2
    first = conn.execute("SELECT * FROM competitor_discovery_queries WHERE runs = 1 AND last_new = 2").fetchone()
    assert (first["cell"] or {}).get("country") != "PL"                         # Poland is the best covered country: asked later
    assert len({c["query"].split(" in ")[0][:20] for c in s.calls}) == 2                                     # two families, not one twice
    assert first["ttl_days"] == cd.TTL_DAYS and first["next_due_at"] == NOW + timedelta(days=cd.TTL_DAYS)
    empty = conn.execute("SELECT * FROM competitor_discovery_queries WHERE runs = 1 AND last_new = 0").fetchone()
    assert empty["ttl_days"] == cd.TTL_DAYS * 2                                 # found nothing new: asked half as often
    rows = {r["name"]: r for r in conn.execute("SELECT * FROM competitor_candidates").fetchall()}
    assert set(rows) == {"Brightforge", "Sava-dev", "A firm we track"}
    assert rows["Brightforge"]["domain"] == "brightforge.example.ro" and rows["Brightforge"]["country"] is None   # where we looked is not where it is
    assert (rows["A firm we track"]["status"], rows["A firm we track"]["competitor_key"]) == ("known", tracked["key"])   # matched by its website
    sight = conn.execute("SELECT * FROM competitor_candidate_sightings WHERE candidate_id=%s", (rows["Brightforge"]["id"],)).fetchone()
    assert sight["source"] == "search" and sight["source_ref"] == first["fingerprint"] and "Custom software" in sight["excerpt"]
    assert [e["entry"] for e in _ledger(conn)] == ["reserve", "settle", "reserve", "settle"]
    lane = conn.execute("SELECT cap, reserved, spent FROM provider_budgets WHERE provider='exa' AND kind='competitor_discovery'").fetchone()
    assert float(lane["cap"]) == 1 and float(lane["reserved"]) == 0 and float(lane["spent"]) == pytest.approx(2 * cd.SEARCH_EST)
    again = FakeSearch(conn)
    cd.search_new(conn, cw.guarded(conn, again), NOW)
    assert again.calls and again.calls[0]["query"] not in {c["query"] for c in s.calls}                       # the asked ones are not due yet
    cd.qualify(conn, cw.guarded(conn, lambda u: "<p>Custom software development and dedicated teams.</p>"), NOW)
    assert conn.execute("SELECT status FROM competitor_candidates WHERE name='Brightforge'").fetchone()["status"] == "qualified"


def test_the_lane_cap_and_provider_stops_end_the_run(conn, monkeypatch):
    ct.load_seed(conn)
    monkeypatch.setenv("RI_COMPETITOR_DISCOVERY_SEARCH_USD", "0.03")          # room for one reservation of 0.02
    monkeypatch.setenv("RI_COMPETITOR_DISCOVERY_SEARCHES", "5")
    s = FakeSearch(conn)
    out = cd.search_new(conn, cw.guarded(conn, s), NOW)
    assert out["searches"] == 1 and out["search_stopped"] == "BudgetExceeded" and len(s.calls) == 1
    monkeypatch.setenv("RI_COMPETITOR_DISCOVERY_SEARCH_USD", "1")
    shared = FakeSearch(conn, fail=BudgetExceeded("exa/monthly"))            # the shared Exa cap is used up
    out = cd.search_new(conn, cw.guarded(conn, shared), NOW + timedelta(days=1))
    assert out["searches"] == 0 and out["search_stopped"] == "BudgetExceeded" and len(shared.calls) == 1
    lane = conn.execute("SELECT reserved FROM provider_budgets WHERE provider='exa' AND kind='competitor_discovery'").fetchone()
    assert float(lane["reserved"]) == 0                                       # the reservation was released
    odd = FakeSearch(conn, fail=ValueError("bad answer"))
    out = cd.search_new(conn, cw.guarded(conn, odd), NOW + timedelta(days=2))
    assert out["searches"] == 0 and "search_stopped" not in out and len(odd.calls) == 5                  # one query's failure, not the provider's
    failed = conn.execute("SELECT count(*) AS n FROM competitor_discovery_queries WHERE last_error='ValueError'").fetchone()["n"]
    assert failed == 5


def test_the_daily_check_passes_search_and_the_page_reads_without_writing(conn, monkeypatch, db_url):
    ct.load_seed(conn)
    monkeypatch.setenv("RI_COMPETITOR_DISCOVERY_SEARCH_USD", "1")
    monkeypatch.setenv("RI_COMPETITOR_DISCOVERY_SEARCHES", "1")
    conn.execute("insert into users(email, display_name, role, team) values ('mkt@x','mkt','marketing','t1')")
    conn.commit()
    s = FakeSearch(conn, [{"url": "https://northlake.example.pt/", "title": "Northlake Software", "text": ""}])
    out = cw.run_check(conn, "discovery", fetch=lambda u: "<p>software house, custom software</p>", search=s, now=NOW)
    assert out["searches"] == 1 and out["search_new"] == 1 and out["pages_qualified"] == 1
    conn.commit()
    before = conn.execute("SELECT count(*) AS n FROM budget_ledger").fetchone()["n"]
    db = Database(db_url, max_size=4)
    try:
        c = TestClient(create_app(Settings(env="development", auth_mode="dev", dev_auth_secret=SECRET), db=db))
        d = c.get("/api/competitors/candidates", headers={"Authorization": f"Bearer {make_dev_token(SECRET, 'mkt@x')}"}).json()
    finally:
        db.close()
    assert d["search"]["on"] is True and d["search"]["cap"] == 1 and d["search"]["perRun"] == 1 and d["search"]["searchesThisMonth"] == 1
    fam = {f["family"]: f for f in d["search"]["families"]}
    assert sum(f["runs"] for f in fam.values()) == 1 and sum(f["firms"] for f in fam.values()) == 1 and sum(f["useful"] for f in fam.values()) == 1
    assert {y["source"] for y in d["yield"]} == {"search"}
    assert conn.execute("SELECT count(*) AS n FROM budget_ledger").fetchone()["n"] == before                  # reading the page spends nothing


def test_the_lane_is_charged_what_exa_reported(conn, monkeypatch):
    from ri import usage
    ct.load_seed(conn)
    monkeypatch.setenv("RI_COMPETITOR_DISCOVERY_SEARCH_USD", "1")
    monkeypatch.setenv("RI_COMPETITOR_DISCOVERY_SEARCHES", "1")

    def search(purpose, body):                       # what ExaSearcher writes after a search: the cost Exa reported, under this purpose
        usage.record(conn, provider="exa", operation="competitor_discovery", units=1, unit="searches", cost_usd=0.008, cost_basis="reported",
                     detail={"purpose": purpose})
        conn.commit()
        return []
    cd.search_new(conn, cw.guarded(conn, search), NOW)
    assert [float(e["amount"]) for e in _ledger(conn)] == [cd.SEARCH_EST, 0.008]
    lane = conn.execute("SELECT spent FROM provider_budgets WHERE provider='exa' AND kind='competitor_discovery'").fetchone()
    assert float(lane["spent"]) == pytest.approx(0.008)
    assert float(conn.execute("SELECT last_cost_usd FROM competitor_discovery_queries WHERE runs=1").fetchone()["last_cost_usd"]) == pytest.approx(0.008)
