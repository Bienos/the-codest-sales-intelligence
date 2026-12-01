"""Company page and person page: Exa research profiles, finding decision makers with Exa, relationship and owner.
Exa and the model are FAKES (no network). What matters: only sourced statements survive, the Exa budget stops research cleanly,
people are de-duplicated before anyone is added, addresses never leave the API, and scope and permissions hold."""
import json

import pytest
from fastapi.testclient import TestClient

from ri import budget, usage
from ri.api.app import create_app
from ri.api import profiles as profiles_api
from ri.api.auth import make_dev_token
from ri.config import Settings
from ri.db import Database, q1, qa
from ri.enrichment.exa_people import normalise_linkedin, parse_result
from ri.research import profile_jobs
from ri.research.company_profile import verify_profile
from ri.research.person_profile import verify_person
from ri.sources.base import AuthError, SchemaDrift
from test_r4_crm_notify import mk_user

SECRET = "s" * 40


def settings(**kw):
    return Settings(env="development", auth_mode="dev", dev_auth_secret=SECRET, approval_ttl_hours=72, **kw)


def org(conn, name, domain, *, owner=None):
    oid = str(conn.execute("insert into organizations(display_name, canonical_domain, country_code, segment, employees_estimate, in_master_list) "
                           "values (%s,%s,'GB','Payments',1800,true) returning id", (name, domain)).fetchone()["id"])
    if owner is not None:
        crm = 100 + conn.execute("select count(*) n from crm_organizations").fetchone()["n"]
        conn.execute("insert into crm_organizations(crm_id, organization_id, name, owner_id, link_status) values (%s,%s,%s,%s,'linked')", (crm, oid, name, owner))
    return oid


def person(conn, oid, name, title, *, email=None, status="Verified", linkedin=None):
    pid = str(conn.execute("insert into people(full_name, work_email, email_verification_status, linkedin_url) values (%s,%s,%s,%s) returning id",
                           (name, email, status if email else "unknown", linkedin)).fetchone()["id"])
    conn.execute("insert into employment(person_id, organization_id, title) values (%s,%s,%s)", (pid, oid, title))
    return pid


def caps(conn, exa=1.0, tokens=1_000_000):
    budget.set_cap(conn, "exa", "monthly", usage.period_now(), exa, "usd")
    budget.set_cap(conn, "anthropic", "monthly", usage.period_now(), tokens, "tokens")
    conn.commit()


def fake_post(pages_by_purpose, calls, cost=0.012, fail=None):
    """Returns Exa-shaped answers; records every request body. `fail(body)` may raise to simulate Exa refusing."""
    def factory():
        async def post(body):
            calls.append(body)
            if fail:
                fail(body)
            key = next((k for k in pages_by_purpose if k in body["query"]), None)
            return {"results": pages_by_purpose.get(key, []), "costDollars": {"total": cost}}
        return post
    return factory


def fake_model(reply, seen=None):
    def factory():
        async def call(system, user):
            if seen is not None:
                seen.append(user)
            return json.dumps(reply), 1500, 400, "fake-model"
        return call
    return factory


@pytest.fixture()
def env(conn, db_url):
    users = {"bdm": mk_user(conn, "bdm@x", "bdm", 555), "bdm2": mk_user(conn, "bdm2@x", "bdm", 666), "mgr": mk_user(conn, "mgr@x", "sales_manager", 700),
             "analyst": mk_user(conn, "analyst@x", "research_analyst"), "comp": mk_user(conn, "comp@x", "compliance"), "admin": mk_user(conn, "admin@x", "admin")}
    o = {"open": org(conn, "Kestrel Pay Ltd", "kestrel.example"), "theirs": org(conn, "Harbour Bank", "harbour.example", owner=666)}
    p = {"ada": person(conn, o["open"], "Ada Clarke", "Chief Technology Officer", email="ada@kestrel.example", linkedin="https://www.linkedin.com/in/ada-clarke"),
         "dan": person(conn, o["open"], "Dan Nowak", "Head of Payments", email="dan@kestrel.example", status="Unverified"),
         "fay": person(conn, o["theirs"], "Fay Dahl", "CTO", email="fay@harbour.example")}
    conn.execute("insert into person_sources(person_id, system, external_id, detail) values (%s,'sheets','C1',%s)",
                 (p["ada"], json.dumps({"seniority": "Executive", "committee_role": "Technical sponsor candidate", "persona": "C-Level Technology", "priority": "P1",
                                        "angle": "Payments platform rebuild", "signal": ""})))
    conn.commit()
    db = Database(db_url, max_size=3)
    hdr = lambda who: {"Authorization": f"Bearer {make_dev_token(SECRET, who + '@x')}"}  # noqa: E731
    apps = {"plain": create_app(settings(), db=db),
            "ready": create_app(settings(exa_api_key="k", exa_monthly_cap_usd=20.0, anthropic_api_key="a", anthropic_monthly_token_cap=1e6), db=db)}
    yield {"c": TestClient(apps["plain"]), "cr": TestClient(apps["ready"]), "h": hdr, "o": o, "p": p, "u": users}
    db.close()


SRC = {"W1": {"url": "https://kestrel.example/about", "title": "About Kestrel Pay", "published": None, "purpose": "about",
              "text": "Kestrel Pay runs account-to-account payments for UK merchants. Headquartered in London with offices in Berlin and Warsaw."},
       "W2": {"url": "https://news.example/kestrel-sepa", "title": "Kestrel Pay launches instant payouts", "published": "2026-09-14", "purpose": "news",
              "text": "Kestrel Pay has launched instant payouts across the eurozone and chose Mambu as its core platform partner for the programme."}}


