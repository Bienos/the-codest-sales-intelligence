"""Workbooks C (Global lead database: ACCOUNTS / LEADS / BUYING SIGNALS by Account ID) and D (Tier 1 research).
All data here is SYNTHETIC (invented names, example.invalid addresses). No network: workbooks are built in memory."""
import io

import openpyxl
import pytest
from fastapi.testclient import TestClient

from ri.api.app import create_app
from ri.api.auth import make_dev_token
from ri.config import Settings
from ri.db import Database
from ri.jobs.handlers import build_handlers
from ri.jobs.queue import run_one
from ri.sheets import contracts as C
from ri.sheets.client import XlsxSheetsClient, XlsxValuesClient, detect_workbook, xlsx_client
from ri.sheets.importer import import_workbook
from ri.sheets.lead_db import do_not_contact, same_signal
from ri.sheets.parsers import parse_period, split_person
from test_r4_crm_notify import mk_user

SECRET = "x" * 32
CT = {wb: {ct.title: ct for ct in C.contracts_for(wb)} for wb in ("C", "D")}
EXTRA_C = ("START & COVERAGE", "LEAD FINDER", "ACCOUNT FINDER", "ENRICHMENT QUEUE", "TAXONOMY", "MARKET COVERAGE")

ACCOUNTS = [
    {"Account ID": "A00001", "Company": "Aviva plc", "Website / domain": "https://www.aviva-synth.example.invalid", "Country": "United Kingdom",
     "Region (auto)": "UK", "Sector": "Insurance", "Employees": "26,000", "Priority": "P1", "Eligibility (auto)": "Eligible",
     "Next action": "Call the CIO office", "Last researched": "2026-11-28"},
    {"Account ID": "A00002", "Company": "Lloyds", "Country": "United Kingdom", "Sector": "Banking", "Employees": "60000", "Priority": "P2",
     "Eligibility (auto)": "Eligible"},
    {"Account ID": "A00003", "Company": "Synthetic Bank One", "Website / domain": "synthbank-one.example.invalid", "Country": "Germany",
     "Sector": "Banking", "Employees": "7,500", "Priority": "P3", "Eligibility (auto)": "Eligible", "Manual eligibility hold": "Hold: parent decides"},
    {"Account ID": "A00004", "Company": "Generali", "Country": "", "Sector": "Insurance", "Priority": "P1", "Eligibility (auto)": "Eligible"},
]
LEADS = [
    {"Contact ID": "L00001", "Account ID": "A00001", "Company (auto)": "", "First name": "Ada", "Last name": "Example", "Job title": "CIO",
     "Persona": "Technology", "Seniority": "C-level", "Buying role": "Decision maker", "LinkedIn URL": "https://www.linkedin.com/in/ada-example/",
     "Work email": "ada@aviva-synth.example.invalid", "Email status": "Unverified", "Outreach permission": "Yes"},
    # the same person again, found by her address: one person
    {"Contact ID": "L00002", "Account ID": "A00001", "Company (auto)": "Aviva plc", "First name": "Ada", "Last name": "Example",
     "Job title": "Chief Information Officer", "Work email": "ADA@aviva-synth.example.invalid", "Email status": "Verified"},
    # found by LinkedIn profile (written differently), no address here
    {"Contact ID": "L00003", "Account ID": "A00001", "Company (auto)": "Aviva plc", "First name": "Ada", "Last name": "Example",
     "LinkedIn URL": "https://linkedin.com/in/Ada-Example?trk=x"},
    {"Contact ID": "L00004", "Account ID": "A00002", "Company (auto)": "Lloyds", "First name": "Ben", "Last name": "Example",
     "Job title": "Head of Procurement", "Work email": "ben@lloyds-synth.example.invalid", "Outreach permission": "Do not contact (existing supplier)"},
    {"Contact ID": "L00005", "Account ID": "A00004", "Company (auto)": "Generali", "First name": "Cy", "Last name": "Example", "Job title": "CTO"},
    {"Contact ID": "L00006", "Account ID": "A00003", "Company (auto)": "Synthetic Bank One", "First name": "Dee", "Last name": "Example",
     "Job title": "VP Engineering", "Outreach permission": "Permission granted", "Outreach status": "Not contacted"},
]
SIGNALS = [
    {"Signal ID": "S00001", "Account ID": "A00001", "Company (auto)": "Aviva plc", "Signal type": "Platform modernisation",
     "Observed fact": "Aviva starts a claims platform rebuild", "Publication date": "2026-11-12",
     "Source URL": "https://aviva-synth.example.invalid/press/claims", "Confidence": "High",
     "Hypothesis / potential need": "Needs senior backend engineers", "Relevant persona": "CIO", "Next action": "What is your timeline?",
     "Last researched": "2026-11-28", "Status": "Open"},
    # the same story again under another ID: a duplicate (same source and fact)
    {"Signal ID": "S00002", "Account ID": "A00001", "Company (auto)": "Aviva plc", "Observed fact": "Aviva starts a claims platform rebuild",
     "Publication date": "2026-11-12", "Source URL": "https://aviva-synth.example.invalid/press/claims/"},
    {"Signal ID": "S00003", "Account ID": "A00003", "Company (auto)": "Synthetic Bank One", "Signal type": "Hiring",
     "Observed fact": "Synthetic Bank One hires 40 engineers", "Publication date": "2026 Q3",
     "Source URL": "https://synthbank-one.example.invalid/careers", "Confidence": "Medium"},
]


