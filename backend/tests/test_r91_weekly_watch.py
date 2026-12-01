"""Weekly targeted web search of the P1 accounts, for what free sources cannot see (a new technology leader, funding with a stated build,
a named programme). Once a week per account, inside the automatic 60% share of the Exa budget, never paying twice for a page already seen.
Exa is a fake (test_r47's); names are invented."""
from __future__ import annotations

from datetime import timedelta

from test_r47_discovery_coverage import NOW, FakeExa, caps, mk_target, run

from ri.discovery.run import WATCH_THEME, WATCH_WINDOW_DAYS, due_count


def p1(conn, name, priority="P1"):
    oid = mk_target(conn, name)
    conn.execute("UPDATE organizations SET list_priority=%s WHERE id=%s", (priority, oid))
    return oid


def watch_plans(exa):
    return [p for p in exa.plans if p.sector == WATCH_THEME]


def test_each_p1_account_gets_one_targeted_search_a_week_and_others_none(conn):
    caps(conn)
    a, b = p1(conn, "Kestrel Bank"), p1(conn, "Osprey Bank")
    p1(conn, "Heron Bank", priority="P2")
    conn.commit()
    exa = FakeExa()
    out = run(conn, exa, coverage_searches=0)
    searched = watch_plans(exa)
    assert out["watch_accounts_searched"] == 2 and len(searched) == 2
    assert all("CTO" in p.query and "funding" in p.query and p.recency_days == WATCH_WINDOW_DAYS for p in searched)
    assert {p.query.split('"')[1] for p in searched} == {"Kestrel Bank", "Osprey Bank"}
    assert conn.execute("select count(*) n from discovery_plans where theme=%s and organization_id = any(%s::uuid[]) and last_run_at is not null",
                        (WATCH_THEME, [a, b])).fetchone()["n"] == 2
    again = FakeExa()
    assert run(conn, again, coverage_searches=0, now=NOW + timedelta(days=6))["watch_accounts_searched"] == 0 and watch_plans(again) == []
    week = FakeExa()
    assert run(conn, week, coverage_searches=0, now=NOW + timedelta(days=8))["watch_accounts_searched"] == 2


def test_it_stays_inside_the_automatic_share_and_never_pays_twice_for_a_page(conn):
    p1(conn, "Kestrel Bank")
    caps(conn, exa=20.0, exa_spent=11.999)                  # 60% of $20 is $12: one more search would pass it
    exa = FakeExa()
    out = run(conn, exa, coverage_searches=0)
    assert watch_plans(exa) == [] and "60%" in (out["stopped"] or "")
    conn.execute("UPDATE provider_budgets SET spent=0 WHERE provider='exa'")
    conn.commit()
    first = run(conn, FakeExa(), coverage_searches=0)
    created = first["requests_created"]
    assert created >= 1
    conn.execute("UPDATE discovery_plans SET last_run_at = last_run_at - interval '8 days' WHERE theme=%s", (WATCH_THEME,))
    conn.commit()
    second = run(conn, FakeExa(), coverage_searches=0, now=NOW)       # the same four pages: only the one not queued last week is new
    assert second["watch_accounts_searched"] == 1 and created == 3 and second["requests_created"] == 1
    urls = [r["url"] for r in conn.execute("select url from verification_requests").fetchall()]
    assert len(urls) == len(set(urls)) == 4


def test_a_due_weekly_search_queues_the_daily_run_and_zero_switches_it_off(conn, monkeypatch):
    p1(conn, "Kestrel Bank")
    caps(conn)
    conn.commit()
    assert due_count(conn, 7, NOW) >= 1
    exa = FakeExa()
    assert run(conn, exa, coverage_searches=0, watch_searches=0).get("watch_accounts_searched") is None and watch_plans(exa) == []
