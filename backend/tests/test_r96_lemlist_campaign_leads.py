"""Lemlist campaign membership and relinking: who is in which campaign (also before any email went out, and in paused or draft
campaigns), and history that arrived before its person existed. Lemlist is a fake: nothing here touches the network, and every call the
fake receives is a read. Every name and address is invented."""
import json
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from test_r4_crm_notify import mk_user
from test_r29_buying_signals import company

from ri import lemlist_campaigns as lc
from ri.access import principal_from_row
from ri.api import today as td
from ri.api.app import create_app
from ri.api.auth import make_dev_token
from ri.config import Settings
from ri.db import Database
from ri.outbound.lemlist import LemlistError
from ri.people import apply_lemlist_activity

SECRET = "l" * 40
NOW = datetime.now(timezone.utc)

RUNNING = {"_id": "cam_Running000001", "name": "UK | Engineering Leadership | 2027", "status": "running"}
DRAFT = {"_id": "cam_Draft00000001", "name": "UK | CTO & CIO | 2027 [DRAFT]", "status": "draft"}
PAUSED = {"_id": "cam_Paused0000001", "name": "DACH | CTO & CIO", "status": "paused"}
ARCHIVED = {"_id": "cam_Archived00001", "name": "Old campaign", "status": "archived"}

RUNNING_LEADS = [
    {"email": "Ada@Fjordsure.example", "firstName": "Ada", "lastName": "Berg", "jobTitle": "CTO", "companyName": "Fjordsure", "lastState": "emailsSent",
     "status": "inProgress", "_id": "lea_Ada0000000001"},
    {"email": "ben@fjordsure.example", "firstName": "Ben", "lastName": "Holm", "jobTitle": "Head of Engineering", "lastState": "scanned",
     "status": "review", "_id": "lea_Ben0000000001"},
    {"email": "cleo@fjordsure.example", "firstName": "Cleo", "lastName": "Dahl", "lastState": "emailsReplied", "status": "done", "_id": "lea_Cle0000000001"},
    {"email": "dan@nowhere-known.example", "firstName": "Dan", "lastName": "Unknown", "lastState": "emailsBounced", "status": "done", "_id": "lea_Dan0000000001"},
]
DRAFT_CSV = ("emailStatus,email,firstName,lastName,picture,phone,linkedinUrl,timezone,companyName,companyDomain,icebreaker,jobTitle,lastState,status,_id\n"
             "deliverable,ben@fjordsure.example,Ben,Holm,,,,Europe/Oslo,Fjordsure,fjordsure.example,\"Saw your talk, great\",Head of Engineering,imported,review,lea_Ben0000000002\n"
             "risky,eva@fjordsure.example,Eva,Lund,,,,Europe/Oslo,Fjordsure,fjordsure.example,,VP Data,scanned,review,lea_Eva0000000001\n")


class FakeLemlist:
    """Campaigns and their leads from fixed payloads; records every call (all are reads)."""

    def __init__(self, campaigns=None, exports=None, leads_pages=None, fail=()):
        self.campaign_rows = campaigns if campaigns is not None else [RUNNING, DRAFT, ARCHIVED]
        self.exports = exports if exports is not None else {RUNNING["_id"]: json.dumps(RUNNING_LEADS), DRAFT["_id"]: DRAFT_CSV}
        self.leads_pages = leads_pages or {RUNNING["_id"]: [{"_id": "lea_Ada0000000001", "createdAt": "2026-11-24T18:29:49.218Z", "state": "emailsSent"}]}
        self.fail = set(fail)
        self.calls = []

    def all_campaigns(self):
        self.calls.append(("campaigns",))
        return self.campaign_rows

    def export_campaign_leads(self, campaign_id):
        self.calls.append(("export", campaign_id))
        if campaign_id in self.fail:
            raise LemlistError("Lemlist 500 after retries", 500)
        return self.exports.get(campaign_id, "[]")

    def campaign_leads(self, campaign_id, *, offset=0, limit=500):
        self.calls.append(("leads", campaign_id, offset))
        return self.leads_pages.get(campaign_id, []) if offset == 0 else []