def _sheet(wb, ct, rows):
    ws = wb.create_sheet(ct.title)
    ws.append(list(ct.headers))
    for r in rows:
        ws.append([r.get(h, "") for h in ct.headers])
    return ws


def make_c(accounts=ACCOUNTS, leads=LEADS, signals=SIGNALS, rename: tuple[str, str, str] | None = None) -> bytes:
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    wb.create_sheet("START & COVERAGE").append(["How to use this workbook"])
    for title, rows in (("ACCOUNTS", accounts), ("LEADS", leads), ("BUYING SIGNALS", signals)):
        ws = _sheet(wb, CT["C"][title], rows)
        if rename and rename[0] == title:
            ws.cell(row=1, column=list(CT["C"][title].headers).index(rename[1]) + 1, value=rename[2])
    for t in EXTRA_C[1:]:
        wb.create_sheet(t).append(["Company", "Country"])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


TIER1 = [
    {"Company": "Synthetic Pay AB", "Country": "Sweden", "Industry": "Payments", "Employees": "1,800", "Website": "https://synthpay.example.invalid",
     "Target decision maker": "Eve Example | Chief Technology Officer", "LinkedIn profile": "https://www.linkedin.com/in/eve-example",
     "Work email": "eve@synthpay.example.invalid", "Recent buying signals": "Synthetic Pay moves card processing to the cloud",
     "Signal date": "Nov 2026", "Buying signal source": "Signal source", "Potential needs (inferred)": "Cloud migration squad",
     "The Codest proposal": "Team extension", "Actionable next step (1 Dec pass)": "Email Eve about the migration",
     "30–90 day priority (1 Dec pass; provisional)": "High"},
    {"Company": "Lloyds Banking Group", "Country": "United Kingdom", "Industry": "Banking", "Target decision maker": "CTO (not yet named)",
     "Recent buying signals": "Lloyds opens a new engineering hub", "Signal date": "2026-10-02",
     "Buying signal source": "https://lloyds-synth.example.invalid/news/hub"},
]
DEEP = [
    {"Company": "Synthetic Pay AB", "Decision maker": "Eve Example (CTO)", "Date / period": "2026 Q3", "Signal strength": "High",
     "New verified evidence": "Synthetic Pay signs a cloud contract", "Source URL": "https://synthpay.example.invalid/ir/cloud",
     "Commercial hypothesis": "They will need migration engineers", "Conversation starter": "How are you staffing the migration?",
     "Next step": "Send case study", "Caveat": "Contract value not public", "Research status": "Verified"},
    # the same evidence twice: imported once
    {"Company": "Synthetic Pay AB", "Decision maker": "Eve Example", "Date / period": "Q3 2026",
     "New verified evidence": "Synthetic Pay signs a cloud contract", "Source URL": "https://synthpay.example.invalid/ir/cloud"},
]
COMMITTEE = [
    {"Company": "Synthetic Pay AB", "Contact": "Eve Example", "Current role": "CTO", "LinkedIn": "https://linkedin.com/in/eve-example/",
     "Likely buying role (inferred)": "Economic buyer", "Signal alignment": "Owns the migration"},
    {"Company": "Synthetic Pay AB", "Contact": "Finn Example", "Current role": "Head of Platform", "Work email": "finn@synthpay.example.invalid",
     "Likely buying role (inferred)": "Technical evaluator"},
    {"Company": "Synthetic Pay AB", "Contact": "Head of Procurement", "Current role": "Procurement"},
]
ARCHIVE = [
    {"Tier": "Tier 2", "Company": "Synthetic Leasing GmbH", "Website": "https://synthlease.example.invalid", "Country": "Germany",
     "Industry": "Leasing", "Employees": "2,100", "Recent buying signals": "Synthetic Leasing tenders a new portal", "Signal date": "H2 2026",
     "Signal source 1": "Source", "The Codest service": "Web platform"},
]


