"""UK Companies House (sources/companies_house.py): confident company matching, technology-leader titles, the officers read becoming a MAN-01
signal through the normal ingest path, the day's allowance and the rate window, and the 30-day pause after a search that found nothing.
Nothing here reaches Companies House: every call goes to a mock transport. Company and person names are invented."""
import asyncio
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from ri.db import q1, qa
from ri.ingest.pipeline import run_source
from ri.ingest.process import process_run
from ri.signals.baseline import import_baseline
from ri.signals.persist import judge_date_windows, sync_rule_versions
from ri.sources import companies_house as ch
from ri.sources.base import AuthError
from ri.sources.registry import seed_registry

NOW = datetime.now(timezone.utc).replace(microsecond=0)      # the signal rules judge against the clock, so the dates are relative to today


def day(n: int) -> str:
    return (NOW - timedelta(days=n)).date().isoformat()


# ------------------------------------------------------------------ titles
@pytest.mark.parametrize("title, role", [
    ("Chief Technology Officer", "cto"), ("CTO", "cto"), ("Group CTO", "cto"), ("CTO & Co-Founder", "cto"), ("Technology Director", "cto"),
    ("Director of Technology", "cto"), ("Chief Operating and Technology Officer", "cto"), ("Chief Product and Technology Officer", "cto"),
    ("Chief Information Officer", "cio"), ("Chief Digital Officer", "cio"), ("Chief Data Officer", "cio"), ("CDO", "cio"), ("CDIO", "cio"),
    ("Chief Digital & Information Officer", "cio"), ("IT Director", "cio"), ("Head of IT", "cio"),
    ("Engineering Director", "head_engineering"), ("Director of Engineering", "head_engineering"), ("VP Engineering", "head_engineering"),
    ("Head of Platform", "head_platform"), ("Head of Payments Technology", "head_payments"),
])
def test_technology_and_digital_leaders_are_recognised(title, role):
    assert ch.leader_role(title) == role


@pytest.mark.parametrize("title", [
    "Chief Financial Officer", "Technical Accountant", "Chief Investment Officer", "CIO", "Chief Operating Officer", "Company Director", "Director",
    "Chief Information Security Officer", "Head of IT Security", "Technical Director", "Chief Risk and Data Officer", "Marketing Data Director",
    "Digital Marketing Director", "Software Engineer", "Banker", "Finance Director", "", None,
])
def test_other_occupations_are_not_technology_leaders(title):
    assert ch.leader_role(title) is None


# ------------------------------------------------------------------ matching
def test_names_compare_without_the_legal_form_but_keep_other_words():
    assert ch.norm_name("The Example Bank PLC") == ch.norm_name("Example Bank Limited") == "example bank"
    assert ch.norm_name("J.P. Morgan & Co Ltd") == "jp morgan and co"
    assert ch.norm_name("Example Bank Holdings Limited") != ch.norm_name("Example Bank")
    assert ch.norm_name("Example Bank (UK) Ltd") == "example bank uk"


def _choose(names, items, domain=None, profiles=None):
    read = []

    async def profile(n):
        read.append(n)
        return (profiles or {}).get(n)
    return asyncio.run(ch.choose(names, domain, items, profile)), read


def test_only_one_active_company_with_the_same_name_is_a_confident_match():
    res, read = _choose(["Synthetic Thames Bank"], [
        {"title": "SYNTHETIC THAMES BANK LIMITED", "company_number": "01234567", "company_status": "active"},
        {"title": "SYNTHETIC THAMES BANK HOLDINGS LIMITED", "company_number": "07654321", "company_status": "active"},
        {"title": "SYNTHETIC THAMES BANK PLC", "company_number": "00000001", "company_status": "dissolved"}])
    assert res["status"] == "matched" and res["number"] == "01234567" and res["basis"] == "exact_name" and read == []


