"""Competitor checks protect the runtime (docs/implementation/competitive-intelligence-v3-plan.md, milestone 1): a failure never looks
fresh, capped batches rotate fairly, no network call runs inside an open transaction, each check is its own small idempotent job, and a long
job keeps (and is fenced on) its lease."""
from datetime import datetime, timedelta, timezone

import pytest
from psycopg import pq

from ri import competitor_freshness as fr
from ri import competitor_sources as cs
from ri import competitor_watch as cw
from ri import competitors as ct
from ri.jobs import queue
from ri.sources.base import BudgetExceeded

NOW = datetime(2026, 12, 1, 6, 0, tzinfo=timezone.utc)


class HttpError(RuntimeError):
    def __init__(self, status):
        super().__init__(str(status))
        self.response = type("R", (), {"status_code": status})()


def row(conn, key, check):
    return conn.execute("select * from competitor_watch where competitor_key=%s and check_name=%s", (key, check)).fetchone()


# ------------------------------------------------------------------ an attempt is not a success
def test_a_failure_records_the_attempt_but_never_moves_the_success_clock(conn):
    cw.remember(conn, "acme", "homepage", "Engineering for banks", NOW)
    r = row(conn, "acme", "homepage")
    assert r["last_success_at"] == r["last_complete_success_at"] == r["last_attempt_at"] == NOW and r["completeness"] == "complete"
    later = NOW + timedelta(days=8)
    cw.remember(conn, "acme", "homepage", None, later, error="ConnectError")
    r = row(conn, "acme", "homepage")
    assert r["last_attempt_at"] == r["last_run_at"] == later                       # the attempt is recorded
    assert r["last_success_at"] == NOW and r["completeness"] == "failed"          # ... but the data is as old as it was
    assert r["last_value"] == "Engineering for banks"                              # the last good value is kept
    assert r["consecutive_failures"] == 1 and r["next_retry_at"] > later


def test_failures_back_off_then_a_success_resets(conn):
    t = NOW
    waits = []
    for _ in range(5):
        cw.remember(conn, "acme", "news", None, t, error="ReadTimeout")
        r = row(conn, "acme", "news")
        waits.append(r["next_retry_at"] - t)
        assert not cw.due(conn, "acme", "news", 7, t + timedelta(minutes=1))     # never hammered straight away
        assert cw.due(conn, "acme", "news", 7, r["next_retry_at"])                # due again once the back-off is over
        t = r["next_retry_at"]
    assert all(b > a for a, b in zip(waits, waits[1:], strict=False))             # 6 h, 12 h, 24 h ... growing
    assert max(waits) <= timedelta(hours=cw.RETRY_MAX_HOURS * 1.16)
    cw.remember(conn, "acme", "news", {"pages": 3}, t)
    r = row(conn, "acme", "news")
    assert r["consecutive_failures"] == 0 and r["next_retry_at"] is None and r["last_error"] is None
    assert not cw.due(conn, "acme", "news", 7, t + timedelta(days=1)) and cw.due(conn, "acme", "news", 7, t + timedelta(days=7))


def test_a_partial_read_is_fresh_but_not_complete(conn):
    cw.remember(conn, "acme", "careers", {"total": 3}, NOW)
    cw.remember(conn, "acme", "careers", {"total": 2}, NOW + timedelta(days=7), error="nofluffjobs: ReadTimeout", outcome="partial")
    r = row(conn, "acme", "careers")
    assert r["completeness"] == "partial" and r["last_success_at"] == NOW + timedelta(days=7)
    assert r["last_complete_success_at"] == NOW and r["last_error"] == "nofluffjobs: ReadTimeout"
    with pytest.raises(ValueError):
        cw.remember(conn, "acme", "careers", {}, NOW, outcome="mostly")


def test_freshness_counts_a_check_that_keeps_failing_as_late(conn):
    ct.load_seed(conn)
    key = next(c["key"] for c in cw.tracked(conn) if c["tier"] == 1)
    cw.remember(conn, key, "homepage", "x", NOW - timedelta(days=20))             # last success 20 days ago (cadence 7)
    cw.remember(conn, key, "homepage", None, NOW - timedelta(hours=1), error="ConnectError")
    out = fr.freshness(conn, can_refresh=False)
    firm = out["firms"][key]
    assert "homepage" in firm["late"]                                            # tried an hour ago, still late
    hp = firm["checks"]["homepage"]
    assert hp["completeness"] == "failed" and hp["at"].startswith((NOW - timedelta(days=20)).date().isoformat())
    check = next(c for c in out["checks"] if c["key"] == "homepage")
    assert check["failing"] == 1 and check["late"] >= 1