def make_d(tier1=TIER1, deep=DEEP, committee=COMMITTEE, archive=ARCHIVE) -> bytes:
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    ws = _sheet(wb, CT["D"]["Tier 1 | Priority Accounts"], tier1)
    col = list(CT["D"]["Tier 1 | Priority Accounts"].headers).index("Buying signal source") + 1
    ws.cell(row=2, column=col).hyperlink = "https://synthpay.example.invalid/news/cloud"      # linked text "Signal source"
    _sheet(wb, CT["D"]["Deep buying signals"], deep)
    _sheet(wb, CT["D"]["Buying committee"], committee)
    ws = _sheet(wb, CT["D"]["Research Archive"], archive)
    ws.cell(row=2, column=list(CT["D"]["Research Archive"].headers).index("Signal source 1") + 1).hyperlink = "https://synthlease.example.invalid/tender"
    wb.create_sheet("Notes").append(["anything"])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _import(conn, key, data, **kw):
    return import_workbook(conn, xlsx_client(key, C.WORKBOOK_IDS[key], data), key, **kw)


def _org(conn, name):
    return conn.execute("insert into organizations(display_name, country_code, in_master_list) values (%s,%s,true) returning id",
                        name if isinstance(name, tuple) else (name, "GB")).fetchone()["id"]


@pytest.fixture()
def existing(conn):
    """Accounts already in the app from earlier workbooks."""
    ids = {"aviva": _org(conn, ("Aviva", "GB")), "lloyds": _org(conn, ("Lloyds Banking Group", "GB")),
           "gen_de": _org(conn, ("Generali", "DE")), "gen_ch": _org(conn, ("Generali", "CH"))}
    for oid, alias in ((ids["aviva"], "aviva"), (ids["lloyds"], "lloyds banking"), (ids["gen_de"], "generali"), (ids["gen_ch"], "generali")):
        conn.execute("insert into organization_aliases(organization_id, alias, alias_norm, source_ref) values (%s,%s,%s,'test')", (oid, alias, alias))
    conn.execute("update organizations set list_priority='P2' where id=%s", (ids["lloyds"],))
    conn.commit()
    return {k: str(v) for k, v in ids.items()}


def n(conn, sql, *a):
    return conn.execute(sql, a).fetchone()["c"]


# ------------------------------------------------------------------------------------------------ parsing
def test_periods_people_and_permissions():
    assert parse_period("2026 Q3").isoformat() == "2026-07-01" and parse_period("Q4 2026").isoformat() == "2026-10-01"
    assert parse_period("H2 2026").isoformat() == "2026-07-01" and parse_period("Nov 2026").isoformat() == "2026-11-01"
    assert parse_period("2026-11-13 (amended)").isoformat() == "2026-11-13" and parse_period("Dec 2025 – Jan 2026").isoformat() == "2025-12-01"
    assert parse_period("recent") is None and parse_period("") is None
    assert split_person("Eve Example | Chief Technology Officer") == ("Eve Example", "Chief Technology Officer")
    assert split_person("CTO (not yet named)") == (None, "CTO (not yet named)")
    assert split_person("Group CTO | Eve Example") == ("Eve Example", "Group CTO")
    assert do_not_contact("Do not contact") and do_not_contact("No") and do_not_contact("Opted out")
    assert do_not_contact(None, "Unsubscribed") and not do_not_contact("Yes", "Not contacted") and not do_not_contact("Permission granted")
    assert same_signal({"sid": "S1", "url": "https://a.example/x", "fact": "A"}, {"sid": "s1", "url": "http://www.a.example/x/", "fact": "B"})
    assert not same_signal({"sid": "S1", "url": "https://a.example/x", "fact": "A"}, {"sid": "S2", "url": "https://a.example/x", "fact": "B"})