@pytest.fixture()
def world(conn, db_url):
    mk_user(conn, "admin@x", "admin")
    mk_user(conn, "bdm@x", "bdm", 555)
    oid = company(conn, "Fjordsure", country="NO", segment="Insurance", priority="P1", score=80)
    ada = str(conn.execute("insert into people(full_name, work_email, email_verification_status) values ('Ada Berg','ada@fjordsure.example','Verified') returning id")
              .fetchone()["id"])
    conn.execute("insert into employment(person_id, organization_id, title) values (%s,%s,'CTO')", (ada, oid))
    conn.commit()
    db = Database(db_url, max_size=3)
    app = TestClient(create_app(Settings(env="development", auth_mode="dev", dev_auth_secret=SECRET, lemlist_api_key="test-key"), db=db))
    hdr = lambda who: {"Authorization": f"Bearer {make_dev_token(SECRET, who + '@x')}"}  # noqa: E731
    yield {"c": app, "h": hdr, "oid": oid, "ada": ada}
    db.close()


def _person(conn, email):
    r = conn.execute("select id from people where lower(work_email)=%s", (email,)).fetchone()
    return str(r["id"]) if r else None


# ------------------------------------------------------------------------------------------------ reading the export
def test_the_export_is_read_as_json_or_csv():
    as_json = lc.parse_export(json.dumps(RUNNING_LEADS))
    assert [x["email"] for x in as_json] == ["ada@fjordsure.example", "ben@fjordsure.example", "cleo@fjordsure.example", "dan@nowhere-known.example"]
    assert as_json[0]["state"] == "emailsSent" and as_json[0]["status"] == "inProgress" and as_json[0]["lead_id"] == "lea_Ada0000000001"
    as_csv = lc.parse_export(DRAFT_CSV)
    assert [(x["email"], x["state"], x["job_title"], x["lead_id"]) for x in as_csv] == [
        ("ben@fjordsure.example", "imported", "Head of Engineering", "lea_Ben0000000002"), ("eva@fjordsure.example", "scanned", "VP Data", "lea_Eva0000000001")]
    # a byte-order mark, a wrapping object, the v2 lead shape with variables, and rows without an address
    assert lc.parse_export(("﻿" + DRAFT_CSV).encode())[0]["email"] == "ben@fjordsure.example"
    assert lc.parse_export({"leads": [{"email": "x@y.example", "state": "emailsOpened"}, {"firstName": "No address"}]})[0]["state"] == "emailsOpened"
    v2 = lc.parse_export([{"_id": "lea_1", "state": "scanned", "isPaused": True, "createdAt": "2026-11-24T08:00:00Z", "variables": {"email": "v@y.example", "firstName": "Vi"}}])
    assert v2[0]["email"] == "v@y.example" and v2[0]["first_name"] == "Vi" and v2[0]["is_paused"] and v2[0]["added_at"].year == 2026
    assert lc.parse_export("") == [] and lc.parse_export(None) == [] and lc.parse_export("email\n") == []


def test_a_lead_state_reads_as_one_status():
    assert lc.lead_state("emailsSent", "inProgress", False, "running") == "in_sequence"
    assert lc.lead_state("scanned", "review", False, "running") == "not_sent"
    assert lc.lead_state("scanned", "review", False, "draft") == "campaign_draft"
    assert lc.lead_state("emailsOpened", "inProgress", False, "paused") == "campaign_paused"
    assert lc.lead_state("emailsSent", "paused", True, "running") == "paused"
    assert lc.lead_state("emailsReplied", "done", False, "paused") == "replied"       # an answer counts whatever the campaign does
    assert lc.lead_state("emailsInterested", "interested", False, "running") == "interested"
    assert lc.lead_state("emailsBounced", "done", False, "running") == "bounced"
    assert lc.lead_state("emailsUnsubscribed", "done", False, "running") == "unsubscribed"
    assert lc.lead_state("emailsSent", "done", False, "running") == "done"
    # combined with the activity feed: in a campaign without an email is 'pushed' (In a campaign), an open is 'opened'
    assert lc.engagement_status("scanned", "review", False, "draft") == "pushed"
    assert lc.engagement_status("emailsOpened", "inProgress", False, "running") == "opened"
    assert lc.engagement_status("emailsReplied", "done", False, "running") == "replied"


