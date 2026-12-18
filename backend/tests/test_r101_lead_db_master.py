"""The Global lead database is the master list (owner's decision of 4 Dec 2026).

* Its newest columns import: "Email domain" (ACCOUNTS); the Clay workflow and "Pipedrive owner" (LEADS). An older export drifts and pauses.
* An address the sheet marks Invalid, or Clay marks "Do not send", is never written to.
* Someone the sheet hands to Pipedrive ("Excluded: in Pipedrive", "Excluded: Open deal or active client", or a named Pipedrive owner) can be
  put in a sequence only by that owner. Clearing the cells lifts the hold.
* A company with an open deal gets no cold sequence unless its Pipedrive owner releases it; the release lapses when the owner changes.

All data here is SYNTHETIC (invented names, example.invalid addresses)."""
import io
import json

import openpyxl
import pytest

from ri import approvals as appr
from ri.outbound import crm_hold, enrol
from ri.sheets import contracts as C
from ri.sheets.lead_db import lead_email_status
from test_r4_crm_notify import mk_user
from test_r14_outbound import STEPS, seed
from test_r94_lead_db_workbooks import ACCOUNTS, SIGNALS, _import, existing, make_c, n  # noqa: F401  (existing is a fixture)

LEADS_NEW = ("Send to Clay", "Clay status", "Sent to Clay at", "Email confidence", "Pipedrive owner", "Email verification (auto)")


def lead(cid, first, email=None, **kw):
    return {"Contact ID": cid, "Account ID": "A00001", "Company (auto)": "Aviva plc", "First name": first, "Last name": "Example",
            "Job title": "CTO", "Work email": email or "", **kw}


def people(conn):
    return {r["full_name"]: r for r in conn.execute("select id::text, full_name, work_email, email_verification_status as st from people")}


def plan_names(plan):
    return {k: sorted(c["name"] for c in plan[k]) for k in ("eligible", "crm_held")}


def without_columns(data: bytes, title: str, headers: tuple[str, ...]) -> bytes:
    wb = openpyxl.load_workbook(io.BytesIO(data))
    ws = wb[title]
    for h in headers:
        col = [c.value for c in ws[1]].index(h) + 1
        ws.delete_cols(col)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


# ------------------------------------------------------------------------------------------------ the columns
def test_the_newest_columns_are_in_the_contract_and_an_older_export_pauses(conn, existing):
    leads = C.contracts_for("C")
    heads = {ct.title: ct.headers for ct in leads}
    assert heads["ACCOUNTS"][-1] == "Email domain"
    assert tuple(heads["LEADS"][-len(LEADS_NEW):]) == LEADS_NEW
    ok = _import(conn, "C", make_c(accounts=[{**ACCOUNTS[0], "Email domain": "aviva-synth.example.invalid"}], signals=[],
                                   leads=[lead("L00001", "Ada", "ada@aviva-synth.example.invalid")]))
    assert ok.status == "completed" and ok.tabs["LEADS"]["status"] != "drift", ok.tabs
    old = _import(conn, "C", without_columns(make_c(), "LEADS", LEADS_NEW))
    assert old.status == "paused_schema_drift" and old.tabs["LEADS"]["status"] == "drift"


