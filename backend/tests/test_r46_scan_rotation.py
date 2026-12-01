"""The rotating check of every target account's own pages (scheduler lane ``scan_rotation``): who is next, what is skipped, the limits, no
double queueing, the pause switch, the AI reserve, and that the job runs on the background worker lane. Companies are invented; nothing here
reads a website, calls Exa or calls the AI (jobs are only queued)."""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from ri import scheduler
from ri.jobs.queue import enqueue
from ri.scheduler import LANE, lane_next, run_maintenance, schedule_finance_pilot, schedule_watchlist
from ri.signals.baseline import import_baseline
from ri.signals.persist import sync_rule_versions
from ri.sources import registry, scan_rotation
from ri.sources.scan_rotation import KIND, Limits, schedule
import pytest


@pytest.fixture(autouse=True)
def _normal_pace(request, monkeypatch):
    """These tests are about the normal pace and the P1/P2 sprint: the first-look backlog pace (every never-checked company at once) is
    tested on its own below."""
    if "backlog" not in request.node.name:
        for name in ("BACKLOG_PER_DAY", "BACKLOG_PER_RUN", "BACKLOG_MAX_QUEUED"):
            monkeypatch.setattr(scan_rotation, name, 0)

NOW = datetime(2026, 11, 26, 10, 2, tzinfo=timezone.utc)
BIG = Limits(per_day=100, per_run=100, max_queued=100)       # no limit in the way: the test is about order and skips


def target(conn, name, *, website=True, eligibility="Eligible", master=False, score=None, stopped=False, checked=None, endpoint_read=None, priority=None):
    """A target account (the lead list marks it Eligible). `checked`: when its coverage record was written; `endpoint_read`: when one of its pages was last read."""
    slug = name.lower().replace(" ", "")
    oid = str(conn.execute(
        "insert into organizations(display_name, canonical_domain, country_code, segment, entity_type, company_ownership, in_master_list, list_eligibility) "
        "values (%s,%s,'GB','Banking','company','unknown',%s,%s) returning id", (name, f"{slug}.example" if website else None, master, eligibility)).fetchone()["id"])
    if priority:
        conn.execute("update organizations set list_priority=%s where id=%s", (priority, oid))
    if score is not None or stopped:
        conn.execute("insert into account_scores(organization_id, score, band, stopped) values (%s,%s,'none',%s)", (oid, score or 0, stopped))
    if checked:
        conn.execute("insert into account_source_coverage(organization_id, source_family, coverage_state, updated_at) values (%s,'newsroom','source_not_found',%s)", (oid, checked))
    if endpoint_read:
        conn.execute("insert into account_endpoints(organization_id, kind, url, last_scanned_at) values (%s,'newsroom',%s,%s)", (oid, f"https://{slug}.example/news", endpoint_read))
    return oid


def scan_job(conn, oid, status="scheduled", *, kind="account_scan", age_days=0.0):
    jid, _ = enqueue(conn, kind, {"organization_id": oid}, idempotency_key=f"seed:{kind}:{oid}:{status}")
    conn.execute("update jobs set status=%s, updated_at=%s where id=%s", (status, NOW - timedelta(days=age_days), jid))
    return jid


def queued(conn, key_prefix="scan-rotation:"):
    """The accounts this lane queued, in the order the worker will take them (run_after is the insert time, so it keeps the queueing order)."""
    return [str(r["payload"]["organization_id"]) for r in conn.execute("select payload from jobs where kind=%s and idempotency_key like %s order by run_after", (KIND, key_prefix + "%"))]


def names(conn, ids):
    return [conn.execute("select display_name from organizations where id=%s", (i,)).fetchone()["display_name"] for i in ids]


def ai_budget(conn, used, *, reserved=0, period="2026-11", cap=1_000_000):
    conn.execute("insert into provider_budgets(provider, kind, period, cap, spent, reserved, unit) values ('anthropic','monthly',%s,%s,%s,%s,'tokens')", (period, cap, used, reserved))


def quiet_daily_and_weekly_checks(conn):
    """Pause the daily and weekly checks so a test sees the rotation on its own (they would queue every one of a handful of targets first)."""
    conn.execute("insert into scheduler_lanes(lane, enabled) values ('finance_pilot_scans', false), ('watchlist_scans', false)")


def _base(conn):
    import_baseline(conn); sync_rule_versions(conn); registry.seed_registry(conn)
    quiet_daily_and_weekly_checks(conn)


# ------------------------------------------------------------------ the lane
def test_the_lane_is_declared_visible_and_pausable_and_queues_the_background_kind():
    lane = LANE["scan_rotation"]
    assert lane.main and lane.can_pause and lane.queues == KIND == "account_scan_background"
    assert lane.every_s == scheduler.TICK_SECONDS and not lane.adjustable           # every tick: the page-watch queue stays topped up
    assert lane.label and lane.what and "every watched ICP company every day" in lane.what and "weekly" in lane.what
    keys = [x.key for x in scheduler.LANES]
    assert keys.index("finance_pilot_scans") < keys.index("watchlist_scans") < keys.index("scan_rotation")     # the daily and weekly checks queue first


# ------------------------------------------------------------------ who is next
def test_never_checked_come_first_then_the_oldest_check_and_a_page_read_counts_as_checked(conn):
    target(conn, "Old Bank", checked=NOW - timedelta(days=40))
    target(conn, "Older Bank", checked=NOW - timedelta(days=90))
    target(conn, "Read Bank", endpoint_read=NOW - timedelta(days=60))                                     # pages read, no coverage record: still "checked"
    target(conn, "Both Bank", checked=NOW - timedelta(days=20), endpoint_read=NOW - timedelta(days=100))  # the later of the two counts
    target(conn, "Never Bank")
    out = schedule(conn, NOW, BIG)
    assert out["queued"] == 5
    # never checked first, then the most overdue: a company with pages is due a day after its check, one whose site showed nothing
    # to watch (only a coverage record) 7 days after: Older -83, Read -59, Old -33, Both -19 days
    assert names(conn, queued(conn)) == ["Never Bank", "Older Bank", "Read Bank", "Old Bank", "Both Bank"]
    assert out["targets_checked"] == 4 and out["targets_total"] == 5


