"""Buying committee (build 2 of the playbook plan): one classifier for C/E/G/V/I in five languages, a role set by hand that wins and is
audited, the company page's lanes and warnings, and a "do not pursue" hold that puts the account in tier 4 with its reason."""
import json

import pytest

from ri import icp
from ri.api.profiles import committee_fields, committee_group, committee_letter
from ri.committee import build as committee_build
from ri.tiers import tier, tiers_for
from test_r28_profiles import env, org, person  # noqa: F401 - fixtures used by name

TITLES = {
    # English
    "Chief Technology Officer": "C", "VP Engineering": "C", "Head of Engineering": "C", "Engineering Manager": "C", "Director of Software Development": "C",
    "Head of Data": "C", "Head of Product": "C", "IT Manager": "C", "Chief Architect": "C", "Head of Digital": "C",
    "Senior Software Engineer": "I", "Solution Architect": "I", "Tech Lead": "I", "Team Lead Backend": "I", "Data Engineer": "I",
    "Product Owner": "I", "Business Analyst": "I", "Lead Developer": "I", "Scrum Master": "I",
    "Security Engineer": "V", "Head of Information Security": "V", "Data Protection Officer": "V", "Chief Risk Officer": "V", "Internal Audit Manager": "V",
    "Procurement Director": "G", "Head of Vendor Management": "G", "Legal Counsel": "G", "Head of Third-Party Risk": "G", "Head of Outsourcing": "G",
    "Chief Financial Officer": "E", "CEO": "E", "Founder": "E", "Managing Director": "E", "Chief Operating Officer": "E",
    # German
    "Leiter Softwareentwicklung": "C", "Bereichsleiter IT": "C", "Abteilungsleiter Informatik": "C", "Softwareentwickler": "I", "Teamleiter Backend": "I",
    "Leiter Einkauf": "G", "Einkäufer IT-Dienstleistungen": "G", "Leiter Auslagerungsmanagement": "G", "Syndikusrechtsanwalt": "G",
    "Informationssicherheitsbeauftragter": "V", "Datenschutzbeauftragter": "V", "Leiter Revision": "V",
    "Geschäftsführer": "E", "Vorstand": "E", "Prokurist": "E",
    # Swedish, Norwegian, Danish
    "IT-chef": "C", "Utvecklingschef": "C", "Systemutvecklare": "I", "Inköpschef": "G", "Upphandlare": "G", "Informationssäkerhetschef": "V",
    "Dataskyddsombud": "V", "VD": "E", "IT-sjef": "C", "Daglig leder": "E", "Innkjøpssjef": "G", "Personvernombud": "V", "Utvikler": "I",
    "Indkøbschef": "G", "Informationssikkerhedschef": "V", "Administrerende direktør": "E",
    # Finnish
    "Tietohallintojohtaja": "C", "IT-päällikkö": "C", "Ohjelmistokehittäjä": "I", "Hankintapäällikkö": "G", "Tietoturvapäällikkö": "V",
    "Tietosuojavastaava": "V", "Toimitusjohtaja": "E",
    # Polish
    "Dyrektor IT": "C", "Kierownik Działu IT": "C", "Kierownik zespołu programistów": "I", "Programista Java": "I", "Inżynier oprogramowania": "I",
    "Dyrektor ds. Zakupów": "G", "Kupiec": "G", "Radca prawny": "G", "Dyrektor Departamentu Bezpieczeństwa": "V", "Inspektor Ochrony Danych": "V",
    "Prezes Zarządu": "E", "Członek Zarządu": "E", "Wiceprezes Zarządu": "E",
    # nothing to place
    "HR Manager": None, "Office Manager": None, "": None,
}


def test_titles_in_five_languages_land_in_the_right_lane():
    got = {t: icp.committee_role(t) for t in TITLES}
    assert {t: (got[t], want) for t, want in TITLES.items() if got[t] != want} == {}
    assert len(TITLES) >= 60