# ------------------------------------------------------------------------------------------------ invalid addresses
def test_clay_do_not_send_and_a_sheet_invalid_make_an_address_unusable(conn, existing):
    assert lead_email_status({"Email status": "Verified", "Email confidence": "Do not send"}) == "Invalid"
    assert lead_email_status({"Email status": "Verified", "Clay status": "Done: do not send"}) == "Invalid"
    assert lead_email_status({"Email status": "Verified", "Email confidence": "High"}) == "Verified"
    rows = [lead("L00001", "Ada", "ada@aviva-synth.example.invalid", **{"Email status": "Verified", "Email confidence": "Do not send"}),
            lead("L00002", "Ben", "ben@aviva-synth.example.invalid", **{"Email status": "Unverified", "Clay status": "Done: do not send"}),
            lead("L00003", "Cy", "cy@aviva-synth.example.invalid", **{"Email status": "Invalid"}),
            lead("L00004", "Dee", "dee@aviva-synth.example.invalid", **{"Email status": "Verified", "Email confidence": "High", "Clay status": "Done: verified"})]
    assert _import(conn, "C", make_c(leads=rows)).status == "completed"
    p = people(conn)
    assert {k: v["st"] for k, v in p.items()} == {"Ada Example": "Invalid", "Ben Example": "Invalid", "Cy Example": "Invalid", "Dee Example": "Verified"}
    detail = conn.execute("select detail from person_sources where system='sheets' and external_id='C:L00004'").fetchone()["detail"]
    assert detail["email_confidence"] == "High" and detail["clay_status"] == "Done: verified" and detail["pipedrive_owner"] == ""
    plan = enrol.plan_contacts(conn, existing["aviva"])
    assert plan["invalid_email"] == 3 and [c["name"] for c in plan["eligible"]] == ["Dee Example"]
    # a later export says Dee's verified address bounced: it stops being usable
    rows[3] = {**rows[3], "Email status": "Invalid"}
    _import(conn, "C", make_c(leads=rows))
    assert people(conn)["Dee Example"]["st"] == "Invalid"
    assert enrol.plan_contacts(conn, existing["aviva"])["eligible"] == []
    assert n(conn, "select count(*) as c from people p where " + enrol.USABLE_EMAIL_SQL.format(p="p")) == 0


# ------------------------------------------------------------------------------------------------ the Pipedrive hold
def test_people_the_sheet_hands_to_pipedrive_are_held_for_their_owner(conn, existing):
    for crm_id, name, active in ((5, "Rory Example", True), (7, "Gil Example", True), (9, "Kit Example", True), (11, "Kit Other", False),
                                 (12, "Ida Example", True), (31415926, "Old Seller", False)):
        conn.execute("insert into crm_users(crm_id, name, active) values (%s,%s,%s)", (crm_id, name, active))
    conn.execute("insert into crm_organizations(crm_id, organization_id, name, owner_id, open_deals_count, link_status) values (70,%s,'Aviva',7,0,'linked')",
                 (existing["aviva"],))
    conn.commit()
    rows = [lead("L00001", "Ada", "ada@aviva-synth.example.invalid", **{"Email confidence": "Excluded: in Pipedrive", "Pipedrive owner": "Rory Example"}),
            lead("L00002", "Ben", "ben@aviva-synth.example.invalid", **{"Clay status": "Excluded: Open deal or active client"}),
            lead("L00003", "Cy", "cy@aviva-synth.example.invalid", **{"Pipedrive owner": "kit"}),           # a first name one active user has
            lead("L00004", "Dee", "dee@aviva-synth.example.invalid", **{"Pipedrive owner": "12"}),          # a Pipedrive user id
            lead("L00005", "Eve", "eve@aviva-synth.example.invalid", **{"Email confidence": "High", "Clay status": "Done: verified"}),
            lead("L00006", "Fay", "fay@aviva-synth.example.invalid", **{"Pipedrive owner": "Zed Nobody"}),     # matches no Pipedrive user
            lead("L00007", "Gus", "gus@aviva-synth.example.invalid", **{"Pipedrive owner": "Kit Other"}),      # deactivated in Pipedrive
            lead("L00008", "Hal", "hal@aviva-synth.example.invalid", **{"Pipedrive owner": "31,415,926"})]     # a deactivated user's id
    assert _import(conn, "C", make_c(leads=rows)).status == "completed"
    org = existing["aviva"]

    anyone = enrol.plan_contacts(conn, org, requester_crm_user=None)
    assert plan_names(anyone) == {"eligible": ["Eve Example"], "crm_held": ["Ada Example", "Ben Example", "Cy Example", "Dee Example",
                                                                            "Fay Example", "Gus Example", "Hal Example"]}
    owners = {c["name"]: c["owner"] for c in anyone["crm_held"]}
    assert owners == {"Ada Example": "Rory Example", "Ben Example": "Gil Example", "Cy Example": "kit", "Dee Example": "Ida Example",
                      "Fay Example": "Zed Nobody", "Gus Example": "Kit Other", "Hal Example": "Old Seller"}
    reasons = {c["name"]: c["reason"] for c in anyone["crm_held"]}
    assert "Excluded: in Pipedrive" in reasons["Ada Example"] and "only Rory Example can add" in reasons["Ada Example"]
    assert "Pipedrive owner named in the lead database" in reasons["Cy Example"]
    assert "matches no single Pipedrive user" in reasons["Fay Example"]
    assert "Kit Other, is no longer an active Pipedrive user" in reasons["Gus Example"] and "Old Seller, is no longer" in reasons["Hal Example"]
    flags = {c["name"]: (c["owner_unmatched"], c["owner_inactive"]) for c in anyone["crm_held"]}
    assert flags["Fay Example"] == (True, False) and flags["Gus Example"] == (False, True) and flags["Hal Example"] == (False, True)
    # nobody can add the people of a deactivated owner, not even someone signed in with that old Pipedrive id
    assert {"Gus Example", "Hal Example"} <= set(plan_names(enrol.plan_contacts(conn, org, requester_crm_user=31415926))["crm_held"])
    # each owner sees their own people as eligible; the company's owner stands in where the sheet names nobody, never for a name it cannot match
    assert plan_names(enrol.plan_contacts(conn, org, requester_crm_user=5))["eligible"] == ["Ada Example", "Eve Example"]
    assert plan_names(enrol.plan_contacts(conn, org, requester_crm_user=7))["eligible"] == ["Ben Example", "Eve Example"]
    assert plan_names(enrol.plan_contacts(conn, org, requester_crm_user=9))["eligible"] == ["Cy Example", "Eve Example"]
    assert plan_names(enrol.plan_contacts(conn, org, requester_crm_user=12))["eligible"] == ["Dee Example", "Eve Example"]

    # no owner anywhere: held for everyone until RevOps names one
    conn.execute("update crm_organizations set link_status='unlinked'")
    conn.commit()
    ben = next(c for c in enrol.plan_contacts(conn, org, requester_crm_user=7)["crm_held"] if c["name"] == "Ben Example")
    assert ben["owner"] is None and "ask RevOps" in ben["reason"]

    # the sheet clears Ada's cells: the hold lifts on the next import
    rows[0] = {**rows[0], "Email confidence": "", "Pipedrive owner": ""}
    _import(conn, "C", make_c(leads=rows))
    assert "Ada Example" in plan_names(enrol.plan_contacts(conn, org, requester_crm_user=None))["eligible"]


