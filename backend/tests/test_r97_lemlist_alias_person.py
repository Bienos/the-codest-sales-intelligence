"""A prospect answers our sequence from another address than the one we wrote to. Lemlist tags the reply with the same contact id; the app used to
look the person up by address only and made a second, empty person out of it. Now the contact (or lead) id links the reply to the real person, the
other address is remembered as an alias, an existing empty duplicate is folded into the real person, and people made from an address get a readable
name. Every name and address here is invented; Lemlist is not called."""
from datetime import datetime, timedelta, timezone

import pytest
from test_r4_crm_notify import mk_user
from test_r29_buying_signals import company

from ri import lemlist_campaigns as lc
from ri import people as pp
from ri import people_merge as pm
from ri.access import principal_from_row
from ri.api import today as td
from ri.connections import gmail_sync as gs
from ri.outbound.email_timeline import record_timeline
from ri.research import person_profile as prof

CONTACT = "ctc_Test0000000001"
LEAD = "lea_Test0000000001"
CAMPAIGN = {"campaignId": "cam_Test000000001", "campaignName": "UK | Commercial | 2027"}
NOW = datetime(2026, 11, 28, 12, 0, tzinfo=timezone.utc)
REPLY_AT = "2026-11-25T10:21:00.000Z"
SIGNED = "Thanks, that is useful.\n\nKind regards,\nRowan Pike\nHead of Commercial - Fintech\n\nOn Tue, 24 Nov 2026 someone wrote:\n> quoted"


@pytest.fixture()
def world(conn):
    mk_user(conn, "admin@x", "admin")
    oid = company(conn, "Northvale Retail", country="GB", segment="Retail")          # its domain: northvaleretail.example
    rowan = str(conn.execute("insert into people(full_name, work_email, email_verification_status, linkedin_url) "
                             "values ('Rowan Pike','rowan.pike@northvaleretail.example','Verified','https://www.linkedin.com/in/rowan-pike-test') returning id").fetchone()["id"])
    conn.execute("insert into employment(person_id, organization_id, title) values (%s,%s,'Head of Commercial')", (rowan, oid))
    conn.execute("insert into person_sources(person_id, system, external_id) values (%s,'pipedrive','901'), (%s,'sheets','MASTER')", (rowan, rowan))
    conn.commit()
    return {"oid": oid, "rowan": rowan, "admin": principal_from_row(conn.execute("select * from users where email='admin@x'").fetchone())}


def act(aid, typ, email, at, **kw):
    return {"_id": aid, "type": typ, "leadEmail": email, "createdAt": at, **CAMPAIGN, **kw}


def sent(conn, aid="act_Sent1", at="2026-11-24T09:00:00.000Z", **kw):
    return pp.apply_lemlist_activity(conn, act(aid, "emailsSent", "rowan.pike@northvaleretail.example", at, subject="Fintech delivery capacity", text="Hello Rowan, ...",
                                               sendUserEmail="admin@x", sendUserName="admin", sequenceStep=0, contactId=CONTACT, leadId=LEAD, **kw))


def people_count(conn):
    return conn.execute("select count(*) n from people").fetchone()["n"]


# ------------------------------------------------------------------------------------------------ linking by Lemlist id
def test_a_reply_from_another_address_links_to_the_person_by_contact_id(world, conn):
    sent(conn)
    r = pp.apply_lemlist_activity(conn, act("act_Reply1", "emailsReplied", "rosalind.pike@northvaleretail.example", REPLY_AT, text=SIGNED, contactId=CONTACT, leadId=LEAD))
    assert r["stored"] and r["person_id"] == world["rowan"]
    assert people_count(conn) == 1                                                       # nobody was created
    la = conn.execute("select person_id, lemlist_contact_id, lemlist_lead_id, email from lemlist_activities where id='act_Reply1'").fetchone()
    assert (str(la["person_id"]), la["lemlist_contact_id"], la["lemlist_lead_id"], la["email"]) == (world["rowan"], CONTACT, LEAD, "rosalind.pike@northvaleretail.example")
    # the address is remembered: the next mail from it needs no id
    assert [x["email"] for x in conn.execute("select email from person_emails where person_id=%s", (world["rowan"],))] == ["rosalind.pike@northvaleretail.example"]
    r2 = pp.apply_lemlist_activity(conn, act("act_Open1", "emailsOpened", "Rosalind.Pike@Northvaleretail.example", "2026-11-25T11:00:00.000Z"))
    assert r2["person_id"] == world["rowan"] and people_count(conn) == 1
    assert pp.person_by_email(conn, ["rosalind.pike@northvaleretail.example"]) == world["rowan"]
    # the person's own address never becomes an alias
    assert pp.record_alias(conn, world["rowan"], "rowan.pike@northvaleretail.example") is False