# ------------------------------------------------------------------ parsing keeps only sourced statements
def test_company_profile_keeps_only_statements_tied_to_returned_pages():
    raw = {"about": {"text": "Kestrel Pay runs A2A payments for UK merchants.", "sources": ["W1", "W9"]},
           "products": [{"name": "Instant payouts", "detail": "Eurozone payouts", "source": "W2"}, {"name": "Cards", "detail": "Invented", "source": "W7"}],
           "footprint": {"hq": {"value": "London", "source": "W1"}, "size": {"value": "About 1,800 staff", "source": "R"}, "markets": {"value": "US", "source": "W8"}},
           "icp_points": [{"label": "Sector", "value": "Payments", "fit": "good", "source": "R"}, {"label": "Region", "value": "UK", "fit": "excellent", "source": "W1"},
                          {"label": "Tech", "value": "Invented", "fit": "good", "source": "W5"}],
           "recent": [{"date": "2026-09-14", "headline": "Instant payouts launched", "detail": "..", "source": "W2", "quote": "has launched instant payouts across the eurozone"},
                      {"date": "2026-10-01", "headline": "No quote", "source": "W2"},
                      {"date": "2026-10-02", "headline": "Quote not on the page", "source": "W2", "quote": "raised 50 million euros in a series C round"}],
           "vendors": [{"name": "Mambu", "role": "core platform", "source": "W2", "quote": "chose Mambu as its core platform partner"},
                       {"name": "Thought Machine", "role": "core", "source": "W2", "quote": "chose Mambu as its core platform partner"}],
           "how_we_help": [{"angle": "Delivery team for the payouts rollout", "why": "..", "sources": ["W2"]}, {"angle": "Unsourced idea", "sources": ["W42"]}],
           "open_questions": ["Who runs delivery?"]}
    out, dropped = verify_profile(raw, SRC)
    assert out["about"]["text"].startswith("Kestrel Pay") and [s["source"] for s in out["about"]["sources"]] == ["W1"]
    assert [p["name"] for p in out["products"]] == ["Instant payouts"]
    assert set(out["footprint"]) == {"hq", "size"} and out["footprint"]["size"]["source_title"] == "Our records"
    assert [i["label"] for i in out["icp_points"]] == ["Sector", "Region"] and out["icp_points"][1]["fit"] == "neutral"     # unknown fit word falls back to neutral
    assert [r["headline"] for r in out["recent"]] == ["Instant payouts launched"] and out["recent"][0]["source_url"] == "https://news.example/kestrel-sepa"
    assert [v["name"] for v in out["vendors"]] == ["Mambu"]                       # the page never names Thought Machine, whatever the quote
    assert [h["angle"] for h in out["how_we_help"]] == ["Delivery team for the payouts rollout"]
    assert dropped == 7


def test_person_profile_drops_contact_details_and_unquoted_activity():
    src = {"W1": {"url": "https://www.linkedin.com/in/ada-clarke", "title": "Ada Clarke - CTO - Kestrel Pay", "published": None, "purpose": "linkedin",
                  "text": "CTO at Kestrel Pay since 2023. Previously Head of Engineering at Northbridge Bank 2018-2023."},
           "W2": {"url": "https://conf.example/talks/ada", "title": "Money20/20 talk", "published": "2026-06-03", "purpose": "activity",
                  "text": "Ada Clarke spoke about moving card processing to the cloud. Call her on +44 20 7946 0000."}}
    raw = {"identity": {"confident": True, "note": "Same company on both pages"},
           "current_role": {"title": "CTO", "remit": "Runs engineering and platform", "since": "2023", "source": "W1"},
           "previous_roles": [{"title": "Head of Engineering", "company": "Northbridge Bank", "period": "2018-2023", "source": "W1"}],
           "focus_areas": [{"label": "Cloud card processing", "source": "W2"}],
           "recent_activity": [{"date": "2026-06-03", "kind": "talk", "title": "Money20/20 talk", "detail": "Cloud card processing", "source": "W2", "quote": "spoke about moving card processing to the cloud"},
                               {"date": "2026-07-01", "kind": "talk", "title": "Phone", "detail": "Call +44 20 7946 0000", "source": "W2", "quote": "Call her on +44 20 7946 0000"},
                               {"date": "2026-08-01", "kind": "podcast", "title": "Invented podcast", "source": "W2", "quote": "a podcast about the future of banking"}],
           "talking_points": [{"point": "Ask how the cloud move went", "why": "Her talk", "sources": ["W2"]}]}
    out, dropped = verify_person(raw, src)
    assert out["identity"]["confident"] is True and out["current_role"]["title"] == "CTO" and out["previous_roles"][0]["company"] == "Northbridge Bank"
    assert [a["title"] for a in out["recent_activity"]] == ["Money20/20 talk"] and dropped == 2
    assert out["talking_points"][0]["sources"][0]["source_url"] == "https://conf.example/talks/ada"


def test_linkedin_results_are_parsed_and_checked_against_the_company():
    keys = ["kestrel pay", "kestrel"]
    assert normalise_linkedin("https://uk.linkedin.com/in/Ben-Weber/?trk=x") == "https://www.linkedin.com/in/ben-weber"
    assert normalise_linkedin("https://www.linkedin.com/company/kestrel") is None
    ben = parse_result({"url": "https://www.linkedin.com/in/ben-weber", "title": "Ben Weber - Head of Engineering - Kestrel Pay | LinkedIn", "text": "Head of Engineering at Kestrel Pay"}, keys)
    assert ben["name"] == "Ben Weber" and ben["title"] == "Head of Engineering" and ben["company_match"] == "headline" and ben["seniority"] == "Head / Director"
    other = parse_result({"url": "https://www.linkedin.com/in/cat", "title": "Cat Other - CTO - Other Bank | LinkedIn", "text": "CTO at Other Bank"}, keys)
    assert other is None
    intern = parse_result({"url": "https://www.linkedin.com/in/zoe", "title": "Zoe Young - Software Engineering Intern - Kestrel Pay | LinkedIn"}, keys)
    assert intern == {"skip": "not a decision role", "name": "Zoe Young"}


def _profile(name, headline, experience, about=""):
    """The text Exa returns for a LinkedIn profile: '# Name', the headline, location, then About and Experience parts."""
    exp = "".join(f"### [{co}](https://www.linkedin.com/company/x)\n" + "".join(f"#### {r}\nJan 2021 - Present\n" for r in roles) for co, roles in experience)
    return f"# {name}\n{headline}\nHamburg, Hamburg, Germany (DE)\n500 connections \u2022 900 followers\n" + (f"## About\n{about}\n" if about else "") + f"## Experience\n{exp}## Education\n### Uni\n"


def test_exa_linkedin_profiles_are_read_from_the_experience_part_not_the_page_title():
    keys = ["hamburger sparkasse", "haspa"]
    # the page title names only the employer; the role is in the headline and in the Experience entry
    jana = parse_result({"url": "https://de.linkedin.com/in/jana-beispiel", "title": "Jana Beispiel - Hamburger Sparkasse | LinkedIn",
                         "text": _profile("Jana Beispiel", "Abteilungsleiterin IT-Architektur bei Hamburger Sparkasse",
                                          [("Hamburger Sparkasse", ["Abteilungsleiterin IT-Architektur", "Senior Architect"]), ("Old Bank", ["Developer"])],
                                          about="Leads the architecture of core banking and payments.")}, keys)
    assert jana["name"] == "Jana Beispiel" and jana["title"] == "Abteilungsleiterin IT-Architektur" and jana["company_match"] == "headline"
    assert jana["seniority"] == "Head / Director" and jana["snippet"].startswith("Abteilungsleiterin IT-Architektur bei Hamburger Sparkasse \u00b7 Leads the architecture")
    # a generic headline: the role comes from the Experience entry at this company, which is also their current job
    tom = parse_result({"url": "https://www.linkedin.com/in/tom-muster", "title": "Tom Muster - Haspa | LinkedIn",
                        "text": _profile("Tom Muster", "Banking | Digital | Leadership", [("Haspa", ["Bereichsleiter Zahlungsverkehr"])])}, keys)
    assert tom["title"] == "Bereichsleiter Zahlungsverkehr" and tom["company_match"] == "headline"
    # left the company: their newest job is elsewhere, the old one is still in the profile
    gone = parse_result({"url": "https://www.linkedin.com/in/ex-cio", "title": "Ex Person - Other Fintech | LinkedIn",
                         "text": _profile("Ex Person", "CTO at Other Fintech", [("Other Fintech", ["CTO"]), ("Hamburger Sparkasse", ["Head of IT"])])}, keys)
    assert gone == {"skip": "works elsewhere now", "name": "Ex Person"}
    # works there, but not in a deciding role
    clerk = parse_result({"url": "https://www.linkedin.com/in/clerk", "title": "Kim Clerk - Hamburger Sparkasse | LinkedIn",
                          "text": _profile("Kim Clerk", "Werkstudentin bei Hamburger Sparkasse", [("Hamburger Sparkasse", ["Werkstudentin IT"])])}, keys)
    assert clerk == {"skip": "not a decision role", "name": "Kim Clerk"}
    # titles in the local language of our markets
    from ri.enrichment.exa_people import seniority
    assert seniority("Dyrektor Departamentu IT") == "Head / Director" and seniority("Członek Zarządu") == "C-level" and seniority("utvecklingschef") == "Head / Director"
    assert seniority("IT-johtaja") == "Head / Director" and seniority("Vorstandsmitglied") == "C-level" and seniority("Abteilungsleiter") == "Head / Director"
    assert seniority("Directeur des systèmes d'information") == "Head / Director" and seniority("Sachbearbeiter") is None


