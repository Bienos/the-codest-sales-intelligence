"""Build 4: pilot board with the graduation gate (docs/plans/playbooks-into-the-platform-2026-12-05.md; gate from v2 section 8)."""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone

import psycopg
import pytest

from ri import pilots as P
from test_r28_profiles import env, org, person  # noqa: F401 - fixtures used by name

NOW = datetime(2026, 12, 7, 9, 0, tzinfo=timezone.utc)          # a Monday


def _pilot(conn, *, start: date, camps=("c1",), gate_type="rates", gate=None, orgs=(), spam=0, name="Card 1"):
    r = conn.execute("""insert into pilots(name, hypothesis, channel, lemlist_campaign_ids, pool_org_ids, gate_type, gate, starts_on, spam_complaints, created_by)
                        values (%s,'Hiring is the bottleneck','email',%s,%s::uuid[],%s,%s::jsonb,%s,%s,'bdm@x') returning *""",
                     (name, list(camps), list(orgs), gate_type, json.dumps(P.gate_of(gate_type, gate)), start, spam)).fetchone()
    return r


def _ev(conn, kind, email, at, camp="c1", pid=None):
    conn.execute("insert into lemlist_activities(id, type, email, campaign_id, person_id, happened_at) values (%s,%s,%s,%s,%s,%s)",
                 (f"{camp}-{kind}-{email}-{at.isoformat()}", kind, email, camp, pid, at))


def _send(conn, n, start, *, camp="c1", offset=0):
    for i in range(n):
        _ev(conn, "emailsSent", f"p{offset + i}@ex.example", datetime.combine(start, datetime.min.time(), tzinfo=timezone.utc) + timedelta(days=1, minutes=i), camp)


def test_the_gate_passes_fails_and_waits(conn, env):  # noqa: F811
    start = NOW.date() - timedelta(weeks=8)
    pid = person(conn, env["o"]["open"], "Mia Holm", "CTO", email="p0@ex.example")
    conn.execute("update lemlist_activities set person_id=%s where lower(email)='p0@ex.example'", (pid,))
    _send(conn, 120, start)
    for i in range(3):
        _ev(conn, "emailsInterested", f"p{i}@ex.example", NOW - timedelta(days=10))
    _ev(conn, "emailsUnsubscribed", "p50@ex.example", NOW - timedelta(days=9))
    _ev(conn, "emailsBounced", "p51@ex.example", NOW - timedelta(days=9))
    for i in range(60, 90):
        _ev(conn, "emailsOpened", f"p{i}@ex.example", NOW - timedelta(days=5))       # opens never count
        _ev(conn, "emailsOpened", f"nobody{i}@ex.example", NOW - timedelta(days=5))
    p = _pilot(conn, start=start)
    f = P.figures(conn, p, NOW)
    assert (f["contacted"], f["positive"], f["optouts"], f["bounced"], f["meetings"]) == (120, 3, 1, 1, 0)
    g = P.check(p, f, NOW)
    assert g["minimum_reached_on"] == (start + timedelta(weeks=6)).isoformat()         # 100 people came first; 6 weeks is later
    states = {i["key"]: i["state"] for i in g["items"]}
    assert states == {"minimum": "ok", "positive_rate": "ok", "positive_vs_optouts": "ok", "meetings": "fail", "bounces": "ok", "spam": "ok"}
    assert g["outcome"] == "fails"
    # a meeting held after the first email (Bluedot or a calendar) completes the gate
    uid = conn.execute("select id from users limit 1").fetchone()["id"]
    conn.execute("insert into contact_interactions(user_id, channel, external_id, person_id, direction, occurred_at) values (%s,'meeting','m1',%s,'both',%s)",
                 (uid, pid, NOW - timedelta(days=3)))
    conn.execute("insert into contact_interactions(user_id, channel, external_id, person_id, direction, occurred_at) values (%s,'meeting','m1b',%s,'both',%s)",
                 (uid, pid, NOW - timedelta(days=3, hours=1)))                        # the same meeting from a second source counts once
    f = P.figures(conn, p, NOW)
    assert f["meetings"] == 1 and P.check(p, f, NOW)["outcome"] == "passes"
    # a person's label wins over lemlist: one "interested" was really out of office, so positives drop under 2%
    act = conn.execute("select id from lemlist_activities where type='emailsInterested' and email='p1@ex.example'").fetchone()["id"]
    conn.execute("insert into reply_labels(activity_id, label, source, set_by) values (%s,'out_of_office','person','bdm@x')", (act,))
    f = P.figures(conn, p, NOW)
    assert f["positive"] == 2 and {i["key"]: i["state"] for i in P.check(p, f, NOW)["items"]}["positive_rate"] == "fail"