def test_among_never_checked_the_master_list_then_the_account_score_then_a_stable_order(conn):
    target(conn, "Plain Bank")
    target(conn, "Scored Bank", score=40)
    target(conn, "More Scored Bank", score=90)
    target(conn, "Master Bank", master=True)
    schedule(conn, NOW, BIG)
    assert names(conn, queued(conn)) == ["Master Bank", "More Scored Bank", "Scored Bank", "Plain Bank"]


def test_target_accounts_and_every_other_icp_company_with_a_website_are_checked_but_not_sellers_public_bodies_or_out_of_scope(conn):
    ok = target(conn, "Fine Bank")
    target(conn, "No Site Bank", website=False)
    target(conn, "Out Of Scope Bank", eligibility="Out of scope")
    target(conn, "Stopped Bank", stopped=True)
    icp = str(conn.execute("insert into organizations(display_name, canonical_domain, country_code, segment, entity_type) values ('Not On The List','nolist.example','GB','Banking','company') returning id").fetchone()["id"])
    conn.execute("insert into organizations(display_name, canonical_domain, country_code, segment, entity_type, list_eligibility) values ('Public Body','pb.example','GB','Banking','public_body','Eligible')")
    conn.execute("insert into organizations(display_name, canonical_domain, country_code, segment, entity_type) values ('Nearshore House','nh.example','PL','Software house','company')")
    conn.execute("insert into organizations(display_name, canonical_domain, country_code, segment, entity_type) values ('Bakery Ltd','bakery.example','GB','Food production','company')")
    conn.execute("insert into organizations(display_name, canonical_domain, country_code, segment, entity_type, company_ownership) values ('State Bank','state.example','GB','Banking','company','state_owned')")
    out = schedule(conn, NOW, BIG)
    assert sorted(queued(conn)) == sorted([ok, icp])
    assert out["targets_total"] == 2 and out["targets_without_website"] == 1 and out["targets_checked"] == 0


def test_cadence_daily_for_every_watched_company_weekly_for_a_site_with_nothing_to_watch_and_the_floor_is_one_day(conn):
    def with_page(oid, days):
        conn.execute("insert into account_endpoints(organization_id, kind, url, last_scanned_at) values (%s,'careers',%s,%s)", (oid, f"https://{oid}.example/careers", NOW - timedelta(days=days)))
        return oid
    fresh = with_page(target(conn, "Fresh Bank"), 0.9)
    due = with_page(target(conn, "Due Bank"), 1.1)
    p1_fresh = with_page(target(conn, "P1 Fresh Bank", priority="P1"), 0.5)
    p1_due = with_page(target(conn, "P1 Due Bank", priority="P1"), 1.05)
    icp = with_page(str(conn.execute("insert into organizations(display_name, canonical_domain, country_code, segment, entity_type) "
                                     "values ('Not A Target','nt.example','GB','Banking','company') returning id").fetchone()["id"]), 1.2)
    empty_recent = target(conn, "Empty Recent Bank", checked=NOW - timedelta(days=6.9))          # its site showed nothing to watch: weekly
    empty_due = target(conn, "Empty Due Bank", checked=NOW - timedelta(days=7.1))
    schedule(conn, NOW, BIG)
    got = queued(conn)
    assert set(got) == {due, p1_due, icp, empty_due}
    assert got[0] == p1_due                                                                   # the hot company that is due goes first
    assert fresh not in got and p1_fresh not in got and empty_recent not in got
    conn.execute("delete from jobs")
    schedule(conn, NOW, Limits(per_day=100, per_run=100, max_queued=100, rescan_days=2))     # a setting can lengthen the interval ...
    assert due not in queued(conn) and icp not in queued(conn)
    assert p1_due in queued(conn) and empty_due in queued(conn)                                # ... but the hot ones stay daily, the empty ones weekly
    assert scan_rotation.interval_days({"last_checked_at": NOW, "endpoints": 2, "is_target": True, "recent_signal": True}) == 1
    assert scan_rotation.interval_days({"last_checked_at": NOW, "endpoints": 2}) == 1
    assert scan_rotation.interval_days({"last_checked_at": NOW, "endpoints": 0, "is_target": True, "list_priority": "P1"}) == 7   # nothing found to watch
    assert scan_rotation.interval_days({"last_checked_at": NOW, "endpoints": 2}, rescan_days=0) == 1                              # ... never shorten it under a day
    assert scan_rotation.MIN_RESCAN_DAYS == 1 and scan_rotation.EMPTY_RESCAN_DAYS == 7


def test_each_day_the_hot_companies_that_are_due_go_first_then_the_most_overdue():
    now = NOW
    rows = [{"organization_id": "a", "last_checked_at": now - timedelta(days=5), "endpoints": 1},                                      # overdue by 4 days
            {"organization_id": "b", "last_checked_at": now - timedelta(days=1.2), "endpoints": 1, "is_target": True, "list_priority": "P2"},   # hot, due
            {"organization_id": "c", "last_checked_at": now - timedelta(days=1.1), "endpoints": 1, "is_target": True, "recent_signal": True},   # hot, due
            {"organization_id": "d", "last_checked_at": now - timedelta(hours=2), "endpoints": 1, "is_target": True, "list_priority": "P1"},    # hot, not due
            {"organization_id": "e", "last_checked_at": None, "list_priority": None},
            {"organization_id": "f", "last_checked_at": now - timedelta(days=2), "endpoints": 1, "is_target": False, "list_priority": "P1"}]  # P1, not a target: not hot
    assert [r["organization_id"] for r in scan_rotation.order(rows, now)] == ["e", "b", "c", "a", "f", "d"]