def test_a_held_person_cannot_be_put_in_a_sequence_by_someone_else(conn, existing):
    conn.execute("insert into crm_users(crm_id, name) values (5,'Rory Example')")
    rows = [lead("L00001", "Ada", "ada@aviva-synth.example.invalid", **{"Email confidence": "Excluded: in Pipedrive", "Pipedrive owner": "Rory Example"}),
            lead("L00002", "Ben", "ben@aviva-synth.example.invalid")]
    _import(conn, "C", make_c(leads=rows))
    did = str(conn.execute("insert into campaign_drafts(organization_id, requested_by, status, steps) values (%s,'x','approved',%s::jsonb) returning id",
                           (existing["aviva"], json.dumps(STEPS))).fetchone()["id"])
    conn.commit()
    ada = people(conn)["Ada Example"]["id"]
    with pytest.raises(appr.ApprovalError, match="only Rory Example can add"):
        enrol.request_enrolment(conn, did, [ada], by="bdm@x", requester_crm_user=6)
    assert enrol.request_enrolment(conn, did, [ada], by="rory@x", requester_crm_user=5)["contacts"] == 1


def test_owner_names_resolve_to_one_pipedrive_user_or_none():
    users = [{"crm_id": 5, "name": "Rory Example"}, {"crm_id": 7, "name": "Gil  Example"}, {"crm_id": 8, "name": "Gil Other"}]
    assert crm_hold.owner_crm_id("rory example", users) == 5 and crm_hold.owner_crm_id("Rory", users) == 5
    assert crm_hold.owner_crm_id("Gil Example", users) == 7          # spacing does not matter
    assert crm_hold.owner_crm_id("Gil", users) is None                # two Gils: nobody is guessed
    assert crm_hold.owner_crm_id("44", users) == 44 and crm_hold.owner_crm_id("", users) is None
    assert crm_hold.owner_crm_id("31415926.0", users) == 31415926 == crm_hold.owner_crm_id("31,415,926", users)


