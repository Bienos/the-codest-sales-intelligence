"""What each source costs and brings (30 and 90 days), and the daily pause of generic news and regulator feeds that cost AI money for 60
days and brought no verified signal. An admin switches one on again. No network; names are invented."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from ri import source_yield, usage
from ri.scheduler import LANE, run_maintenance
from ri.sources.registry import seed_registry

REAL_NOW = datetime.now(timezone.utc)


def _doc(conn, sid, ext, *, days=1, triage=None):
    meta = json.dumps({"triage": triage} if triage else {})
    return str(conn.execute("insert into source_documents(source_id, external_id, version_key, canonical_url, title, content_text, raw_meta, fetched_at) "
                            "values (%s,%s,'v1',%s,'t','body',%s,%s) returning id",
                            (sid, ext, f"https://x.example/{sid}/{ext}", meta, REAL_NOW - timedelta(days=days))).fetchone()["id"])


def _signal_from(conn, doc, key):
    eid = conn.execute("insert into events(event_key, event_type, subject_name_raw, summary, attrs, first_observed_at, lane, extraction_model_version) "
                       "values (%s,'product_launch','Acme','x','{}',%s,'private','test') returning id", (key, REAL_NOW - timedelta(days=2))).fetchone()["id"]
    conn.execute("insert into event_documents(event_id, document_id) values (%s,%s)", (eid, doc))
    conn.execute("insert into signals(event_id, rule_id, rule_version, strength, demand_tier, verification_status, effective_from, reason_code) "
                 "values (%s,'MAN-01','1',2,'D3','verified',now(),'r')", (eid,))


def _spend(conn, sid, cost, n=1):
    for _ in range(n):
        usage.record(conn, provider="anthropic", operation="extract", units=1000, unit="tokens", tokens_in=900, tokens_out=100, cost_usd=cost,
                     cost_basis="estimated", source_id=sid)


@pytest.fixture()
def feeds(conn):
    from ri.signals.baseline import import_baseline
    seed_registry(conn)
    import_baseline(conn)
    conn.execute("update sources set status='active', certification='{\"provider_doc_url\": \"x\"}'::jsonb "
                 "where source_id in ('attention-finextra','attention-thepaypers','regulator-boe','corporate-ir-newsrooms')")
    for sid in ("attention-finextra", "attention-thepaypers", "regulator-boe", "corporate-ir-newsrooms"):
        _doc(conn, sid, "old", days=70)                                      # read for the whole window
    _spend(conn, "attention-finextra", 0.30, 3)                              # cost money, nothing back
    _doc(conn, "attention-finextra", "s1", days=0, triage="skipped_no_account")
    _signal_from(conn, _doc(conn, "attention-thepaypers", "p1"), "k1")       # cost money, one signal
    _spend(conn, "attention-thepaypers", 0.10, 2)
    _spend(conn, "corporate-ir-newsrooms", 0.50, 5)                          # a company's own newsroom: never paused here
    _spend(conn, "regulator-boe", 0.05)
    conn.commit()
    return conn


def test_yield_per_source_and_cost_per_signal(feeds):
    t = source_yield.table(feeds, 30)
    by = {x["source_id"]: x for x in t["items"]}
    fx, tp = by["attention-finextra"], by["attention-thepaypers"]
    assert fx["ai_calls"] == 3 and fx["tokens"] == 3000 and fx["cost_usd"] == pytest.approx(0.9) and fx["signals"] == 0 and fx["cost_per_signal"] is None
    assert fx["read"] == 1 and fx["skipped_free"] == 1                       # the 70-day-old page is outside the 30 days
    assert tp["signals"] == 1 and tp["cost_per_signal"] == pytest.approx(0.2)
    order = [x["source_id"] for x in t["items"]]
    assert order.index("corporate-ir-newsrooms") < order.index("attention-finextra") < order.index("regulator-boe") < order.index("attention-thepaypers")
    assert t["totals"]["signals"] == 1 and t["this_month"]["skipped_no_account"] == 1 and t["this_month"]["ai_calls"] == 11
    assert {x["source_id"]: x for x in source_yield.table(feeds, 90)["items"]}["attention-finextra"]["read"] == 2


def test_the_daily_check_pauses_only_generic_feeds_that_cost_money_and_brought_nothing(feeds):
    out = source_yield.run_daily(feeds)
    st = {r["source_id"]: r for r in feeds.execute("select source_id, status, config from sources").fetchall()}
    assert out["paused"] == 2 and st["attention-finextra"]["status"] == "paused" and st["regulator-boe"]["status"] == "paused"
    assert st["attention-thepaypers"]["status"] == "active" and st["corporate-ir-newsrooms"]["status"] == "active"
    note = st["attention-finextra"]["config"]["review_note"]
    assert "$0.90 in 3 AI reads" in note and "no verified buying signal" in note and st["attention-finextra"]["config"]["auto_paused"]["ai_calls"] == 3
    from ri.sources.autovalidate import person_paused
    assert {"attention-finextra", "regulator-boe"} <= person_paused(feeds)  # the daily source test never switches it on by itself
    assert source_yield.run_daily(feeds)["paused"] == 0                       # already paused: nothing more


def test_a_feed_switched_on_again_by_an_admin_is_left_alone_and_a_new_feed_gets_its_window(feeds):
    source_yield.run_daily(feeds)
    assert source_yield.resume(feeds, "attention-finextra", "admin@x")["status"] == "active"
    cfg = feeds.execute("select config from sources where source_id='attention-finextra'").fetchone()["config"]
    assert "review_note" not in cfg and "auto_paused" not in cfg
    assert source_yield.run_daily(feeds)["paused"] == 0                       # not paused again for 60 days after an admin's switch-on
    feeds.execute("update sources set status='active', certification='{}'::jsonb where source_id='attention-sifted'")
    _doc(feeds, "attention-sifted", "new", days=10)                          # read for 10 days only: too soon to judge
    _spend(feeds, "attention-sifted", 0.2)
    assert "attention-sifted" not in [c["source_id"] for c in source_yield.pause_candidates(feeds, datetime.now(timezone.utc))]
    with pytest.raises(ValueError):
        source_yield.resume(feeds, "attention-sifted", "admin@x")             # not paused


def test_the_lane_and_the_api(feeds, db_url):
    from ri.api.app import create_app
    from ri.api.auth import make_dev_token
    from ri.config import Settings
    from ri.db import Database
    lane = LANE["source_autopause"]
    assert lane.every_s == 86400 and lane.can_pause and lane.main
    out = run_maintenance(feeds, datetime.now(timezone.utc))
    assert out["source_autopause_paused"] == 2
    feeds.execute("insert into users(email, display_name, role, team) values ('admin@x','admin@x','admin','t1'), ('bdm@x','bdm@x','bdm','t1')")
    feeds.commit()
    secret = "x" * 32
    db = Database(db_url, max_size=2)
    try:
        c = TestClient(create_app(Settings(env="development", auth_mode="dev", dev_auth_secret=secret), db=db))

        def h(who):
            return {"Authorization": f"Bearer {make_dev_token(secret, who)}"}
        r = c.get("/api/library/source-yield?days=30", headers=h("bdm@x")).json()
        fx = next(x for x in r["items"] if x["source_id"] == "attention-finextra")
        assert fx["auto_paused"] and fx["status"] == "paused" and "no verified buying signal" in fx["pause_reason"] and r["can_resume"] is False
        assert r["pause_rule"]["window_days"] == 60 and r["this_month"]["ai_calls"] >= 1
        assert c.get("/api/library/source-yield?days=7", headers=h("bdm@x")).status_code == 400
        assert c.post("/api/admin/sources/attention-finextra/resume", headers=h("bdm@x")).status_code == 403
        assert c.post("/api/admin/sources/attention-finextra/resume", headers=h("admin@x")).json()["status"] == "active"
        assert c.post("/api/admin/sources/attention-finextra/resume", headers=h("admin@x")).status_code == 400
        lib = {x["source_id"]: x for x in c.get("/api/admin/library", headers=h("bdm@x")).json()["items"]}
        assert lib["regulator-boe"]["yield_note"] == "auto_paused"
    finally:
        db.close()
