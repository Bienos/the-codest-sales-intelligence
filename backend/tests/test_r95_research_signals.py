"""Your research: the buying signals from the owner's own lead workbooks on the Buying signals tab, the company page and the people pages
(ri.research_signals, ri.person_signals)."""
import itertools
import json
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from ri import research_signals as rs
from ri.api.app import create_app
from ri.api.auth import make_dev_token
from ri.config import Settings
from ri.db import Database
from ri.person_signals import is_named, relevance, role_words
from ri.scoring import recompute_scores
from ri.signals.baseline import import_baseline
from ri.signals.persist import sync_rule_versions
from ri.sources.registry import seed_registry
from test_r4_crm_notify import mk_user
from test_r29_buying_signals import company, event

SECRET = "c" * 40
NOW = datetime.now(timezone.utc)


def day(n: int) -> str:
    return (NOW - timedelta(days=n)).date().isoformat()


# ------------------------------------------------------------------ the reader, without a database
@pytest.mark.parametrize("kind,text,rule", [
    ("Tender / RFP", "", "SRC-01"), ("Public procurement", "", "SRC-01"), ("Framework agreement", "", "SRC-02"), ("Pre-tender market engagement", "", "SRC-07"),
    ("Hiring", "", "CAP-01"), ("Contractor roles", "", "CAP-02"), ("Funding round", "", "COM-01"), ("M&A", "", "COM-02"), ("Acquisition", "", "COM-02"),
    ("Technology investment", "", "PRG-01"), ("Digital transformation programme", "", "PRG-01"), ("Cloud migration", "", "PRG-02"),
    ("Vendor selection", "", "PRG-15"), ("Leadership change", "", "MAN-01"), ("Relationship", "", "REL-04"), ("Expansion", "", "RES-01"),
    ("", "The bank selected Temenos to replace its core banking platform", "PRG-01"), ("", "Opened an office in Lisbon", "RES-01"), ("", "", "RES-01"),
])
def test_kind_of_signal_maps_to_a_rule_family_only_when_clear(kind, text, rule):
    assert rs.classify(kind, text) == rule


def test_strength_grade_and_similarity():
    assert [rs.strength(x) for x in ("High", "medium", "Low", "", "Very high confidence", "4/5")] == [3, 2, 1, 1, 3, 3]
    assert rs.grade("https://news.bank.example/x", "bank.example") == "official"            # their own site
    assert rs.grade("https://www.find-tender.service.gov.uk/n/1", "bank.example") == "official"   # an official portal
    assert rs.grade("https://ted.europa.eu/en/notice/1", None) == "official"
    assert rs.grade("https://fintechnews.example/bank", "bank.example") == "reported"
    assert rs.similar("Kestrel Pay raises a Series B round to grow its payments engineering team", "Kestrel Pay raises Series B round to grow payments engineering")
    assert not rs.similar("Kestrel Pay raises a Series B round", "Kestrel Pay hires a new CTO from Revolut")


def _row(oid="o1", **x):
    return {"id": "r1", "organization_id": oid, "sheet_title": "MASTER BUYING SIGNALS", "original": x}


def test_shape_reads_dates_status_window_and_deadline():
    s = rs.shape(_row(**{"Signal Category": "Funding", "Verified Event": "Raised 40m to build a new lending platform", "Event Date": day(10),
                         "Signal Strength": "High", "Commercial Implication": "Build capacity needed", "Recommended Action": "Ask the CTO about the build",
                         "Relevant Buyer Persona": "CTO", "Source URL": "https://press.example/a"}), domain="bank.example", now=NOW, days=90)
    assert s["rule_id"] == "COM-01" and s["verdict"] == "core" and s["strength"] == 3 and s["origin"] == "your_research"
    assert s["workbook"] == "Leads Master List" and s["label"] == "Funding" and s["evidence"]["grade"] == "reported"
    assert s["why"] == "Build capacity needed" and s["why_specific"] and s["next_step"] == "Ask the CTO about the build"
    assert (s["warm"]["until"] - s["happened"]).days == rs.WARM_DAYS                  # warm for 90 days after the event
    assert rs.shape(_row(**{"Verified event": "x", "Event date": day(10), "Status": "Closed"}), now=NOW) is None
    assert rs.shape(_row(**{"Verified event": "x", "Event date": day(10), "Status": "Past event"}), now=NOW) is None
    assert rs.shape(_row(**{"Verified event": "x", "Event date": day(10), "Status": "Rejected"}), now=NOW) is None
    assert rs.shape(_row(**{"Verified event": "x", "Event date": day(120)}), now=NOW, days=90) is None          # older than the period
    assert rs.shape(_row(**{"Verified event": "x"}), now=NOW) is None                                         # no date at all
    pub = rs.shape(_row(**{"Verified event": "x", "Event date": "planned", "Publication Date": day(4)}), now=NOW)
    assert pub and pub["happened"].date().isoformat() == day(4)                                              # the publication date stands in
    ahead = rs.shape(_row(**{"Verified event": "Go-live planned", "Event date": (NOW + timedelta(days=60)).date().isoformat(), "Last Verified": day(2)}), now=NOW)
    assert ahead and ahead["happened"].date().isoformat() == day(2)
    closes = (NOW + timedelta(days=20)).strftime("%d %b %Y")
    t = rs.shape(_row(**{"Signal type": "Tender", "Verified event": f"RFP for a mobile app, deadline {closes}", "Event date": day(3)}), now=NOW)
    assert t["rule_id"] == "SRC-01" and t["tender"] and t["warm"]["until"].date() == (NOW + timedelta(days=20)).date()