# ------------------------------------------------------------------------------------------------ the open-deal release
def test_open_deal_release_by_the_owner_only_and_it_lapses_when_the_owner_changes(conn):
    org, ids, did = seed(conn)
    conn.execute("insert into crm_organizations(crm_id, organization_id, name, owner_id, open_deals_count, link_status) values (77,%s,'x',5,0,'linked')", (org,))
    with pytest.raises(crm_hold.ReleaseError, match="no open deal"):
        crm_hold.release(conn, org, by="owner@x", requester_crm_user=5, reason="")
    conn.execute("update crm_organizations set open_deals_count=1")
    with pytest.raises(appr.ApprovalError, match="open deal"):
        enrol.request_enrolment(conn, did, [ids[0]], by="owner@x", requester_crm_user=5)
    with pytest.raises(crm_hold.ReleaseError, match="Only the account's owner"):
        crm_hold.release(conn, org, by="other@x", requester_crm_user=6, reason="")
    assert crm_hold.account_status(conn, org, 5)["can_release"] is True

    crm_hold.release(conn, org, by="owner@x", requester_crm_user=5, reason="Passive deal, new programme")
    assert n(conn, "select count(*) as c from audit_events where operation='cold_email_release'") == 1
    st = crm_hold.account_status(conn, org, 5)
    assert st["blocker"] is None and st["release"]["in_force"] is True and st["can_revoke"] is True and st["can_release"] is False
    assert enrol.request_enrolment(conn, did, [ids[0]], by="owner@x", requester_crm_user=5)["contacts"] == 1
    assert enrol.ownership_check(conn, org, 6)["code"] == "ownership_conflict"      # the release is for the owner, nobody else

    # Pipedrive gives the company to someone else: the release lapses, and the new owner decides afresh
    conn.execute("update crm_organizations set owner_id=6")
    assert enrol.ownership_check(conn, org, 6)["code"] == "open_deal"
    assert crm_hold.account_status(conn, org, 6)["release"]["in_force"] is False
    crm_hold.release(conn, org, by="new@x", requester_crm_user=6, reason="")
    rows = conn.execute("select crm_owner_id, revoked_by from crm_cold_email_releases order by created_at").fetchall()
    assert [(r["crm_owner_id"], r["revoked_by"]) for r in rows] == [(5, "system:owner-changed"), (6, None)]
    assert enrol.ownership_check(conn, org, 6) is None

    with pytest.raises(crm_hold.ReleaseError, match="Only the owner who released"):
        crm_hold.revoke(conn, org, by="old@x", requester_crm_user=5, is_admin=False)
    assert crm_hold.revoke(conn, org, by="boss@x", requester_crm_user=None, is_admin=True) is True
    assert enrol.ownership_check(conn, org, 6)["code"] == "open_deal"
    assert crm_hold.revoke(conn, org, by="boss@x", requester_crm_user=None, is_admin=True) is False


def test_release_endpoints_and_the_account_page_plan(conn, db_url):
    from fastapi.testclient import TestClient
    from ri.api.app import create_app
    from ri.api.auth import make_dev_token
    from ri.config import Settings
    from ri.db import Database
    from test_r7_verify_discovery_usage import SECRET
    mk_user(conn, "boss@x", "admin", None)
    mk_user(conn, "bdm@x", "bdm", 555)
    mk_user(conn, "lead@x", "sales_manager", 556)          # same team: sees the account, does not own it
    org, ids, did = seed(conn)
    conn.execute("insert into crm_organizations(crm_id, organization_id, name, owner_id, open_deals_count, link_status) values (88,%s,'x',555,1,'linked')", (org,))
    conn.commit()
    db = Database(db_url, max_size=2)
    try:
        c = TestClient(create_app(Settings(env="development", auth_mode="dev", dev_auth_secret=SECRET), db=db))
        h = {u: {"Authorization": f"Bearer {make_dev_token(SECRET, f'{u}@x')}"} for u in ("boss", "bdm", "lead")}
        crm = c.get(f"/api/accounts/{org}/contacts-plan", headers=h["bdm"]).json()["crm"]
        assert crm["blocker"]["code"] == "open_deal" and crm["owner_is_you"] is True and crm["can_release"] is True and crm["release"] is None
        crm = c.get(f"/api/accounts/{org}/contacts-plan", headers=h["lead"]).json()["crm"]
        assert crm["blocker"]["code"] == "ownership_conflict" and crm["can_release"] is False
        assert c.post(f"/api/accounts/{org}/cold-email-release", headers=h["lead"], json={"reason": "x"}).status_code == 409
        r = c.post(f"/api/accounts/{org}/cold-email-release", headers=h["bdm"], json={"reason": "Passive deal"})
        assert r.status_code == 200 and r.json()["crm"]["blocker"] is None and r.json()["crm"]["release"]["in_force"] is True
        assert c.post(f"/api/campaigns/{did}/enrol", headers=h["bdm"], json={"person_ids": [ids[0]]}).status_code == 200
        assert c.get(f"/api/accounts/{org}/contacts-plan", headers=h["lead"]).json()["crm"]["can_revoke"] is False
        assert c.delete(f"/api/accounts/{org}/cold-email-release", headers=h["lead"]).status_code == 409
        assert c.get(f"/api/accounts/{org}/contacts-plan", headers=h["boss"]).json()["crm"]["can_revoke"] is True
        r = c.delete(f"/api/accounts/{org}/cold-email-release", headers=h["boss"])
        assert r.status_code == 200 and r.json()["revoked"] is True
        assert c.get(f"/api/accounts/{org}/contacts-plan", headers=h["bdm"]).json()["crm"]["blocker"]["code"] == "open_deal"
    finally:
        db.close()