def test_the_lead_id_alone_also_links_and_an_unknown_id_falls_back_to_the_address(world, conn):
    sent(conn)
    r = pp.apply_lemlist_activity(conn, act("act_Reply2", "emailsReplied", "r.pike@northvaleretail.example", REPLY_AT, leadId=LEAD))
    assert r["person_id"] == world["rowan"] and people_count(conn) == 1
    # ids that match nobody (and no ids at all): the old rule, by address, creating the person at the account whose domain matches, named from the address
    for aid, ids in (("act_New1", {"contactId": "ctc_Other000000001"}), ("act_New2", {})):
        email = "sam.wren@northvaleretail.example" if aid == "act_New1" else "kit_lane2@northvaleretail.example"
        pp.apply_lemlist_activity(conn, act(aid, "emailsReplied", email, REPLY_AT, **ids))
    names = {r["work_email"]: r["full_name"] for r in conn.execute("select work_email, full_name from people")}
    assert names["sam.wren@northvaleretail.example"] == "Sam Wren" and names["kit_lane2@northvaleretail.example"] == "Kit Lane"
    assert people_count(conn) == 3


def test_a_shared_mailbox_never_becomes_a_person(world, conn):
    r = pp.apply_lemlist_activity(conn, act("act_Info1", "emailsReplied", "info@northvaleretail.example", REPLY_AT, text="Out of office"))
    assert r["stored"] and r["person_id"] is None and people_count(conn) == 1
    r = pp.apply_lemlist_activity(conn, act("act_Noreply1", "emailsBounced", "noreply@northvaleretail.example", REPLY_AT))
    assert r["person_id"] is None and people_count(conn) == 1
    # but a shared mailbox the contact id vouches for links to the person, without becoming one of their addresses
    sent(conn)
    r = pp.apply_lemlist_activity(conn, act("act_Info2", "emailsReplied", "sales@northvaleretail.example", REPLY_AT, contactId=CONTACT))
    assert r["person_id"] == world["rowan"] and conn.execute("select count(*) n from person_emails").fetchone()["n"] == 0
    assert pp.is_role_mailbox("Info@x.example") and pp.is_role_mailbox("no-reply@x.example") and not pp.is_role_mailbox("rowan.pike@x.example")


def test_an_address_that_is_another_real_persons_own_stays_theirs(world, conn):
    other = str(conn.execute("insert into people(full_name, work_email, linkedin_url) values ('Una Marsh','una.marsh@northvaleretail.example','https://www.linkedin.com/in/una') returning id")
                .fetchone()["id"])
    conn.execute("insert into employment(person_id, organization_id, title) values (%s,%s,'CFO')", (other, world["oid"]))
    sent(conn)
    r = pp.apply_lemlist_activity(conn, act("act_Una1", "emailsReplied", "una.marsh@northvaleretail.example", REPLY_AT, contactId=CONTACT))
    assert r["person_id"] == other


def test_names_are_made_from_the_local_part():
    n = pp.name_from_email
    assert n("hardeep.hans@x.example") == "Hardeep Hans" and n("j_smith2@x.example") == "J. Smith" and n("anna-maria.k@x.example") == "Anna Maria K."
    assert n("o'neil@x.example") == "O'neil" and n("1234@x.example") == "" and n(None) == ""
    assert pp.looks_like_local_part("pat.quill", "pat.quill@x.example") and not pp.looks_like_local_part("Pat Quill", "pat.quill@x.example")
    assert not pp.looks_like_local_part("pat.quill", "someone.else@x.example")


