"""Build 10: engagement signals from data we already hold. They wrote to us (a Pipedrive deal entering Webform MQL, REL-07), they replied
with interest (REL-02), they took a report (REL-01, off until its lead source is named). One event per engagement, judged by the rules;
SP-12 carries the core play's offer once someone engaged. People and companies are invented."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from test_r29_buying_signals import company
from test_r36_today import _brief, world  # noqa: F401 - fixture used by name

from ri.access import principal_from_row
from ri.api.today import _engaged_offers, brief
from ri.buyer.plays import engaged_offer, engaged_rules
from ri.offers import offer_line, problems
from ri.signals import engagement as E

NOW = datetime.now(timezone.utc)


def _org(conn, name, crm_id, owner=555):
    oid = company(conn, name)
    conn.execute("insert into crm_organizations(crm_id, organization_id, name, owner_id, link_status) values (%s,%s,%s,%s,'linked')",
                 (crm_id, oid, name, owner))
    return oid


def _person(conn, name, oid, crm_id=None, title="Head of Engineering"):
    pid = str(conn.execute("insert into people(full_name) values (%s) returning id", (name,)).fetchone()["id"])
    if crm_id:
        conn.execute("insert into crm_persons(crm_id, person_id, name) values (%s,%s,%s)", (crm_id, pid, name))
    conn.execute("insert into employment(person_id, organization_id, title, observed_at) values (%s,%s,%s,%s)", (pid, oid, title, NOW - timedelta(days=200)))
    return pid


def _deal(conn, crm_id, org_crm, title, *, stage="Webform MQL", days=2.0, person_crm=None, source=None, owner=555):
    conn.execute("insert into crm_deals(crm_id, crm_org_id, title, owner_id, status, stage_name, add_time, person_crm_id, lead_source_raw) "
                 "values (%s,%s,%s,%s,'open',%s,%s,%s,%s)", (crm_id, org_crm, title, owner, stage, NOW - timedelta(days=days), person_crm, source))


def _signals(conn, rule):
    return conn.execute("select s.*, e.attrs from signals s join events e on e.id=s.event_id where s.rule_id=%s and s.status='active' order by e.event_at",
                        (rule,)).fetchall()


def _reply(conn, aid, pid, *, kind="emailsReplied", days=1.0, label=None):
    conn.execute("insert into lemlist_activities(id, type, email, campaign_id, campaign_name, person_id, happened_at) "
                 "values (%s,%s,'x@y.example','c1','Claims platforms',%s,%s)", (aid, kind, pid, NOW - timedelta(days=days)))
    if label:
        conn.execute("insert into reply_labels(activity_id, person_id, label, source, set_by) values (%s,%s,%s,'model','sorter')", (aid, pid, label))


def test_they_wrote_to_us_from_the_stage_log_or_the_deal_once_each(world, conn):  # noqa: F811
    kestrel = world["o"]["checked"]
    conn.execute("insert into crm_organizations(crm_id, organization_id, name, owner_id, link_status) values (8810,%s,'Kestrel Pay',555,'linked')",
                 (kestrel,))
    ada = _person(conn, "Ada Lind", kestrel, crm_id=81)
    vistula = _org(conn, "Vistula Bank", 8811)
    conn.execute("insert into crm_stages(crm_id, pipeline_id, name) values (50, 2, 'Webform MQL'), (51, 2, 'Qualified')")
    _deal(conn, 9100, 8810, "Card disputes", person_crm=81)                                     # added in Webform MQL two days ago
    _deal(conn, 9101, 8811, "Core banking", stage="Qualified", days=20)                          # moved through Webform MQL three days ago
    conn.execute("insert into deal_stage_transitions(crm_deal_id, pipeline_id, to_stage_id, to_status, at, source) values (9101, 2, 50, 'open', %s, 'sync')",
                 (NOW - timedelta(days=3),))
    _deal(conn, 9102, 8811, "Old form", days=10)                                                 # outside the 7-day window
    _deal(conn, 9103, 8811, "Another stage", stage="Qualified", days=1)                          # never in Webform MQL
    out = E.emit_engagement(conn, NOW, stages=("Webform MQL",), sources=())
    assert out == {"seen": 2, "recorded": 2, "signals": 2}
    rel = _signals(conn, "REL-07")
    assert [str(s["organization_id"]) for s in rel] == [vistula, kestrel]
    a = rel[1]["attrs"]
    assert a["engagement"] == "asked_us" and a["deal_id"] == 9100 and a["deal_owner_id"] == 555 and a["person_id"] == ada
    assert a["source_tier"] == "internal" and a["stage"] == "Webform MQL" and not a["contact_suppressed"]
    assert rel[1]["demand_tier"] == "D2" and rel[1]["strength"] == 3
    assert rel[1]["expires_at"] - rel[1]["effective_from"] == timedelta(days=7)
    # a second run adds nothing; the stage names are a setting
    assert E.emit_engagement(conn, NOW, stages=("Webform MQL",), sources=())["recorded"] == 0
    assert E.emit_engagement(conn, NOW, stages=(), sources=())["seen"] == 0


def test_an_interested_reply_counts_once_and_opens_never_do(world, conn):  # noqa: F811
    p1 = world["o"]["p1"]
    bo = _person(conn, "Bo Carr", p1)
    cy = _person(conn, "Cy Dahl", p1)
    di = _person(conn, "Di Eng", p1)
    eve = _person(conn, "Eve Falk", p1)
    _reply(conn, "a1", bo, label="interested", days=3)                       # labelled by the sorter
    _reply(conn, "a2", bo, label="interested", days=1)                       # the same person again: one signal while it lasts
    _reply(conn, "b1", cy, kind="emailsInterested", days=2)                  # lemlist's flag, nobody labelled otherwise
    _reply(conn, "c1", di, kind="emailsInterested", days=2)                  # lemlist's flag, but the reply was labelled no
    _reply(conn, "c2", di, label="no", days=2)
    _reply(conn, "d1", eve, kind="emailsOpened", days=1)                     # opens and clicks never count
    _reply(conn, "d2", eve, kind="emailsClicked", days=1)
    _reply(conn, "e1", eve, label="interested", days=20)                     # older than the 14-day window
    out = E.emit_engagement(conn, NOW, stages=(), sources=())
    assert out["recorded"] == 2 and out["signals"] == 2
    rel = _signals(conn, "REL-02")
    assert {s["attrs"]["person_id"] for s in rel} == {bo, cy}
    by = {s["attrs"]["person_id"]: s["attrs"] for s in rel}
    assert by[bo]["labelled_by"] == "model" and by[bo]["activity_id"] == "a1" and by[cy]["labelled_by"] == "lemlist"
    assert all(s["demand_tier"] == "D4" and s["strength"] == 2 for s in rel)
    # a later interested reply from Bo, after the first was recorded, is not a second signal
    _reply(conn, "a3", bo, label="interested", days=0.5)
    assert E.emit_engagement(conn, NOW, stages=(), sources=())["recorded"] == 0


def test_someone_who_asked_not_to_be_contacted_is_recorded_but_never_a_signal(world, conn):  # noqa: F811
    oid = _org(conn, "Quiet Pay", 8820)
    fay = _person(conn, "Fay Gunn", oid, crm_id=82)
    conn.execute("update people set suppressed=true where id=%s", (fay,))
    _deal(conn, 9200, 8820, "Website enquiry", person_crm=82)
    _reply(conn, "f1", fay, label="interested")
    out = E.emit_engagement(conn, NOW, stages=("Webform MQL",), sources=())
    assert out["recorded"] == 2 and out["signals"] == 0
    assert not _signals(conn, "REL-07") and not _signals(conn, "REL-02")
    # an erased person is never read at all
    conn.execute("update people set erased_at=now() where id=%s", (fay,))
    _reply(conn, "f2", fay, label="interested")
    assert E.emit_engagement(conn, NOW, stages=(), sources=())["seen"] == 0


def test_downloads_stay_off_until_the_lead_source_is_named(world, conn, monkeypatch):  # noqa: F811
    oid = _org(conn, "Report Bank", 8830)
    _person(conn, "Gus Hale", oid, crm_id=83, title="CTO")
    _person(conn, "Hal Iver", oid, crm_id=84, title="IT Intern")
    _deal(conn, 9300, 8830, "AI report", stage="Lead in", days=5, person_crm=83, source="AI Banking Report")
    _deal(conn, 9301, 8830, "AI report 2", stage="Lead in", days=4, person_crm=84, source="AI Banking Report")
    monkeypatch.delenv("RI_DOWNLOAD_LEAD_SOURCES", raising=False)
    assert E.download_sources() == ()
    assert E.emit_engagement(conn, NOW, stages=())["seen"] == 0
    monkeypatch.setenv("RI_DOWNLOAD_LEAD_SOURCES", " ai banking report , Webinar ")
    assert E.download_sources() == ("ai banking report", "Webinar")
    out = E.emit_engagement(conn, NOW, stages=())
    assert out["recorded"] == 2 and out["signals"] == 1                     # the intern's download is recorded, not a signal
    [s] = _signals(conn, "REL-01")
    assert s["attrs"]["person_title"] == "CTO" and s["attrs"]["lead_source"] == "AI Banking Report" and s["demand_tier"] == "D4"


def test_they_wrote_to_us_leads_today_for_the_deal_owner_with_a_next_step(world, conn):  # noqa: F811
    kestrel = world["o"]["checked"]
    conn.execute("insert into crm_organizations(crm_id, organization_id, name, owner_id, link_status) values (8810,%s,'Kestrel Pay',555,'linked')",
                 (kestrel,))
    ada = _person(conn, "Ada Lind", kestrel, crm_id=81)
    _deal(conn, 9100, 8810, "Card disputes", person_crm=81, days=1)
    assert E.emit_engagement(conn, NOW, stages=("Webform MQL",), sources=())["signals"] == 1
    conn.commit()
    b = _brief(world)
    first = b["actions"][0]
    assert first["rule_id"] == "REL-07" and first["organization"]["id"] == kestrel          # ahead of the tender closing in five days
    assert first["asked"] == {"stage": "Webform MQL", "deal": "Card disputes"}
    assert first["opener_kind"] == "step" and first["person"]["id"] == ada and first["person"]["name"] == "Ada Lind"
    assert first["source"] == {"name": "Pipedrive", "url": None}                              # no Pipedrive address set here
    bdm = principal_from_row(conn.execute("select * from users where email='bdm@x'").fetchone())
    direct = brief(conn, bdm, settings=SimpleNamespace(pipedrive_domain="acme"), conversations=False)
    assert direct["actions"][0]["source"]["url"] == "https://acme.pipedrive.com/deal/9100"
    # someone who asked not to be contacted drops off the list
    conn.execute("update people set suppressed=true where id=%s", (ada,))
    conn.commit()
    b = _brief(world)
    assert not [a for a in b["actions"] + (b["queue"] if isinstance(b["queue"], list) else []) if a.get("rule_id") == "REL-07"]


def test_sp12_keeps_the_core_offer_and_allows_the_offer_email(world, conn):  # noqa: F811
    assert problems() == []                                                  # SP-12's engagement rules exist and are active
    oid = world["o"]["p1"]
    pid = _person(conn, "Ivy Jonas", oid)
    assert engaged_rules(conn, oid) == []
    _reply(conn, "g1", pid, label="interested")
    E.emit_engagement(conn, NOW, stages=(), sources=())
    assert engaged_rules(conn, oid) == ["REL-02"]
    sp = engaged_offer("SP-02")
    core = offer_line("SP-02")
    assert sp["play_id"] == "SP-12" and sp["offer"] == core["offer"] and sp["entry_offer"] == core["entry_offer"]
    assert sp["offer_email"] is True and sp["core_play"] == {"id": "SP-02", "name": core["play"]} and sp["live"] is True
    items = [{"organization": {"id": oid}, "offer": core}, {"organization": {"id": oid}, "offer": offer_line("SP-09")},
             {"organization": {"id": world["o"]["p2"]}, "offer": offer_line("SP-02")}]
    _engaged_offers(conn, items)
    assert items[0]["offer"]["play_id"] == "SP-12"                           # engaged: the warmer play, same offer
    assert items[1]["offer"]["play_id"] == "SP-09"                           # a tender keeps the supplier-entry play
    assert items[2]["offer"]["play_id"] == "SP-02"                           # nobody there engaged


def test_the_newest_event_type_list_keeps_every_earlier_type():
    """Each migration that widens events.event_type rewrites the whole list: the newest must keep every type an earlier one allowed."""
    import re
    from pathlib import Path
    lists = []
    for f in sorted((Path(__file__).resolve().parents[1] / "migrations").glob("*.sql")):
        sql = f.read_text(encoding="utf-8")
        if "ADD CONSTRAINT events_event_type_check" in sql:
            body = sql.split("ADD CONSTRAINT events_event_type_check", 1)[1].split(";", 1)[0]
            lists.append((f.name, set(re.findall(r"'([a-z_]+)'", body))))
    assert len(lists) >= 2
    name, newest = lists[-1]
    dropped = set().union(*(types for _, types in lists[:-1])) - newest
    assert not dropped, f"{name} drops {sorted(dropped)}"
    assert "first_party_engagement" in newest and E.EVENT_TYPE == "first_party_engagement"
