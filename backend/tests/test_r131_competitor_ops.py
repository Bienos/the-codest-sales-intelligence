"""Running competitor intelligence (ri/competitor_ops.py): coverage and the firms behind it from the read model, per-check runs from jobs,
and competitor spend from the budget ledger, including what the capped gauge hides."""
import json
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from ri import budget
from ri import competitor_ops as co
from ri import competitor_readmodel as rm
from ri import competitor_watch as cw
from ri import competitors as ct
from ri.api.app import create_app
from ri.api.auth import make_dev_token
from ri.config import Settings
from ri.db import Database

SECRET = "x" * 32
NOW = datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc)


def _job(conn, kind, payload, status, *, result=None, attempts=1, ago=timedelta(hours=1), error=None, claimed_for=timedelta(seconds=5)):
    at = NOW - ago
    return conn.execute(
        "INSERT INTO jobs(kind, payload, payload_hash, idempotency_key, status, attempts, result, last_error, claimed_at, created_at, updated_at) "
        "VALUES (%s,%s,'x',gen_random_uuid()::text,%s,%s,%s,%s,%s,%s,%s) RETURNING id",
        (kind, json.dumps(payload), status, attempts, json.dumps(result) if result is not None else None, error, at - claimed_for, at - claimed_for, at)).fetchone()["id"]


def test_coverage_lists_the_firms_with_late_failing_or_partial_checks(conn):
    ct.load_seed(conn)
    keys = [c["key"] for c in cw.tracked(conn, lean=True)][:2]
    cw.remember(conn, keys[0], "clutch", None, NOW, error="HTTP 503")                                   # failed
    cw.remember(conn, keys[1], "careers", {"n": 3}, NOW, error="one page timed out", outcome="partial")  # read in part
    conn.commit()
    rm.rebuild(conn, force=True)
    cov = co.coverage(conn)
    by = {f["key"]: f for f in cov["attention"]}
    assert by[keys[0]]["failing"] == ["clutch"] and by[keys[1]]["partial"] == ["careers"]
    assert cov["attentionTotal"] == len(cov["attention"]) >= 2 and cov["dataAsOf"]
    assert {c["key"] for c in cov["checks"]} >= {"clutch", "careers"}                                  # per source, from the overview
    assert len(co.coverage(conn, limit=1)["attention"]) == 1 and co.coverage(conn, limit=1)["attentionTotal"] == cov["attentionTotal"]


def test_runs_per_check_count_outcomes_and_times_within_the_window(conn):
    for i, s in enumerate((10.0, 20.0, 30.0)):
        _job(conn, "competitor_check", {"check": "news", "day": f"d{i}"}, "completed", result={"seconds": s}, ago=timedelta(hours=5 - i))
    _job(conn, "competitor_check", {"check": "news", "day": "y"}, "completed", attempts=2,                                  # needed a retry; the latest
         result={"check": "news", "firms": 84, "pages": 12, "seconds": 40.0, "partial": True})
    _job(conn, "competitor_check", {"check": "news", "day": "old"}, "completed", result={"seconds": 900.0}, ago=timedelta(days=40))  # outside
    _job(conn, "competitor_check", {"check": "clutch", "day": "x"}, "completed", result={"seconds": 5.0}, ago=timedelta(days=2))
    _job(conn, "competitor_check", {"check": "clutch", "day": "y"}, "permanent_failed", error="ReadTimeout:  clutch.co\n  took too long")
    _job(conn, "competitor_readmodel", {"watermark": "w"}, "completed", result={"firms": 84, "build_ms": 1500})
    _job(conn, "competitor_refresh", {"key": "x"}, "completed", claimed_for=timedelta(seconds=90))                         # no own timing
    conn.commit()
    out = co.runs(conn, now=NOW, days=30)
    by = {r["check"]: r for r in out["checks"]}
    assert [r["check"] for r in out["checks"]][:len(co.RUNS)] == list(co.RUNS)                                            # every daily check, in order
    news = by["news"]
    assert news["done"] == 4 and news["retried"] == 1 and news["typicalSeconds"] == 25.0 and news["slowestSeconds"] == 40.0
    assert news["lastResult"] == {"firms": 84, "pages": 12}                                       # the latest finished run's numbers (no flags, no time)
    clutch = by["clutch"]
    assert clutch["failed"] == 1 and clutch["failing"] is True and clutch["error"] == "ReadTimeout: clutch.co took too long"
    assert by["aws"]["done"] == 0 and by["aws"]["typicalSeconds"] is None                                                # never ran: unknown, not zero
    other = {r["kind"]: r for r in out["other"]}
    assert other["competitor_readmodel"]["typicalSeconds"] == 1.5 and other["competitor_refresh"]["typicalSeconds"] == 90.0
    assert other["competitor_readmodel"]["lastResult"] == {"firms": 84}                                                  # its time is not repeated as a number
    assert co.runs(conn, now=NOW, days=7)["checks"][0]["check"] == "identity"


