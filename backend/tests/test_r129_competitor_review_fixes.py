"""Regression tests for the Phase 2 review (docs/implementation/competitive-intelligence-v3-progress.md): the identity pass never overwrites a
decision made while it ran, a company taken a moment ago becomes a review, a switched-off source is neither late nor failing, a lost lease
drops the unit of work instead of committing it, a failed UK tender read is not called a cut-off, and the switched-off sources are skipped by
every path (news, cases, "Check now")."""
from datetime import datetime, timedelta, timezone

import pytest

from ri import competitor_cases as cc
from ri import competitor_freshness as fr
from ri import competitor_identity as ci
from ri import competitor_readmodel as rm
from ri import competitor_sourceplan as sp
from ri import competitor_sources as cs
from ri import competitor_watch as cw
from ri import competitors as ct
from ri.db import connect
from ri.jobs import queue

NOW = datetime(2026, 12, 1, 6, 0, tzinfo=timezone.utc)


def org(conn, name, country=None, ids=()):
    oid = str(conn.execute("insert into organizations(display_name, country_code) values (%s,%s) returning id", (name, country)).fetchone()["id"])
    for scheme, juris, ident in ids:
        conn.execute("insert into organization_identifiers(organization_id, scheme, jurisdiction, identifier) values (%s,%s,%s,%s)", (oid, scheme, juris, ident))
    return oid


def link(conn, key):
    return conn.execute("select organization_id, link_status, link_reason, link_candidates, linked_by from competitors where key=%s", (key,)).fetchone()


# ------------------------------------------------------------------ identity
def test_the_daily_pass_never_overwrites_a_decision_made_while_it_ran(conn, db_url, monkeypatch):
    ct.load_seed(conn)
    org(conn, "10Clouds", country="PL")
    ci.link_all(conn, now=NOW)
    assert link(conn, "10clouds")["link_status"] == "review"
    real = ci.propose

    def racing(c, row, taken):
        if row["key"] == "10clouds":                     # a person rejects the candidate in another session, after the pass read the firm
            with connect(db_url) as other:
                ci.decide(other, "10clouds", action="reject", actor="ra@x")
                other.commit()
        return real(c, row, taken)
    monkeypatch.setattr(ci, "propose", racing)
    ci.link_all(conn, now=NOW + timedelta(days=1))
    r = link(conn, "10clouds")
    assert r["link_status"] == "rejected" and r["link_reason"] == "manual" and r["linked_by"] == "ra@x" and r["link_candidates"] == []
    monkeypatch.setattr(ci, "propose", real)
    ci.link_all(conn, now=NOW + timedelta(days=2))       # the next pass finds nothing new: the person's reason stays
    assert link(conn, "10clouds")["link_status"] == "rejected" and link(conn, "10clouds")["link_reason"] == "manual"


def test_a_company_linked_to_another_firm_a_moment_ago_becomes_a_review(conn, monkeypatch):
    ct.load_seed(conn)
    tsh = org(conn, "TSH", ids=[("KRS", "PL", "0000435101")])
    conn.execute("update competitors set organization_id=%s, link_status='linked', linked_by='p@x' where key='netguru'", (tsh,))
    stale = {"status": "linked", "organization_id": tsh, "reason": "registry_number", "candidates": []}      # worked out before netguru took it
    monkeypatch.setattr(ci, "propose", lambda c, row, taken: stale)
    ci.link_all(conn, now=NOW, keys=["the-software-house"])
    r = link(conn, "the-software-house")
    assert r["link_status"] == "review" and r["link_reason"] == "company_linked_to_another_firm" and [str(x) for x in r["link_candidates"]] == [tsh]


def test_our_own_row_and_retired_firms_take_no_identity_decision(conn):
    ct.load_seed(conn)
    us = conn.execute("select key from competitors where is_us").fetchone()["key"]
    with pytest.raises(KeyError):
        ci.decide(conn, us, action="reset", actor="ra@x")
    conn.execute("update competitors set retired_at=now() where key='neontri'")
    with pytest.raises(KeyError):
        ci.decide(conn, "neontri", action="reset", actor="ra@x")


