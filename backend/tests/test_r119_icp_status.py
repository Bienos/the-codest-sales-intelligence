"""Build 16: ICP status badges and the 60/40 split. Nothing is set until Decision 7; a manager sets each segment's status; the split counts
outbound touches (one per company per day) on focus-now segments against 60%. Names are invented."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from test_r4_crm_notify import mk_user
from test_r64_forecast import SECRET

from ri import icp_status as S
from ri.api.app import create_app
from ri.api.auth import make_dev_token
from ri.config import Settings
from ri.db import Database

NOW = datetime.now(timezone.utc)


def _company(conn, name, segment, employees=800):
    return str(conn.execute("insert into organizations(display_name, canonical_domain, entity_type, segment, employees_estimate) values (%s,%s,'company',%s,%s) returning id",
                            (name, f"{name.lower()}.example", segment, employees)).fetchone()["id"])


def _touch(conn, oid, days_ago, n=1, kind="emailsSent"):
    pid = conn.execute("insert into people(full_name) values ('Ada Nowak') returning id").fetchone()["id"]
    conn.execute("insert into employment(person_id, organization_id, title) values (%s,%s,'CTO')", (pid, oid))
    for i in range(n):
        conn.execute("insert into lemlist_activities(id, type, email, person_id, happened_at) values (%s,%s,'a@x',%s,%s)",
                     (f"{oid}-{days_ago}-{i}-{kind}", kind, pid, NOW - timedelta(days=days_ago, minutes=i)))


def test_nothing_is_decided_until_a_manager_sets_it_and_the_split_counts_touches(conn):
    pay, saas, shop = _company(conn, "Kestrel", "Fintech"), _company(conn, "Ledgerly", "Enterprise Software"), _company(conn, "Cartly", "E-commerce")
    other = _company(conn, "Plumbers", "Construction")
    _touch(conn, pay, 1, n=3)                      # three emails the same day: one touch
    _touch(conn, pay, 2)
    _touch(conn, pay, 3)
    _touch(conn, saas, 4)
    _touch(conn, shop, 5)
    _touch(conn, other, 6)
    _touch(conn, shop, 45)                         # outside the 30 days
    b = S.board(conn, NOW)
    assert [s["status"] for s in b["segments"]] == [None] * 5 and b["set_count"] == 0
    by = {s["key"]: s for s in b["segments"]}
    assert (by["fs"]["touches"], by["software"]["touches"], by["commerce"]["touches"]) == (3, 1, 1)
    assert b["split"]["touches"] == 5 and b["split"]["outside_icp"] == 1
    assert b["split"]["decided"] is False and b["split"]["focus_share"] is None and "verdict" not in b["split"]
    conn.execute("insert into icp_segment_status(segment, status, updated_by) values ('fs','focus_now','m@x'), ('software','build_next','m@x')")
    b = S.board(conn, NOW)
    assert b["split"]["focus_share"] == 0.6 and b["split"]["verdict"] == "on_target"
    conn.execute("update icp_segment_status set status='focus_now' where segment='software'")
    assert S.board(conn, NOW)["split"]["verdict"] == "too_much_focus"
    assert S.board(conn, NOW, split=False)["segments"][0]["touches"] == 0


def test_only_a_manager_sets_a_status_and_every_change_is_audited(conn, db_url):
    mk_user(conn, "mgr@x", "sales_manager", 700)
    mk_user(conn, "bdm@x", "bdm", 555)
    conn.commit()
    h = lambda who: {"Authorization": f"Bearer {make_dev_token(SECRET, who + '@x')}"}            # noqa: E731
    db = Database(db_url, max_size=4)
    try:
        c = TestClient(create_app(Settings(env="development", auth_mode="dev", dev_auth_secret=SECRET), db=db))
        r = c.get("/api/icp-status?split=false", headers=h("bdm"))
        assert r.status_code == 200, r.text
        assert r.json()["can_set"] is False and [x["key"] for x in r.json()["statuses"]] == list(S.STATUSES)
        assert c.put("/api/icp-status/fs", json={"status": "focus_now"}, headers=h("bdm")).status_code == 403
        assert c.put("/api/icp-status/nowhere", json={"status": "focus_now"}, headers=h("mgr")).status_code == 404
        assert c.put("/api/icp-status/fs", json={"status": "soon"}, headers=h("mgr")).status_code == 422
        r = c.put("/api/icp-status/specialist", json={"status": "research_only", "note": " Until a sector has a dated trigger. "}, headers=h("mgr"))
        assert r.status_code == 200, r.text
        sp = next(x for x in r.json()["segments"] if x["key"] == "specialist")
        assert sp["status"] == "research_only" and sp["note"] == "Until a sector has a dated trigger." and sp["updated_by"] == "mgr@x"
        assert c.put("/api/icp-status/specialist", json={"status": None}, headers=h("mgr")).json()["set_count"] == 0
        assert conn.execute("select count(*) n from audit_events where operation='icp_segment_status_set'").fetchone()["n"] == 2
    finally:
        db.close()