# ------------------------------------------------------------------------------------------------ relinking and campaign leads
def test_relink_and_campaign_leads_use_the_same_ids(world, conn):
    # the reply is stored first, from an address at no account and with no person to be found by id yet
    pp.apply_lemlist_activity(conn, act("act_Early1", "emailsReplied", "rowan.pike.home@mailhost.example", REPLY_AT, text=SIGNED, contactId=CONTACT))
    conn.commit()
    assert conn.execute("select person_id from lemlist_activities where id='act_Early1'").fetchone()["person_id"] is None
    assert lc.relink_lemlist_activities(conn)["by_id"] == 0
    sent(conn)                                                      # now an activity with the same contact id belongs to the person
    out = lc.relink_lemlist_activities(conn)
    assert out["by_id"] == 1 and out["activities"] == 1 and out["timeline"] >= 1
    assert str(conn.execute("select person_id from lemlist_activities where id='act_Early1'").fetchone()["person_id"]) == world["rowan"]
    assert pp.person_by_email(conn, ["rowan.pike.home@mailhost.example"]) == world["rowan"] and people_count(conn) == 1
    assert lc.relink_lemlist_activities(conn)["by_id"] == 0         # idempotent

    class Fake:
        def all_campaigns(self):
            return [{"_id": CAMPAIGN["campaignId"], "name": CAMPAIGN["campaignName"], "status": "running"}]

        def export_campaign_leads(self, cid):
            return [{"email": "rosalind.pike@northvaleretail.example", "_id": LEAD, "contactId": CONTACT, "firstName": "Rosalind", "lastName": "Pike", "lastState": "emailsSent"}]

        def campaign_leads(self, cid, *, offset=0, limit=500):
            return []

    lc.sync_campaign_leads(conn, Fake(), now=NOW)
    lead = conn.execute("select person_id from lemlist_campaign_leads").fetchone()
    assert str(lead["person_id"]) == world["rowan"] and people_count(conn) == 1


# ------------------------------------------------------------------------------------------------ folding the ghost
def ghost_case(conn, world):
    """The shape found in production: an empty second person made from the alias reply, whose activity carries the real person's contact id."""
    admin_id = str(world["admin"].user_id)
    sent(conn)
    pp.apply_lemlist_activity(conn, act("act_Open0", "emailsOpened", "rowan.pike@northvaleretail.example", "2026-11-24T09:30:00.000Z", contactId=CONTACT, leadId=LEAD))
    # the older sync had no id lookup: the alias reply made a person (here: the same call without the ids, then the ids as `remember` stored them)
    r = pp.apply_lemlist_activity(conn, act("act_Reply1", "emailsReplied", "rosalind.pike@northvaleretail.example", REPLY_AT, text=SIGNED))
    ghost = r["person_id"]
    assert ghost and ghost != world["rowan"]
    conn.execute("update lemlist_activities set lemlist_contact_id=%s, lemlist_lead_id=%s where id='act_Reply1'", (CONTACT, LEAD))
    # our answers went to the real address, from the seller's Gmail
    for ext, at in (("g1", "2026-11-25T13:42:00Z"), ("g2", "2026-11-27T15:49:00Z")):
        conn.execute("insert into contact_interactions(user_id, channel, external_id, person_id, organization_id, direction, occurred_at, title, visibility) "
                     "values (%s,'email',%s,%s,%s,'out',%s,'Re: Fintech delivery capacity','owner')", (admin_id, ext, world["rowan"], world["oid"], at))
    conn.commit()
    record_timeline(conn)
    return ghost


def waiting(conn, world, person_ids):
    """The two places that decide 'waiting for your reply' per person: Today's replies minus its answers, and the Gmail sync's waiting contacts."""
    replies = td._replies(conn, world["admin"], NOW - timedelta(days=7))
    answered = td._answers(conn, world["admin"], replies)
    today = sorted(r["person_id"] for r in replies if r["person_id"] not in answered)
    index = {str(i): gs.Contact(person_id=p, organization_id=world["oid"], query=f"q{i}", key=f"k{i}") for i, p in enumerate(person_ids)}
    mail = sorted(p for p in (c[0] for c in gs.waiting_contacts(conn, str(world["admin"].user_id), index, NOW)))
    return today, mail, [r["person_id"] for r in replies]