# ------------------------------------------------------------------ switched-off sources
def test_a_switched_off_source_is_neither_late_nor_failing(conn):
    ct.load_seed(conn)
    for _ in range(3):
        cw.remember(conn, "neontri", "clutch", None, NOW - timedelta(days=120), error="HTTPStatusError")
    f = fr.freshness(conn, can_refresh=False)
    assert "clutch" in f["firms"]["neontri"]["late"] and "clutch" in f["firms"]["neontri"]["errors"]
    before = next(c for c in f["checks"] if c["key"] == "clutch")
    sp.switch_off(conn, "neontri", "clutch", status="blocked", reason="Profile removed from Clutch", actor="mkt@x")
    f = fr.freshness(conn, can_refresh=False)
    assert "clutch" not in f["firms"]["neontri"]["late"]
    assert "clutch" not in f["firms"]["neontri"]["errors"] and f["firms"]["neontri"]["switchedOff"] == ["clutch"]
    after = next(c for c in f["checks"] if c["key"] == "clutch")
    assert after["firms"] == before["firms"] - 1 and after["switchedOff"] == 1 and after["failing"] == before["failing"] - 1
    conn.commit()
    rm.rebuild(conn)
    item = next(i for i in rm.firms(conn, limit=200)["items"] if i["key"] == "neontri")
    assert "clutch" not in item["freshness"]["failing"] and "clutch" not in item["freshness"]["late"] and item["freshness"]["switchedOff"] == ["clutch"]


def test_news_cases_and_check_now_skip_a_switched_off_source(conn):
    ct.load_seed(conn)
    comps = cw.tracked(conn, lean=True)
    off, on = [c for c in comps if c["tier"] == 1][:2]
    sp.switch_off(conn, off["key"], "news", status="not_applicable", reason="Name too common to search", actor="mkt@x")
    searched: list[str] = []

    def search(purpose, body):
        searched.append(purpose)
        return []
    cw.news(conn, [off, on], search, NOW)
    assert searched == [f"competitor_news:{on['key']}"]
    for check in sp.CHECKS:                                     # every per-firm source switched off: "Check now" reads nothing at all
        sp.switch_off(conn, off["key"], check, status="blocked", reason="Site refuses automated reading", actor="mkt@x")
    asked: list[str] = []

    def fetch(url, **kw):
        asked.append(url)
        return ""

    def ask(*a, **kw):
        raise AssertionError("no case study is read")
    assert cc.run(conn, fetch=fetch, ask=ask, now=NOW, only=off["key"])["firms"] == 0
    searched.clear()
    out = cw.refresh_firm(conn, off["key"], fetch=fetch, search=search, post=lambda url, body: asked.append(url) or "{}", ask=ask, now=NOW)
    assert asked == [] and searched == [] and not out.get("errors")


# ------------------------------------------------------------------ jobs and collectors
def test_a_lost_lease_drops_the_unit_of_work_instead_of_committing_it(conn):
    ct.load_seed(conn)
    jid, _ = queue.enqueue(conn, "competitor_check", {"check": "homepage", "day": "d"})
    conn.commit()
    job = queue.claim(conn, "w1", ["competitor_check"])
    conn.commit()
    conn.execute("update jobs set claimed_by='w2' where id=%s", (jid,))          # the lease ran out and another worker took the job
    conn.commit()
    call = cw.guarded(conn, lambda url: "page", renew=lambda: queue.renew_lease(conn, job, every_s=0))
    cw.remember(conn, "neontri", "homepage", {"hero": "x"}, NOW)                   # the unit of work, not committed yet
    with pytest.raises(queue.LeaseLost):
        call("https://x.example/")
    assert not conn.execute("select 1 from competitor_watch where competitor_key='neontri'").fetchone()


def test_a_failed_uk_tender_read_is_not_reported_as_cut_off(conn):
    ct.load_seed(conn)

    def fetch(url):
        if "contractsfinder" in url:
            raise RuntimeError("boom")
        return "[]" if "ezamowienia" in url else '{"releases": []}'
    cs.tenders(conn, cw.tracked(conn, lean=True), fetch, NOW, sleep=lambda s: None)
    err = conn.execute("select last_error from competitor_watch where competitor_key='_all' and check_name='tenders'").fetchone()["last_error"]
    assert "cf: RuntimeError" in err and "stopped after" not in err


def test_the_source_plan_reads_only_whether_a_feed_was_found(conn):
    ct.load_seed(conn)
    tsh = next(c for c in cw.tracked(conn, lean=True) if c["key"] == "the-software-house")
    cw.remember(conn, tsh["key"], "feed", {"feed": None, "seen": [f"h{i}" for i in range(400)]}, NOW)
    assert sp.plan(conn, [tsh])[tsh["key"]]["feed"]["status"] in ("missing", "active")
    no_feed = {**tsh, "track": {**(tsh.get("track") or {}), "rss": None}}
    assert sp.plan(conn, [no_feed])[tsh["key"]]["feed"]["status"] == "missing"
    cw.remember(conn, tsh["key"], "feed", {"seen": ["a"]}, NOW + timedelta(days=1))           # no 'feed' key: not "none found"
    assert sp.plan(conn, [no_feed])[tsh["key"]]["feed"]["status"] == "active"