# ------------------------------------------------------------------ company research job, cost and budget
def _company_pages():
    return {"overview": [{"url": "https://kestrel.example/about", "title": "About Kestrel Pay", "text": SRC["W1"]["text"]}],
            "news": [{"url": "https://news.example/kestrel-sepa", "title": "Kestrel Pay launches instant payouts", "publishedDate": "2026-09-14T08:00:00.000Z", "text": SRC["W2"]["text"]}],
            "partner": [{"url": "https://news.example/kestrel-sepa", "title": "duplicate page is numbered once", "text": SRC["W2"]["text"]}],
            "hiring": []}


REPLY = {"about": {"text": "Kestrel Pay runs account-to-account payments for UK merchants.", "sources": ["W1"]},
         "recent": [{"date": "2026-09-14", "headline": "Instant payouts", "source": "W2", "quote": "has launched instant payouts across the eurozone"}],
         "vendors": [{"name": "Mambu", "role": "core platform", "source": "W2", "quote": "chose Mambu as its core platform partner"}],
         "icp_points": [{"label": "Sector", "value": "Payments", "fit": "good", "source": "R"}], "how_we_help": [], "open_questions": []}


def test_company_research_job_searches_writes_a_cited_profile_and_records_cost(conn, env):
    caps(conn)
    oid = env["o"]["open"]
    rid = str(conn.execute("insert into account_profiles(organization_id, requested_by) values (%s,'bdm@x') returning id", (oid,)).fetchone()["id"])
    conn.commit()
    calls, prompts = [], []
    out = profile_jobs.account_profile(conn, {"payload": {"profile_id": rid}}, post_factory=fake_post(_company_pages(), calls), call_factory=fake_model(REPLY, prompts))
    row = q1(conn, "select * from account_profiles where id=%s", (rid,))
    assert out["status"] == "done" and row["status"] == "done" and row["searches"] == 5 and float(row["exa_cost_usd"]) == pytest.approx(0.06)      # four research searches and the tiny logo search (r45)
    assert [c.get("category") for c in calls] == [None, "news", None, None, None] and calls[0]["includeDomains"] == ["kestrel.example"]
    assert calls[4]["includeDomains"] == ["linkedin.com"] and calls[4]["numResults"] == 3
    assert all(c["contents"]["text"]["maxCharacters"] <= 2200 for c in calls) and "startPublishedDate" in calls[1]
    assert [s["id"] for s in row["sources"]] == ["W1", "W2"] and "text" not in row["sources"][0]      # page text is not stored
    assert row["content"]["vendors"][0]["name"] == "Mambu" and row["content"]["partial"] is False
    assert "<page id=\"W1\"" in prompts[0] and "Our records (R)" in prompts[0]
    used = qa(conn, "select cost_usd, cost_basis, operation from provider_usage where provider='exa'")
    assert len(used) == 5 and all(u["cost_basis"] == "reported" and u["operation"] == "account_profile" for u in used)
    b = q1(conn, "select spent, reserved from provider_budgets where provider='exa'")
    assert float(b["spent"]) == pytest.approx(0.06) and float(b["reserved"]) == 0


def test_exa_budget_exhaustion_stops_cleanly(conn, env):
    oid = env["o"]["open"]
    # room for one search only: the profile is written from it and marked partial
    caps(conn, exa=0.03)
    rid = str(conn.execute("insert into account_profiles(organization_id, requested_by) values (%s,'bdm@x') returning id", (oid,)).fetchone()["id"])
    conn.commit()
    calls = []
    profile_jobs.account_profile(conn, {"payload": {"profile_id": rid}}, post_factory=fake_post(_company_pages(), calls), call_factory=fake_model(REPLY))
    row = q1(conn, "select * from account_profiles where id=%s", (rid,))
    assert len(calls) == 1 and row["status"] == "done" and row["content"]["partial"] is True and "budget" in row["content"]["notes"][0]
    assert q1(conn, "select count(*) n from budget_ledger where provider='exa' and entry='denied'")["n"] == 1
    # no budget at all: nothing is sent, the run fails with a plain reason
    conn.execute("update provider_budgets set spent=cap where provider='exa'")
    rid2 = str(conn.execute("insert into account_profiles(organization_id, requested_by) values (%s,'bdm@x') returning id", (oid,)).fetchone()["id"])
    conn.commit()
    calls2 = []
    out = profile_jobs.account_profile(conn, {"payload": {"profile_id": rid2}}, post_factory=fake_post(_company_pages(), calls2), call_factory=fake_model(REPLY))
    row2 = q1(conn, "select status, error from account_profiles where id=%s", (rid2,))
    assert out["reason"] == "budget" and calls2 == [] and row2["status"] == "failed" and "Exa budget" in row2["error"]


def test_exa_refusing_the_key_fails_the_run_and_releases_the_reservation(conn, env):
    caps(conn)
    rid = str(conn.execute("insert into account_profiles(organization_id, requested_by) values (%s,'bdm@x') returning id", (env["o"]["open"],)).fetchone()["id"])
    conn.commit()

    def refuse(body):
        raise AuthError("401 unauthorized", status=401)
    out = profile_jobs.account_profile(conn, {"payload": {"profile_id": rid}}, post_factory=fake_post({}, [], fail=refuse), call_factory=fake_model(REPLY))
    row = q1(conn, "select status, error from account_profiles where id=%s", (rid,))
    assert out["reason"] == "auth" and row["status"] == "failed" and "EXA_API_KEY" in row["error"]
    assert float(q1(conn, "select reserved from provider_budgets where provider='exa'")["reserved"]) == 0