def test_people_relevance_rules():
    assert is_named("Jane Doe", "Jane Doe, CTO") and is_named("Zoë Łukasz-Nowak", "zoe lukasz nowak (Head of IT)") and not is_named("Jane Doe", "John Doe")
    assert role_words("Chief Technology Officer") == {"technology"} and role_words("technical_sponsor") == {"technology", "sponsor"}
    sig = {"rule_id": "SRC-01", "summary": "RFP for a mobile app rebuild", "persona": "Head of Digital", "decision_maker": None}
    assert relevance({"name": "Piotr Nowak", "signal_alignment": "Mobile app rebuild RFP"}, sig)["level"] == "alignment"
    assert relevance({"name": "Ann Lee", "title": "Head of Digital Channels"}, sig)["level"] == "role"
    assert relevance({"name": "Ann Lee", "title": "Procurement Manager"}, sig)["level"] == "role"          # SRC-01's buyer roles name procurement
    assert relevance({"name": "Bob Stone", "title": "Sales Director"}, sig) is None
    assert relevance({"name": "Jane Doe", "title": "Sales Director"}, {**sig, "decision_maker": "Jane Doe"})["level"] == "named"
    assert relevance({"name": "Piotr Nowak", "signal_alignment": "Banking programme"}, sig) is None          # one generic word is not an overlap


# ------------------------------------------------------------------ the pages
_ROWS = itertools.count(1)


def research(conn, oid, name, row, *, kind="buying_signal_log", tab="Deep buying signals"):
    n = next(_ROWS)
    link = conn.execute("insert into account_source_links(source_system, source_file_id, sheet_id, sheet_title, row_identity, row_number, imported_hash, raw_company_name, "
                        "observed_at, organization_id) values ('google_sheets','wb','s',%s,%s,%s,'h',%s,now(),%s) returning id",
                        (tab, f"r{n}", n, name, oid)).fetchone()["id"]
    conn.execute("insert into legacy_account_research(organization_id, source_link_id, kind, original, observed_at) values (%s,%s,%s,%s,now())",
                 (oid, link, kind, json.dumps(row)))
    return link


def staff(conn, oid, name, title, detail=None, email=None):
    pid = str(conn.execute("insert into people(full_name, work_email, email_verification_status) values (%s,%s,%s) returning id",
                           (name, email, "Verified" if email else "Missing")).fetchone()["id"])
    conn.execute("insert into employment(person_id, organization_id, title) values (%s,%s,%s)", (pid, oid, title))
    if detail is not None:
        conn.execute("insert into person_sources(person_id, system, external_id, detail) values (%s,'sheets',%s,%s)", (pid, name, json.dumps(detail)))
    return pid