def test_the_lead_list_beats_the_title_and_the_group_follows_the_letter():
    assert icp.committee_role("Head of Strategy", listed="Economic buyer") == "E"
    assert icp.committee_role("Head of Strategy", listed="Technology sponsor / potential influencer") == "C"       # a sponsor is not only an influencer
    assert icp.committee_role("Head of Strategy", listed="Technical evaluator") == "I"
    assert icp.committee_role("Head of Payments", "Director / Head", persona="Procurement & vendors") == "G"
    assert icp.committee_role("VP Sales", "VP") == "E"                                                              # the top of a business line holds a budget
    # the colour groups the lists use come from the letter, so the two never disagree
    assert committee_group("Chief Technology Officer") == "decision" and committee_group("Engineering Manager") == "technical"
    assert committee_group("CISO") == "decision" and committee_group("Security Engineer") == "technical"
    assert committee_group("Procurement Director") == "procurement" and committee_group("Senior Software Engineer") == "influencer"
    assert {k: icp.BUYER_ROLE_LETTER[k] for k in ("problem_owner", "economic_buyer", "procurement_owner", "risk_security", "technical_evaluator")} == \
        {"problem_owner": "C", "economic_buyer": "E", "procurement_owner": "G", "risk_security": "V", "technical_evaluator": "I"}


def test_a_role_set_by_hand_wins_over_title_and_lead_list():
    assert committee_letter("Senior Software Engineer", override="C") == ("C", "set_by_hand")
    assert committee_letter("Senior Software Engineer", committee_role="Economic buyer", override="G") == ("G", "set_by_hand")
    assert committee_letter("Senior Software Engineer", committee_role="Economic buyer") == ("E", "lead_list")
    assert committee_letter("Senior Software Engineer") == ("I", "title") and committee_letter("HR Manager") == (None, None)
    assert committee_fields("Senior Software Engineer", override="C") == {"committee": "technical", "icp_role": "C", "role_source": "set_by_hand"}
    assert committee_letter("Senior Software Engineer", override="X") == ("I", "title")        # anything else is ignored


def test_person_role_override_is_saved_shown_everywhere_and_audited(conn, env):  # noqa: F811
    c, h, o, p = env["c"], env["h"], env["o"], env["p"]
    dan = p["dan"]                                                    # Head of Payments: the title places him nowhere
    assert c.get(f"/api/people/{dan}/profile", headers=h("bdm")).json()["person"]["icp_role"] is None
    r = c.put(f"/api/people/{dan}/committee-role", json={"role": "C"}, headers=h("bdm"))
    assert r.status_code == 200 and r.json()["role"] == "C"
    prof = c.get(f"/api/people/{dan}/profile", headers=h("bdm")).json()["person"]
    assert (prof["icp_role"], prof["role_source"], prof["committee"], prof["role_by_hand"]["set_by"]) == ("C", "set_by_hand", "technical", "bdm@x")
    assert prof["role_from_records"] is None
    people = {x["name"]: x for x in c.get(f"/api/accounts/{o['open']}/people", headers=h("bdm")).json()["items"]}
    assert people["Dan Nowak"]["icp_role"] == "C" and people["Dan Nowak"]["committee"] == "technical"
    lanes = {ln["key"]: [x["name"] for x in ln["people"]] for ln in c.get(f"/api/accounts/{o['open']}/committee", headers=h("bdm")).json()["lanes"]}
    assert "Dan Nowak" in lanes["C"]
    log = conn.execute("select actor, detail from audit_events where operation='person_committee_role_set' and record_id=%s", (dan,)).fetchall()
    assert [(x["actor"], x["detail"]) for x in log] == [("bdm@x", {"from": None, "to": "C"})]
    assert c.put(f"/api/people/{dan}/committee-role", json={"role": "X"}, headers=h("bdm")).status_code == 422
    assert c.put(f"/api/people/{dan}/committee-role", json={"role": "C"}, headers=h("analyst")).status_code == 403       # cannot see contacts
    assert c.put(f"/api/people/{p['fay']}/committee-role", json={"role": "E"}, headers=h("bdm")).status_code == 404      # another seller's account
    assert c.put(f"/api/people/{dan}/committee-role", json={"role": None}, headers=h("bdm")).json()["role"] is None      # back to the records
    assert c.get(f"/api/people/{dan}/profile", headers=h("bdm")).json()["person"]["icp_role"] is None