# ------------------------------------------------------------------ find people with Exa
def _linkedin_pages():
    return {"Chief Technology Officer": [
                {"url": "https://uk.linkedin.com/in/ada-clarke/", "title": "Ada Clarke - CTO - Kestrel Pay | LinkedIn", "text": "CTO at Kestrel Pay"},
                {"url": "https://www.linkedin.com/in/ben-weber", "title": "Ben Weber - Head of Engineering - Kestrel Pay | LinkedIn", "text": "Leads engineering at Kestrel Pay"},
                {"url": "https://www.linkedin.com/company/kestrel-pay", "title": "Kestrel Pay | LinkedIn"},
                {"url": "https://www.linkedin.com/in/cat-other", "title": "Cat Other - CTO - Other Bank | LinkedIn", "text": "CTO at Other Bank"}],
            "Head of Payments": [
                {"url": "https://www.linkedin.com/in/dan-nowak-1", "title": "Dan Nowak - Head of Payments - Kestrel Pay | LinkedIn"},
                {"url": "https://www.linkedin.com/in/zoe-young", "title": "Zoe Young - Software Engineering Intern - Kestrel Pay | LinkedIn"},
                {"url": "https://www.linkedin.com/in/ben-weber", "title": "Ben Weber - Head of Engineering - Kestrel Pay | LinkedIn"}]}


def test_find_people_dedupes_against_known_people_and_add_creates_an_exa_person(conn, env):
    caps(conn)
    oid = env["o"]["open"]
    sid = str(conn.execute("insert into people_searches(organization_id, requested_by) values (%s,'bdm@x') returning id", (oid,)).fetchone()["id"])
    conn.commit()
    calls = []

    def old_category_refused(body):
        if body.get("category") == "linkedin profile":
            raise SchemaDrift("unexpected status 400: invalid category", status=400)
    out = profile_jobs.people_search(conn, {"payload": {"search_id": sid}}, post_factory=fake_post(_linkedin_pages(), calls, fail=old_category_refused))
    assert out["status"] == "done"
    assert calls[0]["category"] == "linkedin profile" and calls[1]["category"] == "people" and all(c["category"] == "people" for c in calls[2:])    # fell back once, then kept the fallback
    assert calls[1]["contents"]["text"]["maxCharacters"] == 2000                 # enough of the profile to read the newest Experience entries
    row = q1(conn, "select * from people_searches where id=%s", (sid,))
    cands = {r["name"]: r for r in qa(conn, "select * from people_candidates where organization_id=%s", (oid,))}
    assert set(cands) == {"Ada Clarke", "Ben Weber", "Dan Nowak"} and row["skipped"] == 1 and row["searches"] == 5     # a GB account: no local-language search
    assert cands["Ada Clarke"]["status"] == "already_known" and cands["Dan Nowak"]["status"] == "already_known"      # by LinkedIn address, and by name
    assert cands["Ben Weber"]["status"] == "found" and cands["Ben Weber"]["persona"] == "Technology leadership" and row["new_candidates"] == 1

    c, h = env["c"], env["h"]
    state = c.get(f"/api/accounts/{oid}/people-search", headers=h("bdm")).json()
    assert state["search"]["status"] == "done" and {i["name"] for i in state["items"]} == {"Ada Clarke", "Ben Weber", "Dan Nowak"} and state["setup"]["ready"] is False
    r = c.post(f"/api/people-candidates/{cands['Ben Weber']['id']}/add", headers=h("bdm"))
    assert r.status_code == 200 and r.json()["created"] is True
    pid = r.json()["person_id"]
    p = q1(conn, "select linkedin_url, work_email from people where id=%s", (pid,))
    assert p["linkedin_url"] == "https://www.linkedin.com/in/ben-weber" and p["work_email"] is None
    assert q1(conn, "select system from person_sources where person_id=%s", (pid,))["system"] == "exa"
    assert q1(conn, "select status from people_candidates where id=%s", (cands["Ben Weber"]["id"],))["status"] == "added"
    assert c.post(f"/api/people-candidates/{cands['Ben Weber']['id']}/add", headers=h("bdm")).json() == {"person_id": pid, "created": False}     # idempotent
    people = c.get(f"/api/accounts/{oid}/people", headers=h("bdm"))
    assert people.status_code == 200 and "@kestrel.example" not in people.text
    by = {x["name"]: x for x in people.json()["items"]}
    assert by["Ben Weber"]["sources"] == ["exa"] and by["Ada Clarke"]["lead_list"]["committee_role"] == "Technical sponsor candidate"
    assert by["Ada Clarke"]["email"] == "verified" and by["Dan Nowak"]["email"] == "unverified" and by["Ada Clarke"]["linkedin_url"].endswith("/ada-clarke")
    assert list(by)[0] == "Ada Clarke"                                           # lead-list priority first
    assert c.get("/api/people?source=exa", headers=h("bdm")).status_code == 200    # the global list knows the new source
    assert q1(conn, "select count(*) n from audit_events where operation='pii_read' and record_type='organization_people'")["n"] == 1