@pytest.fixture()
def world(conn, db_url):
    import_baseline(conn); sync_rule_versions(conn); seed_registry(conn)
    mk_user(conn, "bdm@x", "bdm", 555); mk_user(conn, "mkt@x", "marketing"); mk_user(conn, "other@x", "bdm", 777)
    o = {"kestrel": company(conn, "Kestrel Pay", priority="P1"), "sheet": company(conn, "Sheet Only Bank", segment="Banking", priority="P2"),
         "outside": company(conn, "Outside Fintech", eligibility="Out of scope"), "theirs": company(conn, "Owned Elsewhere", owner=999)}
    event(conn, o["kestrel"], "Kestrel Pay", "funding")                         # the platform's own checked COM-01, 10 days ago
    # the same funding story in the Leads Master List (same page): shown once, on the platform signal
    research(conn, o["kestrel"], "Kestrel Pay", {"Signal Category": "Funding", "Verified Event": "Kestrel Pay raised a Series B", "Event Date": day(10),
                                                 "Source URL": "https://kestrelpay.example/funding/", "Signal Strength": "High"}, tab="MASTER BUYING SIGNALS")
    research(conn, o["kestrel"], "Kestrel Pay", {"Signal type": "Hiring", "Verified event": "Kestrel Pay is hiring 12 Java engineers for its ledger", "Event date": day(5),
                                                 "Signal Strength": "High", "Source URL": "https://jobs.example/kestrel", "Lead database": "Global lead database"}, tab="BUYING SIGNALS")
    closes = (NOW + timedelta(days=20)).strftime("%d %b %Y")
    research(conn, o["sheet"], "Sheet Only Bank", {"Workbook": "Tier 1 research", "Verified event": "Sheet Only Bank picked Temenos to replace its core banking platform",
                                                   "Event date": day(20), "Signal Strength": "High", "Decision maker": "Jane Doe, CTO", "Relevant Buyer Persona": "Jane Doe, CTO",
                                                   "Commercial Implication": "Integration work around Temenos", "Recommended Action": "Ask Jane who runs the integrations?",
                                                   "Source URL": "https://sheetonlybank.example/news/temenos"})
    research(conn, o["sheet"], "Sheet Only Bank", {"Signal Category": "RFP", "Verified Event": f"Sheet Only Bank RFP for a mobile app rebuild, deadline {closes}",
                                                   "Event Date": day(3), "Signal Strength": "Medium", "Relevant Buyer Persona": "Head of Digital",
                                                   "Source URL": "https://ted.europa.eu/en/notice/123"}, tab="MASTER BUYING SIGNALS")
    research(conn, o["sheet"], "Sheet Only Bank", {"Signal type": "Expansion", "Verified event": "Sheet Only Bank opens a hub in Krakow", "Event date": day(30),
                                                   "Lead database": "Global lead database"}, tab="BUYING SIGNALS")
    research(conn, o["sheet"], "Sheet Only Bank", {"Signal type": "Tender", "Verified event": "Old tender for a CMS", "Event date": day(15), "Status": "Closed",
                                                   "Lead database": "Global lead database"}, tab="BUYING SIGNALS")
    research(conn, o["sheet"], "Sheet Only Bank", {"Signal type": "Leadership change", "Verified event": "Sheet Only Bank named a new CIO", "Event date": day(200),
                                                   "Lead database": "Global lead database"}, tab="BUYING SIGNALS")
    research(conn, o["outside"], "Outside Fintech", {"Signal type": "Funding", "Verified event": "Outside raised money", "Event date": day(5)}, tab="BUYING SIGNALS")
    research(conn, o["theirs"], "Owned Elsewhere", {"Signal type": "Funding", "Verified event": "Theirs raised money", "Event date": day(5)}, tab="BUYING SIGNALS")
    people = {"jane": staff(conn, o["sheet"], "Jane Doe", "Chief Technology Officer", {"workbook": "Tier 1 research", "decision_maker": "Tier 1 target decision maker"},
                            email="jane@sheetonlybank.example"),
              "piotr": staff(conn, o["sheet"], "Piotr Nowak", "Head of Mobile", {"workbook": "Tier 1 research", "committee_role": "Technical sponsor",
                                                                              "signal_alignment": "Mobile app rebuild RFP"}),
              "bob": staff(conn, o["sheet"], "Bob Stone", "Sales Director"),
              "theirs": staff(conn, o["theirs"], "Tom Theirs", "CTO")}
    recompute_scores(conn, NOW)
    conn.commit()
    db = Database(db_url, max_size=3)
    app = create_app(Settings(env="development", auth_mode="dev", dev_auth_secret=SECRET), db=db)
    hdr = lambda who: {"Authorization": f"Bearer {make_dev_token(SECRET, who + '@x')}"}  # noqa: E731
    yield {"c": TestClient(app), "h": hdr, "o": o, "p": people}
    db.close()


def _by_name(body):
    return {c["organization"]["name"]: c for c in body["companies"]}