def _lemlist(conn, pid, kind):
    conn.execute("insert into lemlist_activities(id, type, email, person_id, happened_at) values (%s,%s,'x@example.com',%s,now())", (f"act-{pid}-{kind}", kind, pid))


def _meeting(conn, pid, oid):
    uid = conn.execute("select id from users limit 1").fetchone()["id"]
    conn.execute("insert into contact_interactions(user_id, channel, external_id, person_id, organization_id, direction, occurred_at) "
                 "values (%s,'meeting',%s,%s,%s,'both',now())", (uid, f"m-{pid}", pid, oid))


def _late_deal(conn, oid, stage_name="Proposal/Shortlist"):
    for sid, name, order in ((10, "Webform MQL", 1), (12, "SQL", 4), (13, "Proposal/Shortlist", 5), (14, "Commercials/NDA", 6), (16, "On-Hold", 9)):
        conn.execute("insert into crm_stages(crm_id, pipeline_id, name, order_nr) values (%s,2,%s,%s) on conflict do nothing", (sid, name, order))
    crm = conn.execute("select crm_id from crm_organizations where organization_id=%s", (oid,)).fetchone()
    if not crm:
        conn.execute("insert into crm_organizations(crm_id, organization_id, name, link_status) values (900,%s,'K','linked')", (oid,))
    stage = {"Proposal/Shortlist": 13, "SQL": 12, "On-Hold": 16, "Commercials/NDA": 14}[stage_name]
    conn.execute("insert into crm_deals(crm_id, title, stage_id, stage_name, status, pipeline_id, crm_org_id) values (77,'Kestrel platform',%s,%s,'open',2,900) "
                 "on conflict (crm_id) do update set stage_id=excluded.stage_id, stage_name=excluded.stage_name", (stage, stage_name))


def keys(conn, oid):
    from ri.api.profiles import account_people
    return {w["key"] for w in committee_build(conn, oid, account_people(conn, oid))["warnings"]}


def test_warnings_appear_and_disappear_with_the_data(conn, env):  # noqa: F811
    o = env["o"]
    oid = org(conn, "Fjord Pay AS", "fjord.example")
    assert keys(conn, oid) == {"no_champion"}                                  # nobody known yet
    buyer = person(conn, oid, "Per Berg", "Innkjøpssjef")
    assert keys(conn, oid) == {"no_champion", "procurement_only"}            # the only person we know is procurement
    cto = person(conn, oid, "Ina Holm", "IT-sjef")
    assert keys(conn, oid) == set()                                            # a champion, and not only procurement
    _lemlist(conn, buyer, "emailsReplied")
    assert keys(conn, oid) == {"procurement_only", "single_threaded"}       # the one person who answered is procurement
    _meeting(conn, cto, oid)
    assert keys(conn, oid) == set()                                            # two engaged, one of them the champion
    _lemlist(conn, cto, "emailsOpened")                                        # opens are not engagement
    _late_deal(conn, oid, "SQL")
    assert keys(conn, oid) == set()                                            # before Proposal three people are not needed yet
    _late_deal(conn, oid, "Proposal/Shortlist")
    assert keys(conn, oid) == {"few_engaged"}
    _late_deal(conn, oid, "On-Hold")                                           # a parking stage is not late, whatever its order
    assert keys(conn, oid) == set()
    _late_deal(conn, oid, "Commercials/NDA")
    dev = person(conn, oid, "Ola Nes", "Utvikler")
    _lemlist(conn, dev, "emailsInterested")
    assert keys(conn, oid) == set()                                            # three engaged at Commercials
    conn.execute("update people set suppressed=true where id=%s", (dev,))
    assert keys(conn, oid) == {"few_engaged"}                                  # someone who asked not to be contacted does not count
    from ri.api.profiles import account_people
    out = committee_build(conn, oid, account_people(conn, oid))
    lanes = {ln["key"]: [(x["name"], x["engaged"], x["engaged_how"]) for x in ln["people"]] for ln in out["lanes"]}
    assert lanes["C"] == [("Ina Holm", True, ["met"])] and lanes["G"] == [("Per Berg", True, ["replied"])] and lanes["I"] == []
    assert (out["known"], out["engaged"], out["not_to_contact"]) == (2, 2, 1)
    assert o                                                                    # the shared fixture's accounts are untouched


