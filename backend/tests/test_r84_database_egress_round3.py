"""Database egress, round three (Supabase bills every byte a query sends back): scores are not read again when nothing changed, workers are
woken by the database instead of asking every few seconds, and the slow checks run weekly. Each test pins one of the savings."""
import time
from datetime import UTC, datetime, timedelta

import psycopg

from ri import scheduler, scoring
from ri.jobs.queue import enqueue
from ri.jobs.wake import CHANNEL, Waker
from ri.scheduler import WEEK, record_lane


# ------------------------------------------------------------------------------------------------ scores
def test_scores_are_not_read_again_while_nothing_changed(conn, monkeypatch):
    calls = []
    real = scoring._recompute
    monkeypatch.setattr(scoring, "_recompute", lambda c, n: (calls.append(1), real(c, n))[1])
    now = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
    first = scoring.recompute_scores(conn, now)
    record_lane(conn, "score", now, first)                                 # what the scheduler does after every run
    again = scoring.recompute_scores(conn, now + timedelta(minutes=5))
    assert len(calls) == 1 and again["score_skipped"] == 1                 # the same signals five minutes later: no read
    record_lane(conn, "score", now + timedelta(minutes=5), again)          # a skipped tick must not push the hourly full run back
    scoring.recompute_scores(conn, now + timedelta(minutes=61))
    assert len(calls) == 2                                                 # freshness fades, so once an hour it is worked out again


def test_scores_are_worked_out_again_when_a_signal_changes(conn, monkeypatch):
    calls = []
    real = scoring._recompute
    monkeypatch.setattr(scoring, "_recompute", lambda c, n: (calls.append(1), real(c, n))[1])
    now = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
    record_lane(conn, "score", now, scoring.recompute_scores(conn, now))
    fp_before = scoring._fingerprint(conn, now)
    conn.execute("INSERT INTO negative_findings(rule_id, rule_version, scope_type, scope_id, kind, effect, status) VALUES ('X','1','account','a1','hard_block','stop','active')")
    assert scoring._fingerprint(conn, now) != fp_before
    scoring.recompute_scores(conn, now + timedelta(minutes=5))
    assert len(calls) == 2


# ------------------------------------------------------------------------------------------------ workers woken by the database
def test_a_ready_job_notifies_and_a_job_for_later_does_not(db_url, conn):
    listener = psycopg.connect(db_url, autocommit=True)
    listener.execute(f"LISTEN {CHANNEL}")
    enqueue(conn, "source_run", {"source_id": "s1"})
    enqueue(conn, "source_run", {"source_id": "s2"}, run_after=datetime.now(UTC) + timedelta(hours=2))
    conn.commit()
    got = [n.payload for n in listener.notifies(timeout=2, stop_after=1)]
    assert got == ["source_run"]
    assert not list(listener.notifies(timeout=0.5))                        # the job that waits for later made no noise
    listener.close()


def test_a_failed_job_waiting_for_its_retry_notifies_only_when_it_is_due(db_url, conn):
    jid, _ = enqueue(conn, "source_run", {"source_id": "s3"})
    conn.commit()
    listener = psycopg.connect(db_url, autocommit=True)
    listener.execute(f"LISTEN {CHANNEL}")
    conn.execute("UPDATE jobs SET status='retryable_failed', run_after = now() + interval '1 hour' WHERE id=%s", (jid,))
    conn.commit()
    assert not list(listener.notifies(timeout=0.5))
    listener.close()


def test_a_lane_wakes_for_its_own_kinds_only_and_polls_when_notifications_do_not_work():
    w = Waker("unused", lambda kind: "interactive" if kind == "account_scan" else "background", ("interactive", "background"))
    w.notify("account_scan")
    assert w.events["interactive"].is_set() and not w.events["background"].is_set()
    w.notify("source_run")
    assert w.events["background"].is_set()
    w.events["interactive"].clear()
    t = time.monotonic()
    w.wait("interactive", 0.05)                                            # notifications not proven: the old short polling interval
    assert time.monotonic() - t < 1.0
    w.live = True                                                          # proven: an idle lane sleeps long and is woken by the event
    w.events["interactive"].set()
    t = time.monotonic()
    w.wait("interactive", 0.05)
    assert time.monotonic() - t < 1.0 and not w.events["interactive"].is_set()


# ------------------------------------------------------------------------------------------------ weekly checks
def test_the_slow_checks_run_weekly_and_the_ones_people_wait_for_do_not():
    weekly = {"finance_pilot_scans", "source_check_queued", "tender_relevance"}
    for key in weekly:
        assert scheduler.LANE[key].every_s == WEEK, key
    # The competitor lanes run daily since CI v3 milestone 1 (a weekly lane with per-run caps took ~7 weeks to cover 84 firms). Their egress is
    # bounded instead: each check job reads the lean profile copy (test_r123: test_a_check_job_reads_the_lean_profile_copy).
    for key in ("competitor_watch", "competitor_cases"):
        assert scheduler.LANE[key].every_s == scheduler.DAY, key
    for key in ("connection_sync", "scan_rotation", "discovery_plans", "fit_queued", "tender_summaries_queued", "dead_letters_replayed"):
        assert scheduler.LANE[key].every_s < WEEK, key


def test_an_interactive_lane_never_sleeps_long_even_while_notifications_work(monkeypatch):
    import ri.jobs.wake as wake
    w = Waker("unused", lambda kind: "background", ("interactive", "background"), max_idle={"interactive": 0.05})
    monkeypatch.setattr(wake, "CHECK_S", 5.0)
    w.live = True
    t = time.monotonic()
    w.wait("interactive", 3)                                               # nothing wakes it: it looks again after its own short limit
    assert time.monotonic() - t < 1.0