def test_c_and_d_are_recognised_and_c_is_streamed():
    c, d = make_c(), make_d()
    assert detect_workbook(c) == "C" and detect_workbook(d) == "D"
    assert isinstance(xlsx_client("C", C.WORKBOOK_IDS["C"], c), XlsxValuesClient)        # no cell links needed: only three tabs held
    assert type(xlsx_client("D", C.WORKBOOK_IDS["D"], d)) is XlsxSheetsClient             # linked "Signal source" cells are read


# ------------------------------------------------------------------------------------------------ workbook C
def test_c_links_existing_accounts_by_name_and_people_by_account_id(conn, existing):
    res = _import(conn, "C", make_c())
    assert res.status == "completed", res.tabs
    assert {t for t, v in res.tabs.items() if v["status"] == "unknown_tab"} == set(EXTRA_C)
    assert not res.reconcile["errors"], res.reconcile["errors"]
    links = {r["row_identity"]: r["organization_id"] for r in conn.execute(
        "select row_identity, organization_id::text from account_source_links where sheet_title='ACCOUNTS'")}
    assert links["a00001"] == existing["aviva"]           # "Aviva plc" is "Aviva"
    assert links["a00002"] == existing["lloyds"]          # "Lloyds" is "Lloyds Banking Group" (listed-account matcher)
    assert links["a00004"] is None                        # "Generali" without a country: two accounts fit, a person decides
    review = conn.execute("select raw_company_name, candidate_org_ids from identity_reviews").fetchall()
    assert [r["raw_company_name"] for r in review] == ["Generali"] and len(review[0]["candidate_org_ids"]) == 2
    new = conn.execute("select * from organizations where id=%s", (links["a00003"],)).fetchone()
    assert new["display_name"] == "Synthetic Bank One" and new["country_code"] == "DE" and new["in_master_list"]
    # the list's own priority and eligibility; a manual hold keeps an eligible account in review; Account IDs stay inside workbook C
    orgs = {str(r["id"]): r for r in conn.execute("select * from organizations")}
    assert (orgs[existing["aviva"]]["list_priority"], orgs[existing["aviva"]]["list_eligibility"]) == ("P1", "Eligible")
    assert orgs[links["a00003"]]["list_eligibility"] == "Review"
    assert all(o["list_account_id"] is None for o in orgs.values())
    master = conn.execute("select original from legacy_account_research where kind='master_account' and organization_id=%s",
                          (existing["aviva"],)).fetchone()["original"]
    assert (master["Industry"], master["Account Priority"], master["Eligibility"], master["Next Action"], master["Last Researched"]) == (
        "Insurance", "P1", "Eligible", "Call the CIO office", "2026-11-28")
    assert master["Website"].startswith("https://www.aviva-synth") and master["Primary Source URL"].endswith("/press/claims")
    assert master["Strongest Buying Signal"] == "Aviva starts a claims platform rebuild"
    # people: Ada once (address, then LinkedIn), Ben suppressed, Cy waits for the Generali review, Dee contactable
    people = {r["full_name"]: r for r in conn.execute("select * from people")}
    assert set(people) == {"Ada Example", "Ben Example", "Dee Example"}
    assert people["Ada Example"]["email_verification_status"] == "Verified" and people["Ada Example"]["linkedin_url"].startswith("https://www.linkedin")
    assert people["Ben Example"]["suppressed"] and "Do not contact" in people["Ben Example"]["suppression_reason"]
    assert not people["Dee Example"]["suppressed"]
    at = conn.execute("select e.organization_id::text o, e.title from employment e join people p on p.id=e.person_id where p.full_name='Ada Example'").fetchall()
    assert [r["o"] for r in at] == [existing["aviva"]] and at[0]["title"] == "CIO"
    src = conn.execute("select detail from person_sources where external_id='C:L00001'").fetchone()["detail"]
    assert (src["persona"], src["seniority"], src["committee_role"]) == ("Technology", "C-level", "Decision maker")
    # signals: Today's columns, the duplicate skipped, quarter dates stored at the period start
    logs = [r["original"] for r in conn.execute("select original from legacy_account_research where kind='buying_signal_log' order by original->>'Signal ID'")]
    assert [x["Signal ID"] for x in logs] == ["S00001", "S00003"]
    s1, s3 = logs
    assert (s1["Verified event"], s1["Event date"], s1["Signal Strength"], s1["Recommended Action"], s1["Relevant Buyer Persona"],
            s1["Last Verified"], s1["Commercial Implication"]) == (
        "Aviva starts a claims platform rebuild", "2026-11-12", "High", "What is your timeline?", "CIO", "2026-11-28", "Needs senior backend engineers")
    assert s3["Event date"] == "2026-07-01" and s3["Event date (as written)"] == "2026 Q3"
    s = res.summary
    assert s["accounts_matched"] == 2 and s["companies_created"] == 1 and s["sent_to_review"] == 1
    assert s["contacts_added"] == 3 and s["contacts_updated"] == 1 and s["contacts_suppressed"] == 1 and s["waiting_for_account"] == 1
    assert s["signals_added"] == 2 and s["signals_duplicate"] == 1 and s["source_urls_queued"] == 2
    assert s["tabs"]["LEADS"]["rows_read"] == len(LEADS) and s["unknown_tabs"] == sorted(EXTRA_C)
    from ri.api.intel import org_urls                     # the page check can now read the signal's page
    assert "https://aviva-synth.example.invalid/press/claims" in org_urls(conn, existing["aviva"])


