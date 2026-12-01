"""Company profiles on demand (lane ``research_sprint``): Exa company research only for target accounts that just got a verified core signal
and whose profile is missing or older than 90 days, a few an hour, inside the automatic share of the Exa budget and the AI reserve, stopping
after repeated failures. Nothing here calls Exa: the lane only queues jobs. Names are invented."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from ri.db import q1, qa
from ri.events.store import add_claim, store_event
from ri.research import sprint
from ri.scheduler import LANE, run_maintenance
from ri.signals.baseline import import_baseline
from ri.signals.persist import sync_rule_versions

NOW = datetime(2026, 11, 28, 10, 0, tzinfo=timezone.utc)
READY = SimpleNamespace(exa_api_key="k", exa_monthly_cap_usd=20.0, anthropic_api_key="k", discovery_auto_budget_share=0.6)


@pytest.fixture(autouse=True)
def rules(conn):
    import_baseline(conn); sync_rule_versions(conn)
    conn.commit()


def signal(conn, org, rule="MAN-01", *, age=timedelta(hours=5), strength=2):
    claim = add_claim(conn, subject="x", predicate="p", obj={}, doc_id=None, anchor=None)
    eid, _ = store_event(conn, event_type="technology_leader_appointed", subject_name="x", subject_org_id=org, summary=f"{rule} at {org} {age}", attrs={},
                         key_parts=(rule, org, str(age)), event_at=NOW, pub_at=NOW, claim_ids=[claim], document_ids=[])
    conn.execute("insert into signals(event_id, rule_id, rule_version, organization_id, strength, demand_tier, status, verification_status, effective_from, reason_code, created_at) "
                 "values (%s,%s,'1.0.0',%s,%s,'D4','active','verified',%s,'r',%s)", (eid, rule, org, strength, NOW - age, NOW - age))


def acct(conn, name, priority="P1", *, website=True, master=True, score=50, core=True, age=timedelta(hours=5)):
    oid = str(conn.execute(
        "insert into organizations(display_name, canonical_domain, country_code, segment, entity_type, company_ownership, in_master_list, list_eligibility, "
        "list_priority, list_score) values (%s,%s,'GB','Banking','company','private',%s,'Eligible',%s,%s) returning id",
        (name, f"{name.lower().replace(' ', '')}.example" if website else None, master, priority, score)).fetchone()["id"])
    if core:
        signal(conn, oid, age=age)
    return oid


def queued(conn):
    return [r["display_name"] for r in qa(conn, "select o.display_name from account_profiles ap join organizations o on o.id=ap.organization_id "
                                                "where ap.requested_by='research-sprint' order by ap.created_at, o.display_name")]


def budget(conn, provider, cap, spent, unit):
    conn.execute("insert into provider_budgets(provider, kind, period, cap, spent, reserved, unit) values (%s,'monthly','2026-11',%s,%s,0,%s)", (provider, cap, spent, unit))


def test_only_accounts_with_a_fresh_core_signal_are_researched_newest_first(conn):
    acct(conn, "Old Signal Bank", age=timedelta(days=10))                 # its core signal is not new any more
    acct(conn, "No Signal Bank", core=False)                               # the sweep of every P1 account is gone
    test_only = acct(conn, "Test Signal Bank", core=False)
    signal(conn, test_only, "CAP-01")                                       # a "test" signal is not core
    acct(conn, "No Site Bank", website=False)
    acct(conn, "Newer Bank", "P2", age=timedelta(hours=1))
    acct(conn, "Newest Bank", None, age=timedelta(minutes=10))
    acct(conn, "Older Bank", age=timedelta(days=2))
    acct(conn, "Oldest Fresh Bank", age=timedelta(days=2, hours=12))
    out = sprint.schedule(conn, NOW, READY)
    assert out["queued"] == 3 and queued(conn) == sorted(["Newest Bank", "Newer Bank", "Older Bank"])
    assert out["waiting"] == 1 and sprint.left(conn, NOW) == {"waiting": 1}
    assert q1(conn, "select count(*) n from jobs where kind='account_profile'")["n"] == 3


def test_a_profile_older_than_90_days_is_made_again(conn):
    stale = acct(conn, "Stale Bank")
    fresh = acct(conn, "Fresh Bank")
    conn.execute("insert into account_profiles(organization_id, requested_by, status, created_at, finished_at) values (%s,'seller@x','done',%s,%s)",
                 (stale, NOW - timedelta(days=120), NOW - timedelta(days=120)))
    conn.execute("insert into account_profiles(organization_id, requested_by, status, created_at, finished_at) values (%s,'seller@x','done',%s,%s)",
                 (fresh, NOW - timedelta(days=30), NOW - timedelta(days=30)))
    sprint.schedule(conn, NOW, READY)
    assert queued(conn) == ["Stale Bank"]


def test_accounts_with_a_profile_or_a_recent_failure_are_left_alone(conn):
    done = acct(conn, "Done Bank", "P1")
    failed = acct(conn, "Failed Bank", "P1")
    old = acct(conn, "Old Failure Bank", "P1")
    conn.execute("insert into account_profiles(organization_id, requested_by, status) values (%s,'seller@x','done')", (done,))
    conn.execute("insert into account_profiles(organization_id, requested_by, status, created_at) values (%s,'seller@x','failed',%s)", (failed, NOW - timedelta(days=2)))
    conn.execute("insert into account_profiles(organization_id, requested_by, status, created_at) values (%s,'seller@x','failed',%s)", (old, NOW - timedelta(days=20)))
    sprint.schedule(conn, NOW, READY)
    assert queued(conn) == ["Old Failure Bank"]


def test_it_holds_when_not_set_up_over_the_exa_share_or_the_ai_reserve(conn):
    acct(conn, "P1 Bank", "P1")
    assert sprint.schedule(conn, NOW, SimpleNamespace(exa_api_key=None, exa_monthly_cap_usd=0, anthropic_api_key=None))["held_by"] == "not_set_up"
    budget(conn, "exa", 20, 11.99, "usd")                       # 60% of $20 is $12: one more profile would pass it
    assert sprint.schedule(conn, NOW, READY)["held_by"] == "exa_budget"
    conn.execute("update provider_budgets set spent=5 where provider='exa'")
    budget(conn, "anthropic", 1_000_000, 750_000, "tokens")     # 25% of the AI limit left, under the 30% reserve
    assert sprint.schedule(conn, NOW, READY)["held_by"] == "ai_budget"
    conn.execute("update provider_budgets set spent=100000 where provider='anthropic'")
    assert sprint.schedule(conn, NOW, READY)["queued"] == 1 and queued(conn) == ["P1 Bank"]


def test_three_failures_in_a_row_stop_it_and_the_day_has_a_limit(conn):
    for i in range(50):
        acct(conn, f"Bank {i:02d}", "P1")
    for h in range(8):
        sprint.schedule(conn, NOW + timedelta(minutes=5 * h), READY)
        conn.execute("update account_profiles set status='done', finished_at=now() where requested_by='research-sprint' and status='queued'")
    assert len(queued(conn)) == sprint.PER_DAY == 10 and sprint.schedule(conn, NOW + timedelta(hours=2), READY)["held_by"] == "daily_limit"
    conn.execute("update account_profiles set status='failed', finished_at=now() + interval '1 hour' where id in "
                 "(select id from account_profiles where requested_by='research-sprint' order by created_at desc limit 3)")
    assert sprint.schedule(conn, NOW + timedelta(hours=20), READY)["held_by"] == "repeated_failures"


def test_the_lane_is_hourly_pausable_and_runs_in_the_scheduler(conn, monkeypatch):
    lane = LANE["research_sprint"]
    assert lane.every_s == 3600 and lane.can_pause and lane.main and lane.queues == "account_profile"
    acct(conn, "P1 Bank", "P1")
    monkeypatch.setattr(sprint, "_settings", lambda: READY)
    run_maintenance(conn, NOW)
    row = q1(conn, "select last_result, last_error from scheduler_lanes where lane='research_sprint'")
    assert row["last_error"] is None and row["last_result"]["queued"] == 1


def test_the_daily_limit_can_be_set_from_the_environment(monkeypatch, conn):
    monkeypatch.setenv("RI_RESEARCH_SPRINT_PER_DAY", "40")      # the old sweep's setting is no longer read
    assert sprint.per_day() == sprint.PER_DAY == 10
    monkeypatch.setenv("RI_PROFILE_AUTO_PER_DAY", "25")
    assert sprint.per_day() == 25
    monkeypatch.setenv("RI_PROFILE_AUTO_PER_DAY", "500")
    assert sprint.per_day() == sprint.MAX_DAY == 72          # three an hour is the most the hourly lane can queue
    monkeypatch.setenv("RI_PROFILE_AUTO_PER_DAY", "lots")
    assert sprint.per_day() == sprint.PER_DAY
    monkeypatch.setenv("RI_PROFILE_AUTO_PER_DAY", "0")
    assert sprint.per_day() == 0
    acct(conn, "P1 Bank")
    assert sprint.schedule(conn, NOW, READY)["held_by"] == "off"


def test_passing_and_one_address_failures_never_hold_the_lane(conn):
    """1 Dec 2026: the lane sat on repeated_failures behind 429s and timeouts. Those, and a host that does not resolve or an expired
    certificate, say nothing about the next company; three failures that do (a refused key) still hold it."""
    for i in range(10):
        acct(conn, f"Bank {i:02d}", "P1")
    sprint.schedule(conn, NOW, READY)
    passing = ["Exa is rate limiting us. Try again in a few minutes.", "The profile could not be written (TransientError: ConnectTimeout: timed out)",
               "The profile could not be written (ServerError: 503 server error)", "Exa did not answer (transient_network).",
               "The profile could not be written (NotFound: host does not resolve: bank.example)",
               "The profile could not be written (TlsInvalid: the site's certificate is not valid (expired or for another name))"]
    ids = [r["id"] for r in qa(conn, "select id from account_profiles where requested_by='research-sprint' order by created_at")]
    conn.execute("update account_profiles set status='done', finished_at=%s where id=%s", (NOW - timedelta(hours=2), ids[0]))
    oid = conn.execute("select organization_id from account_profiles where id=%s", (ids[0],)).fetchone()["organization_id"]
    for n, msg in enumerate(passing):
        conn.execute("insert into account_profiles(organization_id, requested_by, status, error, finished_at, created_at) values (%s,'research-sprint','failed',%s,%s,%s)",
                     (oid, msg, NOW - timedelta(minutes=50 - n), NOW - timedelta(minutes=55)))
    assert not sprint.repeated_failures(conn)
    out = sprint.schedule(conn, NOW + timedelta(hours=20), READY)
    assert out.get("held_by") != "repeated_failures" and out["queued"] >= 1
    for n in range(3):
        conn.execute("insert into account_profiles(organization_id, requested_by, status, error, finished_at, created_at) values (%s,'research-sprint','failed',%s,%s,%s)",
                     (oid, "Exa refused the API key. Check EXA_API_KEY.", NOW + timedelta(hours=21, minutes=n), NOW + timedelta(hours=21)))
    assert sprint.schedule(conn, NOW + timedelta(hours=22), READY)["held_by"] == "repeated_failures"