def test_unconfident_results_are_never_matched():
    near, _ = _choose(["Synthetic Thames Bank"], [{"title": "SYNTHETIC THAMES BANKING GROUP LIMITED", "company_number": "1", "company_status": "active"}])
    assert near["status"] == "no_match" and near["basis"] == "no_exact_name"
    gone, _ = _choose(["Synthetic Thames Bank"], [{"title": "SYNTHETIC THAMES BANK LIMITED", "company_number": "1", "company_status": "dissolved"}])
    assert gone["status"] == "no_match" and gone["basis"] == "not_active"
    two = [{"title": "SYNTHETIC THAMES BANK LIMITED", "company_number": "1", "company_status": "active"},
           {"title": "SYNTHETIC THAMES BANK PLC", "company_number": "2", "company_status": "active"}]
    tie, read = _choose(["Synthetic Thames Bank"], two, domain="thamesbank.example")
    assert tie["status"] == "ambiguous" and read == ["1", "2"]                         # profiles read, neither shows the website: no guess
    shown, _ = _choose(["Synthetic Thames Bank"], two, domain="www.thamesbank.example", profiles={"2": {"links": {"website": "https://thamesbank.example"}}})
    assert shown["status"] == "matched" and shown["number"] == "2" and shown["basis"] == "exact_name_and_website"
    legal, _ = _choose(["Thames", "Synthetic Thames Bank PLC"], two[:1])                # the legal name counts as one of the account's names
    assert legal["status"] == "matched"


# ------------------------------------------------------------------ the connector against a mock Companies House
class FakeHouse:
    """Answers like Companies House for a few invented companies and records every call."""

    def __init__(self, search=None, officers=None, profiles=None):
        self.search, self.officers, self.profiles = search or {}, officers or {}, profiles or {}
        self.calls: list[str] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(request.url.path)
        assert request.url.host == "api.company-information.service.gov.uk"
        assert request.headers["Authorization"].startswith("Basic ")
        p = request.url.path
        if p == "/search/companies":
            return httpx.Response(200, json={"items": self.search.get(request.url.params["q"], [])})
        if p.endswith("/officers"):
            n = p.split("/")[2]
            if n not in self.officers:
                return httpx.Response(404, json={"errors": [{"error": "company-profile-not-found"}]})
            items = self.officers[n]
            return httpx.Response(200, json={"items": items, "total_results": len(items)})
        n = p.split("/")[2]
        return httpx.Response(200, json=self.profiles[n]) if n in self.profiles else httpx.Response(404, json={})


def officer(name, occupation, appointed_days, *, resigned=False, oid=None):
    return {"name": name, "occupation": occupation, "officer_role": "director", "appointed_on": day(appointed_days),
            **({"resigned_on": day(1)} if resigned else {}), "links": {"officer": {"appointments": f"/officers/{oid or name.split(',')[0].lower()}/appointments"}}}


@pytest.fixture()
def setup(conn):
    import_baseline(conn); sync_rule_versions(conn); seed_registry(conn)
    conn.execute("UPDATE sources SET status='active' WHERE source_id=%s", (ch.SOURCE_ID,))
    conn.commit()
    return conn


def account(conn, name, *, country="GB", domain=None, legal=None):
    return str(conn.execute(
        "insert into organizations(display_name, legal_name, canonical_domain, country_code, segment, entity_type, company_ownership, in_master_list, list_eligibility) "
        "values (%s,%s,%s,%s,'Banking','company','private',true,'Eligible') returning id",
        (name, legal, domain or f"{name.lower().replace(' ', '')}.example", country)).fetchone()["id"])


def connector(conn, house, *, at=None, daily=1000, key="test-key"):
    return ch.CompaniesHouseConnector(httpx.AsyncClient(transport=httpx.MockTransport(house)), key, conn, daily_requests=daily,
                                      window=ch.RateWindow(10_000, 300), now_fn=lambda: at or NOW)


def fetch(c):
    return asyncio.run(c.fetch(None, 100))


THAMES = [{"title": "SYNTHETIC THAMES BANK LIMITED", "company_number": "01234567", "company_status": "active"}]