def test_c_import_again_changes_nothing(conn, existing):
    data = make_c()
    _import(conn, "C", data)
    before = {t: n(conn, f"select count(*) c from {t}") for t in ("organizations", "people", "employment", "legacy_account_research", "identity_reviews")}  # noqa: S608
    res = _import(conn, "C", data)
    assert res.tabs["LEADS"]["unchanged"] == len(LEADS) and res.summary["signals_added"] == 0
    assert {t: n(conn, f"select count(*) c from {t}") for t in before} == before  # noqa: S608


def test_a_waiting_lead_follows_its_account_once_linked(conn, existing):
    from ri.identity.review import apply_decision
    _import(conn, "C", make_c())
    rid = str(conn.execute("select id from identity_reviews where raw_company_name='Generali'").fetchone()["id"])
    apply_decision(conn, rid, "link", actor="admin@x", note="the German one", organization_id=existing["gen_de"])
    row = conn.execute("select e.organization_id::text o from employment e join people p on p.id=e.person_id where p.full_name='Cy Example'").fetchone()
    assert row and row["o"] == existing["gen_de"]


def test_c_header_drift_pauses_only_that_tab(conn, existing):
    res = _import(conn, "C", make_c(rename=("LEADS", "Work email", "Email")))
    assert res.status == "paused_schema_drift"
    assert res.tabs["LEADS"]["status"] == "drift" and "Work email" in res.tabs["LEADS"]["missing"]
    assert res.tabs["ACCOUNTS"]["status"] == "ok" and res.tabs["BUYING SIGNALS"]["status"] == "ok"
    assert n(conn, "select count(*) c from people") == 0 and res.summary["tabs"]["LEADS"]["status"] == "drift"


def test_a_signal_already_imported_from_workbook_a_is_not_added_twice(conn, existing):
    from test_r26_lead_list_v2 import make_v2
    data_a = make_v2()
    import_workbook(conn, xlsx_client("A", C.WORKBOOK_IDS["A"], data_a), "A")
    oid = str(conn.execute("select id from organizations where display_name='Kreissparkasse Synthbach'").fetchone()["id"])
    acc = [{"Account ID": "A00009", "Company": "Kreissparkasse Synthbach", "Country": "Germany", "Priority": "P2"}]
    sig = [{"Signal ID": "S00001", "Account ID": "A00009", "Observed fact": "Synthbach starts a core banking replacement",
            "Source URL": "https://ks-synthbach.example.invalid/press/core", "Publication date": "2026-11-12"}]
    res = _import(conn, "C", make_c(accounts=acc, leads=[], signals=sig))
    assert res.summary["accounts_matched"] == 1 and res.summary["signals_duplicate"] == 1 and res.summary["signals_added"] == 0
    assert n(conn, "select count(*) c from legacy_account_research where kind='buying_signal_log' and organization_id=%s", oid) == 1