def test_when_linkedin_finds_few_the_company_pages_and_news_name_more_people(conn, env):
    caps(conn)
    oid = str(conn.execute("insert into organizations(display_name, canonical_domain, country_code, segment, in_master_list) values "
                           "('Elbe Sparkasse', 'elbe-sparkasse.example', 'DE', 'Banking', true) returning id").fetchone()["id"])
    sid = str(conn.execute("insert into people_searches(organization_id, requested_by) values (%s,'bdm@x') returning id", (oid,)).fetchone()["id"])
    conn.commit()
    board = ("Der Vorstand der Elbe Sparkasse: Petra Muster, Vorstandsmitglied verantwortlich für IT und Organisation. "
             "Max Beispiel leitet als Bereichsleiter IT-Betrieb die Informatik der Bank.")
    pages = {"Leiter IT, Bereichsleiter IT": [],
             "management board and leadership team": [{"url": "https://elbe-sparkasse.example/vorstand", "title": "Vorstand | Elbe Sparkasse", "text": board}],
             "appoints a new CIO": [],
             "Petra Muster Elbe Sparkasse": [{"url": "https://de.linkedin.com/in/petra-muster", "title": "Petra Muster - Elbe Sparkasse | LinkedIn",
                                             "text": _profile("Petra Muster", "Vorstand bei Elbe Sparkasse", [("Elbe Sparkasse", ["Mitglied des Vorstands"])])}],
             "Max Beispiel Elbe Sparkasse": []}
    reply = {"people": [
        {"name": "Petra Muster", "title": "Vorstandsmitglied (IT und Organisation)", "source": "W1", "quote": "Petra Muster, Vorstandsmitglied verantwortlich für IT"},
        {"name": "Max Beispiel", "title": "Bereichsleiter IT-Betrieb", "source": "W1", "quote": "Max Beispiel leitet als Bereichsleiter IT-Betrieb"},
        {"name": "Ina Erfunden", "title": "CIO", "source": "W1", "quote": "Ina Erfunden ist CIO der Elbe Sparkasse"},          # not on the page: dropped
        {"name": "Ola Contact", "title": "Head of IT", "source": "W1", "quote": "ola@elbe-sparkasse.example Head of IT"}]}      # an email address: dropped
    calls, prompts = [], []
    out = profile_jobs.people_search(conn, {"payload": {"search_id": sid}}, post_factory=fake_post(pages, calls), call_factory=fake_model(reply, prompts))
    assert out["status"] == "done" and out["web_named"] == 2 and out["web_only"] == 1
    assert calls[1]["query"].startswith("Leiter IT, Bereichsleiter IT") and calls[6]["includeDomains"] == ["elbe-sparkasse.example"]   # German wording; the bank's own site
    assert calls[7]["excludeDomains"] == ["linkedin.com"] and len(calls) == 10            # 6 LinkedIn + 2 web + 2 name lookups
    assert "Der Vorstand der Elbe Sparkasse" in prompts[0]
    cands = {r["name"]: r for r in qa(conn, "select * from people_candidates where organization_id=%s", (oid,))}
    assert set(cands) == {"Petra Muster", "Max Beispiel"}
    petra, max_ = cands["Petra Muster"], cands["Max Beispiel"]
    assert petra["linkedin_url"] == "https://www.linkedin.com/in/petra-muster" and petra["company_match"] == "headline" and petra["persona"] == "Named on the web"
    assert petra["evidence_url"] == "https://elbe-sparkasse.example/vorstand"
    assert max_["linkedin_url"] is None and max_["company_match"] == "web" and max_["evidence_url"] == "https://elbe-sparkasse.example/vorstand"
    assert "Bereichsleiter IT-Betrieb" in max_["snippet"] and max_["seniority"] == "Head / Director"
    # the screen gets the page, and adding the person keeps that page as the evidence for the role (no LinkedIn address is invented)
    c, h = env["c"], env["h"]
    item = next(i for i in c.get(f"/api/accounts/{oid}/people-search", headers=h("bdm")).json()["items"] if i["name"] == "Max Beispiel")
    assert item["evidence_url"] == "https://elbe-sparkasse.example/vorstand" and item["linkedin_url"] is None
    r = c.post(f"/api/people-candidates/{max_['id']}/add", headers=h("bdm"))
    assert r.status_code == 200 and r.json()["created"] is True
    pid = r.json()["person_id"]
    assert q1(conn, "select linkedin_url from people where id=%s", (pid,))["linkedin_url"] is None
    assert q1(conn, "select evidence_url from employment where person_id=%s", (pid,))["evidence_url"] == "https://elbe-sparkasse.example/vorstand"
    # searching again does not duplicate the web-only person
    sid2 = str(conn.execute("insert into people_searches(organization_id, requested_by) values (%s,'bdm@x') returning id", (oid,)).fetchone()["id"])
    conn.commit()
    profile_jobs.people_search(conn, {"payload": {"search_id": sid2}}, post_factory=fake_post(pages, []), call_factory=fake_model(reply))
    assert q1(conn, "select count(*) n from people_candidates where organization_id=%s and lower(name)='max beispiel'", (oid,))["n"] == 1


def test_people_search_without_ai_still_searches_linkedin(conn, env):
    caps(conn)
    oid = env["o"]["open"]
    sid = str(conn.execute("insert into people_searches(organization_id, requested_by) values (%s,'bdm@x') returning id", (oid,)).fetchone()["id"])
    conn.commit()
    calls = []
    out = profile_jobs.people_search(conn, {"payload": {"search_id": sid}}, post_factory=fake_post({}, calls))
    assert out["status"] == "done" and out["found"] == 0 and len(calls) == 5 and out["web_named"] == 0      # no model: no web pass, nothing invented


# ------------------------------------------------------------------ person research and the person page
def test_person_research_and_person_page(conn, env):
    caps(conn)
    pid = env["p"]["ada"]
    rid = str(conn.execute("insert into person_profiles(person_id, organization_id, requested_by) values (%s,%s,'bdm@x') returning id", (pid, env["o"]["open"])).fetchone()["id"])
    conn.commit()
    pages = {"Ada Clarke Kestrel Pay Ltd Chief": [{"url": "https://www.linkedin.com/in/ada-clarke", "title": "Ada Clarke - CTO - Kestrel Pay | LinkedIn", "text": "CTO at Kestrel Pay since 2023."},
                                                  {"url": "https://www.linkedin.com/in/ada-clarke-2", "title": "Ada Clarke - Nurse | LinkedIn", "text": "Nurse in Leeds"}],
             "conference": [{"url": "https://conf.example/ada", "title": "Talk", "publishedDate": "2026-06-03T00:00:00Z", "text": "Ada Clarke spoke about moving card processing to the cloud."}]}
    reply = {"identity": {"confident": True}, "current_role": {"title": "CTO", "remit": "Engineering", "source": "W1"},
             "recent_activity": [{"date": "2026-06-03", "kind": "talk", "title": "Cloud talk", "source": "W2", "quote": "spoke about moving card processing to the cloud"}],
             "talking_points": [{"point": "Ask about the cloud move", "sources": ["W2"]}]}
    calls, prompts = [], []
    profile_jobs.person_profile(conn, {"payload": {"profile_id": rid}}, post_factory=fake_post(pages, calls), call_factory=fake_model(reply, prompts))
    row = q1(conn, "select * from person_profiles where id=%s", (rid,))
    assert row["status"] == "done" and [s["url"] for s in row["sources"]] == ["https://www.linkedin.com/in/ada-clarke", "https://conf.example/ada"]   # the namesake nurse is filtered out
    assert calls[0]["category"] == "linkedin profile" and calls[1]["excludeDomains"] == ["linkedin.com"] and len(calls) == 3
    assert "ada@kestrel.example" not in prompts[0]                                 # the address never reaches the model
    assert all(u["query"] is None for u in qa(conn, "select query from provider_usage where operation='person_profile'"))   # names are not kept in usage logs

    c, h = env["c"], env["h"]
    r = c.get(f"/api/people/{pid}/profile", headers=h("bdm"))
    assert r.status_code == 200 and "ada@kestrel.example" not in r.text
    d = r.json()
    assert d["person"]["email"] == "verified" and d["employment"][0]["company"]["name"] == "Kestrel Pay Ltd" and d["lead_list"]["angle"] == "Payments platform rebuild"
    assert d["research"]["profile"]["content"]["recent_activity"][0]["title"] == "Cloud talk" and d["research"]["running"] is False
    assert q1(conn, "select count(*) n from audit_events where operation='pii_read' and record_type='person' and record_id=%s", (pid,))["n"] == 1