# ------------------------------------------------------------------------------------------------ the membership sync
def test_sync_stores_every_campaign_links_people_and_creates_them_at_the_account(world, conn):
    fake = FakeLemlist()
    out = lc.sync_campaign_leads(conn, fake, now=NOW)
    assert out["campaigns"] == 2 and out["skipped_campaigns"] == 1 and out["leads"] == 6 and out["new"] == 6 and out["errors"] == 0
    assert ("export", ARCHIVED["_id"]) not in fake.calls                        # archived campaigns are not read
    rows = {(r["campaign_id"], r["email"]): r for r in conn.execute("select * from lemlist_campaign_leads")}
    ada = rows[(RUNNING["_id"], "ada@fjordsure.example")]
    assert str(ada["person_id"]) == world["ada"] and ada["state"] == "emailsSent" and ada["campaign_status"] == "running"
    assert ada["added_at"] == datetime(2026, 11, 24, 18, 29, 49, 218000, tzinfo=timezone.utc)
    # Ben and Eva were unknown, at an account whose domain matches: created there, marked as Lemlist's unverified address
    ben = _person(conn, "ben@fjordsure.example")
    assert ben and str(rows[(RUNNING["_id"], "ben@fjordsure.example")]["person_id"]) == ben == str(rows[(DRAFT["_id"], "ben@fjordsure.example")]["person_id"])
    p = conn.execute("select full_name, email_verification_status from people where id=%s", (ben,)).fetchone()
    assert p["full_name"] == "Ben Holm" and p["email_verification_status"] == "Unverified (Lemlist)"
    assert conn.execute("select title from employment where person_id=%s", (ben,)).fetchone()["title"] == "Head of Engineering"
    assert conn.execute("select count(*) n from person_sources where person_id=%s and system='lemlist'", (ben,)).fetchone()["n"] == 2
    # Dan's domain is no account: stored without a person, to be linked later; his bounce suppresses nobody
    assert rows[(RUNNING["_id"], "dan@nowhere-known.example")]["person_id"] is None
    # the summary per person: Ada in sequence (step from the activity feed), Ben's best is the running campaign
    apply_lemlist_activity(conn, {"_id": "act_AdaSent1", "type": "emailsSent", "leadEmail": "ada@fjordsure.example", "campaignId": RUNNING["_id"],
                                  "campaignName": RUNNING["name"], "createdAt": (NOW - timedelta(days=1)).isoformat(), "sequenceStep": 1})
    m = lc.memberships(conn, [world["ada"], ben])
    assert lc.summary(m[world["ada"]])["state"] == "in_sequence" and lc.summary(m[world["ada"]])["step"] == 2
    s = lc.summary(m[ben])
    assert s["state"] == "not_sent" and s["count"] == 2 and [c["state"] for c in s["campaigns"]] == ["not_sent", "campaign_draft"]


def test_sync_runs_at_most_every_six_hours_and_marks_who_left(world, conn):
    fake = FakeLemlist()
    lc.sync_campaign_leads(conn, fake, now=NOW)
    n = len(fake.calls)
    assert lc.sync_campaign_leads(conn, fake, now=NOW + timedelta(hours=5)) == {"skipped": "fresh"}
    assert len(fake.calls) == n                                                # no Lemlist call while fresh
    # six hours on: Eva left the draft campaign, Cleo's campaign was archived... Cleo is in the running one: the running campaign failed
    fake.exports[DRAFT["_id"]] = DRAFT_CSV.splitlines()[0] + "\n" + DRAFT_CSV.splitlines()[1] + "\n"
    fake.fail = {RUNNING["_id"]}
    out = lc.sync_campaign_leads(conn, fake, now=NOW + timedelta(hours=6, minutes=1))
    assert out["errors"] == 1 and out["removed"] == 1
    gone = conn.execute("select email from lemlist_campaign_leads where removed_at is not null").fetchall()
    assert [r["email"] for r in gone] == ["eva@fjordsure.example"]
    # a failed campaign keeps its leads; once it reads again nothing is lost. A campaign deleted in Lemlist: its leads leave.
    fake.fail = set()
    fake.campaign_rows = [RUNNING]
    out = lc.sync_campaign_leads(conn, fake, now=NOW + timedelta(hours=13))
    assert out["removed"] == 1                                                 # Ben's draft membership
    assert conn.execute("select count(*) n from lemlist_campaign_leads where removed_at is null").fetchone()["n"] == 4
    # forced: runs regardless of the watermark
    assert "skipped" not in lc.sync_campaign_leads(conn, fake, now=NOW + timedelta(hours=13, minutes=5), force=True)