def test_before_the_minimum_everything_waits_and_a_spam_complaint_fails_at_once(conn, env):  # noqa: F811
    start = NOW.date() - timedelta(weeks=2)
    _send(conn, 150, start, camp="c2")
    p = _pilot(conn, start=start, camps=("c2",))
    f = P.figures(conn, p, NOW)
    g = P.check(p, f, NOW)
    assert f["contacted"] == 150 and g["minimum_reached_on"] is None and g["outcome"] == "not_yet"
    assert {i["state"] for i in g["items"]} == {"not_yet"}
    q = _pilot(conn, start=start, camps=("c2",), spam=1, name="With a complaint")
    g = P.check(q, P.figures(conn, q, NOW), NOW)
    assert {i["key"]: i["state"] for i in g["items"]}["spam"] == "fail" and g["outcome"] == "fails"


def test_a_pilot_judged_on_meetings_has_no_people_minimum(conn, env):  # noqa: F811
    start = NOW.date() - timedelta(weeks=7)
    o = env["o"]["open"]
    people = [person(conn, o, f"Champ {i}", "CTO", email=f"champ{i}@kestrel.example") for i in range(3)]
    uid = conn.execute("select id from users limit 1").fetchone()["id"]
    for i, x in enumerate(people):      # emailed by hand from a connected mailbox
        conn.execute("insert into contact_interactions(user_id, channel, external_id, person_id, direction, occurred_at) values (%s,'email',%s,%s,'out',%s)",
                     (uid, f"e{i}", x, NOW - timedelta(weeks=6)))
    p = _pilot(conn, start=start, camps=(), gate_type="meetings", orgs=())
    for x in people:
        conn.execute("insert into pilot_people(pilot_id, person_id, added_by) values (%s,%s,'bdm@x')", (p["id"], x))
    f = P.figures(conn, p, NOW)
    assert f["contacted"] == 3
    assert P.check(p, f, NOW)["outcome"] == "fails"                          # six weeks in, no meetings yet
    for i, x in enumerate(people[:2]):
        conn.execute("insert into contact_interactions(user_id, channel, external_id, person_id, direction, occurred_at) values (%s,'meeting',%s,%s,'both',%s)",
                     (uid, f"mt{i}", x, NOW - timedelta(weeks=2)))
    g = P.check(p, P.figures(conn, p, NOW), NOW)
    assert g["outcome"] == "passes" and [i["key"] for i in g["items"]] == ["minimum", "meetings", "bounces", "spam"]


def test_monday_rows_are_written_once_and_frozen(conn, env):  # noqa: F811
    start = date(2026, 11, 16)                                    # a Monday: rows on 23 and 30 Nov and 7 Dec
    _send(conn, 30, start, camp="c3")
    p = _pilot(conn, start=start, camps=("c3",))
    rows = P.snapshot_due(conn, NOW)
    assert [r["week_of"] for r in rows] == ["2026-11-23", "2026-11-30", "2026-12-07"]
    assert P.snapshot_due(conn, NOW) == []                                    # nothing new to write
    before = conn.execute("select figures from pilot_weeks where pilot_id=%s and week_of='2026-11-23'", (p["id"],)).fetchone()["figures"]
    _send(conn, 10, start, camp="c3", offset=500)                             # late-arriving data does not move a frozen row
    assert conn.execute("select figures from pilot_weeks where pilot_id=%s and week_of='2026-11-23'", (p["id"],)).fetchone()["figures"] == before
    conn.commit()
    with pytest.raises(psycopg.errors.RaiseException):
        conn.execute("update pilot_weeks set figures='{}'::jsonb where pilot_id=%s", (p["id"],))
    conn.rollback()


