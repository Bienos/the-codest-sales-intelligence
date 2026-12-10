"""Build 11: the journey stage of each account, worked out from data we hold, with the next move; a seller marks a client that speaks for
us. People and companies are invented."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from test_r29_buying_signals import company
from test_r36_today import world  # noqa: F401 - fixture used by name

from ri import journey as J

# the last midday (UTC) already past: touches are counted by calendar day, so 3 and 3.1 days back must not straddle a midnight whenever this runs
NOW = (datetime.now(timezone.utc) - timedelta(hours=12)).replace(hour=12, minute=0, second=0, microsecond=0)
_crm = iter(range(9500, 9600))


def _link(conn, oid, owner=555):
    crm = next(_crm)
    conn.execute("insert into crm_organizations(crm_id, organization_id, name, owner_id, link_status) values (%s,%s,'x',%s,'linked')", (crm, oid, owner))
    return crm


def _deal(conn, crm_org, *, status="open", stage="Proposal", won_days=None, deal_id=None):
    conn.execute("insert into crm_deals(crm_id, crm_org_id, title, owner_id, status, stage_name, add_time, won_time) values (%s,%s,'Work',555,%s,%s,%s,%s)",
                 (deal_id or next(_crm) + 10000, crm_org, status, stage, NOW - timedelta(days=60), NOW - timedelta(days=won_days) if won_days else None))


def _person(conn, oid, name="Ada Lind"):
    pid = str(conn.execute("insert into people(full_name) values (%s) returning id", (name,)).fetchone()["id"])
    conn.execute("insert into employment(person_id, organization_id, title, observed_at) values (%s,%s,'CTO',%s)", (pid, oid, NOW - timedelta(days=300)))
    return pid


def _act(conn, aid, pid, kind, days):
    conn.execute("insert into lemlist_activities(id, type, email, campaign_id, campaign_name, person_id, happened_at) values (%s,%s,'x@y.example','c1','C',%s,%s)",
                 (aid, kind, pid, NOW - timedelta(days=days)))


def _stage(conn, oid):
    return J.journey_for(conn, [oid], NOW)[oid]


def test_a_quiet_target_is_awareness_and_touches_are_counted_by_day(world, conn):  # noqa: F811
    oid = company(conn, "Quiet Pay")
    pid = _person(conn, oid)
    for i, (kind, days) in enumerate([("emailsSent", 3), ("emailsSent", 3.1), ("linkedinInviteDone", 10), ("emailsSent", 40),
                                      ("emailsOpened", 2), ("emailsClicked", 2), ("emailsSent", 200)]):
        _act(conn, f"t{i}", pid, kind, days)
    j = _stage(conn, oid)
    assert j["stage"] == "awareness" and j["reasons"] == [{"code": "in_icp_quiet"}] and j["funnel"] == "TOFU"
    assert j["touches"] == {"count": 3, "goal": [10, 14], "days": 180}               # one per day; opens, clicks and old sends do not count
    assert "No offer yet" in j["next"]
    # outside the ICP and quiet: no stage
    assert _stage(conn, company(conn, "Elsewhere Ltd", eligibility="Out of scope"))["stage"] is None


def test_a_reply_or_a_message_to_us_is_interest_and_opens_are_not(world, conn):  # noqa: F811
    oid = company(conn, "Reply Bank")
    pid = _person(conn, oid)
    _act(conn, "o1", pid, "emailsOpened", 1)
    assert _stage(conn, oid)["stage"] == "awareness"
    _act(conn, "r1", pid, "emailsReplied", 5)
    j = _stage(conn, oid)
    assert j["stage"] == "interest" and j["reasons"] == [{"code": "engaged", "how": ["replied"]}] and j["touches"]["count"] == 0
    assert "10 to 14 touches" in j["next"]
    # a deal entering Webform MQL means they wrote to us: still Interest, not Decision
    other = company(conn, "Form Bank")
    _deal(conn, _link(conn, other), stage="Webform MQL")
    assert _stage(conn, other)["reasons"] == [{"code": "engaged", "how": ["wrote"]}]
    # a reply older than a year does not count
    old = company(conn, "Old Reply Bank")
    _act(conn, "r2", _person(conn, old, "Bo Carr"), "emailsReplied", 400)
    assert _stage(conn, old)["stage"] == "awareness"


def test_an_open_deal_is_decision_unless_it_is_parked(world, conn):  # noqa: F811
    oid = company(conn, "Deal Bank")
    crm = _link(conn, oid)
    _deal(conn, crm, stage="On hold")
    assert _stage(conn, oid)["stage"] == "awareness"
    _deal(conn, crm, stage="Proposal/Shortlist")
    j = _stage(conn, oid)
    assert j["stage"] == "decision" and j["reasons"] == [{"code": "open_deal", "stage": "Proposal/Shortlist"}] and j["touches"] is None
    assert j["next"].startswith("Send the offer email")
    talks = company(conn, "Talks Bank")
    conn.execute("update organizations set relationship='in_talks' where id=%s", (talks,))
    assert _stage(conn, talks)["reasons"] == [{"code": "in_talks"}]


def test_a_client_is_growth_and_an_old_win_is_not(world, conn):  # noqa: F811
    recent, active, old = company(conn, "Won Bank"), company(conn, "Delivery Bank"), company(conn, "Long Ago Bank")
    _deal(conn, _link(conn, recent), status="won", stage="Won", won_days=100)
    _deal(conn, _link(conn, active), stage="Active Delivery")
    _deal(conn, _link(conn, old), status="won", stage="Won", won_days=800)
    assert _stage(conn, recent)["reasons"] == [{"code": "won_recent"}] and _stage(conn, recent)["stage"] == "growth"
    assert _stage(conn, active)["reasons"] == [{"code": "won_stage"}]
    assert _stage(conn, old)["stage"] == "awareness"
    # on hold: the stage stays, the next move says not to pursue
    conn.execute("update organizations set pursue_hold='client_conflict', pursue_hold_reason='x' where id=%s", (recent,))
    assert _stage(conn, recent)["next"] == J.ON_HOLD


def test_a_seller_marks_a_client_that_speaks_for_us(world, conn):  # noqa: F811
    c, h = world["c"], world["h"]
    client = company(conn, "Advocate Bank")
    _deal(conn, _link(conn, client), stage="Active Delivery")
    prospect = company(conn, "Prospect Bank")
    conn.commit()
    r = c.put(f"/api/accounts/{prospect}/advocacy", json={"advocacy": "reference"}, headers=h("bdm"))
    assert r.status_code == 422                                                        # only a client or a past client
    r = c.put(f"/api/accounts/{client}/advocacy", json={"advocacy": "intro", "note": "Introduced us to their parent"}, headers=h("bdm"))
    assert r.status_code == 200, r.text
    j = r.json()["journey"]
    assert j["stage"] == "advocacy" and j["reasons"] == [{"code": "advocacy_intro"}] and j["advocacy"]["note"] == "Introduced us to their parent"
    assert j["advocacy"]["set_by"] == "bdm@x" and j["advocacy"]["label"] == "Introduced us to someone"
    assert conn.execute("select count(*) n from audit_events where operation='account_advocacy_set' and record_id=%s", (client,)).fetchone()["n"] == 1
    page = c.get(f"/api/accounts/{client}", headers=h("bdm")).json()
    assert page["journey"]["stage"] == "advocacy"
    r = c.put(f"/api/accounts/{client}/advocacy", json={"advocacy": None}, headers=h("bdm"))
    assert r.json()["journey"]["stage"] == "growth" and r.json()["journey"]["advocacy"] is None
    # a past client may speak for us too
    conn.execute("update organizations set relationship='past_client' where id=%s", (prospect,))
    conn.commit()
    assert c.put(f"/api/accounts/{prospect}/advocacy", json={"advocacy": "case_study"}, headers=h("bdm")).json()["journey"]["stage"] == "advocacy"
    # marketing cannot mark
    assert c.put(f"/api/accounts/{client}/advocacy", json={"advocacy": "intro"}, headers=h("mkt")).status_code == 403


def test_the_accounts_list_shows_the_stage_of_each_row_on_the_page(world, conn):  # noqa: F811
    oid = company(conn, "Listed Deal Bank")
    _deal(conn, _link(conn, oid), stage="Negotiation")
    conn.commit()
    r = world["c"].get("/api/leads?scope=target&size=200", headers=world["h"]("bdm"))
    assert r.status_code == 200, r.text
    rows = {x["id"]: x for x in r.json()["items"]}
    assert rows[oid]["journey"] == {"stage": "decision", "label": "Decision"}
    assert all("journey" in x for x in rows.values())