def test_spend_reads_the_ledger_and_shows_what_the_cap_hid(conn):
    month, last = "2026-12", "2026-11"
    budget.set_cap(conn, "anthropic", "monthly", month, 20000, "tokens")
    budget.set_cap(conn, "exa", "monthly", month, 1.0, "usd")
    budget.set_cap(conn, "anthropic", "monthly", last, 20000, "tokens")
    budget.reserve(conn, "anthropic", "monthly", month, 1000, key="m0", ref_type="extract", purpose="extract")            # not competitor work
    budget.settle(conn, "anthropic", "monthly", month, 1000, 1000, key="m0")
    budget.reserve(conn, "anthropic", "monthly", month, 6000, key="c1", ref_type="competitor_cases", purpose="competitor_cases")
    budget.settle(conn, "anthropic", "monthly", month, 6000, 7000, key="c1")                                              # 1000 above its reservation
    budget.reserve(conn, "anthropic", "monthly", month, 6000, key="c2", ref_type="competitor_cases", purpose="competitor_cases")
    budget.settle(conn, "anthropic", "monthly", month, 6000, 13000, key="c2")                                             # runs past the cap
    with pytest.raises(budget.BudgetExceeded):
        budget.reserve(conn, "anthropic", "monthly", month, 6000, key="c3", ref_type="competitor_cases", purpose="competitor_cases")
    for k in ("e1", "e2", "e3"):
        budget.reserve(conn, "exa", "monthly", month, 0.02, key=k, ref_type="competitor_check", ref_id="d:news", purpose="competitor_news competitor_news:stx-next")
    budget.release(conn, "exa", "monthly", month, 0.02, key="e1")
    budget.settle(conn, "exa", "monthly", month, 0.02, 0.03, key="e2")                                                    # e3 still open
    budget.reserve(conn, "anthropic", "monthly", last, 6000, key="l1", ref_type="competitor_cases", purpose="competitor_cases")
    budget.settle(conn, "anthropic", "monthly", last, 6000, 5000, key="l1")
    conn.commit()
    out = co.spend(conn, now=NOW)
    assert out["months"] == [month, last]
    uses = {(u["period"], u["operation"]): u for u in out["uses"]}
    assert set(uses) == {(month, "competitor_cases"), (month, "competitor_news"), (last, "competitor_cases")}             # 'extract' is not competitor work
    cases = uses[(month, "competitor_cases")]
    assert (cases["calls"], cases["denied"], cases["settled"], cases["charged"], cases["aboveReserved"], cases["unit"]) == (2, 1, 2, 20000.0, 8000.0, "tokens")
    news = uses[(month, "competitor_news")]
    assert (news["calls"], news["released"], news["settled"], news["open"], news["charged"], news["aboveReserved"]) == (3, 1, 1, 1, 0.03, 0.01)
    b = {(x["period"], x["provider"]): x for x in out["budgets"]}
    ai = b[(month, "anthropic")]
    assert (ai["cap"], ai["gauge"], ai["charged"], ai["hiddenByCap"], ai["overCap"], ai["competitor"]) == (20000.0, 20000.0, 21000.0, 1000.0, 1000.0, 20000.0)
    ex = b[(month, "exa")]
    assert (ex["gauge"], ex["charged"], ex["hiddenByCap"], ex["overCap"], ex["reservedNow"]) == (0.03, 0.03, 0.0, 0.0, 0.02)
    assert b[(last, "anthropic")]["charged"] == 5000.0


# ------------------------------------------------------------------ the API
def _user(conn, email, role):
    conn.execute("insert into users(email, display_name, role, team) values (%s,%s,%s,'t1')", (email, email.split("@")[0], role))


@pytest.fixture()
def api(conn, db_url):
    ct.load_seed(conn)
    for email, role in (("bdm@x", "bdm"), ("mkt@x", "marketing"), ("adm@x", "admin")):
        _user(conn, email, role)
    conn.commit()
    rm.rebuild(conn)
    db = Database(db_url, max_size=4)
    app = create_app(Settings(env="development", auth_mode="dev", dev_auth_secret=SECRET), db=db)
    yield TestClient(app), (lambda who: {"Authorization": f"Bearer {make_dev_token(SECRET, who + '@x')}"})
    db.close()


def test_api_access_and_spend_only_for_people_who_see_costs(api):
    c, h = api
    assert c.get("/api/competitors/operations", headers=h("bdm")).status_code == 403                 # sellers do not run the collection
    mkt = c.get("/api/competitors/operations", headers=h("mkt")).json()
    assert mkt["spend"] is None and mkt["coverage"]["checks"] and len(mkt["runs"]["checks"]) >= len(co.RUNS)
    adm = c.get("/api/competitors/operations?days=7", headers=h("adm")).json()
    assert adm["spend"] is not None and adm["runs"]["days"] == 7
    assert c.get("/api/competitors/operations?days=14", headers=h("adm")).status_code == 422
