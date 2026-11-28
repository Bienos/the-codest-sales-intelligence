"""Our own dates on the Calendar (meetings, deal close dates, client contract ends: a seller's own, everyone's for managers) and the
Pipedrive deals on an account page. Names are invented."""
from datetime import date, datetime, timezone

from test_r4_crm_notify import mk_user
from test_r64_forecast import api  # noqa: F401  (fixture: mgr@x is sales_manager with Pipedrive user 700, bdm@x is bdm with 555)

FROM, TO = "2026-12-01", "2026-12-31"


def world(conn):
    acc = str(conn.execute("insert into organizations(display_name, canonical_domain, entity_type) values ('Synthetic Leeds Bank','leeds.example','company') returning id").fetchone()["id"])
    conn.execute("insert into crm_users(crm_id, name) values (555,'Ola'), (700,'Marta')")
    conn.execute("insert into crm_organizations(crm_id, name, organization_id, owner_id, owner_name, link_status, contract_end) values "
                 "(1,'Leeds Bank',%s,555,'Ola','linked','2026-12-20'), (2,'Graz Fintech',null,700,'Marta','unlinked','2026-12-22')", (acc,))
    conn.execute("insert into crm_deals(crm_id, title, crm_org_id, owner_id, pipeline_id, stage_id, stage_name, status, value, currency, expected_close_date, add_time) values "
                 "(10,'Leeds core',1,555,2,12,'SQL','open',90000,'EUR','2026-12-15', now()), (11,'Graz app',2,700,2,13,'Proposal','open',40000,'EUR','2026-12-16', now()), "
                 "(12,'Leeds old',1,555,2,12,'SQL','lost',null,'EUR',null, now() - interval '400 days')")
    conn.execute("update crm_deals set lost_time = now() - interval '300 days', lost_reason = 'No budget' where crm_id = 12")
    conn.execute("insert into crm_activities(crm_id, crm_deal_id, crm_org_id, type, subject, done, due_at, owner_id) values "
                 "(100, 10, 1, 'meeting', 'Leeds QBR', false, %s, 555), (101, 11, null, 'meeting', 'Graz demo', false, %s, 700), "
                 "(102, 10, null, 'call', 'Not a meeting', false, %s, 555)",
                 (datetime(2026, 12, 9, 23, 30, tzinfo=timezone.utc), datetime(2026, 12, 10, 9, 0, tzinfo=timezone.utc), datetime(2026, 12, 11, 9, 0, tzinfo=timezone.utc)))
    conn.execute("insert into crm_activities(crm_id, crm_deal_id, type, subject, done, done_at, owner_id) values (103, 10, 'call', 'Intro', true, now() - interval '3 days', 555)")
    return acc


def items(c, h, who, layers="meetings,closes,contracts"):
    r = c.get(f"/api/calendar/events?from={FROM}&to={TO}&layers={layers}&per_day=50", headers=h(who))
    assert r.status_code == 200, r.text
    return [(i["layer"], i["date"], i["title"]) for d in r.json()["days"] for i in d["items"]]


def test_managers_see_everyones_dates_and_sellers_their_own(api, conn):
    c, h = api
    world(conn)
    conn.commit()
    boss = items(c, h, "mgr")
    assert ("meetings", "2026-12-10", "Leeds QBR") in boss                        # 23:30 UTC on 9 December is 10 December in Warsaw
    assert ("meetings", "2026-12-10", "Graz demo") in boss and ("closes", "2026-12-16", "Graz app") in boss and ("contracts", "2026-12-22", "Graz Fintech") in boss
    assert not any(t == "Not a meeting" for _, _, t in boss)                     # a call is not a meeting
    seller = items(c, h, "bdm")
    assert set(seller) == {("meetings", "2026-12-10", "Leeds QBR"), ("closes", "2026-12-15", "Leeds core"), ("contracts", "2026-12-20", "Leeds Bank")}
    mk_user(conn, "new@x", "bdm")                                                 # no Pipedrive user: nothing of anyone's
    conn.commit()
    assert items(c, h, "new") == []
    day = next(d for d in c.get(f"/api/calendar/events?from={FROM}&to={TO}&per_day=50", headers=h("mgr")).json()["days"] if d["date"] == "2026-12-15")
    assert day["items"][0]["layer"] == "closes" and day["items"][0]["value"] == 90000.0


def test_account_page_lists_its_pipedrive_deals_open_first(api, conn):
    c, h = api
    acc = world(conn)
    conn.commit()
    rel = c.get(f"/api/accounts/{acc}/relationship", headers=h("bdm")).json()
    deals = rel["deal_list"]
    assert [d["crm_id"] for d in deals] == [10, 12]                              # open first, then the closed one
    first = deals[0]
    assert first["next_step"] == "Leeds QBR" and first["next_step_at"].startswith("2026-12-09") and first["owner"] == "Ola"
    assert first["last_contact_at"] is not None and first["expected_close_date"] == date(2026, 12, 15).isoformat()
    assert deals[1]["status"] == "lost" and deals[1]["lost_reason"] == "No budget"