def test_a_new_cto_filed_at_companies_house_becomes_a_verified_man_01_signal(setup):
    conn = setup
    org = account(conn, "Synthetic Thames Bank")
    account(conn, "Synthetic Fjord Bank", country="NO")                        # not a UK account: never searched
    house = FakeHouse(search={"Synthetic Thames Bank": THAMES}, officers={"01234567": [
        officer("DOE, Jane", "Chief Technology Officer", 45, oid="jane"),
        officer("ROE, Richard", "Chief Financial Officer", 40),                  # not technology
        officer("POE, Edgar", "Chief Information Officer", 200),                # appointed too long ago
        officer("LOE, Lisa", "IT Director", 50, resigned=True),                  # already gone
        officer("MOE, Max", "Company Director", 20)]})
    conn.commit()
    c = connector(conn, house)
    first = run_source(conn, c)
    assert first.status == "success" and first.new == 0 and house.calls == ["/search/companies"]       # first run: the match
    link = q1(conn, "select * from companies_house_links where organization_id=%s", (org,))
    assert link["status"] == "matched" and link["company_number"] == "01234567" and link["basis"] == "exact_name"
    assert q1(conn, "select identifier from organization_identifiers where organization_id=%s and scheme='COMPANIES_HOUSE'", (org,))["identifier"] == "01234567"

    res = run_source(conn, c)                                                   # second run: the officers
    out = process_run(conn, res)
    conn.commit()
    assert res.status == "success" and res.new == 1 and out["events_created"] == 1 and out["signals"] == 1
    ev = q1(conn, "select * from events where event_type='technology_leader_appointed'")
    a = ev["attrs"]
    assert str(ev["subject_org_id"]) == org and ev["verification_status"] == "verified" and ev["proven"]
    assert (a["leader_role"], a["leader_start_date"], a["leader_title"], a["source_tier"]) == ("cto", day(45), "Chief Technology Officer", "S1")
    assert a["company_number"] == "01234567" and a["authoritative_url"] == ch.OFFICERS_PAGE.format(n="01234567") and a["summary_pl_checked"]
    sig = qa(conn, "select * from signals where organization_id=%s", (org,))
    assert [s["rule_id"] for s in sig] == ["MAN-01"] and sig[0]["verification_status"] == "verified" and sig[0]["status"] == "active"
    assert sig[0]["expires_at"].date() == (NOW - timedelta(days=45) + timedelta(days=120)).date()
    doc = q1(conn, "select * from source_documents where source_id=%s", (ch.SOURCE_ID,))
    assert doc["content_text"] is None and doc["raw_meta"]["officer"]["name"] == "DOE, Jane"
    assert q1(conn, "select sum(units) n from provider_usage where provider='companies_house'")["n"] == 2

    again = run_source(conn, connector(conn, house, at=NOW + timedelta(days=8)))      # read again a week later: nothing new, nothing doubled
    assert again.new == 0 and process_run(conn, again)["events_created"] == 0
    assert q1(conn, "select count(*) n from signals")["n"] == 1


def test_an_appointment_too_new_for_man_01_gets_its_signal_on_day_30(setup):
    conn = setup
    org = account(conn, "Synthetic Thames Bank")
    house = FakeHouse(search={"Synthetic Thames Bank": THAMES}, officers={"01234567": [officer("DOE, Jane", "Chief Digital Officer", 10)]})
    conn.commit()
    c = connector(conn, house)
    run_source(conn, c)
    out = process_run(conn, run_source(conn, c))
    conn.commit()
    assert out["events_created"] == 1 and out["signals"] == 0                  # day 10: MAN-01 counts from day 30
    assert judge_date_windows(conn, NOW + timedelta(days=5))["events_judged"] == 0
    got = judge_date_windows(conn, NOW + timedelta(days=21))                    # day 31
    assert got == {"events_judged": 1, "signals_made": 1, "more": 0}
    assert [s["rule_id"] for s in qa(conn, "select rule_id from signals where organization_id=%s", (org,))] == ["MAN-01"]
    assert judge_date_windows(conn, NOW + timedelta(days=22))["events_judged"] == 0       # judged once


def test_a_search_without_a_confident_match_is_not_repeated_for_30_days(setup):
    conn = setup
    org = account(conn, "Synthetic Thames Bank")
    house = FakeHouse(search={"Synthetic Thames Bank": [{"title": "SYNTHETIC THAMES BANKING GROUP LIMITED", "company_number": "9", "company_status": "active"}]})
    conn.commit()
    fetch(connector(conn, house))
    assert q1(conn, "select status, basis from companies_house_links where organization_id=%s", (org,)) == {"status": "no_match", "basis": "no_exact_name"}
    fetch(connector(conn, house, at=NOW + timedelta(days=29)))
    assert house.calls == ["/search/companies"]
    fetch(connector(conn, house, at=NOW + timedelta(days=31)))
    assert house.calls == ["/search/companies"] * 2