def test_the_ghost_is_folded_into_the_real_person_and_the_reply_stops_waiting(world, conn):
    ghost = ghost_case(conn, world)
    today, mail, listed = waiting(conn, world, [world["rowan"], ghost])
    assert today == [ghost] and listed == [ghost]                                      # the bug: the reply sits on a person nobody answered
    assert mail == ["q1"]                                                              # and the Gmail sync keeps looking for an answer to it
    assert conn.execute("select full_name from people where id=%s", (ghost,)).fetchone()["full_name"] == "Rosalind Pike"

    dry = pm.repair_lemlist_people(conn, dry_run=True)
    assert {(p["kept"], p["folded"]) for p in dry["folds"]["pairs"]} == {(world["rowan"], ghost)}
    assert people_count(conn) == 2                                                    # a dry run writes nothing
    out = pm.repair_lemlist_people(conn)
    assert out["folds"]["folded"] == 1 and out["folds"]["errors"] == 0 and "pairs" not in out["folds"]

    assert people_count(conn) == 1 and conn.execute("select count(*) n from people where id=%s", (ghost,)).fetchone()["n"] == 0
    assert {str(r["person_id"]) for r in conn.execute("select person_id from lemlist_activities")} == {world["rowan"]}
    assert conn.execute("select count(*) n from employment where person_id=%s", (world["rowan"],)).fetchone()["n"] == 1      # no second job at the company
    assert conn.execute("select title from employment where person_id=%s", (world["rowan"],)).fetchone()["title"] == "Head of Commercial"
    systems = {r["system"] for r in conn.execute("select system from person_sources where person_id=%s", (world["rowan"],))}
    assert systems == {"pipedrive", "sheets", "lemlist"}
    assert pp.person_by_email(conn, ["rosalind.pike@northvaleretail.example"]) == world["rowan"]                    # the ghost's address is an alias now
    assert conn.execute("select work_email from people where id=%s", (world["rowan"],)).fetchone()["work_email"] == "rowan.pike@northvaleretail.example"
    ev = conn.execute("select actor, detail from audit_events where operation='person_merge'").fetchall()
    assert len(ev) == 1 and ev[0]["detail"]["merged_person_id"] == ghost and ev[0]["detail"]["reason"] == "same Lemlist contact id"

    # the Conversations timeline of the real person: their reply, then our answers
    tl = conn.execute("select direction, occurred_at, meta->>'type' t from contact_interactions where person_id=%s order by occurred_at", (world["rowan"],)).fetchall()
    reply = [r for r in tl if r["t"] == "emailsReplied"]
    assert len(reply) == 1 and reply[0]["direction"] == "in" and reply[0]["occurred_at"] == datetime(2026, 11, 25, 10, 21, tzinfo=timezone.utc)
    outs = [r["occurred_at"].strftime("%Y-%m-%d %H:%M") for r in conn.execute(
        "select occurred_at from contact_interactions where person_id=%s and channel='email' and direction='out' order by occurred_at", (world["rowan"],))]
    assert outs == ["2026-11-25 13:42", "2026-11-27 15:49"]

    # Today: the reply is the real person's, answered at 13:42 and again on the 27th, so nothing waits
    today, mail, listed = waiting(conn, world, [world["rowan"]])
    assert listed == [world["rowan"]] and today == [] and mail == []
    answer = td._answers(conn, world["admin"], [{"person_id": world["rowan"], "at": datetime(2026, 11, 25, 10, 21, tzinfo=timezone.utc)}])[world["rowan"]]
    assert answer["at"] == datetime(2026, 11, 27, 15, 49, tzinfo=timezone.utc) and answer["via"] == "gmail" and answer["by_you"]
    conv = td._conversations(conn, world["admin"], NOW)
    mine = [i for i in conv["items"] if i["person"]["id"] == world["rowan"]]
    assert len(mine) == 1 and mine[0]["status"] == "answered" and not [i for i in conv["items"] if i["person"]["id"] == ghost]

    # idempotent: nothing left to fold, nothing changes
    again = pm.repair_lemlist_people(conn)
    assert again["folds"]["folded"] == 0 and again["folds"]["groups"] == 0 and people_count(conn) == 1
    assert conn.execute("select count(*) n from audit_events where operation='person_merge'").fetchone()["n"] == 1


def test_the_hourly_lemlist_sync_runs_the_repair(world, conn, monkeypatch):
    from ri.jobs.handlers import build_handlers
    from ri.outbound import lemlist as ll

    class Quiet:
        def activities(self, offset=0, limit=100, campaign_id=None):
            return []

        def reply_activities(self, offset=0, limit=100):
            return []

        def contact_messages(self, contact_id):
            return []

        def lead_by_email(self, email):
            return None

    monkeypatch.setattr(ll, "LemlistClient", lambda key: Quiet())
    monkeypatch.setenv("LEMLIST_API_KEY", "test-key")
    ghost = ghost_case(conn, world)
    res = build_handlers(connector_factory=lambda s: None)["lemlist_sync"](conn, {"id": None, "payload": {}})
    assert res["repair"]["folds"]["folded"] == 1 and res["repair"]["timeline"] >= 0
    assert people_count(conn) == 1 and conn.execute("select count(*) n from people where id=%s", (ghost,)).fetchone()["n"] == 0