def test_buying_signals_include_your_research_by_default(world):
    c, h = world["c"], world["h"]
    body = c.get("/api/buying-signals", headers=h("bdm")).json()
    cos = _by_name(body)
    assert set(cos) == {"Kestrel Pay", "Sheet Only Bank"}            # not the company outside the target market, nor another seller's account
    sheet = cos["Sheet Only Bank"]
    assert all(s["origin"] == "your_research" for s in sheet["signals"])
    by_rule = {s["rule_id"]: s for s in sheet["signals"]}
    assert set(by_rule) == {"SRC-01", "PRG-01", "RES-01"}             # the closed row and the 200-day-old row stay out
    rfp = by_rule["SRC-01"]
    assert rfp["verdict"] == "core" and rfp["tender"]["deadline"] and rfp["evidence"]["grade"] == "official" and rfp["workbook"] == "Leads Master List"
    assert by_rule["PRG-01"]["workbook"] == "Tier 1 research" and by_rule["PRG-01"]["evidence"]["grade"] == "official"      # their own site
    assert by_rule["PRG-01"]["why"] == "Integration work around Temenos" and by_rule["RES-01"]["label"] == "Expansion"
    assert sheet["verdict"] == "core" and sheet["strength"] == 3 and sheet["family_counts"] == {"SRC": 1, "PRG": 1, "RES": 1}
    assert sheet["warm"]["closes"] and sheet["heat"]["score"] > 0 and sum(sheet["weeks"]) == 3
    # the funding story the list also logged is shown once, on the platform's signal, which says the research has it too
    kestrel = cos["Kestrel Pay"]
    assert sorted((s["rule_id"], s.get("origin") or "") for s in kestrel["signals"]) == [("CAP-01", "your_research"), ("COM-01", "")]
    com = next(s for s in kestrel["signals"] if s["rule_id"] == "COM-01")
    assert com["also_in_research"] == "Leads Master List" and com["more"] == 0
    assert body["research"] == {"included": True, "signals": 4, "companies": 2, "only": 1}
    kinds = {k["rule_id"]: k for k in body["kinds"]}
    assert kinds["RES-01"]["name"] == "Other research" and kinds["SRC-01"]["companies"] == 1
    sectors = {r["sector"]: r for r in body["sectors"]}
    assert sum(r["families"].get("RES", 0) for r in sectors.values()) == 1
    pulse = body["pulse"]
    assert [f["family"] for f in pulse["families"]][-1] == "RES" and pulse["research"]["companies"] == 2 and pulse["research"]["news"] == 4


def test_the_switch_filters_and_core_only(world):
    c, h = world["c"], world["h"]
    off = c.get("/api/buying-signals?research=false", headers=h("bdm")).json()
    assert set(_by_name(off)) == {"Kestrel Pay"} and off["research"]["included"] is False and off["research"]["signals"] == 0
    assert [f["family"] for f in off["pulse"]["families"]] == ["SRC", "CAP", "PRG", "MAN", "COM", "REL"]
    assert "also_in_research" not in off["companies"][0]["signals"][0]
    core = c.get("/api/buying-signals?verdict=core", headers=h("bdm")).json()
    assert set(_by_name(core)) == {"Kestrel Pay", "Sheet Only Bank"}        # an RFP from the research maps to SRC-01, a core rule
    res = c.get("/api/buying-signals?family=RES", headers=h("bdm")).json()
    assert set(_by_name(res)) == {"Sheet Only Bank"} and res["companies"][0]["signals"][0]["rule_id"] == "RES-01"
    short = c.get("/api/buying-signals?days=30&q=Temenos", headers=h("bdm")).json()
    assert set(_by_name(short)) == {"Sheet Only Bank"} and [s["rule_id"] for s in short["companies"][0]["signals"]] == ["PRG-01"]
    year = c.get("/api/buying-signals?days=365", headers=h("bdm")).json()
    assert "MAN-01" in {s["rule_id"] for s in _by_name(year)["Sheet Only Bank"]["signals"]}       # the older row is inside a year


def test_today_keeps_reading_the_log_itself(world, conn):
    from ri.api.today import _checked_signals
    from ri.access import principal_from_row
    u = conn.execute("select * from users where email='bdm@x'").fetchone()
    checked = _checked_signals(conn, principal_from_row(u))
    assert {c["organization"]["name"] for c in checked["companies"]} == {"Kestrel Pay"}        # Today's own list reads the research rows
    assert not any(s.get("origin") for c in checked["companies"] for s in c["signals"])
    r = world["c"].get("/api/today/brief", headers=world["h"]("bdm"))
    assert r.status_code == 200
    texts = {a.get("text") for a in r.json()["actions"] + r.json()["queue"]}
    assert any("Temenos" in (t or "") for t in texts) or any("mobile app" in (t or "") for t in texts)


