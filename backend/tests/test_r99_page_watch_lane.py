"""The page-watch lane (1 Dec 2026): companies' own pages are checked on their own worker threads, every watched company daily, and on
demand ("Check pages now" for one company, a selection or a whole filtered list). Politeness per host across threads, the free page-check
limit apart from the paid web search's, org scope, the 2,000 cap and the progress the Accounts page shows. Synthetic companies; nothing
here reads a real website or calls Exa or the AI."""
from __future__ import annotations

import asyncio
import threading
import time

import pytest

from ri.api import page_checks
from ri.sources import scan_rotation
from ri.sources.account_scan import HostPacer, PoliteClient
from test_r29_buying_signals import world  # noqa: F401  (companies with websites, a seller, an administrator, marketing, an app)


# ---------------------------------------------------------------------------------------------------------------- politeness across threads
class _Recorder:
    """A stand-in for the safe client: records when each request went out."""

    def __init__(self):
        self.lock = threading.Lock()
        self.calls: list[tuple[str, float]] = []

    async def get(self, url, **kw):
        with self.lock:
            self.calls.append((url, time.monotonic()))
        return url


def test_threads_sharing_a_host_never_send_two_requests_closer_than_the_interval():
    pacer, inner, gap = HostPacer(), _Recorder(), 0.15

    def scan(n):          # one page-watch thread: its own event loop, its own PoliteClient, as the job handler builds it
        pc = PoliteClient(inner, min_interval=gap, pacer=pacer)

        async def go():
            for i in range(3):
                await pc.get(f"https://boards.example/{n}/{i}")
        asyncio.run(go())
    ts = [threading.Thread(target=scan, args=(n,)) for n in range(4)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    times = sorted(t for _, t in inner.calls)
    assert len(times) == 12
    assert min(b - a for a, b in zip(times, times[1:], strict=False)) >= gap - 0.01        # 12 requests to one host from 4 threads: one every 0.15 s at most


def test_different_hosts_do_not_wait_for_each_other():
    pacer, inner = HostPacer(), _Recorder()

    def scan(n):
        pc = PoliteClient(inner, min_interval=1.0, pacer=pacer)
        asyncio.run(pc.get(f"https://site{n}.example/careers"))
    start = time.monotonic()
    ts = [threading.Thread(target=scan, args=(n,)) for n in range(6)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert time.monotonic() - start < 0.8 and len(inner.calls) == 6


def test_the_pacer_reserves_slots_in_order_and_forgets_old_hosts():
    clock = [100.0]
    p = HostPacer(1.0, clock=lambda: clock[0])
    assert [p.reserve("a.example") for _ in range(3)] == [0.0, 1.0, 2.0]       # three at once: now, +1 s, +2 s
    assert p.reserve("b.example") == 0.0
    clock[0] = 110.0
    assert p.reserve("a.example") == 0.0                                         # long since free
    for i in range(5001):
        p.reserve(f"h{i}.example")
    clock[0] = 120.0
    p.reserve("trigger.example")
    assert len(p._next) < 100                                                    # bounded memory on a long-running worker


def test_every_scan_job_shares_the_one_pacer():
    from ri.sources import account_scan
    assert PoliteClient(object()).pacer is account_scan.SHARED_PACER


# ---------------------------------------------------------------------------------------------------------------- threads and connections
def test_page_watch_threads_default_six_within_one_to_sixteen(monkeypatch):
    assert scan_rotation.page_watch_threads() == 6
    for raw, want in (("12", 12), ("0", 1), ("40", 16), ("x", 6)):
        monkeypatch.setenv("RI_PAGE_WATCH_THREADS", raw)
        assert scan_rotation.page_watch_threads() == want


def test_the_canary_watches_the_page_watch_lane_once_it_has_reported(conn):
    from ri.canary import run_checks
    assert "page_watch_silent" not in {b["code"] for b in run_checks(conn)}            # an older worker without the lane: not judged
    conn.execute("INSERT INTO system_heartbeats(component, at, detail) VALUES ('worker-page-watch', now() - interval '30 minutes', '{}')")
    assert "page_watch_silent" in {b["code"] for b in run_checks(conn)}
    conn.execute("UPDATE system_heartbeats SET at=now() WHERE component='worker-page-watch'")
    assert "page_watch_silent" not in {b["code"] for b in run_checks(conn)}


# ---------------------------------------------------------------------------------------------------------------- on demand: limits
def _jobs(conn, kind):
    return [r["payload"] for r in conn.execute("SELECT payload FROM jobs WHERE kind=%s ORDER BY created_at", (kind,))]


def test_a_page_check_alone_uses_the_free_limit_and_the_exa_search_keeps_sixty(world, conn):
    c, h, o = world["c"], world["h"], world["o"]
    for _ in range(60):
        conn.execute("INSERT INTO audit_events(actor, operation, record_type) VALUES ('bdm@x','account_scan_requested','organization')")
    conn.commit()
    assert c.post(f"/api/accounts/{o['kestrel']}/scan", headers=h("bdm")).status_code == 429                       # with the search: 60 used
    r = c.post(f"/api/accounts/{o['kestrel']}/scan?with_search=false", headers=h("bdm"))                           # page check only: free
    assert r.status_code == 200 and r.json()["with_search"] is False and "search_job" not in r.json()
    assert len(_jobs(conn, "account_scan")) == 1 and not _jobs(conn, "discovery_run")                              # one company: the fast lane
    assert page_checks.used(conn, "bdm@x") == 1
    conn.execute("INSERT INTO audit_events(actor, operation, record_type, detail) VALUES ('bdm@x',%s,'organization','{\"count\": 1999}')", (page_checks.AUDIT_OP,))
    conn.commit()
    assert c.post(f"/api/accounts/{o['fjord']}/scan?with_search=false", headers=h("bdm")).status_code == 429       # 2,000 page checks a day
    assert c.post("/api/leads/scan", headers=h("bdm"), json={"ids": [o["fjord"]]}).status_code == 429


def test_page_checks_are_free_and_paid_search_budgets_are_untouched(world, conn):
    c, h, o = world["c"], world["h"], world["o"]
    c.post("/api/leads/check-pages?scope=target", headers=h("bdm"))
    assert conn.execute("SELECT count(*) n FROM provider_usage").fetchone()["n"] == 0
    assert not _jobs(conn, "discovery_run") and not _jobs(conn, "exa_followup")


# ---------------------------------------------------------------------------------------------------------------- on demand: a whole list
def _list_ids(c, h, who, query):
    return {r["id"] for r in c.get(f"/api/leads?{query}&size=200", headers=h(who)).json()["items"]}


def test_check_pages_now_queues_every_company_the_list_shows_in_the_persons_scope_on_the_page_watch_lane(world, conn):
    c, h, o = world["c"], world["h"], world["o"]
    shown = _list_ids(c, h, "bdm", "scope=target")
    assert shown and o["theirs"] not in shown
    r = c.post("/api/leads/check-pages?scope=target", headers=h("bdm"))
    assert r.status_code == 200
    body = r.json()
    queued = {p["organization_id"] for p in _jobs(conn, scan_rotation.NOW_KIND)}
    assert queued == shown and body["queued"] == len(shown) == body["matching"]
    assert o["theirs"] not in queued                                             # another seller's account is never checked from here
    assert not _jobs(conn, "account_scan") and not _jobs(conn, scan_rotation.KIND)
    job = conn.execute("SELECT * FROM jobs WHERE kind=%s LIMIT 1", (scan_rotation.NOW_KIND,)).fetchone()
    assert job["correlation_id"] == body["correlation_id"] and job["payload"]["requested_by"] == "bdm@x" and job["max_attempts"] == 2
    audit = conn.execute("SELECT * FROM audit_events WHERE operation=%s", (page_checks.AUDIT_OP,)).fetchall()
    assert len(audit) == 1 and audit[0]["detail"]["count"] == len(shown) and audit[0]["record_id"] == "list"       # one entry, with the count
    assert body["check"]["total"] == len(shown) and body["check"]["running"] is True and body["left_today"] == 2000 - len(shown)


def test_the_filters_narrow_the_check_and_an_administrator_sees_every_account(world, conn):
    c, h, o = world["c"], world["h"], world["o"]
    c.post("/api/leads/check-pages?scope=target&priority=P1", headers=h("bdm"))
    assert {p["organization_id"] for p in _jobs(conn, scan_rotation.NOW_KIND)} == _list_ids(c, h, "bdm", "scope=target&priority=P1")
    conn.execute("DELETE FROM jobs"); conn.commit()
    c.post("/api/leads/check-pages?q=owned", headers=h("admin"))                     # another person's check: their own
    assert {p["organization_id"] for p in _jobs(conn, scan_rotation.NOW_KIND)} == {o["theirs"]}


def test_a_list_check_is_capped_at_2000_and_skips_companies_without_a_website_or_already_waiting(world, conn, monkeypatch):
    c, h, o = world["c"], world["h"], world["o"]
    monkeypatch.setattr(page_checks, "LIST_CAP", 2)
    conn.execute("UPDATE organizations SET canonical_domain=NULL WHERE id=%s", (o["quiet"],))
    conn.execute("INSERT INTO jobs(kind, payload, payload_hash, idempotency_key) VALUES ('account_scan_background', %s, 'x', 'waiting')",
                 (f'{{"organization_id": "{o["kestrel"]}"}}',))
    conn.commit()
    body = c.post("/api/leads/check-pages?scope=target&sort=name", headers=h("bdm")).json()
    assert body["no_website"] == 1 and body["capped"] >= 1
    queued = [p["organization_id"] for p in _jobs(conn, scan_rotation.NOW_KIND)]
    assert len(queued) + body["already_queued"] == 2 and o["quiet"] not in queued and o["kestrel"] not in queued
    assert page_checks.LIST_CAP == 2 and page_checks.DAILY_PAGE_CHECK_LIMIT == 2000


def test_the_real_cap_and_the_daily_limit(world, conn):
    assert page_checks.DAILY_PAGE_CHECK_LIMIT == 2000 and page_checks.LIST_CAP == 2000
    c, h = world["c"], world["h"]
    conn.execute("INSERT INTO audit_events(actor, operation, record_type, detail) VALUES ('bdm@x',%s,'organization','{\"count\": 1999}')", (page_checks.AUDIT_OP,))
    conn.commit()
    body = c.post("/api/leads/check-pages?scope=target", headers=h("bdm")).json()
    assert body["queued"] == 1 and body["over_limit"] >= 1 and body["left_today"] == 0           # as many as are left today, and it says so
    conn.execute("UPDATE jobs SET status='completed'"); conn.commit()
    assert c.post("/api/leads/check-pages?scope=target", headers=h("bdm")).status_code == 429


def test_one_list_check_at_a_time_and_its_progress(world, conn):
    c, h = world["c"], world["h"]
    assert c.get("/api/leads/check-pages", headers=h("bdm")).json() == {"check": None, "left_today": 2000, "daily_limit": 2000, "list_cap": 2000}
    first = c.post("/api/leads/check-pages?scope=target", headers=h("bdm")).json()
    n = first["queued"]
    assert n >= 3
    assert c.post("/api/leads/check-pages?scope=target", headers=h("bdm")).status_code == 409           # still running
    ids = [r["id"] for r in conn.execute("SELECT id FROM jobs WHERE correlation_id=%s ORDER BY created_at", (first["correlation_id"],))]
    conn.execute("UPDATE jobs SET status='completed', result='{\"status\": \"ok\", \"documents\": 3}' WHERE id=%s", (ids[0],))
    conn.execute("UPDATE jobs SET status='permanent_failed' WHERE id=%s", (ids[1],))
    conn.execute("UPDATE jobs SET status='fetching' WHERE id=%s", (ids[2],))
    conn.commit()
    p = c.get("/api/leads/check-pages", headers=h("bdm")).json()["check"]
    assert (p["total"], p["done"], p["failed"], p["reading"], p["waiting"], p["new_items"]) == (n, 1, 1, 1, n - 2, 3)
    assert p["running"] is True and p["poll_seconds"] == 5
    assert c.get("/api/leads/check-pages", headers=h("admin")).json()["check"] is None                  # each person sees their own check
    conn.execute("UPDATE jobs SET status='completed' WHERE correlation_id=%s AND status <> 'permanent_failed'", (first["correlation_id"],))
    conn.commit()
    done = c.get("/api/leads/check-pages", headers=h("bdm")).json()["check"]
    assert done["running"] is False and done["done"] == n - 1 and done["poll_seconds"] == 0
    assert c.post("/api/leads/check-pages?scope=target", headers=h("bdm")).status_code == 200           # finished: may check again


def test_a_button_press_never_runs_a_second_scan_of_a_company_whose_page_check_is_waiting(world, conn):
    c, h, o = world["c"], world["h"], world["o"]
    assert c.post("/api/leads/scan", headers=h("bdm"), json={"ids": [o["kestrel"]]}).json()["queued"] == 1        # on the page-watch lane
    r = c.post(f"/api/accounts/{o['kestrel']}/scan?with_search=false", headers=h("bdm")).json()
    assert r["scan_job"] is None and r["already_queued"] is True and not _jobs(conn, "account_scan")
    assert c.post("/api/leads/scan", headers=h("bdm"), json={"ids": [o["kestrel"]]}).json() == {"queued": 0, "already_queued": 1, "no_website": 0}


def test_only_people_who_may_request_research_can_check_a_list(world):
    c, h = world["c"], world["h"]
    assert c.post("/api/leads/check-pages?scope=target", headers=h("mkt")).status_code == 403
    assert c.post("/api/leads/check-pages?scope=nonsense", headers=h("bdm")).status_code == 422


@pytest.mark.parametrize("kind", [scan_rotation.NOW_KIND])
def test_the_worker_runs_a_persons_page_check_with_the_scan_handler_and_without_the_icp_gate(kind):
    from ri.jobs.handlers import build_handlers
    handlers = build_handlers(connector_factory=lambda sid: None)
    assert handlers[kind] is handlers["account_scan"]