# ------------------------------------------------------------------ permissions, scope, starting research
def test_permissions_scope_and_research_start_rules(conn, env):
    c, cr, h, o, p = env["c"], env["cr"], env["h"], env["o"], env["p"]
    assert c.get(f"/api/accounts/{o['theirs']}/research", headers=h("bdm")).status_code == 404          # a colleague's account is invisible
    assert c.get(f"/api/accounts/{o['theirs']}/people", headers=h("bdm")).status_code == 404
    assert c.get(f"/api/people/{p['fay']}/profile", headers=h("bdm")).status_code == 404
    assert c.get(f"/api/people/{p['fay']}/profile", headers=h("bdm2")).status_code == 200
    assert c.get(f"/api/accounts/{o['open']}/people", headers=h("analyst")).status_code == 403          # no contact data for analysts
    assert c.get(f"/api/accounts/{o['open']}/research", headers=h("analyst")).status_code == 200
    assert c.post(f"/api/accounts/{o['open']}/people-search", headers=h("analyst")).status_code == 403
    assert c.get(f"/api/accounts/{o['open']}/research", headers=h("comp")).status_code == 403
    assert c.get("/api/accounts/not-a-uuid/research", headers=h("bdm")).status_code == 404
    # not configured: explained, nothing queued
    st = c.get(f"/api/accounts/{o['open']}/research", headers=h("bdm")).json()
    assert st["setup"]["ready"] is False and "EXA_API_KEY" in st["setup"]["note"] and st["profile"] is None
    r = c.post(f"/api/accounts/{o['open']}/research", headers=h("bdm"))
    assert r.status_code == 409 and "not set up" in r.json()["detail"]
    assert q1(conn, "select count(*) n from jobs")["n"] == 0
    # configured: one run at a time
    r = cr.post(f"/api/accounts/{o['open']}/research", headers=h("bdm"))
    # one research: the company, and with it the decision makers and the suppliers, counted once against the daily limit
    assert r.status_code == 200 and r.json()["also"] == {"people": True, "vendors": True}
    assert sorted(x["kind"] for x in qa(conn, "select kind from jobs")) == ["account_profile", "people_search", "vendor_intel"]
    assert q1(conn, "select count(*) n from audit_events where operation = any(%s)", (list(profiles_api.RESEARCH_OPS),))["n"] == 1
    assert cr.post(f"/api/accounts/{o['open']}/research", headers=h("bdm")).status_code == 409
    assert cr.get(f"/api/accounts/{o['open']}/research", headers=h("bdm")).json()["running"] is True
    assert cr.post(f"/api/people/{p['ada']}/research", headers=h("bdm")).status_code == 200
    assert cr.post(f"/api/accounts/{o['open']}/people-search", headers=h("bdm")).status_code == 409        # already running with the research
    assert {r["kind"] for r in qa(conn, "select kind from jobs")} == {"account_profile", "person_profile", "people_search", "vendor_intel"}
    # a finished profile is not redone straight away
    conn.execute("update account_profiles set status='done', finished_at=now(), content='{}'")
    conn.commit()
    assert cr.post(f"/api/accounts/{o['open']}/research", headers=h("bdm")).status_code == 409


# ------------------------------------------------------------------ relationship and owner
def test_relationship_is_computed_recorded_and_owner_assignment_respects_roles(conn, env):
    c, h, o, u = env["c"], env["h"], env["o"], env["u"]
    oid = o["open"]
    rel = c.get(f"/api/accounts/{oid}/relationship", headers=h("bdm")).json()
    assert rel["suggested"] == "prospect" and rel["lead_list"]["on_list"] is True and rel["recorded"]["status"] is None and rel["owner"] is None
    assert rel["people"] == {"n": 2, "with_email": 2, "verified": 1, "suppressed": 0}
    did = conn.execute("insert into campaign_drafts(organization_id, requested_by, status) values (%s,'bdm@x','approved') returning id", (oid,)).fetchone()["id"]
    conn.execute("insert into outbound_enrolments(campaign_draft_id, organization_id, person_id, email, status) values (%s,%s,%s,'ada@kestrel.example','interested')", (did, oid, env["p"]["ada"]))
    conn.commit()
    rel = c.get(f"/api/accounts/{oid}/relationship", headers=h("bdm"))
    assert rel.json()["suggested"] == "in_talks" and rel.json()["outreach"]["engagement"] == "interested" and "ada@kestrel.example" not in rel.text
    assert c.put(f"/api/accounts/{oid}/relationship", json={"status": "partner"}, headers=h("bdm")).status_code == 422
    assert c.put(f"/api/accounts/{oid}/relationship", json={"status": "past_client", "note": "Delivered a QA team in 2024"}, headers=h("comp")).status_code == 403
    r = c.put(f"/api/accounts/{oid}/relationship", json={"status": "past_client", "note": "Delivered a QA team in 2024"}, headers=h("bdm"))
    assert r.status_code == 200 and c.get(f"/api/accounts/{oid}/relationship", headers=h("bdm")).json()["recorded"]["status"] == "past_client"
    # a seller takes the account; cannot hand it to someone else; a colleague cannot take it away
    assert c.put(f"/api/accounts/{oid}/owner", json={"user_id": u["bdm2"]}, headers=h("bdm")).status_code == 403
    r = c.put(f"/api/accounts/{oid}/owner", json={"user_id": u["bdm"]}, headers=h("bdm"))
    assert r.status_code == 200 and r.json()["owner"]["name"] == "bdm"
    assert c.put(f"/api/accounts/{oid}/owner", json={"user_id": u["bdm2"]}, headers=h("bdm2")).status_code == 403
    assert c.put(f"/api/accounts/{oid}/owner", json={"user_id": None}, headers=h("bdm2")).status_code == 403
    # a manager reassigns; nobody can own an account with a role that does not sell
    assert c.put(f"/api/accounts/{oid}/owner", json={"user_id": u["comp"]}, headers=h("mgr")).status_code == 400
    r = c.put(f"/api/accounts/{oid}/owner", json={"user_id": u["bdm2"]}, headers=h("mgr"))
    assert r.status_code == 200 and str(q1(conn, "select owner_user_id from organizations where id=%s", (oid,))["owner_user_id"]) == u["bdm2"]
    assert q1(conn, "select count(*) n from audit_events where operation='account_owner_set'")["n"] == 2
    team = c.get(f"/api/accounts/{oid}/relationship", headers=h("bdm")).json()["team"]
    assert {t["role"] for t in team} <= {"bdm", "sales_manager", "admin"}
    assert c.get(f"/api/accounts/{oid}/tenders", headers=h("bdm")).json() == {"notices": [], "awards": []}


def test_a_broken_json_answer_is_repaired_once_then_raised():
    """Production run on 25 Nov 2026: the model left a raw double quote inside a copied excerpt, so the profile failed after Exa had been paid for."""
    import asyncio

    from ri.research.company_profile import ask_json

    calls = []
    good = '{"about": {"text": "A payments company.", "sources": ["W1"]}}'

    async def call(system, user):
        calls.append(user)
        if len(calls) == 1:
            return '{"about": {"text": "A payments company.", "sources": ["W1"]', 100, 50, "fake"          # cut off: nothing local can repair it
        return good, 10, 5, "fake"
    out, tin, tout, _ = ask_json(call, lambda c: asyncio.run(c), "sys", "user text")
    assert out["about"]["text"] == "A payments company." and (tin, tout) == (110, 55) and len(calls) == 2
    assert "not valid JSON" in calls[1] and "A payments company" in calls[1]

    async def always_bad(system, user):
        return '{"about": ', 1, 1, "fake"
    import pytest
    with pytest.raises(ValueError, match="still invalid after one repair"):
        ask_json(always_bad, lambda c: asyncio.run(c), "sys", "u")