def test_a_ghost_with_a_title_or_a_link_or_another_source_is_not_folded(world, conn):
    ghost = ghost_case(conn, world)
    conn.execute("insert into person_sources(person_id, system) values (%s,'manual')", (ghost,))              # somebody added them by hand
    conn.commit()
    assert not pp.is_ghost(conn, ghost)
    out = pm.fold_lemlist_ghosts(conn)
    assert out["folded"] == 0 and out["ambiguous"] >= 1 and people_count(conn) == 2                        # two records with information: a person decides


def test_people_with_different_ids_are_never_merged(world, conn):
    sent(conn)
    # same name and company, a different Lemlist contact: another human (or at least not provably the same)
    pp.apply_lemlist_activity(conn, act("act_Twin1", "emailsReplied", "rowan.pike2@northvaleretail.example", REPLY_AT, contactId="ctc_Other000000002", leadId="lea_Other000000002"))
    pp.apply_lemlist_activity(conn, act("act_Twin2", "emailsSent", "someone.else@northvaleretail.example", REPLY_AT, contactId="ctc_Other000000003"))
    before = people_count(conn)
    out = pm.repair_lemlist_people(conn)
    assert before == 3 and people_count(conn) == 3 and out["folds"]["groups"] == 0 and out["folds"]["folded"] == 0


def test_a_ghost_at_another_company_is_left_alone(world, conn):
    ghost = ghost_case(conn, world)
    other = company(conn, "Elsewhere Foods", country="GB", segment="Retail")
    conn.execute("update employment set organization_id=%s where person_id=%s", (other, ghost))
    conn.execute("update people set work_email='rosalind.pike@elsewherefoods.example' where id=%s", (ghost,))
    conn.commit()
    out = pm.fold_lemlist_ghosts(conn)
    assert out["folded"] == 0 and out["other_company"] >= 1 and people_count(conn) == 2


def test_a_suppressed_ghost_is_not_folded(world, conn):
    ghost = ghost_case(conn, world)
    conn.execute("update people set suppressed=true, suppression_reason='unsubscribed in Lemlist' where id=%s", (ghost,))
    conn.commit()
    assert pm.fold_lemlist_ghosts(conn)["folded"] == 0 and people_count(conn) == 2


def test_the_merge_moves_everything_that_points_at_a_person(world, conn):
    """Every table with a foreign key to people is dealt with by the merge, so a table added later cannot be forgotten silently."""
    fks = {r["t"] for r in conn.execute("""select c.conrelid::regclass::text t from pg_constraint c where c.contype='f' and c.confrelid='people'::regclass""")}
    assert fks - pm.HANDLED == set(), f"merge_person does not know: {fks - pm.HANDLED}"
    ghost = ghost_case(conn, world)
    conn.execute("insert into person_profiles(person_id, organization_id, requested_by, status) values (%s,%s,'t','done')", (ghost, world["oid"]))
    conn.execute("insert into people_candidates(organization_id, name, person_id, found_by) values (%s,'Rosalind Pike',%s,'t')", (world["oid"], ghost))
    pilot = conn.execute("insert into pilots(name, hypothesis, channel, gate, starts_on, created_by) values ('P','H','email','{}',current_date,'t') returning id").fetchone()["id"]
    conn.execute("insert into pilot_people(pilot_id, person_id, added_by) values (%s,%s,'t'), (%s,%s,'t')", (pilot, ghost, pilot, world["rowan"]))
    conn.commit()
    moved = pm.merge_person(conn, world["rowan"], ghost)
    conn.commit()
    assert moved["lemlist_activities"] == 1 and moved["alias"] == 1 and moved["people_candidates"] == 1 and moved["contact_interactions"] >= 1
    assert conn.execute("select person_id from people_candidates").fetchone()["person_id"] == conn.execute("select %s::uuid id", (world["rowan"],)).fetchone()["id"]
    assert conn.execute("select count(*) n from person_profiles where person_id=%s", (world["rowan"],)).fetchone()["n"] == 0     # the ghost's research (the wrong name) goes with it
    assert conn.execute("select count(*) n from pilot_people").fetchone()["n"] == 1                                   # one person, once in the pilot
    with pytest.raises(ValueError):
        pm.merge_person(conn, world["rowan"], world["rowan"])


def test_when_the_person_has_no_address_the_ghosts_becomes_theirs(world, conn):
    ghost_case(conn, world)
    conn.execute("update people set work_email=NULL where id=%s", (world["rowan"],))
    conn.commit()
    assert pm.fold_lemlist_ghosts(conn)["folded"] == 1
    assert conn.execute("select work_email from people where id=%s", (world["rowan"],)).fetchone()["work_email"] == "rosalind.pike@northvaleretail.example"