def test_each_run_spends_only_its_share_of_the_day_and_never_past_the_daily_cap(setup):
    conn = setup
    for i in range(6):
        account(conn, f"Synthetic Bank {i}")
    house = FakeHouse()
    conn.commit()
    assert ch.run_allowance(conn, NOW, 48) == 2                                 # 48 a day over 24 hourly runs
    c = connector(conn, house, daily=48)
    fetch(c)
    assert len(house.calls) == 2 and c.last["stopped"] == "allowance" and c.last["requests"] == 2
    assert ch.used_today(conn, NOW) == 2
    conn.execute("insert into provider_usage(at, period, provider, operation, units, unit) values (%s,%s,'companies_house','x',45,'requests')",
                 (NOW, NOW.strftime("%Y-%m")))
    assert ch.run_allowance(conn, NOW, 48) == 1
    fetch(connector(conn, house, daily=48))
    assert len(house.calls) == 3 and ch.run_allowance(conn, NOW, 48) == 0
    fetch(connector(conn, house, daily=48))
    assert len(house.calls) == 3                                                # the day's cap is reached: no call at all


def test_the_rate_window_waits_instead_of_passing_the_limit():
    clock = [0.0]
    waits: list[float] = []

    async def sleep(s):
        waits.append(s)
        clock[0] += s
    w = ch.RateWindow(3, 10, clock=lambda: clock[0], sleep=sleep)

    async def go():
        for _ in range(4):
            await w.wait()
            clock[0] += 1
    asyncio.run(go())
    assert waits == [7.0]                                                       # the 4th call waits until the 1st leaves the 10-second window
    assert ch.RATE_MAX <= 600 and ch.RATE_WINDOW_S == 300                        # inside Companies House's 600 per 5 minutes


def test_without_a_key_nothing_is_called_and_the_source_says_why(setup):
    conn = setup
    account(conn, "Synthetic Thames Bank")
    house = FakeHouse(search={"Synthetic Thames Bank": THAMES})
    conn.commit()
    c = connector(conn, house, key=None)
    hc = asyncio.run(c.health_check())
    assert not hc.ok and hc.error_class == "auth" and "COMPANIES_HOUSE_API_KEY" in hc.detail
    with pytest.raises(AuthError):
        fetch(c)
    res = run_source(conn, c)
    assert res.status == "failed" and res.error_class == "auth" and house.calls == []
    from ri.sources.factory import build_connector
    assert isinstance(build_connector(conn, ch.SOURCE_ID), ch.CompaniesHouseConnector)


def test_a_known_number_needs_no_search_and_a_number_is_never_given_to_two_accounts(setup):
    conn = setup
    known = account(conn, "Synthetic Known Bank")
    conn.execute("insert into organization_identifiers(organization_id, scheme, jurisdiction, identifier) values (%s,'COMPANIES_HOUSE','GB','01234567')", (known,))
    twin = account(conn, "Synthetic Thames Bank")
    house = FakeHouse(search={"Synthetic Thames Bank": THAMES})
    conn.commit()
    fetch(connector(conn, house))
    assert q1(conn, "select status, basis, company_number from companies_house_links where organization_id=%s", (known,)) == \
        {"status": "matched", "basis": "identifier", "company_number": "01234567"}
    t = q1(conn, "select * from companies_house_links where organization_id=%s", (twin,))
    assert t["status"] == "ambiguous" and t["basis"] == "number_on_another_account" and t["company_number"] is None
    assert house.calls == ["/search/companies"]


def test_a_paused_source_is_not_read_and_the_registry_runs_it_hourly(setup):
    conn = setup
    src = q1(conn, "select * from sources where source_id=%s", (ch.SOURCE_ID,))
    assert src["poll_interval_s"] == 3600 and src["signal_rule_ids"] == ["MAN-01"] and src["credential_ref"] == "COMPANIES_HOUSE_API_KEY"
    conn.execute("UPDATE sources SET status='paused' WHERE source_id=%s", (ch.SOURCE_ID,))
    account(conn, "Synthetic Thames Bank")
    house = FakeHouse(search={"Synthetic Thames Bank": THAMES})
    conn.commit()
    res = run_source(conn, connector(conn, house))
    assert res.status == "skipped" and house.calls == []