def test_parse_json_survives_the_usual_small_model_slips():
    from ri.research.company_profile import parse_json
    assert parse_json('{"a": {"text": "He said "hello" to us", "sources": ["W1"]}}')["a"]["text"] == 'He said "hello" to us'
    assert parse_json('{"a": "He said "go", then fled", "b": "x"}') == {"a": 'He said "go", then fled', "b": "x"}
    assert parse_json('{"a": "line one\nline two"}')["a"] == "line one line two"
    assert parse_json('Here you go:\n```json\n{"a": "x"}\n```\nNote: done {ok}') == {"a": "x"}
    assert parse_json('{"a": "plain \\"escaped\\" quote", "b": 1, "c": true}')["b"] == 1


def test_research_is_ready_when_the_worker_has_the_keys(conn):
    """Production, 25 Nov 2026: the keys were on the worker but not the web app, so the research buttons stayed disabled."""
    from types import SimpleNamespace

    from ri.heartbeat import beat
    from ri.research.exa_search import configured
    web = SimpleNamespace(exa_api_key=None, exa_monthly_cap_usd=0, anthropic_api_key=None)
    assert configured(web, conn)["ready"] is False
    beat(conn, "worker-interactive", {"jobs_since_start": 0, "can": {"exa": True, "ai": True}})
    assert configured(web, conn)["ready"] is True and configured(web, conn)["exa"] is True
    beat(conn, "worker-interactive", {"jobs_since_start": 0, "can": {"exa": False, "ai": True}})
    assert configured(web, conn)["missing"] == ["EXA_API_KEY", "RI_EXA_MONTHLY_CAP_USD"]
    conn.execute("update system_heartbeats set at = now() - interval '1 hour' where component='worker-interactive'")
    assert configured(SimpleNamespace(exa_api_key=None, exa_monthly_cap_usd=0, anthropic_api_key="k"), conn)["ready"] is False      # a stale beat counts for nothing


# ------------------------------------------------------------------ the redesigned pages: committee groups, emails, career years, connections
def test_people_are_grouped_by_buying_committee():
    from ri.api.profiles import committee_group, title_seniority
    assert committee_group("Chief Technology Officer") == "decision"
    assert committee_group("VP Engineering") == "decision"
    assert committee_group("Head of Platform", "Director / Head", "Engineering Leadership", "Technical sponsor candidate") == "technical"
    assert committee_group("Director, IT Procurement", "Director / Head") == "procurement"                     # procurement before seniority
    assert committee_group("Chief Procurement Officer", "Executive") == "procurement"
    assert committee_group("Head of Strategy", "Director / Head", None, "Technical influencer") == "influencer"
    assert committee_group("Head of Strategy", "Director / Head", None, "Technology sponsor / potential influencer") == "technical"      # a sponsor is not only an influencer
    assert committee_group("Head of Payments", "Director / Head", "Payments & digital") == "influencer"
    assert committee_group("Head of Delivery & PMO", None, "Engineering & delivery") == "technical"
    assert committee_group(None) == "influencer"
    assert title_seniority("Head of Engineering") == "Head / Director" and title_seniority("Analyst") is None


def test_person_profile_keeps_a_cited_summary_and_career_years():
    from datetime import datetime, timezone
    src = {"W1": {"url": "https://www.linkedin.com/in/ada-clarke", "title": "Ada Clarke - CTO - Kestrel Pay", "published": None, "purpose": "linkedin",
                  "text": "CTO at Kestrel Pay since 2023. Previously Head of Engineering at Northbridge Bank 2018-2023 and Lead Engineer at Fenwick 2014-2018."}}
    raw = {"summary": {"text": "CTO at Kestrel Pay, previously ran engineering at Northbridge Bank.", "sources": ["W1", "W9"]},
           "current_role": {"title": "CTO", "since": "2023", "source": "W1"},
           "previous_roles": [{"title": "Head of Engineering", "company": "Northbridge Bank", "from": "2018", "to": 2023, "source": "W1"},
                              {"title": "Lead Engineer", "company": "Fenwick", "period": "2014 - 2018", "source": "W1"},
                              {"title": "Intern", "company": "Old Co", "from": "around 2010", "to": "2031", "source": "W1"},
                              {"title": "Backwards", "company": "X", "from": "2020", "to": "2016", "source": "W1"}]}
    out, dropped = verify_person(raw, src, datetime(2026, 11, 25, tzinfo=timezone.utc))
    assert out["summary"]["text"].startswith("CTO at Kestrel Pay") and [s["source"] for s in out["summary"]["sources"]] == ["W1"]
    assert out["current_role"]["since_year"] == 2023 and out["current_role"]["since"] == "2023"
    years = {r["title"]: (r["from"], r["to"]) for r in out["previous_roles"]}
    assert years == {"Head of Engineering": (2018, 2023), "Lead Engineer": (2014, 2018), "Intern": (None, None), "Backwards": (None, None)}
    assert out["previous_roles"][0]["period"] == "2018-2023" and dropped == 0
    # a summary with no returned page, or with a phone number, is dropped
    out, dropped = verify_person({"summary": {"text": "Call +44 20 7946 0000", "sources": ["W1"]}}, src)
    assert out["summary"] is None and dropped == 1
    out, dropped = verify_person({"summary": {"text": "Runs engineering.", "sources": ["W7"]}}, src)
    assert out["summary"] is None and dropped == 1


def test_company_profile_angles_name_one_of_our_services():
    raw = {"how_we_help": [{"angle": "QA for the payouts rollout", "service": "qa", "sources": ["W2"]},
                           {"angle": "Engineers for the app", "service": "body_shopping", "sources": ["W1"]},
                           {"angle": "Data platform team", "service": ["ai_data"], "sources": ["W1"]}]}
    out, _ = verify_profile(raw, SRC)
    assert [h["service"] for h in out["how_we_help"]] == ["qa", None, None]


