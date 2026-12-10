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



def test_freshness_for_one_firm_or_none_keeps_the_totals_and_the_running_list(conn):
    ct.load_seed(conn)
    key = next(c["key"] for c in cw.tracked(conn) if c["tier"] == 1)
    cw.remember(conn, key, "homepage", None, NOW - timedelta(hours=1), error="ConnectError")
    conn.execute("INSERT INTO jobs(kind, payload, payload_hash, idempotency_key, status) VALUES ('competitor_refresh', %s, 'x', 'r1', 'scheduled')",
                 (f'{{"key": "{key}"}}',))
    full = fr.freshness(conn, can_refresh=False)
    one = fr.freshness(conn, can_refresh=False, firms_of=key)
    none = fr.freshness(conn, can_refresh=False, firms_of="none")
    assert one["firms"] == {key: full["firms"][key]} and none["firms"] == {}
    for x in (one, none):                                                         # the strip's totals and the running list are unchanged
        assert {k: v for k, v in x.items() if k not in ("firms", "now")} == {k: v for k, v in full.items() if k not in ("firms", "now")}
    assert full["refreshing"] == [key] and full["firms"][key]["refreshing"]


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


def test_a_lost_lease_stops_the_collector_without_blaming_the_firms_left(conn):
    ct.load_seed(conn)
    calls = []

    def renew():
        if calls:
            raise queue.LeaseLost()
    fetch = cw.guarded(conn, lambda u: calls.append(u) or "<h1>Hi</h1>", renew=renew)
    with pytest.raises(queue.LeaseLost):                                         # not swallowed by the per-firm `except Exception`
        cw.homepages(conn, cw.tracked(conn), fetch, NOW)
    assert len(calls) == 1
    assert not conn.execute("select 1 from competitor_watch where check_name='homepage' and completeness='failed'").fetchone()


def test_a_worker_that_lost_its_job_writes_nothing_to_it(conn, db_url):
    import psycopg

    def take_over(job):                                                          # the lease ran out and w2 took the job (another session)
        with psycopg.connect(db_url, autocommit=True) as other:
            other.execute("update jobs set claimed_by='w2' where id=%s", (job["id"],))

    def wrapped(c, job):
        c.execute("insert into audit_events(actor, operation, record_type) values ('t','handler_wrote','x')")
        take_over(job)
        return {"ok": True}

    def failing(c, job):
        take_over(job)
        raise RuntimeError("boom")
    failing.own_transactions = True

    def own(c, job):
        take_over(job)
        return {"ok": True}
    own.own_transactions = True
    for kind, handler in (("t_wrapped", wrapped), ("t_failed", failing), ("t_own", own)):
        jid, _ = queue.enqueue(conn, kind, {}, max_attempts=1)
        conn.commit()
        assert queue.run_one(conn, "w1", {kind: handler}, [kind]) == "lease_lost"
        j = conn.execute("select status, claimed_by, result from jobs where id=%s", (jid,)).fetchone()
        assert j["status"] == "claimed" and j["claimed_by"] == "w2" and not j["result"]          # the new owner's row is untouched
    assert not conn.execute("select 1 from audit_events where operation='handler_wrote'").fetchone()   # the wrapped handler's writes rolled back
    assert not conn.execute("select 1 from dead_letters").fetchone()


def test_an_error_inside_a_check_retries_and_only_a_bad_check_name_is_permanent(conn, monkeypatch):
    from ri.jobs.handlers import build_handlers
    ct.load_seed(conn)

    def bad_json(conn, comps, fetch, post, search, now, sleep):
        raise ValueError("Expecting value: line 1 column 1")
    monkeypatch.setattr(cw, "_steps", lambda: {"homepage": bad_json})
    handlers = build_handlers(connector_factory=lambda sid: None, extractor_factory=lambda c: None)
    queue.enqueue(conn, "competitor_check", {"check": "homepage", "day": "d"})
    conn.commit()
    assert queue.run_one(conn, "w1", handlers, ["competitor_check"]) == "retryable_failed"


def test_the_read_model_notices_an_outcome_change_inside_the_same_job(conn):
    from ri import competitor_readmodel as rm
    ct.load_seed(conn)
    cw.remember(conn, "acme", "homepage", "x", NOW)
    conn.commit()
    before = rm.watermark(conn)
    cw.remember(conn, "acme", "homepage", None, NOW, error="ConnectError")      # same job, same timestamp: only the outcome changed
    conn.commit()
    assert rm.watermark(conn) != before