def test_a_rescan_asks_the_scan_to_look_for_pages_again_and_a_first_scan_does_not_need_to(conn):
    again = target(conn, "Again Bank", checked=NOW - timedelta(days=50))
    first = target(conn, "First Bank")
    schedule(conn, NOW, BIG)
    jobs = {str(r["payload"]["organization_id"]): r for r in conn.execute("select * from jobs where kind=%s", (KIND,))}
    assert jobs[again]["payload"]["rediscover"] is True and jobs[first]["payload"]["rediscover"] is False
    for j in jobs.values():
        assert j["correlation_id"] == "scan-rotation" and j["max_attempts"] == 2 and j["status"] == "scheduled" and j["payload"]["rotation"] is True
        assert j["idempotency_key"] == f"scan-rotation:{j['payload']['organization_id']}:2026-11-26"


# ------------------------------------------------------------------ skips
def test_an_account_with_a_scan_already_waiting_or_running_is_never_doubled_whoever_queued_it(conn):
    waiting = target(conn, "Waiting Bank")
    running = target(conn, "Running Bank")
    retrying = target(conn, "Retrying Bank")
    free = target(conn, "Free Bank")
    scan_job(conn, waiting, "scheduled")                                   # a seller's button press, or the daily check
    scan_job(conn, running, "claimed", kind=KIND)                          # an earlier job of this lane that the worker holds
    scan_job(conn, retrying, "retryable_failed")
    out = schedule(conn, NOW, BIG)
    assert out["queued"] == 1 and queued(conn) == [free]


def test_an_account_whose_scan_failed_in_the_last_3_days_waits_and_is_tried_again_after(conn):
    failed = target(conn, "Failed Bank")
    refused = target(conn, "Refused Bank")
    long_ago = target(conn, "Long Ago Bank")
    scan_job(conn, failed, "permanent_failed", age_days=2.9)
    scan_job(conn, refused, "quarantined", kind=KIND, age_days=1)          # e.g. a worker without a handler for the kind
    scan_job(conn, long_ago, "permanent_failed", age_days=3.1)
    assert schedule(conn, NOW, BIG)["queued"] == 1 and queued(conn) == [long_ago]
    later = schedule(conn, NOW + timedelta(days=1), BIG)                   # a day later `failed` is 3.9 days old, `refused` 2 days
    assert later["queued"] == 1 and sorted(queued(conn)) == sorted([long_ago, failed]) and refused


def test_a_finished_earlier_job_does_not_block_an_account_that_is_due_again(conn):
    oid = target(conn, "Done Bank", checked=NOW - timedelta(days=30))
    scan_job(conn, oid, "completed", age_days=30)
    assert schedule(conn, NOW, BIG)["queued"] == 1 and queued(conn) == [oid]


# ------------------------------------------------------------------ limits
def test_each_run_queues_a_few_and_the_day_has_a_limit_that_resets_at_midnight_utc(conn):
    for i in range(12):
        target(conn, f"Bank {chr(65 + i)}")
    limits = Limits(per_day=5, per_run=2, max_queued=100)
    assert [schedule(conn, NOW + timedelta(hours=h), limits)["queued"] for h in range(4)] == [2, 2, 1, 0]
    held = schedule(conn, NOW + timedelta(hours=5), limits)
    assert held["queued"] == 0 and held["held_by"] == "daily_limit" and held["queued_today"] == 5
    assert len(queued(conn)) == 5 and len(set(queued(conn))) == 5
    tomorrow = schedule(conn, datetime(2026, 11, 27, 0, 30, tzinfo=timezone.utc), limits)
    assert tomorrow["queued"] == 2 and tomorrow["queued_today"] == 2 and "held_by" not in tomorrow and len(set(queued(conn))) == 7


def test_never_more_than_the_allowed_number_waiting_or_running_at_once(conn):
    for i in range(10):
        target(conn, f"Bank {chr(65 + i)}")
    limits = Limits(per_day=100, per_run=4, max_queued=5)
    assert schedule(conn, NOW, limits)["queued"] == 4
    assert schedule(conn, NOW + timedelta(hours=1), limits)["queued"] == 1 and len(queued(conn)) == 5          # only one slot was free
    full = schedule(conn, NOW + timedelta(hours=2), limits)
    assert full["queued"] == 0 and full["held_by"] == "queue_busy"
    conn.execute("update jobs set status='completed' where id in (select id from jobs where kind=%s order by run_after limit 3)", (KIND,))
    assert schedule(conn, NOW + timedelta(hours=3), limits)["queued"] == 3                                      # slots free up as the worker finishes
    assert len(set(queued(conn))) == 8                                                                          # three new accounts, not the finished three again


def test_the_default_limits_and_their_environment_overrides(monkeypatch):
    d = Limits()
    assert (d.per_day, d.per_run, d.max_queued, d.rescan_days) == (2000, 120, 120, 1)
    assert Limits.from_env() == d
    monkeypatch.setenv("RI_SCAN_ROTATION_PER_DAY", "35"); monkeypatch.setenv("RI_SCAN_ROTATION_PER_RUN", "3")
    monkeypatch.setenv("RI_SCAN_ROTATION_MAX_QUEUED", "8"); monkeypatch.setenv("RI_SCAN_ROTATION_RESCAN_DAYS", "30")
    assert Limits.from_env() == Limits(35, 3, 8, 30)
    monkeypatch.setenv("RI_SCAN_ROTATION_RESCAN_DAYS", "0"); monkeypatch.setenv("RI_SCAN_ROTATION_PER_DAY", "100000"); monkeypatch.setenv("RI_SCAN_ROTATION_PER_RUN", "x")
    again = Limits.from_env()
    assert again.rescan_days == 1 and again.per_day == 5000 and again.per_run == 120        # never under a day, capped, a bad value falls back
    monkeypatch.setenv("RI_SCAN_ROTATION_PER_DAY", "0")
    assert Limits.from_env().per_day == 0