def test_registration_locks_at_the_start_and_later_changes_are_kept(conn, env):  # noqa: F811
    c, h, o = env["c"], env["h"], env["o"]
    body = {"name": "Card 1", "hypothesis": "Hiring is the bottleneck", "play_id": "SP-01", "channel": "email", "lemlist_campaign_ids": ["c9"],
            "pool_org_ids": [o["open"]], "person_ids": [], "gate_type": "rates", "gate": {}, "starts_on": (date.today() + timedelta(days=7)).isoformat()}
    assert c.post("/api/pilots", json={**body, "play_id": "SP-99"}, headers=h("bdm")).status_code == 422
    assert c.post("/api/pilots", json={**body, "pool_org_ids": [o["theirs"]]}, headers=h("bdm")).status_code == 404    # not the reader's account
    assert c.post("/api/pilots", json={**body, "lemlist_campaign_ids": [], "pool_org_ids": []}, headers=h("bdm")).status_code == 422
    pid = c.post("/api/pilots", json=body, headers=h("bdm")).json()["id"]
    r = c.put(f"/api/pilots/{pid}", json={**body, "hypothesis": "Hiring is the bottleneck in payments"}, headers=h("bdm"))
    assert r.status_code == 200 and r.json() == {"changed": ["hypothesis"], "locked": False}
    conn.execute("update pilots set starts_on = current_date - 1 where id=%s", (pid,))
    conn.commit()
    started = {**body, "hypothesis": "Hiring is the bottleneck in payments", "starts_on": (date.today() - timedelta(days=1)).isoformat()}
    assert c.put(f"/api/pilots/{pid}", json={**started, "gate": {"positive_rate": 0.01}}, headers=h("bdm")).status_code == 422   # no reason
    r = c.put(f"/api/pilots/{pid}", json={**started, "gate": {"positive_rate": 0.01}, "reason": "The board lowered the bar"}, headers=h("bdm"))
    assert r.json() == {"changed": ["gate"], "locked": True}
    d = c.get(f"/api/pilots/{pid}", headers=h("bdm")).json()
    assert d["locked"] and d["changes"][0]["reason"] == "The board lowered the bar" and d["changes"][0]["after"]["gate"]["positive_rate"] == 0.01
    log = conn.execute("select operation from audit_events where record_id=%s order by id", (pid,)).fetchall()
    assert [x["operation"] for x in log] == ["pilot_registered", "pilot_changed", "pilot_changed_after_start"]
    # only a manager records the verdict, with what it rests on; graduating does not start any sending
    assert c.put(f"/api/pilots/{pid}/verdict", json={"verdict": "graduate", "note": "ok"}, headers=h("bdm")).status_code == 403
    assert c.put(f"/api/pilots/{pid}/verdict", json={"verdict": "graduate"}, headers=h("mgr")).status_code == 422
    assert c.put(f"/api/pilots/{pid}/verdict", json={"verdict": "rewrite", "note": "Two positives in 104"}, headers=h("mgr")).status_code == 200
    d = c.get(f"/api/pilots/{pid}", headers=h("bdm")).json()
    assert d["status"] == "decided" and d["verdict"]["label"] == "Rewrite once"
    assert c.put(f"/api/pilots/{pid}", json={**started, "reason": "x"}, headers=h("bdm")).status_code == 409
    assert c.get("/api/pilots", headers=h("analyst")).status_code == 403


def test_an_edit_keeps_pool_entries_the_editor_cannot_see(conn, env):  # noqa: F811
    c, h, o = env["c"], env["h"], env["o"]
    body = {"name": "Card 2", "hypothesis": "Late payments", "channel": "email", "lemlist_campaign_ids": [], "pool_org_ids": [o["open"], o["theirs"]],
            "person_ids": [], "gate_type": "meetings", "gate": {}, "starts_on": (date.today() + timedelta(days=3)).isoformat()}
    pid = c.post("/api/pilots", json=body, headers=h("mgr")).json()["id"]
    seen = c.get(f"/api/pilots/{pid}", headers=h("bdm")).json()
    assert [a["id"] for a in seen["pool"]["accounts"]] == [o["open"]] and seen["pool"]["accounts_total"] == 2
    assert c.put(f"/api/pilots/{pid}", json={**body, "pool_org_ids": [o["open"]], "name": "Card 2b"}, headers=h("bdm")).json()["changed"] == ["name"]
    kept = conn.execute("select pool_org_ids from pilots where id=%s", (pid,)).fetchone()["pool_org_ids"]
    assert sorted(map(str, kept)) == sorted([o["open"], o["theirs"]])