# ------------------------------------------------------------------------------------------------ workbook D
def test_d_tier1_accounts_signals_and_buying_committee(conn, existing):
    res = _import(conn, "D", make_d())
    assert res.status == "completed", res.tabs
    assert res.tabs["Notes"]["status"] == "unknown_tab" and not res.reconcile["errors"], res.reconcile["errors"]
    pay = conn.execute("select * from organizations where display_name='Synthetic Pay AB'").fetchone()
    assert pay and pay["country_code"] == "SE" and pay["list_priority"] == "P1"         # Tier 1: P1 when no priority was set
    lloyds = conn.execute("select list_priority from organizations where id=%s", (existing["lloyds"],)).fetchone()
    assert lloyds["list_priority"] == "P2"                                               # a priority already set is kept
    assert n(conn, "select count(*) c from organizations where display_name ilike 'lloyds%%'") == 1        # matched, not duplicated
    m = conn.execute("select original from legacy_account_research where kind='master_account' and organization_id=%s", (pay["id"],)).fetchone()["original"]
    assert m["Tier"] == "Tier 1" and m["Primary Source URL"] == "https://synthpay.example.invalid/news/cloud"      # the cell's link, not its text
    assert (m["Strongest Buying Signal"], m["Signal Date"], m["Potential Opportunity"], m["The Codest Service Fit"], m["Next Action"]) == (
        "Synthetic Pay moves card processing to the cloud", "2026-11-01", "Cloud migration squad", "Team extension", "Email Eve about the migration")
    assert (m["Named Decision-Maker"], m["Target Buyer Role"]) == ("Eve Example", "Chief Technology Officer")
    logs = {r["original"]["Verified event"]: r["original"] for r in conn.execute(
        "select original from legacy_account_research where kind='buying_signal_log' and organization_id=%s", (pay["id"],))}
    deep = logs["Synthetic Pay signs a cloud contract"]
    assert (deep["Event date"], deep["Event date (as written)"], deep["Signal Strength"], deep["Recommended Action"]) == (
        "2026-07-01", "2026 Q3", "High", "How are you staffing the migration?")
    assert deep["Source Notes"] == "Contract value not public · Next step: Send case study" and deep["Status"] == "Verified"
    assert logs["Synthetic Pay moves card processing to the cloud"]["Source URL"] == "https://synthpay.example.invalid/news/cloud"
    assert res.summary["signals_duplicate"] == 1 and res.summary["tabs"]["Deep buying signals"]["signals_added"] == 1
    # Eve: the decision maker and the committee member are one person (same LinkedIn profile); a role without a name is no one
    people = {r["full_name"]: r for r in conn.execute("select * from people")}
    assert set(people) == {"Eve Example", "Finn Example"}
    assert people["Eve Example"]["work_email"] == "eve@synthpay.example.invalid"
    src = conn.execute("select detail from person_sources where person_id=%s", (people["Finn Example"]["id"],)).fetchone()["detail"]
    assert src["committee_role"] == "Technical evaluator"
    lease = conn.execute("select id from organizations where display_name='Synthetic Leasing GmbH'").fetchone()
    arch = conn.execute("select kind, original from legacy_account_research where organization_id=%s order by kind", (lease["id"],)).fetchall()
    assert [a["kind"] for a in arch] == ["buying_signal_log", "new_account_research"]
    assert arch[0]["original"]["Source URL"] == "https://synthlease.example.invalid/tender" and arch[0]["original"]["Event date"] == "2026-07-01"
    assert arch[1]["original"]["Evidence URL"] == "https://synthlease.example.invalid/tender"