def test_company_page_story_and_why_now_carry_your_research(world):
    c, h, o = world["c"], world["h"], world["o"]
    d = c.get(f"/api/accounts/{o['sheet']}", headers=h("bdm")).json()
    nodes = d["signal_story"]["nodes"]
    mine = [n for n in nodes if n.get("origin") == "your_research"]
    assert {n["rule_id"] for n in mine} == {"SRC-01", "PRG-01", "RES-01", "MAN-01"}               # the story covers 12 months
    rfp = next(n for n in mine if n["rule_id"] == "SRC-01")
    assert rfp["source"]["url"] == "https://ted.europa.eu/en/notice/123" and rfp["workbook"] == "Leads Master List" and rfp["live"]
    lead = d["signal_story"]["lead"]
    assert lead["origin"] == "your_research" and lead["rule_id"] == "SRC-01"
    reasons = d["why_now"]["reasons"]
    assert reasons and all(r.get("origin") == "your_research" for r in reasons if r["kind"] == "lead_list")
    assert not any("Old tender" in (r.get("text") or "") + (r.get("detail") or "") for r in reasons)      # closed in the research
    k = c.get(f"/api/accounts/{o['kestrel']}", headers=h("bdm")).json()
    story = k["signal_story"]["nodes"]
    com = [n for n in story if n["rule_id"] == "COM-01"]
    assert len(com) == 1 and com[0]["also_in_research"] == "Leads Master List" and not com[0].get("origin")


def test_person_signals_relevant_first_with_the_reason(world):
    c, h, p = world["c"], world["h"], world["p"]
    jane = c.get(f"/api/people/{p['jane']}/signals", headers=h("bdm")).json()
    assert jane["company"]["name"] == "Sheet Only Bank" and jane["lead_list"]["decision_maker"] == "Tier 1 target decision maker"
    first = jane["signals"][0]
    assert first["rule_id"] == "PRG-01" and first["relevance"]["level"] == "named"
    piotr = c.get(f"/api/people/{p['piotr']}/signals", headers=h("bdm")).json()
    assert piotr["lead_list"]["signal_alignment"] == "Mobile app rebuild RFP" and piotr["lead_list"]["committee_role"] == "Technical sponsor"
    assert piotr["signals"][0]["rule_id"] == "SRC-01" and piotr["signals"][0]["relevance"]["level"] == "alignment"
    bob = c.get(f"/api/people/{p['bob']}/signals", headers=h("bdm")).json()
    assert bob["summary"]["relevant"] == 0 and bob["signals"][0]["rule_id"] == "SRC-01"          # context: the strongest first
    assert bob["summary"]["count"] == 3 and bob["summary"]["top"]["family"] == "SRC"
    # access: someone who may not read contacts, and a person at another seller's account
    assert c.get(f"/api/people/{p['jane']}/signals", headers=h("mkt")).status_code == 403
    assert c.get(f"/api/people/{p['theirs']}/signals", headers=h("bdm")).status_code == 404


def test_people_lists_carry_a_signals_cell(world):
    c, h, o, p = world["c"], world["h"], world["o"], world["p"]
    items = {i["name"]: i for i in c.get(f"/api/accounts/{o['sheet']}/people", headers=h("bdm")).json()["items"]}
    assert items["Jane Doe"]["signals"]["count"] == 3 and items["Jane Doe"]["signals"]["relevant"] >= 1
    assert items["Jane Doe"]["signals"]["lead"]["relevance"]["level"] == "named"
    assert items["Bob Stone"]["signals"]["relevant"] == 0 and items["Bob Stone"]["signals"]["lead"] is None
    listed = {i["name"]: i for i in c.get("/api/people?q=Sheet", headers=h("bdm")).json()["items"]}
    assert listed["Piotr Nowak"]["signals"]["lead"]["relevance"]["level"] == "alignment"
    assert p["theirs"] not in {i["id"] for i in c.get("/api/people", headers=h("bdm")).json()["items"]}


def test_campaign_preview_marks_people_a_signal_is_relevant_to(world, conn):
    c, h, o = world["c"], world["h"], world["o"]
    staff(conn, o["kestrel"], "Rita Lane", "Head of Payments Engineering", {"workbook": "Global lead database", "committee_role": "Technical sponsor"},
          email="rita@kestrelpay.example")
    conn.commit()
    pv = c.post("/api/signal-campaigns/preview", headers=h("bdm"), json={"rule_ids": ["COM-01"], "days": 90, "per_account": 3}).json()
    item = next(i for i in pv["items"] if i["company"] == "Kestrel Pay")
    rita = next(x for x in item["people"] if x["name"] == "Rita Lane")
    assert rita["relevant"]["level"] == "role" and rita["relevant"]["rule_id"]