def test_a_day_limit_of_zero_queues_nothing(conn):
    target(conn, "Some Bank")
    out = schedule(conn, NOW, Limits(per_day=0))
    assert out["queued"] == 0 and out["held_by"] == "daily_limit" and queued(conn) == []


# ------------------------------------------------------------------ idempotency and the other checks
def test_running_the_same_tick_twice_queues_nothing_new(conn):
    for i in range(4):
        target(conn, f"Bank {chr(65 + i)}")
    assert schedule(conn, NOW, BIG)["queued"] == 4
    assert schedule(conn, NOW, BIG)["queued"] == 0 and len(queued(conn)) == 4
    conn.execute("update jobs set status='cancelled' where kind=%s", (KIND,))          # even with the first jobs gone from the queue, today's key stays used
    assert schedule(conn, NOW, BIG)["queued"] == 0 and len(queued(conn)) == 4


def test_a_job_that_finished_today_without_a_check_on_record_is_not_picked_again_the_same_day(conn):
    stuck = target(conn, "Stuck Bank")
    other = target(conn, "Other Bank")
    one = Limits(per_day=100, per_run=1, max_queued=100)
    assert schedule(conn, NOW, one)["queued"] == 1
    first = queued(conn)[0]
    conn.execute("update jobs set status='completed' where kind=%s", (KIND,))          # finished, but no coverage was written (should not happen; must not loop)
    assert schedule(conn, NOW + timedelta(hours=1), one)["queued"] == 1
    assert sorted(queued(conn)) == sorted([stuck, other]) and queued(conn)[0] == first  # the second hour moved on to the other account


def test_the_daily_check_and_the_rotation_do_not_double_an_account(conn):
    for i in range(3):
        target(conn, f"Bank {chr(65 + i)}", master=True)
    assert schedule_finance_pilot(conn, NOW) == 3                                       # the top-25 check queued all three
    assert schedule(conn, NOW, BIG)["queued"] == 0 and queued(conn) == []
    assert conn.execute("select count(*) c from jobs where kind='account_scan'").fetchone()["c"] == 3


def test_with_more_than_25_targets_the_daily_check_takes_the_top_25_and_the_rotation_the_rest(conn):
    _base(conn)
    conn.execute("delete from scheduler_lanes")                                         # both the daily and weekly checks and the rotation run this time
    for i in range(30):
        target(conn, f"Bank {i:02d}", master=i < 25, score=100 - i)
    out = run_maintenance(conn, NOW)
    pilot = {str(r["payload"]["organization_id"]) for r in conn.execute("select payload from jobs where kind='account_scan'")}
    rotation = set(queued(conn))
    assert len(pilot) == 25 and len(rotation) == out["scan_rotation_queued"] == 5 and not pilot & rotation
    assert out["scan_rotation_targets_total"] == 30


def test_accounts_the_daily_and_weekly_checks_read_count_as_checked_so_the_rotation_moves_on(conn):
    target(conn, "Daily Bank", checked=NOW - timedelta(hours=9))                                         # the top-25 check read it this morning
    starred = target(conn, "Starred Bank", endpoint_read=NOW - timedelta(hours=20))                       # read 20 hours ago: not due (daily)
    stale_star = target(conn, "Stale Star Bank", endpoint_read=NOW - timedelta(days=10))                  # the weekly check queues it; the rotation does not double it
    yesterday = target(conn, "Yesterday Bank", endpoint_read=NOW - timedelta(hours=26))                   # read over a day ago: due again
    nobody = target(conn, "Nobody Bank")
    conn.execute("insert into watchlist(organization_id, user_email) values (%s,'bdm@x'), (%s,'bdm@x')", (starred, stale_star))
    assert schedule_watchlist(conn, NOW) == 1                                                             # only the stale star
    out = schedule(conn, NOW, BIG)
    assert queued(conn) == [nobody, yesterday] and out["targets_checked"] == 4


def test_a_starred_account_never_checked_is_queued_by_the_weekly_check_and_left_to_it(conn):
    starred = target(conn, "Starred Bank")
    other = target(conn, "Other Bank")
    conn.execute("insert into watchlist(organization_id, user_email) values (%s,'bdm@x')", (starred,))
    assert schedule_watchlist(conn, NOW) == 1
    schedule(conn, NOW, BIG)
    assert queued(conn) == [other]


# ------------------------------------------------------------------ money: the AI reserve, no Exa
def test_it_stops_queueing_at_70_percent_of_the_monthly_ai_limit_and_resumes_below(conn):
    target(conn, "Some Bank")
    ai_budget(conn, 710_000)
    held = schedule(conn, NOW, BIG)
    assert held["queued"] == 0 and held["held_by"] == "ai_budget" and queued(conn) == []
    assert held["targets_total"] == 1                                                  # the progress figures are still reported while it waits
    conn.execute("update provider_budgets set spent=690000, reserved=5000 where provider='anthropic'")        # 69.5% in use: under the line
    assert schedule(conn, NOW, BIG)["queued"] == 1
    conn.execute("update provider_budgets set spent=700001 where provider='anthropic'")                       # 70.0% spent plus the reservation: over
    assert schedule(conn, NOW + timedelta(hours=1), BIG)["held_by"] == "ai_budget"


def test_a_reserved_but_unspent_share_counts_like_a_spent_one(conn):
    target(conn, "Some Bank")
    ai_budget(conn, 300, reserved=410, cap=1000)
    assert schedule(conn, NOW, BIG)["held_by"] == "ai_budget"