def test_a_bounce_or_unsubscribe_in_a_campaign_suppresses_the_person(world, conn):
    leads = [dict(RUNNING_LEADS[0], lastState="emailsUnsubscribed", status="done")]
    lc.sync_campaign_leads(conn, FakeLemlist(campaigns=[RUNNING], exports={RUNNING["_id"]: json.dumps(leads)}), now=NOW)
    p = conn.execute("select suppressed, suppression_reason from people where id=%s", (world["ada"],)).fetchone()
    assert p["suppressed"] and p["suppression_reason"] == "unsubscribed in Lemlist"


# ------------------------------------------------------------------------------------------------ relinking
def test_history_stored_before_its_person_is_linked_later(world, conn):
    # a reply and a sent email arrive for someone we do not know, at a domain that is no account: stored without a person
    for a in ({"_id": "act_ZoeSent", "type": "emailsSent", "createdAt": (NOW - timedelta(days=2)).isoformat(), "subject": "Claims platform",
               "text": "Hello Zoe, would an extra team help?", "sendUserEmail": "admin@x", "sendUserName": "admin", "sequenceStep": 0},
              {"_id": "act_ZoeReply", "type": "emailsReplied", "createdAt": (NOW - timedelta(hours=3)).isoformat(), "text": "Yes, let us talk on Tuesday."},
              {"_id": "act_ZoeOpen", "type": "emailsOpened", "createdAt": (NOW - timedelta(hours=4)).isoformat()}):
        r = apply_lemlist_activity(conn, {**a, "leadEmail": "Zoe@Elsewhere.example", "campaignId": RUNNING["_id"], "campaignName": RUNNING["name"]})
        assert r["stored"] and r["person_id"] is None
    conn.commit()
    assert lc.relink_lemlist_activities(conn)["activities"] == 0                 # nothing to link to yet; cheap no-op
    # the sheet import creates her later, at an account
    oid = company(conn, "Elsewhere Bank", country="GB", segment="Banking")
    zoe = str(conn.execute("insert into people(full_name, work_email, email_verification_status) values ('Zoe Park','zoe@elsewhere.example','Verified') returning id")
              .fetchone()["id"])
    conn.execute("insert into employment(person_id, organization_id, title) values (%s,%s,'CIO')", (zoe, oid))
    conn.commit()
    out = lc.relink_lemlist_activities(conn)
    assert out["activities"] == 3 and out["timeline"] == 2
    assert {str(r["person_id"]) for r in conn.execute("select person_id from lemlist_activities")} == {zoe}
    assert conn.execute("select count(*) n from person_sources where person_id=%s and system='lemlist'", (zoe,)).fetchone()["n"] == 1
    # both emails are on her Conversations timeline, once
    ci = conn.execute("select direction, meta->>'activity_id' a from contact_interactions where person_id=%s and channel='lemlist' order by occurred_at", (zoe,)).fetchall()
    assert [(r["direction"], r["a"]) for r in ci] == [("out", "act_ZoeSent"), ("in", "act_ZoeReply")]
    # idempotent
    assert lc.relink_lemlist_activities(conn)["activities"] == 0
    assert conn.execute("select count(*) n from contact_interactions where person_id=%s", (zoe,)).fetchone()["n"] == 2