# ------------------------------------------------------------------------------------------------ one profile, one human
def test_a_row_whose_address_and_profile_sit_on_two_records_folds_them_instead_of_failing(conn, existing):
    """A list row names an address that one record holds and the LinkedIn profile that another record holds: the same human. The profile
    index refused the write and the row was lost (9 rows of the 5 Dec 2026 import). Now the two are folded and the row imports."""
    prof = "https://linkedin.com/in/andr%C3%A9-notter-0612a943"
    by_profile = conn.execute("insert into people(full_name, linkedin_url) values ('André Notter', %s) returning id::text", (prof,)).fetchone()["id"]
    by_email = conn.execute("insert into people(full_name, work_email, email_verification_status) values ('A. Notter', 'andre@aviva-synth.example.invalid', 'Verified') "
                            "returning id::text").fetchone()["id"]
    conn.commit()
    run = _import(conn, "C", make_c(accounts=[ACCOUNTS[0]], signals=[], leads=[
        lead("L00900", "André", "andre@aviva-synth.example.invalid", **{"LinkedIn URL": prof, "Last name": "Notter"})]))
    assert run.status == "completed" and not run.tabs["LEADS"].get("errors"), run.tabs
    rows = conn.execute("select id::text, work_email, linkedin_url from people where full_name in ('André Notter', 'A. Notter')").fetchall()
    assert len(rows) == 1 and rows[0]["id"] in (by_profile, by_email)               # one human, one record
    assert rows[0]["work_email"] == "andre@aviva-synth.example.invalid" and rows[0]["linkedin_url"] == prof
    src = conn.execute("select 1 from person_sources where person_id=%s and system='sheets' and external_id like %s", (rows[0]["id"], "%L00900")).fetchone()
    assert src, "the row's own source is on the surviving record"
    again = _import(conn, "C", make_c(accounts=[ACCOUNTS[0]], signals=[], leads=[
        lead("L00900", "André", "andre@aviva-synth.example.invalid", **{"LinkedIn URL": prof, "Last name": "Notter"})]))
    assert again.status == "completed" and conn.execute("select count(*) n from people where full_name in ('André Notter', 'A. Notter')").fetchone()["n"] == 1


def test_email_verification_auto_column_is_read_and_never_overrides_the_sheets_own_status():
    from ri.sheets import contracts as C
    from ri.sheets.lead_db import lead_email_status
    leads = next(c for c in C.CONTRACTS if c.workbook == "C" and c.title == "LEADS")
    assert leads.headers[-1] == "Email verification (auto)"
    assert lead_email_status({"Email verification (auto)": "Clay: do not send", "Email status": "Verified"}) == "Invalid"
    assert lead_email_status({"Email verification (auto)": "Clay verified by The Codest"}) == "Verified"
    assert lead_email_status({"Email verification (auto)": "Verified (no Clay record)"}) == "Verified"
    assert lead_email_status({"Email verification (auto)": "Not verified"}) == "Unverified"
    assert lead_email_status({"Email verification (auto)": "Clay: unknown, on hold"}) == "Unverified"
    assert lead_email_status({"Email verification (auto)": "Not verified", "Email status": "Verified"}) == "Verified"
    assert lead_email_status({}) == ""