def test_the_ai_limit_of_another_month_or_no_limit_at_all_does_not_hold_it_back(conn):
    target(conn, "Some Bank")
    ai_budget(conn, 990_000, period="2026-10")
    assert schedule(conn, NOW, BIG)["queued"] == 1             # no limit saved this month: pages are still found and kept for later reading


def test_the_reserve_is_the_one_the_scan_handler_gives_its_extractor_and_no_exa_is_touched(conn):
    import ri.jobs.handlers as handlers
    assert scan_rotation.AI_RESERVE_FRACTION == 0.3 and "reserve_fraction = 0.3" in Path(handlers.__file__).read_text()
    code = Path(scan_rotation.__file__).read_text().split("from __future__")[1].lower()
    assert "exa" not in code and "apollo" not in code           # nothing here can call Exa or Apollo
    conn.execute("insert into provider_budgets(provider, kind, period, cap, spent, reserved, unit) values ('exa','monthly','2026-11',20,15,0,'usd')")     # Exa 75% used
    target(conn, "Some Bank")
    assert schedule(conn, NOW, BIG)["queued"] == 1             # reading pages costs no Exa, so Exa spending is no reason to wait
    assert conn.execute("select count(*) c from provider_usage").fetchone()["c"] == 0
    assert float(conn.execute("select spent from provider_budgets where provider='exa'").fetchone()["spent"]) == 15


# ------------------------------------------------------------------ the lane inside the scheduler
def test_the_lane_runs_every_tick_records_its_progress_and_cheap_ticks_reuse_the_figures(conn, monkeypatch):
    monkeypatch.setenv("RI_SCAN_ROTATION_PER_RUN", "2")
    _base(conn)
    a = target(conn, "Bank A", checked=NOW - timedelta(days=3))
    for i in range(1, 6):
        target(conn, f"Bank {chr(65 + i)}")
    target(conn, "No Site Bank", website=False)
    out = run_maintenance(conn, NOW)
    assert out["scan_rotation_queued"] == 2 and out["scan_rotation_targets_total"] == 6 and out["scan_rotation_targets_checked"] == 1
    row = conn.execute("select * from scheduler_lanes where lane='scan_rotation'").fetchone()
    assert row["runs"] == 1 and row["last_error"] is None
    assert row["last_result"] == {"queued": 2, "queued_today": 2, "targets_checked": 1, "targets_total": 6, "targets_without_website": 1, "sprint_left": 0,
                                  "backlog_left": 5, "due": 5, "hot": 0, "checked_today": 0, "full_at": NOW.isoformat()}
    out2 = run_maintenance(conn, NOW + timedelta(minutes=5))                            # every tick: the next tick queues the next two
    assert out2["scan_rotation_queued"] == 2 and len(queued(conn)) == 4 and a not in queued(conn)
    assert out2["scan_rotation_targets_total"] == 6                                     # the progress figures are still there

    calls = []
    real = scan_rotation.targets
    monkeypatch.setattr(scan_rotation, "targets", lambda c, n: calls.append(n) or real(c, n))
    monkeypatch.setenv("RI_SCAN_ROTATION_MAX_QUEUED", "4")
    busy = run_maintenance(conn, NOW + timedelta(minutes=10))                           # the queue is full (4 waiting): a cheap tick
    assert busy["scan_rotation_queued"] == 0 and busy["scan_rotation_held_by"] == "queue_busy" and busy["scan_rotation_targets_total"] == 6
    assert calls == []                                                                  # every watched company was not read again
    conn.execute("update jobs set status='completed' where kind=%s", (KIND,))
    full = run_maintenance(conn, NOW + timedelta(minutes=15))                           # room again: a full run
    assert full["scan_rotation_queued"] == 1 and len(calls) == 1                         # the last due company (Bank A: nothing to watch, weekly)
    later = run_maintenance(conn, NOW + timedelta(minutes=80))                          # the last full run's figures are over an hour old: a full run
    assert len(calls) == 2 and later["scan_rotation_full_at"] == (NOW + timedelta(minutes=80)).isoformat()


def test_once_every_due_company_is_queued_the_next_ticks_wait_for_the_next_one_to_fall_due(conn, monkeypatch):
    _base(conn)
    soon = NOW + timedelta(minutes=40)
    t = target(conn, "Checked Bank", endpoint_read=soon - timedelta(days=1))           # falls due 40 minutes from now
    new = target(conn, "New Bank")
    first = run_maintenance(conn, NOW)
    assert first["scan_rotation_queued"] == 1 and queued(conn) == [new] and first["scan_rotation_idle_until"] == soon.isoformat()
    calls = []
    real = scan_rotation.targets
    monkeypatch.setattr(scan_rotation, "targets", lambda c, n: calls.append(n) or real(c, n))
    quiet = run_maintenance(conn, NOW + timedelta(minutes=5))
    assert quiet["scan_rotation_queued"] == 0 and calls == [] and quiet["scan_rotation_idle_until"] == soon.isoformat()
    due = run_maintenance(conn, soon + timedelta(minutes=1))                            # it fell due: a full run queues it
    assert due["scan_rotation_queued"] == 1 and t in queued(conn) and len(calls) == 1
    conn.execute("update scheduler_lanes set run_requested_by='admin@x' where lane='scan_rotation'")
    run_maintenance(conn, soon + timedelta(minutes=6))                                  # "Run now" is always a full run
    assert len(calls) == 2