def test_every_email_counts_and_the_pages_connect(conn, env):
    c, h, o, p = env["c"], env["h"], env["o"], env["p"]
    oid = o["open"]
    nomail = person(conn, oid, "Eve Lund", "Director of IT Procurement")
    conn.commit()
    # the people list: "any" means has an email, whatever its verification; the old values still work
    r = c.get("/api/people?email=any", headers=h("bdm")).json()
    assert {x["name"] for x in r["items"]} == {"Ada Clarke", "Dan Nowak"} and r["counts"]["with_email"] == 2
    assert {x["name"] for x in c.get("/api/people?email=none", headers=h("bdm")).json()["items"]} == {"Eve Lund"}
    assert {x["name"] for x in c.get("/api/people?email=verified", headers=h("bdm")).json()["items"]} == {"Ada Clarke"}
    assert c.get("/api/people?email=maybe", headers=h("bdm")).status_code == 422
    # people at the account: grouped by buying committee, an address is an address
    people = c.get(f"/api/accounts/{oid}/people", headers=h("bdm"))
    by = {x["name"]: x for x in people.json()["items"]}
    assert "@kestrel.example" not in people.text
    assert (by["Ada Clarke"]["committee"], by["Dan Nowak"]["committee"], by["Eve Lund"]["committee"]) == ("decision", "influencer", "procurement")
    assert by["Dan Nowak"]["has_email"] is True and by["Eve Lund"]["has_email"] is False and by["Eve Lund"]["seniority"] == "Head / Director"
    # the person page links back to the company and its other people
    r = c.get(f"/api/people/{p['dan']}/profile", headers=h("bdm"))
    d = r.json()
    assert "@kestrel.example" not in r.text and d["person"]["has_email"] is True and d["person"]["seniority"] == "Head / Director"
    assert d["company"]["id"] == oid and d["company"]["employees"] == 1800 and d["company"]["signal"] is None
    assert {x["name"] for x in d["colleagues"]} == {"Ada Clarke", "Eve Lund"} and all(set(x) == {"id", "name", "title", "committee", "has_email", "seniority", "suppressed", "photo_url"} for x in d["colleagues"])
    assert nomail in {x["id"] for x in d["colleagues"]}


def test_research_answers_are_asked_for_as_structured_json(conn, monkeypatch):
    """The Ebury failure: long answers full of copied excerpts came back as broken JSON. The research call now sends the profile's
    schema as structured output; a model that refuses the schema gets one plain retry; a cut-off answer is said plainly."""
    import asyncio

    from ri import budget, usage
    from ri.config import Settings
    from ri.jobs import modelcall
    from ri.research import company_profile, person_profile
    from ri.sources import http as http_mod
    from ri.sources.base import SchemaDrift
    budget.set_cap(conn, "anthropic", "monthly", usage.period_now(), 1_000_000, "tokens")
    conn.commit()
    sent: list[dict] = []
    replies: list = []

    async def fake(client, method, url, **kw):
        sent.append(kw["json"])
        r = replies.pop(0)
        if isinstance(r, Exception):
            raise r
        return r

    monkeypatch.setattr(http_mod, "request_json", fake)
    st = Settings.from_env(require_auth=False)
    ok = {"content": [{"type": "text", "text": '{"about": {"text": "x", "sources": []}}'}], "stop_reason": "end_turn", "usage": {"input_tokens": 10, "output_tokens": 5}}
    call = modelcall.make_call(conn, st, org_id=None, operation="account_profile", key_prefix="t", models=["m1"], schema=company_profile.SCHEMA)
    replies.append(ok)
    text, *_ = asyncio.run(call("sys", "user"))
    assert company_profile.parse_json(text)["about"]["text"] == "x"
    assert sent[-1]["output_config"]["format"] == {"type": "json_schema", "schema": company_profile.SCHEMA}
    # every object in both schemas is strict: all fields required, nothing extra
    def strict(s):
        if s.get("type") == "object":
            assert s["additionalProperties"] is False and set(s["required"]) == set(s["properties"])
            for v in s["properties"].values():
                strict(v)
        if s.get("type") == "array":
            strict(s["items"])
    strict(company_profile.SCHEMA)
    strict(person_profile.SCHEMA)
    # a model that will not take the schema answers once without it
    replies.extend([SchemaDrift("unexpected status 400: output_config not supported", status=400), ok])
    asyncio.run(call("sys", "user"))
    assert "output_config" in sent[-2] and "output_config" not in sent[-1]
    # a cut-off answer is asked once more with more room; a second cut-off is named, and its reservation released
    replies.extend([{**ok, "stop_reason": "max_tokens"}, {**ok, "stop_reason": "max_tokens"}])
    with pytest.raises(ValueError, match="cut off"):
        asyncio.run(call("sys", "user"))
    assert [s["max_tokens"] for s in sent[-2:]] == [4000, modelcall.retry_limit(4000)]


def test_stray_escapes_between_items_are_ignored():
    from ri.research.company_profile import parse_json
    bad = '{"recent":[{"quote":"A Ebury lançou (SEPA Instant)"},\\n{"quote":"Ebury Bank listed"}]}'
    assert [x["quote"] for x in parse_json(bad)["recent"]] == ["A Ebury lançou (SEPA Instant)", "Ebury Bank listed"]


def test_research_skips_a_recent_people_search_and_everyone_found_can_be_added_or_dismissed_at_once(conn, env):
    c, cr, h, oid = env["c"], env["cr"], env["h"], env["o"]["open"]
    sid = str(conn.execute("insert into people_searches(organization_id, requested_by, status, found, finished_at) values (%s,'bdm@x','done',3,now()) returning id", (oid,)).fetchone()["id"])
    for name, url in (("Ann Lee", "https://www.linkedin.com/in/ann-lee"), ("Bo Ek", "https://www.linkedin.com/in/bo-ek"), ("Cy Ma", "https://www.linkedin.com/in/cy-ma")):
        conn.execute("insert into people_candidates(search_id, organization_id, name, title, linkedin_url, company_match, status, found_by) values (%s,%s,%s,'CTO',%s,'headline','found','bdm@x')",
                     (sid, oid, name, url))
    conn.commit()
    r = cr.post(f"/api/accounts/{oid}/research", headers=h("bdm"))
    assert r.status_code == 200 and r.json()["also"] == {"people": False, "vendors": True}      # people were found two minutes ago: not searched again
    assert c.post(f"/api/accounts/{oid}/people-candidates/add-all", headers=h("analyst")).status_code == 403
    assert c.post(f"/api/accounts/{oid}/people-candidates/everything", headers=h("bdm")).status_code == 422
    r = c.post(f"/api/accounts/{oid}/people-candidates/add-all", headers=h("bdm"))
    assert r.status_code == 200 and r.json() == {"added": 3, "failed": 0}
    assert {x["status"] for x in qa(conn, "select status from people_candidates where organization_id=%s", (oid,))} == {"added"}
    assert c.get(f"/api/accounts/{oid}/people-search", headers=h("bdm")).json()["items"] and not [
        i for i in c.get(f"/api/accounts/{oid}/people-search", headers=h("bdm")).json()["items"] if i["status"] == "found"]
    conn.execute("insert into people_candidates(search_id, organization_id, name, title, linkedin_url, company_match, status, found_by) values (%s,%s,'Di Ko','CIO','https://www.linkedin.com/in/di-ko','profile','found','bdm@x')", (sid, oid))
    conn.commit()
    assert c.post(f"/api/accounts/{oid}/people-candidates/dismiss-all", headers=h("bdm")).json() == {"dismissed": 1}
    assert q1(conn, "select status from people_candidates where name='Di Ko'")["status"] == "dismissed"