# ------------------------------------------------------------------------------------------------ dry run
def test_dry_run_reports_and_writes_nothing(conn, existing):
    tables = ("organizations", "people", "employment", "legacy_account_research", "identity_reviews", "import_runs", "staging_sheet_rows",
              "account_source_links", "audit_events", "jobs")
    before = {t: n(conn, f"select count(*) c from {t}") for t in tables}  # noqa: S608
    res = _import(conn, "C", make_c(), dry_run=True)
    assert res.dry_run and res.status == "completed"
    assert res.summary["companies_created"] == 1 and res.summary["contacts_added"] == 3 and res.summary["signals_added"] == 2
    assert {t: n(conn, f"select count(*) c from {t}") for t in tables} == before  # noqa: S608
    real = _import(conn, "C", make_c())                   # the real run does what the dry run said
    assert {k: real.summary[k] for k in ("companies_created", "accounts_matched", "contacts_added", "signals_added")} == {
        k: res.summary[k] for k in ("companies_created", "accounts_matched", "contacts_added", "signals_added")}


@pytest.fixture()
def api(conn, db_url):
    mk_user(conn, "admin@x", "admin")
    conn.commit()
    db = Database(db_url, max_size=4)
    app = create_app(Settings(env="development", auth_mode="dev", dev_auth_secret=SECRET, approval_ttl_hours=72), db=db)
    yield TestClient(app), {"Authorization": f"Bearer {make_dev_token(SECRET, 'admin@x')}"}
    db.close()


def test_upload_accepts_c_and_d_and_a_dry_run_keeps_only_its_summary(api, conn):
    c, h = api
    r = c.post("/api/admin/import/upload?dry_run=true", headers=h, files={"file": ("lead-db.xlsx", make_c())})
    assert r.status_code == 200 and r.json()["workbook"] == "C" and r.json()["dry_run"] is True
    assert run_one(conn, "w", build_handlers(connector_factory=lambda s: None)) == "completed"
    assert n(conn, "select count(*) c from organizations") == 0 and n(conn, "select count(*) c from import_runs") == 0
    up = conn.execute("select status, dry_run, content is null gone, dry_run_stats from import_uploads").fetchone()
    assert up["status"] == "completed" and up["dry_run"] and up["gone"] and up["dry_run_stats"]["summary"]["companies_created"] == 4
    hist = c.get("/api/admin/imports/history", headers=h).json()["items"][0]
    assert hist["dry_run"] and hist["workbook_name"] == "Global lead database" and hist["summary"]["contacts_added"] == 4
    r = c.post("/api/admin/import/upload", headers=h, files={"file": ("tier1.xlsx", make_d())})
    assert r.json()["workbook"] == "D" and r.json()["workbook_name"] == "Tier 1 research"
    assert run_one(conn, "w", build_handlers(connector_factory=lambda s: None)) == "completed"
    assert n(conn, "select count(*) c from organizations where list_priority='P1'") == 2
    listing = c.get("/api/admin/imports", headers=h).json()
    assert set(listing["google_sheets"]["workbooks"]) == {"A", "B", "C", "D"} and listing["workbook_names"]["D"] == "Tier 1 research"
    assert c.post("/api/admin/import/sync?workbook=C", headers=h).status_code == 409          # accepted key; Google is not connected here
    assert c.post("/api/admin/import/sync?workbook=E", headers=h).status_code == 422


def test_google_client_reads_inserted_links_as_well_as_hyperlink_formulas():
    """A cell whose text is linked with Insert link has no =HYPERLINK formula; the grid data carries its link. Mocked transport only."""
    import httpx

    from ri.sheets.client import GoogleSheetsClient

    def handler(req: httpx.Request) -> httpx.Response:
        if "/values/" in req.url.path:
            return httpx.Response(200, json={"values": [['=HYPERLINK("https://a.example/1","Signal source")'], ["Signal source"], ["Signal source"]]})
        assert req.url.params["includeGridData"] == "true"
        return httpx.Response(200, json={"sheets": [{"data": [{"startRow": 1, "rowData": [
            {"values": [{}]}, {"values": [{"hyperlink": "https://b.example/2"}]},
            {"values": [{"textFormatRuns": [{"startIndex": 0, "format": {"link": {"uri": "https://c.example/3"}}}]}]}]}]}]})

    client = GoogleSheetsClient(None, credentials_json='{"client_email": "x@y", "private_key": "k", "token_uri": "https://t.example"}',
                                http=httpx.Client(transport=httpx.MockTransport(handler)))
    client._bearer = lambda: "token"          # no token exchange in a test
    assert client.get_hyperlinks("wb", "Tier 1 | Priority Accounts", 14, 2, 4) == {
        2: "https://a.example/1", 3: "https://b.example/2", 4: "https://c.example/3"}