def test_the_pause_switch_stops_the_lane_and_switching_it_on_again_resumes_it(conn):
    _base(conn)
    target(conn, "Some Bank")
    conn.execute("insert into scheduler_lanes(lane, enabled) values ('scan_rotation', false)")
    assert lane_next(LANE["scan_rotation"], conn.execute("select * from scheduler_lanes where lane='scan_rotation'").fetchone(), NOW) is None
    out = run_maintenance(conn, NOW)
    assert "scan_rotation_queued" not in out and queued(conn) == []
    conn.execute("update scheduler_lanes set enabled=true where lane='scan_rotation'")
    assert run_maintenance(conn, NOW + timedelta(minutes=5))["scan_rotation_queued"] == 1


def test_a_person_can_ask_for_the_lane_to_run_at_the_next_tick(conn, monkeypatch):
    monkeypatch.setenv("RI_SCAN_ROTATION_PER_RUN", "2")
    _base(conn)
    for i in range(3):
        target(conn, f"Bank {chr(65 + i)}")
    run_maintenance(conn, NOW)                                                           # queues 2 of the 3
    conn.execute("update scheduler_lanes set run_requested_by='admin@x' where lane='scan_rotation'")
    out = run_maintenance(conn, NOW + timedelta(minutes=5))
    assert out["scan_rotation_queued"] == 1 and len(set(queued(conn))) == 3
    assert conn.execute("select run_requested_by from scheduler_lanes where lane='scan_rotation'").fetchone()["run_requested_by"] is None


def test_a_failing_lane_reports_its_error_and_the_rest_of_the_tick_still_runs(conn, monkeypatch):
    _base(conn)
    monkeypatch.setattr(scan_rotation, "schedule", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("synthetic failure")))
    out = run_maintenance(conn, NOW)
    assert out["scan_rotation_error"].startswith("RuntimeError") and "reevaluated" in out and "score_scored" in out
    assert conn.execute("select last_error from scheduler_lanes where lane='scan_rotation'").fetchone()["last_error"].startswith("RuntimeError")


def test_data_health_lists_the_lane_with_its_progress(conn):
    from ri.api.admin_ops import data_health
    _base(conn)
    target(conn, "Some Bank")
    run_maintenance(conn, NOW)
    lane = next(x for x in data_health(conn, NOW, can_edit_lanes=True)["lanes"] if x["key"] == "scan_rotation")
    assert lane["main"] and lane["can_pause"] and lane["enabled"] and lane["queues"] == KIND
    assert lane["result"]["targets_total"] == 1 and lane["result"]["queued"] == 1 and lane["last_run_at"] == NOW


# ------------------------------------------------------------------ the worker's lanes: page checks on their own threads
def _interactive_kinds() -> list[str]:
    cli = Path(scan_rotation.__file__).parents[1] / "cli.py"
    return re.findall(r'"(\w+)"', re.search(r"INTERACTIVE = \[(.*?)\]", cli.read_text(), re.S).group(1))


def test_the_rotation_job_kind_is_not_on_the_workers_interactive_list():
    interactive = _interactive_kinds()
    assert "account_scan" in interactive             # a seller's button press stays on the fast lane ...
    assert KIND not in interactive and scan_rotation.NOW_KIND not in interactive      # ... page checks are not on it


def test_the_page_watch_lane_takes_only_page_checks_and_the_background_lane_never_takes_them():
    cli = (Path(scan_rotation.__file__).parents[1] / "cli.py").read_text()
    assert scan_rotation.PAGE_WATCH_KINDS == ("account_scan_now", "account_scan_background")       # a person's check first, then the rotation
    assert 'lane("background", conn, lambda all_: [k for k in all_ if k not in INTERACTIVE and k not in PAGE_WATCH])' in cli
    assert re.search(r'target=lane, args=\(f"page-watch-\{i \+ 1\}", connect\(s\.database_url\), lambda all_: \[k for k in PAGE_WATCH if k in all_\], PAGE_WATCH\[:1\]\)', cli)
    assert "for i in range(threads):" in cli and '"worker-page-watch"' in cli          # N threads, each its own connection, one heartbeat
    from ri.jobs.handlers import build_handlers
    every = list(build_handlers(connector_factory=lambda sid: None))
    interactive = _interactive_kinds()
    page_watch = [k for k in scan_rotation.PAGE_WATCH_KINDS if k in every]
    background = [k for k in every if k not in interactive and k not in page_watch]
    assert page_watch == ["account_scan_now", "account_scan_background"]
    assert not set(background) & set(scan_rotation.SCAN_KINDS) and "source_run" in background and "lemlist_sync" in background


def test_lanes_claim_only_their_kinds_and_a_persons_check_jumps_the_rotation_queue(conn):
    from ri.jobs.queue import claim
    rot = [enqueue(conn, KIND, {"organization_id": f"r{i}"}, idempotency_key=f"rot{i}")[0] for i in range(3)]
    feed, _ = enqueue(conn, "source_run", {"source_id": "x"}, idempotency_key="feed")
    now_job, _ = enqueue(conn, scan_rotation.NOW_KIND, {"organization_id": "p"}, idempotency_key="now")      # queued last
    background = [k for k in ("source_run", "lemlist_sync", "gmail_sync")]
    pw = list(scan_rotation.PAGE_WATCH_KINDS)
    assert str(claim(conn, "page-watch-1", pw, pw[:1])["id"]) == now_job          # a person's check first, although queued last
    assert str(claim(conn, "page-watch-2", pw, pw[:1])["id"]) == rot[0]           # then the rotation, oldest first
    assert str(claim(conn, "background", background)["id"]) == feed                # the background lane never takes a page check
    assert claim(conn, "background", background) is None
    assert str(claim(conn, "page-watch-1", pw, pw[:1])["id"]) == rot[1]