def test_a_check_job_reads_the_lean_profile_copy(conn):
    import json
    ct.load_seed(conn)
    full, lean = cw.tracked(conn), cw.tracked(conn, lean=True)
    assert {c["key"]: c["tier"] for c in lean} == {c["key"]: c["tier"] for c in full}            # tiering is unchanged
    size = lambda x: len(json.dumps(x, ensure_ascii=False).encode())                            # noqa: E731
    assert size(lean) < 0.35 * size(full)                                                       # 69 KB instead of 255 KB on the seed
    assert all("howWeWin" not in c and "url" in c and "track" in c for c in lean if c["key"] == "stx-next")
    seen = []
    real = cw.tracked
    try:
        cw.tracked = lambda conn, lean=False: seen.append(lean) or real(conn, lean=lean)       # every check path asks for the lean copy
        cw.run_check(conn, "homepage", fetch=lambda u: "<h1>Hi</h1>", now=NOW)
        cw.run_check(conn, "identity", fetch=lambda u: "", now=NOW)                             # identity reads no firm list at all
    finally:
        cw.tracked = real
    assert seen == [True]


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
    assert len(asked) == 1 and out["news_stopped"] == "BudgetExceeded"          # no budget: stop at once
    assert out["news_failed"] == 0 and not row(conn, others[0]["key"], "news")    # ... and the firm is not blamed (no failure, no back-off)


def _tender_fetch(asked, fail_day=None):
    def fetch(url):
        asked.append(url)
        if fail_day and "ezamowienia" in url and f"PublicationDateFrom={fail_day}&" in url:
            raise HttpError(503)
        return "[]" if "ezamowienia" in url else '{"releases": []}'
    return fetch


def _first_bzp_day(asked):
    return min(u.split("PublicationDateFrom=")[1][:10] for u in asked if "ezamowienia" in u)


def test_tender_window_reads_a_failed_day_again_and_always_reaches_today(conn):
    ct.load_seed(conn)
    comps, asked = cw.tracked(conn), []
    cw.remember(conn, "_all", "tenders", {}, NOW - timedelta(days=5))            # read fully five days ago
    bad = (NOW - timedelta(days=4)).date().isoformat()
    cs.tenders(conn, comps, _tender_fetch(asked, fail_day=bad), NOW, sleep=lambda s: None)
    assert _first_bzp_day(asked) == (NOW - timedelta(days=6)).date().isoformat()          # from the last success, one day of overlap
    r = row(conn, "_all", "tenders")
    assert r["completeness"] == "partial" and r["last_value"]["retry_from"] == bad
    asked.clear()
    later = NOW + timedelta(days=1)
    cs.tenders(conn, comps, _tender_fetch(asked), later, sleep=lambda s: None)
    days = {u.split("PublicationDateFrom=")[1][:10] for u in asked if "ezamowienia" in u}
    assert min(days) == bad and later.date().isoformat() in days                 # the failed day again, up to today
    assert row(conn, "_all", "tenders")["completeness"] == "complete" and "retry_from" not in row(conn, "_all", "tenders")["last_value"]


def test_a_source_failing_for_weeks_never_freezes_the_tender_window(conn):
    ct.load_seed(conn)
    comps, asked = cw.tracked(conn), []
    cw.remember(conn, "_all", "tenders", {"retry_from": (NOW - timedelta(days=30)).date().isoformat()}, NOW - timedelta(days=1),
                error="bzp: ReadTimeout", outcome="partial")
    out = cs.tenders(conn, comps, _tender_fetch(asked), NOW, sleep=lambda s: None)
    days = sorted({u.split("PublicationDateFrom=")[1][:10] for u in asked if "ezamowienia" in u})
    assert len(days) == cs.TENDER_WINDOW_DAYS and days[-1] == NOW.date().isoformat()      # the newest days are always read
    assert out["days_not_read"] == 30 - cs.TENDER_WINDOW_DAYS + 1                         # ... and the gap is said, not hidden
    r = row(conn, "_all", "tenders")
    assert r["completeness"] == "partial" and "not read" in r["last_error"]


def test_too_many_uk_notices_for_one_run_is_marked_incomplete(conn):
    ct.load_seed(conn)

    def fetch(url):
        if "ezamowienia" in url:
            return "[]"
        return '{"releases": [], "links": {"next": "https://www.contractsfinder.service.gov.uk/next"}}' if "contractsfinder" in url else '{"releases": []}'
    cs.tenders(conn, cw.tracked(conn), fetch, NOW, sleep=lambda s: None)
    r = row(conn, "_all", "tenders")
    assert r["completeness"] == "partial" and "cf: stopped after 30 pages" in r["last_error"] and "retry_from" not in r["last_value"]