def test_pursue_hold_drops_the_account_to_tier_4_with_its_reason(conn, env):  # noqa: F811
    c, h, o = env["c"], env["h"], env["o"]
    oid = o["open"]
    conn.execute("update organizations set list_priority='P1' where id=%s", (oid,))
    conn.commit()
    before = tiers_for(conn, [oid])[oid]
    assert before["n"] != 4 or before["timing"] != "stopped"
    assert c.put(f"/api/accounts/{oid}/pursue-hold", json={"hold": "client_conflict"}, headers=h("bdm")).status_code == 422      # a reason is required
    parent = org(conn, "Kestrel Group plc", "kestrel-group.example")
    conn.commit()
    r = c.put(f"/api/accounts/{oid}/pursue-hold", json={"hold": "subsidiary_cannot_buy", "reason": "Group IT buys for all subsidiaries", "parent_id": parent},
              headers=h("bdm"))
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["tier"]["n"] == 4 and body["tier"]["label"] == "Monitor" and "do not pursue" in body["tier"]["why"]
    assert "Group IT buys for all subsidiaries" in body["tier"]["why"] and body["hold"]["parent"] == {"id": parent, "name": "Kestrel Group plc"}
    assert c.get(f"/api/accounts/{oid}", headers=h("bdm")).json()["tier"]["n"] == 4
    com = c.get(f"/api/accounts/{oid}/committee", headers=h("bdm")).json()
    stop = next(w for w in com["warnings"] if w["key"] == "do_not_pursue")
    assert stop["level"] == "stop" and "Kestrel Group plc is the company that can buy" in stop["why"]
    log = conn.execute("select actor, detail from audit_events where operation='account_pursue_hold_set' and record_id=%s", (oid,)).fetchall()
    assert log and log[0]["actor"] == "bdm@x" and log[0]["detail"]["to"] == "subsidiary_cannot_buy"
    assert c.put(f"/api/accounts/{o['theirs']}/pursue-hold", json={"hold": "client_conflict", "reason": "x"}, headers=h("bdm")).status_code == 404
    assert c.put(f"/api/accounts/{oid}/pursue-hold", json={"hold": None}, headers=h("bdm")).json()["hold"] is None
    assert tiers_for(conn, [oid])[oid] == before
    with pytest.raises(Exception):                                             # the database refuses a hold without a reason
        conn.execute("update organizations set pursue_hold='client_conflict', pursue_hold_reason=' ' where id=%s", (oid,))
    conn.rollback()
    assert tier("P1", "hot", hold="client_conflict")["n"] == 4 and tier("P1", "hot")["n"] == 1


def test_the_assistant_can_read_the_committee(env):  # noqa: F811
    from ri.assistant.tools import ACCOUNT_SECTIONS
    assert "committee" in ACCOUNT_SECTIONS
    assert json.dumps(icp.COMMITTEE) and set(icp.LETTERS) == {"C", "E", "G", "V", "I"}