def test_two_threads_never_claim_the_same_job(conn, db_url):
    """Each page-watch thread holds its own connection; a claim locks its row (SKIP LOCKED), so a job, and so a company, is run once."""
    import threading
    from ri.db import connect
    from ri.jobs.queue import claim
    for i in range(12):
        enqueue(conn, KIND, {"organization_id": f"o{i}"}, idempotency_key=f"thr{i}")
    conn.commit()
    got: list[str] = []
    lock = threading.Lock()

    def work(n):
        c = connect(db_url)
        try:
            while True:
                j = claim(c, f"page-watch-{n}", list(scan_rotation.PAGE_WATCH_KINDS), [scan_rotation.NOW_KIND])
                c.commit()
                if not j:
                    return
                with lock:
                    got.append(str(j["id"]))
        finally:
            c.close()
    ts = [threading.Thread(target=work, args=(n,)) for n in range(4)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert len(got) == 12 and len(set(got)) == 12


def test_the_worker_has_a_handler_for_the_rotation_kind_the_same_function_as_the_account_scan():
    from ri.jobs.handlers import build_handlers
    handlers = build_handlers(connector_factory=lambda sid: None)
    assert KIND in handlers, "jobs/handlers.py must map the kind to the account_scan handler: add \"account_scan_background\": account_scan to its returned dict"
    assert handlers[KIND] is handlers["account_scan"] and getattr(handlers[KIND], "own_transactions", False)


def _worker(conn, monkeypatch, *, ai=True):
    """The worker's handler for the scan with fake pages and a fake model, wired to the rotation kind the way jobs/handlers.py must wire it."""
    import httpx
    from test_r7_verify_discovery_usage import ANCHOR, FakeInner
    from test_r9_account_scan import site
    from ri.events.budgeted import BudgetedExtractor
    from ri.jobs.handlers import build_handlers
    from ri.sources import safe
    monkeypatch.setattr(safe, "SafeClient", lambda timeout=30: httpx.AsyncClient(transport=httpx.MockTransport(site)))
    handlers = build_handlers(connector_factory=lambda sid: None, extractor_factory=(lambda c: BudgetedExtractor(FakeInner(ANCHOR), c)) if ai else None)
    return {KIND: handlers["account_scan"]}


def test_a_rotation_job_runs_through_the_scan_handler_records_the_check_and_the_rotation_moves_on(conn, monkeypatch):
    from ri import budget, usage
    from ri.jobs.queue import run_one
    registry.seed_registry(conn)
    budget.set_cap(conn, "anthropic", "monthly", usage.period_now(), 1_000_000, "tokens")
    oid = str(conn.execute("insert into organizations(display_name, canonical_domain, country_code, segment, entity_type, list_eligibility) "
                           "values ('Synthetic Example Bank AG','bank.example','GB','Banking','company','Eligible') returning id").fetchone()["id"])
    conn.commit()
    assert schedule(conn, NOW, BIG)["queued"] == 1
    conn.commit()
    assert run_one(conn, "background-test", _worker(conn, monkeypatch), [KIND]) == "completed"
    job = conn.execute("select status, result from jobs where kind=%s", (KIND,)).fetchone()
    assert job["status"] == "completed" and job["result"]["status"] == "ok" and job["result"]["documents"] >= 1
    assert conn.execute("select count(*) c from account_source_coverage where organization_id=%s", (oid,)).fetchone()["c"] == 3
    after = schedule(conn, NOW + timedelta(days=1), BIG)                       # it is on record as checked now: the rotation leaves it alone
    assert after["queued"] == 0 and after["targets_checked"] == 1 and "held_by" not in after
    week = schedule(conn, datetime.now(timezone.utc) + timedelta(days=8), BIG)             # a week on it is due again; its pages were found a week ago
    assert week["queued"] == 1
    assert conn.execute("select payload from jobs where kind=%s order by run_after desc", (KIND,)).fetchone()["payload"]["rediscover"] is False
    conn.execute("update jobs set status='completed' where kind=%s", (KIND,))
    again = schedule(conn, datetime.now(timezone.utc) + timedelta(days=31), BIG)           # a month on, the scan is asked to look for pages anew
    assert again["queued"] == 1
    assert conn.execute("select payload from jobs where kind=%s order by run_after desc", (KIND,)).fetchone()["payload"]["rediscover"] is True


def test_a_job_queued_before_the_ai_reserve_was_reached_still_reads_pages_but_does_not_spend_into_the_reserve(conn, monkeypatch):
    from ri import budget, usage
    from ri.jobs.queue import run_one
    registry.seed_registry(conn)
    budget.set_cap(conn, "anthropic", "monthly", usage.period_now(), 1_000_000, "tokens")
    conn.execute("update provider_budgets set spent=720000 where provider='anthropic'")                     # 72% used: the worker's extractor must refuse
    oid = str(conn.execute("insert into organizations(display_name, canonical_domain, country_code, segment, entity_type, list_eligibility) "
                           "values ('Synthetic Example Bank AG','bank.example','GB','Banking','company','Eligible') returning id").fetchone()["id"])
    scan_rotation_job = enqueue(conn, KIND, {"organization_id": oid, "rediscover": False, "rotation": True}, idempotency_key=f"scan-rotation:{oid}:2026-11-26")
    conn.commit()
    assert scan_rotation_job and run_one(conn, "background-test", _worker(conn, monkeypatch), [KIND]) == "completed"
    assert float(conn.execute("select spent from provider_budgets where provider='anthropic'").fetchone()["spent"]) == 720000      # nothing was spent
    assert conn.execute("select count(*) c from events where subject_org_id=%s and event_type='vendor_selected'", (oid,)).fetchone()["c"] == 0      # the news page waits for the AI
    assert conn.execute("select count(*) c from source_documents where raw_meta->>'pending_extraction'='true'").fetchone()["c"] >= 1
    assert conn.execute("select count(*) c from account_source_coverage where organization_id=%s", (oid,)).fetchone()["c"] == 3     # but the account is checked


# ------------------------------------------------------------------ the coverage sprint (P1 and P2 first)
def test_among_never_checked_the_lead_lists_p1_then_p2_come_first(conn):
    target(conn, "Master Bank", master=True, score=90)
    target(conn, "P3 Bank", priority="P3")
    target(conn, "P2 Bank", priority="P2")
    target(conn, "P1 Bank", priority="P1")
    target(conn, "Checked P1 Bank", priority="P1", checked=NOW - timedelta(days=30))     # already checked once: waits its turn by date
    schedule(conn, NOW, BIG)
    assert names(conn, queued(conn))[:4] == ["P1 Bank", "P2 Bank", "P3 Bank", "Master Bank"]


def test_while_p1_and_p2_wait_for_a_first_check_the_lane_runs_faster_and_then_slows_down_by_itself(conn):
    for i in range(8):
        target(conn, f"Sprint Bank {i}", priority="P1" if i < 4 else "P2")
    target(conn, "Other Bank")
    normal = Limits(per_day=20, per_run=2, max_queued=6)
    out = schedule(conn, NOW, normal)
    assert out["sprint_left"] == 8 and out["queued"] == scan_rotation.SPRINT_PER_RUN          # 8 an hour instead of 2
    conn.execute("update jobs set status='completed'")
    for oid in [r["organization_id"] for r in conn.execute("select id as organization_id from organizations where list_priority in ('P1','P2')")]:
        conn.execute("insert into account_source_coverage(organization_id, source_family, coverage_state, updated_at) values (%s,'newsroom','source_not_found',%s)", (oid, NOW))
    later = schedule(conn, NOW + timedelta(hours=1), normal)
    assert later["sprint_left"] == 0 and later["queued"] == 1                                 # only "Other Bank" is left, at the normal pace


def test_the_sprint_never_raises_a_paused_lane(conn):
    target(conn, "P1 Bank", priority="P1")
    out = schedule(conn, NOW, Limits(per_day=0, per_run=2, max_queued=6))
    assert out["queued"] == 0 and out["sprint_left"] == 1


def test_the_pace_covers_every_watched_company_daily_on_the_page_watch_threads():
    """1 Dec 2026: about 1,600 watched companies with a website, a scan takes about 15 s on average (p90 about 40 s). Every company every day
    must fit in the day's limit and in the 5-minute ticks, and a tick's queue must keep the page-watch threads busy until the next tick."""
    watched, avg_s, tick_s = 1600, 15, 300
    threads = scan_rotation.page_watch_threads()
    assert threads == scan_rotation.DEFAULT_THREADS == 6
    assert scan_rotation.DEFAULT_RESCAN_DAYS == scan_rotation.HOT_RESCAN_DAYS == 1 and scan_rotation.EMPTY_RESCAN_DAYS == 7
    assert watched <= scan_rotation.DEFAULT_PER_DAY <= scan_rotation.DEFAULT_PER_RUN * (86400 // tick_s)
    assert scan_rotation.DEFAULT_MAX_QUEUED >= threads * tick_s // avg_s                   # the threads never wait for the next tick
    assert scan_rotation.DEFAULT_MAX_QUEUED >= 3 * threads
    sweep_hours = watched * avg_s / threads / 3600
    assert sweep_hours < 2                                                                # the full daily sweep: about 70 minutes
    assert scan_rotation.SPRINT_PER_RUN * 24 >= scan_rotation.SPRINT_PER_DAY


def test_a_sprint_day_queues_up_to_150_over_the_hourly_runs_and_the_ai_reserve_still_stops_it(conn):
    for i in range(160):
        target(conn, f"Sprint Bank {i:03d}", priority="P1" if i % 2 else "P2")
    total = 0
    slow = Limits(per_day=40, per_run=2, max_queued=6)          # a lane set to a slow pace is still raised to the sprint pace
    for h in range(24):
        out = schedule(conn, NOW.replace(hour=0) + timedelta(hours=h), slow)
        total += out["queued"]
        conn.execute("update jobs set status='completed' where kind=%s", (KIND,))      # the worker keeps up
    assert total == 150 and out["held_by"] == "daily_limit"
    ai_budget(conn, 750_000, period="2026-11")
    held = schedule(conn, datetime(2026, 11, 27, 1, 0, tzinfo=timezone.utc), Limits())
    assert held["queued"] == 0 and held["held_by"] == "ai_budget"


# ------------------------------------------------------------------ the first look at every watched company, not spread over days
def test_the_backlog_of_never_checked_companies_is_taken_at_the_fast_pace_and_then_the_lane_slows_down(conn, monkeypatch):
    rows = [{"organization_id": f"o{i}", "website": True, "stopped": False, "last_checked_at": None} for i in range(5)]
    seen: dict = {}

    def fake_pick(rows_, now, limit, **kw):
        seen["limit"] = limit
        return []
    monkeypatch.setattr(scan_rotation, "targets", lambda conn, now: rows)
    monkeypatch.setattr(scan_rotation, "order", lambda rows_, now, rescan_days: rows_)
    monkeypatch.setattr(scan_rotation, "pick", fake_pick)
    monkeypatch.setattr(scan_rotation, "ai_share_left", lambda conn, now: None)
    out = schedule(conn, limits=Limits(per_day=40, per_run=2, max_queued=6))
    assert out["backlog_left"] == 5 and seen["limit"] == scan_rotation.BACKLOG_PER_RUN
    for r in rows:
        r["last_checked_at"] = datetime.now(timezone.utc)
    out = schedule(conn, limits=Limits(per_day=40, per_run=2, max_queued=6))
    assert out["backlog_left"] == 0 and seen["limit"] == 2                    # back to the normal pace by itself


def test_the_backlog_pace_clears_the_first_looks_within_a_day():
    assert scan_rotation.BACKLOG_PER_RUN * 24 >= scan_rotation.BACKLOG_PER_DAY >= 1500