def test_a_relinked_reply_reaches_today(world, conn):
    apply_lemlist_activity(conn, {"_id": "act_YuReply", "type": "emailsReplied", "leadEmail": "yu@laterco.example", "campaignId": RUNNING["_id"],
                                  "campaignName": RUNNING["name"], "createdAt": (NOW - timedelta(hours=2)).isoformat(), "text": "Happy to talk."})
    conn.commit()
    admin = principal_from_row(conn.execute("select * from users where email='admin@x'").fetchone())
    assert td._replies(conn, admin, NOW - timedelta(days=7)) == []
    # the account now exists (an import), with a person at it from the lead list
    oid = company(conn, "Laterco", country="GB", segment="Banking")
    yu = str(conn.execute("insert into people(full_name, work_email) values ('Yu Chen','yu@laterco.example') returning id").fetchone()["id"])
    conn.execute("insert into employment(person_id, organization_id, title) values (%s,%s,'CTO')", (yu, oid))
    conn.commit()
    lc.relink_lemlist_activities(conn)
    got = td._replies(conn, admin, NOW - timedelta(days=7))
    assert [(r["person_id"], r["campaign_name"]) for r in got] == [(yu, RUNNING["name"])]


def test_unlinked_campaign_leads_and_activities_link_by_domain_once_the_account_exists(world, conn):
    lc.sync_campaign_leads(conn, FakeLemlist(campaigns=[RUNNING]), now=NOW)
    apply_lemlist_activity(conn, {"_id": "act_DanBounce", "type": "emailsBounced", "leadEmail": "dan@nowhere-known.example", "campaignId": RUNNING["_id"],
                                  "createdAt": NOW.isoformat()})
    conn.commit()
    company(conn, "Nowhere Known", country="GB")
    conn.execute("update organizations set canonical_domain='nowhere-known.example' where display_name='Nowhere Known'")
    conn.commit()
    out = lc.relink_lemlist_activities(conn)
    dan = _person(conn, "dan@nowhere-known.example")
    assert dan and out["by_domain"] == 1 and out["campaign_leads"] == 1 and out["activities"] == 1
    assert conn.execute("select full_name from people where id=%s", (dan,)).fetchone()["full_name"] == "Dan Unknown"   # the name Lemlist gave
    assert conn.execute("select suppressed from people where id=%s", (dan,)).fetchone()["suppressed"]


# ------------------------------------------------------------------------------------------------ the API
def test_people_list_filters_by_lemlist_and_shows_the_status(world, conn):
    lc.sync_campaign_leads(conn, FakeLemlist(), now=NOW)
    # someone at the account who is in no campaign
    nobody = str(conn.execute("insert into people(full_name, work_email) values ('Nils Quiet','nils@fjordsure.example') returning id").fetchone()["id"])
    conn.execute("insert into employment(person_id, organization_id, title) values (%s,%s,'CFO')", (nobody, world["oid"]))
    conn.execute("insert into person_sources(person_id, system) values (%s,'manual')", (nobody,))
    conn.commit()
    c, h = world["c"], world["h"]("admin")
    get = lambda qs="": c.get(f"/api/people?{qs}", headers=h)  # noqa: E731
    everyone = get().json()
    names = {i["name"]: i for i in everyone["items"]}
    assert {"Ada Berg", "Ben Holm", "Cleo Dahl", "Eva Lund", "Nils Quiet"} <= set(names)
    assert everyone["counts"]["in_lemlist"] == 4
    assert names["Ben Holm"]["lemlist"]["state"] == "not_sent" and names["Ben Holm"]["lemlist"]["count"] == 2
    assert names["Ben Holm"]["engagement"] == "pushed" and "lemlist" in names["Ben Holm"]["sources"]           # combined with the old engagement
    assert names["Eva Lund"]["lemlist"]["state"] == "campaign_draft" and names["Nils Quiet"]["lemlist"] is None
    assert names["Cleo Dahl"]["engagement"] == "replied"
    assert {i["name"] for i in get("lemlist=in").json()["items"]} == {"Ada Berg", "Ben Holm", "Cleo Dahl", "Eva Lund"}
    assert {i["name"] for i in get("lemlist=out").json()["items"]} == {"Nils Quiet"}
    assert {i["name"] for i in get("lemlist=replied").json()["items"]} == {"Cleo Dahl"}
    assert {i["name"] for i in get("lemlist=in&engagement=pushed").json()["items"]} == {"Ben Holm", "Eva Lund"}
    assert get("lemlist=maybe").status_code == 422
    # the person page and the company
    prof = c.get(f"/api/people/{world['ada']}/profile", headers=h).json()
    assert prof["outreach"]["lemlist"]["campaign"] == RUNNING["name"] and prof["outreach"]["engagement"] == "sent"
    team = c.get(f"/api/accounts/{world['oid']}/people", headers=h).json()["items"]
    assert {p["name"]: (p["lemlist"] or {}).get("state") for p in team}["Eva Lund"] == "campaign_draft"
    rel = c.get(f"/api/accounts/{world['oid']}/relationship", headers=h).json()
    lem = rel["outreach"]["lemlist"]
    assert lem == {"people": 4, "running": 2, "answered": 1, "campaigns": 2}