# ------------------------------------------------------------------------------------------------ names
def test_people_named_after_their_address_are_renamed(world, conn):
    def mk(name, email, sources=("lemlist",), linkedin=None):
        pid = str(conn.execute("insert into people(full_name, work_email, linkedin_url) values (%s,%s,%s) returning id", (name, email, linkedin)).fetchone()["id"])
        conn.execute("insert into employment(person_id, organization_id) values (%s,%s)", (pid, world["oid"]))
        for s in sources:
            conn.execute("insert into person_sources(person_id, system) values (%s,%s)", (pid, s))
        return pid
    plain = mk("pat.quill", "pat.quill@northvaleretail.example")
    lead = mk("dee.vane", "dee.vane@northvaleretail.example")
    conn.execute("insert into lemlist_campaign_leads(campaign_id, email, person_id, first_name, last_name) values ('cam_x','dee.vane@northvaleretail.example',%s,'Deirdre','Vane')", (lead,))
    from_sheet = mk("sam.reed", "sam.reed@northvaleretail.example", sources=("sheets", "lemlist"))
    with_link = mk("kay.dunn", "kay.dunn@northvaleretail.example", linkedin="https://www.linkedin.com/in/kay")
    proper = mk("Lou Hart", "lou.hart@northvaleretail.example")
    other_addr = mk("max.rowe", "someone.else@northvaleretail.example")
    conn.commit()
    out = pm.rename_email_named_people(conn)
    assert out["renamed"] == 2
    name = lambda pid: conn.execute("select full_name from people where id=%s", (pid,)).fetchone()["full_name"]  # noqa: E731
    assert (name(plain), name(lead)) == ("Pat Quill", "Deirdre Vane")                      # a name Lemlist already carried beats one made from the address
    assert (name(from_sheet), name(with_link), name(proper), name(other_addr)) == ("sam.reed", "kay.dunn", "Lou Hart", "max.rowe")
    assert pm.rename_email_named_people(conn)["renamed"] == 0                               # idempotent


# ------------------------------------------------------------------------------------------------ research hints
def test_research_searches_the_readable_name_and_gets_unverified_hints(world, conn):
    sent(conn)
    ghost = pp.apply_lemlist_activity(conn, act("act_Reply1", "emailsReplied", "rosalind.pike@northvaleretail.example", REPLY_AT, text=SIGNED))["person_id"]
    rec = prof.recorded_person(conn, ghost)
    assert rec["name"] == "Rosalind Pike"                                                  # never "rosalind.pike"
    assert rec["name_in_reply_signature_unverified"] == "Rowan Pike" and rec["title_reported_in_reply_signature_unverified"] == "Head of Commercial - Fintech"
    q = prof.plan(rec, NOW)[0][1]["query"]
    assert q.startswith("Rosalind Pike Northvale Retail") and q.endswith("Head of Commercial - Fintech")
    # the real person has a title on record: the signature's title is not passed, and the alias name is
    conn.execute("insert into person_emails(person_id, email) values (%s,'rosalind.pike@northvaleretail.example') on conflict do nothing", (world["rowan"],))
    conn.execute("update lemlist_activities set person_id=%s where id='act_Reply1'", (world["rowan"],))
    rec = prof.recorded_person(conn, world["rowan"])
    assert rec["title_on_record"] == "Head of Commercial" and "title_reported_in_reply_signature_unverified" not in rec
    assert rec["also_writes_as_unverified"] == ["Rosalind Pike"] and "name_in_reply_signature_unverified" not in rec        # the signature carries their own name
    assert "_unverified" in prof.SYSTEM


def test_the_signature_hint_reads_only_a_clear_sign_off():
    s = prof.signature_hint
    assert s(SIGNED) == {"name": "Rowan Pike", "title": "Head of Commercial - Fintech"}
    assert s("Thanks\n\nBest regards,\nRowan Pike | Head of Product\nNorthvale") == {"name": "Rowan Pike", "title": "Head of Product"}
    assert s("Best,\nRowan Pike\nrowan@northvaleretail.example") == {"name": "Rowan Pike"}                  # an address is not a title
    assert s("Kind regards,\nsent from my phone") == {} and s("no sign-off here\nRowan Pike\nCTO") == {} and s(None) == {}
    assert s("Kind regards,\nRowan Pike\nCall +44 20 7946 0000") == {"name": "Rowan Pike"}