# ------------------------------------------------------------------ fair rotation
def test_a_capped_batch_rotates_through_every_firm(conn):
    ct.load_seed(conn)
    comps = [c for c in cw.tracked(conn) if (c.get("url") or "").startswith("https://") and c["tier"] in (1, 2)]
    pages = {c["url"]: f"<h1>{c['name']} builds software</h1>" for c in comps}
    seen: set[str] = set()
    t = NOW
    for _ in range(len(comps) // cw.HOMEPAGES_PER_RUN + 1):
        calls: list[str] = []
        cw.homepages(conn, comps, lambda u, calls=calls: calls.append(u) or pages[u], t)
        seen |= set(calls)
        t += timedelta(days=1)
    assert seen == {c["url"] for c in comps}                                     # nobody is skipped for ever


def test_a_never_checked_firm_goes_first_but_cannot_starve_known_firms_for_ever(conn):
    comps = [{"key": "old", "tier": 1}, {"key": "new", "tier": 3}]
    cw.remember(conn, "old", "sitemap", {}, NOW - timedelta(days=8))             # a little late for its 7-day cadence
    order = lambda now: [c["key"] for c in cw.most_overdue(conn, comps, "sitemap", now, lambda c: 7)]     # noqa: E731
    assert order(NOW) == ["new", "old"]
    assert order(NOW + timedelta(days=7)) == ["old", "new"]                       # 15 days late outranks "never checked" (aging)


# ------------------------------------------------------------------ no network inside an open transaction
def test_no_fetch_runs_inside_an_open_transaction(conn):
    ct.load_seed(conn)
    states = []

    def fetch(url):
        states.append(conn.info.transaction_status)
        if url.endswith("sitemap.xml"):
            return "<urlset><url><loc>https://x.example/services/banking/</loc></url></urlset>"
        raise HttpError(404)
    for check in ("sitemap", "homepage", "registers", "clutch"):
        cw.run_check(conn, check, fetch=fetch, now=NOW)
    assert states and all(s == pq.TransactionStatus.IDLE for s in states)


# ------------------------------------------------------------------ one small job per check
def test_a_check_job_is_idempotent_within_its_cadence(conn):
    ct.load_seed(conn)
    calls: list[str] = []
    fetch = lambda u: calls.append(u) or "<h1>Same headline</h1>"                 # noqa: E731
    first = cw.run_check(conn, "homepage", fetch=fetch, now=NOW)
    assert first["homepages_checked"] == cw.HOMEPAGES_PER_RUN and first["check"] == "homepage"
    calls.clear()
    again = cw.run_check(conn, "homepage", fetch=fetch, now=NOW + timedelta(hours=3))
    assert again["homepages_checked"] == len(calls)
    checked_first = {r["competitor_key"] for r in conn.execute("select competitor_key from competitor_watch where check_name='homepage' and last_success_at=%s", (NOW,)).fetchall()}
    assert len(checked_first) == cw.HOMEPAGES_PER_RUN
    assert not {c["key"] for c in cw.tracked(conn) if c.get("url") in calls} & checked_first     # the second run moved on to other firms


def test_unknown_check_is_refused(conn):
    with pytest.raises(ValueError):
        cw.run_check(conn, "linkedin", fetch=lambda u: "")


def test_the_handler_runs_one_check_and_rejects_a_bad_payload(conn, monkeypatch):
    from ri.jobs.handlers import build_handlers
    ct.load_seed(conn)
    monkeypatch.setattr(cw, "http_fetch", lambda url, headers=None: "<h1>Hello</h1>")
    handlers = build_handlers(connector_factory=lambda sid: None, extractor_factory=lambda c: None)
    jid, _ = queue.enqueue(conn, "competitor_check", {"check": "homepage", "day": NOW.date().isoformat()})
    conn.commit()
    assert queue.run_one(conn, "w1", handlers, ["competitor_check"]) == "completed"
    done = conn.execute("select status, result from jobs where id=%s", (jid,)).fetchone()
    assert done["result"]["check"] == "homepage" and done["result"]["homepages_checked"] >= 1
    queue.enqueue(conn, "competitor_check", {"check": "nope", "day": "x"})
    conn.commit()
    assert queue.run_one(conn, "w1", handlers, ["competitor_check"]) == "permanent_failed"


# ------------------------------------------------------------------ lease renewal, fenced on the claiming worker
def test_a_long_job_renews_its_lease_and_stops_when_it_lost_it(conn):
    jid, _ = queue.enqueue(conn, "competitor_check", {"check": "homepage", "day": "d"})
    conn.commit()
    job = queue.claim(conn, "w1", ["competitor_check"])
    conn.commit()
    conn.execute("update jobs set lease_expires_at = now() + interval '5 seconds' where id=%s", (jid,))
    conn.commit()
    queue.renew_lease(conn, job, every_s=0)
    left = conn.execute("select lease_expires_at - now() as l from jobs where id=%s", (jid,)).fetchone()["l"]
    assert left > timedelta(seconds=queue.LEASE_SECONDS - 30)
    conn.execute("update jobs set claimed_by='w2' where id=%s", (jid,))          # the lease expired and another worker took it over
    conn.commit()
    with pytest.raises(queue.LeaseLost):
        queue.renew_lease(conn, job, every_s=0)


# ------------------------------------------------------------------ incomplete sources never look like change
def test_a_partly_loaded_job_board_keeps_the_last_counts_and_raises_no_hiring_move(conn):
    ct.load_seed(conn)
    full = "<urlset>" + "".join(f"<url><loc>https://justjoin.it/job-offer/stx-next-role-{i}</loc></url>" for i in range(30)) + "</urlset>"

    def good(url):
        if url == cw.JOBS_SITEMAP.format(0):
            return full
        raise HttpError(404)                                                     # the list simply ends
    cw.open_roles(conn, cw.tracked(conn), good, NOW)
    assert conn.execute("select profile->'jobs'->>'n' n from competitors where key='stx-next'").fetchone()["n"] == "30"

    def broken(url):
        if url == cw.JOBS_SITEMAP.format(0):
            return "<urlset><url><loc>https://justjoin.it/job-offer/stx-next-role-1</loc></url></urlset>"
        raise HttpError(503)                                                     # part 1 failed: the list is incomplete
    assert cw.open_roles(conn, cw.tracked(conn), broken, NOW + timedelta(days=8)) == {}
    assert conn.execute("select profile->'jobs'->>'n' n from competitors where key='stx-next'").fetchone()["n"] == "30"
    assert not conn.execute("select 1 from competitor_moves where added_by='collector:jobs' and happened_on=%s",
                            ((NOW + timedelta(days=8)).date().isoformat(),)).fetchone()        # the broken read raised no move at all
    r = row(conn, "_all", "jobs")
    assert r["completeness"] == "failed" and "part 1" in r["last_error"]


def test_news_goes_on_after_one_failed_query_and_stops_when_the_budget_is_used_up(conn):
    ct.load_seed(conn)
    comps = [c for c in cw.tracked(conn) if c["tier"] == 1][:3]
    asked = []

    def flaky(purpose, body):
        asked.append(purpose)
        if len(asked) == 1:
            raise HttpError(500)
        return []
    out = cw.news(conn, comps, flaky, NOW)
    assert out["news_searches"] == 3 and out["news_failed"] == 1                 # one bad answer does not stop the others
    asked.clear()

    def broke(purpose, body):
        asked.append(purpose)
        raise BudgetExceeded("exa monthly cap")
    others = [c for c in cw.tracked(conn) if c["tier"] == 1][3:6]
    out = cw.news(conn, others, broke, NOW)
    assert len(asked) == 1 and out["news_failed"] == 1                           # no budget: stop at once


def test_tender_window_restarts_from_the_last_complete_read(conn):
    ct.load_seed(conn)
    cw.remember(conn, "_all", "tenders", {}, NOW - timedelta(days=5))            # complete five days ago
    cw.remember(conn, "_all", "tenders", {}, NOW - timedelta(days=1), error="bzp: ReadTimeout", outcome="partial")
    asked: list[str] = []

    def fetch(url):
        asked.append(url)
        return "[]" if "ezamowienia" in url else '{"releases": []}'
    cs.tenders(conn, cw.tracked(conn), fetch, NOW, sleep=lambda s: None)
    first_bzp = min(u for u in asked if "ezamowienia" in u)
    assert (NOW - timedelta(days=6)).date().isoformat() in first_bzp            # the failed days are read again (one day of overlap)
    assert row(conn, "_all", "tenders")["completeness"] == "complete"