# ------------------------------------------------------------------------------------------------ the client and the hourly job
def test_the_client_only_reads_and_accepts_csv_or_json():
    import httpx

    from ri.outbound import lemlist as ll
    seen = []

    def route(req: httpx.Request) -> httpx.Response:
        seen.append((req.method, req.url.path, dict(req.url.params)))
        if req.url.path == "/api/campaigns":
            return httpx.Response(200, json={"campaigns": [RUNNING, DRAFT], "pagination": {"totalRecords": 2}})
        if req.url.path.endswith("/export/leads"):
            return httpx.Response(200, text=DRAFT_CSV, headers={"content-type": "text/csv"})
        if req.url.path.endswith("/leads/"):
            return httpx.Response(200, json=[{"_id": "lea_1", "createdAt": "2026-11-24T08:00:00Z"}])
        return httpx.Response(404)

    c = ll.LemlistClient("k", http=httpx.Client(transport=httpx.MockTransport(route)))
    assert [x["_id"] for x in c.all_campaigns()] == [RUNNING["_id"], DRAFT["_id"]]
    assert lc.parse_export(c.export_campaign_leads(DRAFT["_id"]))[1]["email"] == "eva@fjordsure.example"
    assert c.campaign_leads(DRAFT["_id"])[0]["_id"] == "lea_1"
    assert {m for m, _, _ in seen} == {"GET"}
    assert seen[0][2]["version"] == "v2" and seen[1][1] == f"/api/v2/campaigns/{DRAFT['_id']}/export/leads" and seen[1][2] == {"state": "all", "format": "json"}


def test_the_hourly_job_relinks_and_refreshes_membership(world, conn, monkeypatch):
    from ri.jobs.handlers import build_handlers
    from ri.outbound import lemlist as ll
    fake = FakeLemlist()
    fake.activities = lambda offset=0, limit=100, campaign_id=None: []
    fake.reply_activities = lambda offset=0, limit=100: []
    monkeypatch.setattr(ll, "LemlistClient", lambda key: fake)
    monkeypatch.setenv("LEMLIST_API_KEY", "test-key")
    apply_lemlist_activity(conn, {"_id": "act_Late1", "type": "emailsOpened", "leadEmail": "late@fjordsure-group.example", "createdAt": NOW.isoformat()})
    oid = company(conn, "Late Co", country="GB")
    late = str(conn.execute("insert into people(full_name, work_email) values ('Late Person','late@fjordsure-group.example') returning id").fetchone()["id"])
    conn.execute("insert into employment(person_id, organization_id) values (%s,%s)", (late, oid))
    conn.commit()
    run = build_handlers(connector_factory=lambda s: None)["lemlist_sync"]
    res = run(conn, {"id": None, "payload": {}})
    assert res["relinked"]["activities"] == 1 and res["campaign_leads"]["campaigns"] == 2
    assert ("export", RUNNING["_id"]) in fake.calls
    # the next hour: membership is fresh, so no export is read again
    n = sum(1 for x in fake.calls if x[0] == "export")
    res = run(conn, {"id": None, "payload": {}})
    assert res["campaign_leads"] == {"skipped": "fresh"} and sum(1 for x in fake.calls if x[0] == "export") == n
