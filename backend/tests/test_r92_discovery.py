"""Findings are matched to our accounts first; then new companies with buying signals are found, researched and qualified by themselves.
No network: company facts is never called here, its result is written to the rows directly."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from ri.db import jb
from ri.events.store import add_claim, store_event
from ri.events.verify import verify_event
from ri.geo import domain_country, infer_country, places_named
from ri.identity import account_match as am
from ri.identity.discovery import Limits, gate, icp_group, judge, promote_candidates, qualify_candidates
from ri.target_market import target_sql
from test_r29_buying_signals import event, world  # noqa: F401  (pytest fixture)

NOW = datetime.now(timezone.utc)

# ------------------------------------------------------------------------------------------------ the market of a finding (pure)


def test_the_market_comes_from_what_the_finding_holds_in_order_of_trust():
    assert infer_country(attrs={"country": "SE"}, summary="A London fintech") == ("SE", "core", "attrs.country")
    assert infer_country(attrs={"website": "https://acme.co.uk/about"}) == ("GB", "core", "domain")
    assert infer_country(domains=["acme.com"], summary="The Warsaw-based lender raised money") == ("PL", "core", "summary")
    assert infer_country(subject_name="Acme Bank Lithuania", summary="It opened in London") == ("LT", "secondary", "name")
    assert infer_country(summary="A bank in Germany and France picked a vendor") == (None, None, "")      # two countries: not sure
    assert infer_country(summary="A bank picked a vendor", source_countries=["NO"]) == ("NO", "core", "source")
    assert infer_country(summary="A bank picked a vendor", language="pl") == ("PL", "core", "language")
    assert infer_country(summary="A bank picked a vendor", language="de") == (None, "core", "language")       # DACH, country unknown
    assert infer_country(summary="Nigerian fintech raises seed round") == ("NG", "other", "summary")
    assert infer_country(summary="A fintech raised money") == (None, None, "")
    assert domain_country("bank.pl") == "PL" and domain_country("bank.io") is None and domain_country("") is None
    assert places_named("offices in Zürich and Geneva") == {"CH"}


def test_an_unknown_company_finding_gets_its_market_from_its_summary(conn):
    cid = add_claim(conn, subject="Fjordpay AS", predicate="raised", obj={}, doc_id=None, anchor="Fjordpay raised", kind="quote", anchor_verified=True)
    eid, _ = store_event(conn, event_type="funding_announced", subject_name="Fjordpay AS", subject_org_id=None,
                         summary="The Oslo payments start-up Fjordpay raised NOK 80m to build its platform", attrs={}, key_parts=("fjord",),
                         event_at=NOW - timedelta(days=2), pub_at=NOW - timedelta(days=2), claim_ids=[cid], document_ids=[])
    verify_event(conn, eid)
    row = conn.execute("select market_country, market_tier, lane from events where id=%s", (eid,)).fetchone()
    assert (row["market_country"], row["market_tier"], row["lane"]) == ("NO", "core", "private")


# ------------------------------------------------------------------------------------------------ our accounts first (pure)
ACCOUNTS = [("Lloyds Banking Group", "GB"), ("Nationwide Building Society", "GB"), ("Starling Bank", "GB"), ("Danske Bank", "DK"),
            ("Deutsche Bank AG", "DE"), ("BarmeniaGothaer Group", "DE"), ("Provinzial Konzern", "DE"), ("HYPO NOE Landesbank", "AT"),
            ("PayPal", "US"), ("Resurs Bank", "SE"), ("Finanz Informatik", "DE"), ("Planet", "GB"), ("NatWest", "GB"), ("Revolut", "GB"),
            ("Generali Deutschland", "DE"), ("Generali Österreich", "AT"), ("Generali (Schweiz)", "CH"), ("Asseco Poland", "PL"),
            ("Asseco International", "SK"), ("Shine", "FR")]
POSITIVES = [("Lloyds", None, "Lloyds Banking Group"), ("Nationwide", None, "Nationwide Building Society"), ("Starling", "GB", "Starling Bank"),
             ("Danske Bank Group", None, "Danske Bank"), ("Deutsche Bank Private Bank", "DE", "Deutsche Bank AG"),
             ("BarmeniaGothaer AG", None, "BarmeniaGothaer Group"), ("Provinzial Group", None, "Provinzial Konzern"),
             ("HYPO NOE Landesbank für Niederösterreich und Wien AG", "AT", "HYPO NOE Landesbank"), ("PayPal Holdings, Inc.", None, "PayPal"),
             ("Resurs Bank Aktiebolag", None, "Resurs Bank"), ("Finanz Informatik GmbH und Co KG", None, "Finanz Informatik"),
             ("Generali", "AT", "Generali Österreich"), ("Planet", "GB", "Planet")]
NEGATIVES = [("Planet Pay", None, "none"), ("NatWest and Sainsbury's", None, "none"), ("Revolut Bank New Zealand", None, "none"),
             ("Revolut Bank UAB", None, "none"), ("Generali", None, "review"), ("Asseco", None, "review"), ("Planet", None, "none"),
             ("Shine", "GB", "none"), ("Lloyd", None, "none")]


@pytest.fixture()
def idx():
    i = am.Index()
    for n, (name, country) in enumerate(ACCOUNTS):
        i.add(am.Account(str(n), name, country, None), [name])
    return i


def test_our_accounts_written_another_way_are_recognised(idx):
    for name, country, account in POSITIVES:
        m = am.match(name, idx, country=country)
        assert m.action == "link" and idx.accounts[m.org_id].name == account, (name, m)


def test_common_words_joint_items_foreign_subsidiaries_and_ambiguous_names_are_not_guessed(idx):
    for name, country, action in NEGATIVES:
        assert am.match(name, idx, country=country).action == action, name
    assert am.match("Shine", idx, country="FR").action == "link"            # a common word with the same country is enough
    assert am.match("Revolut Bank UAB", idx, country="GB").action == "link"  # the finding is in one of our markets: the group's account


def test_names_compare_without_legal_forms_group_words_and_accents():
    assert am.key("PayPal Holdings, Inc.") == am.key("PayPal") == ("paypal",)
    assert am.key("Provinzial Konzern") == am.key("Provinzial Group")
    assert am.key("Bank Polska Kasa Opieki S.A.") == ("bank", "polska", "kasa", "opieki")
    assert am.is_joint("NatWest and Sainsbury's") and not am.is_joint("Finanz Informatik GmbH & Co. KG")


# ------------------------------------------------------------------------------------------------ our accounts first (database)
def _org(conn, name, country, *, listed=True, domain=None):
    return str(conn.execute("insert into organizations(display_name, country_code, canonical_domain, in_master_list, list_eligibility) values (%s,%s,%s,%s,%s) returning id",
                            (name, country, domain, listed, "Eligible" if listed else None)).fetchone()["id"])


def _finding(conn, name, summary, *, etype="vendor_selected", attrs=None, days_ago=3, source_country=None):
    cid = add_claim(conn, subject=name, predicate="p", obj={}, doc_id=None, anchor=summary[:60], kind="quote", anchor_verified=True)
    eid, _ = store_event(conn, event_type=etype, subject_name=name, subject_org_id=None, summary=summary, attrs=attrs or {}, key_parts=(summary,),
                         event_at=NOW - timedelta(days=days_ago), pub_at=NOW - timedelta(days=days_ago), claim_ids=[cid], document_ids=[])
    if source_country:
        conn.execute("insert into sources(source_id, display_name, source_tier, source_type, source_family, provider, countries, collection_method, status) "
                     "values (%s,'T','S2','news','vendor','T',%s,'feed','active') on conflict do nothing", (f"s-{source_country}", [source_country]))
        did = conn.execute("insert into source_documents(source_id, external_id, version_key, title) values (%s,%s,'v','t') returning id",
                           (f"s-{source_country}", summary)).fetchone()["id"]
        conn.execute("insert into event_documents(event_id, document_id) values (%s,%s)", (eid, did))
    verify_event(conn, eid)
    return eid


def test_the_backfill_links_findings_to_our_accounts_and_sends_ambiguous_names_to_review(conn):
    lloyds = _org(conn, "Lloyds Banking Group", "GB")
    for n, c in (("Generali Deutschland", "DE"), ("Generali Österreich", "AT"), ("Planet", "GB")):
        _org(conn, n, c)
    e1 = _finding(conn, "Lloyds", "Lloyds selected a vendor for its payments platform")
    e2 = _finding(conn, "Lloyds", "Lloyds announced a cloud programme with named systems", etype="programme_announced")
    g = _finding(conn, "Generali", "Generali selected a vendor for claims")
    p = _finding(conn, "Planet Pay", "Planet Pay launched a card product", etype="product_launch")
    out = am.run(conn, now=NOW)
    assert out == {"names": 3, "linked": 2, "reviews": 1}
    rows = {str(r["id"]): r for r in conn.execute("select id, subject_org_id, verification_status from events").fetchall()}
    assert str(rows[e1]["subject_org_id"]) == lloyds and str(rows[e2]["subject_org_id"]) == lloyds
    assert rows[e1]["verification_status"] == "verified"                   # judged again as if it had matched on arrival
    assert rows[g]["subject_org_id"] is None and rows[p]["subject_org_id"] is None
    assert conn.execute("select 1 from organization_aliases where organization_id=%s and alias='Lloyds'", (lloyds,)).fetchone()
    review = conn.execute("select * from identity_reviews").fetchone()
    assert review["raw_company_name"] == "Generali" and review["features"]["kind"] == "event_subject" and len(review["candidate_org_ids"]) == 2
    assert am.run(conn, now=NOW)["names"] == 0                            # each finding is looked at once per version
    # a decision on the review (a person's or the automatic matcher's) links the findings
    from ri.identity.review import apply_decision
    target = str(review["candidate_org_ids"][0])
    res = apply_decision(conn, str(review["id"]), "link", actor="tester", organization_id=target)
    assert res["applied"]["events_linked"] == 1
    assert str(conn.execute("select subject_org_id from events where id=%s", (g,)).fetchone()["subject_org_id"]) == target


# ------------------------------------------------------------------------------------------------ the candidate gate
def test_the_gate_takes_private_financial_companies_from_signal_kinds_in_our_markets_or_unknown_ones():
    assert gate("Fjordpay Payments AS", event_type="funding_announced", role=None, tier="unknown")[0]
    assert gate("Nordlys Bank ASA", event_type="technology_leader_appointed", role=None, tier="core")[2] == "banks"
    assert gate("Acme Ltd", event_type="product_launch", role="fintech", tier="secondary")[2] == "payments"
    assert gate("Acme Ltd", event_type="product_launch", role=None, tier="core")[0] is False                # nothing says it is financial
    assert gate("Acme Ltd", event_type="programme_announced", role=None, tier="core", attrs={"programme_domain": "core_banking"})[2] == "banks"
    assert gate("Mumbai Bank Ltd", event_type="funding_announced", role="bank", tier="other")[1] == "outside our markets"
    assert gate("Nordlys Bank ASA", event_type="job_closed", role="bank", tier="core")[0] is False          # no active rule needs it
    assert gate("Stadt Syntheticburg", event_type="vendor_selected", role="bank", tier="core")[0] is False
    assert gate("Bundesbank", event_type="vendor_selected", role="bank", tier="core")[0] is False           # a central bank is not a buyer for us
    assert gate("Acme Integrators Bank Solutions", event_type="vendor_selected", role="si", tier="core")[0] is False
    assert icp_group("Allianz Versicherungs AG") == "insurers" and icp_group("Techniker Krankenkasse", role="bank") is None


def test_a_finding_about_an_unknown_bank_becomes_a_candidate_with_its_findings_linked_and_our_accounts_are_never_duplicated(conn):
    lloyds = _org(conn, "Lloyds Banking Group", "GB")
    a = _finding(conn, "Nordlys Bank ASA", "Nordlys Bank ASA appointed a new CTO", etype="technology_leader_appointed", attrs={"role_of_subject": "bank"})
    b = _finding(conn, "Nordlys Bank ASA", "Nordlys Bank ASA selected a core banking vendor", attrs={"role_of_subject": "bank"})
    lf = _finding(conn, "Lloyds", "Lloyds launched a new savings product", etype="product_launch", attrs={"role_of_subject": "bank"})
    _finding(conn, "Gemeinde Syntheticdorf", "Gemeinde Syntheticdorf selected a vendor")
    out = promote_candidates(conn, now=NOW)
    assert out["created"] == 1 and out["linked_to_accounts"] == 1
    cand = conn.execute("select c.*, o.display_name from new_company_candidates c join organizations o on o.id=c.organization_id").fetchone()
    assert cand["display_name"] == "Nordlys Bank ASA" and cand["origin"] == "discovery" and cand["sector_group"] == "banks"
    assert cand["checks"]["found_by_event"] in (a, b) and cand["status"] == "pending_qualification"
    linked = {str(r["subject_org_id"]) for r in conn.execute("select subject_org_id from events where id = any(%s::uuid[])", ([a, b],)).fetchall()}
    assert linked == {str(cand["organization_id"])}
    assert str(conn.execute("select subject_org_id from events where id=%s", (lf,)).fetchone()["subject_org_id"]) == lloyds
    assert promote_candidates(conn, now=NOW)["created"] == 0                  # each finding is judged once


def test_new_companies_wait_while_the_check_of_our_own_accounts_is_behind(conn):
    _finding(conn, "Nordlys Bank ASA", "Nordlys Bank ASA appointed a new CTO", etype="technology_leader_appointed")
    conn.execute("insert into scheduler_lanes(lane, last_run_at, last_result) values ('scan_rotation', now(), %s)",
                 (jb({"sprint_left": 400, "queued_today": 20}),))
    assert promote_candidates(conn, now=NOW) == {"created": 0, "linked_to_accounts": 0, "events_linked": 0, "rejected": 0, "review": 0,
                                                  "held_by": "account_work_behind"}
    conn.execute("update scheduler_lanes set last_result=%s", (jb({"sprint_left": 0, "queued_today": 20}),))
    assert promote_candidates(conn, now=NOW)["created"] == 1
    assert promote_candidates(conn, now=NOW, limits=Limits(per_day=1))["held_by"] == "daily_limit"


# ------------------------------------------------------------------------------------------------ qualification
def _row(**kw):
    base = {"name": "Nordlys Bank ASA", "entity_type": "company", "company_ownership": "private", "segment": "Retail banking", "country_code": "NO",
            "employees_estimate": 800, "facts_checked_at": NOW, "created_at": NOW - timedelta(days=3)}
    return {**base, **kw}


def test_a_candidate_qualifies_only_on_confirmed_facts_and_a_verified_signal():
    j = lambda r, sig=True: judge(r, has_signal=sig, now=NOW, min_staff=50)[:2]      # noqa: E731
    assert j(_row()) == ("qualified", None)
    assert j(_row(employees_estimate=None)) == ("qualified", None)                     # size unknown is fine
    assert j(_row(), sig=False) == ("waiting", "no_verified_signal")
    assert j(_row(created_at=NOW - timedelta(days=200)), sig=False) == ("rejected", "no_signal")
    assert j(_row(facts_checked_at=None)) == ("waiting", "waiting_for_facts")
    assert j(_row(segment="Software consulting")) == ("rejected", "seller")         # a software house sells what we sell
    assert j(_row(name="Nordlys Tele ASA", segment="Telecommunications")) == ("rejected", "not_icp")
    assert j(_row(country_code="IN")) == ("rejected", "outside_markets")
    # the ICP map's markets: the US is a backup pool and the rest of Europe is outside the main markets; a person decides, never the platform
    assert j(_row(country_code="US", employees_estimate=5000)) == ("waiting", "backup_market")
    assert j(_row(country_code="FR")) == ("waiting", "outside_main_markets")
    assert j(_row(country_code="PL")) == ("qualified", None)                          # Poland: banks only
    assert j(_row(country_code="PL", name="Kraków Shop Sp. z o.o.", segment="E-commerce")) == ("waiting", "outside_main_markets")
    assert j(_row(employees_estimate=12)) == ("rejected", "too_small")
    assert j(_row(employees_estimate=450)) == ("rejected", "too_small")              # the ICP size rule: more than 500 staff
    assert j(_row(company_ownership="state_owned")) == ("rejected", "state_owned")
    assert j(_row(country_code=None)) == ("waiting", "country_unknown")
    assert j(_row(country_code=None, created_at=NOW - timedelta(days=60))) == ("rejected", "country_unknown")
    assert j(_row(name="Acme Ltd", segment=None)) == ("waiting", "sector_unknown")
    assert j(_row(segment=None)) == ("qualified", None)                                # "Bank" in the name is enough


def test_a_qualified_candidate_is_a_target_account_joins_the_page_check_and_a_rejection_keeps_its_reason(conn):
    from ri.sources.scan_rotation import targets
    _finding(conn, "Nordlys Bank ASA", "Nordlys Bank ASA appointed a new CTO", etype="technology_leader_appointed")
    _finding(conn, "Tiny Pay Ltd", "Tiny Pay Ltd raised a seed round to build its app", etype="funding_announced", attrs={"role_of_subject": "fintech"})
    promote_candidates(conn, now=NOW)
    ids = {r["display_name"]: str(r["id"]) for r in conn.execute("select o.id, o.display_name from organizations o join new_company_candidates c on c.organization_id=o.id")}
    assert set(ids) == {"Nordlys Bank ASA", "Tiny Pay Ltd"}
    # company facts (Exa) found these; written directly here (no network in tests)
    conn.execute("update organizations set country_code='NO', segment='Retail banking', employees_estimate=900, canonical_domain='nordlys.no', "
                 "company_ownership='private', facts_checked_at=now() where id=%s", (ids["Nordlys Bank ASA"],))
    conn.execute("update organizations set country_code='GB', segment='Payments', employees_estimate=8, facts_checked_at=now() where id=%s", (ids["Tiny Pay Ltd"],))
    ev = conn.execute("select id from events where subject_org_id=%s limit 1", (ids["Nordlys Bank ASA"],)).fetchone()["id"]
    conn.execute("insert into signals(event_id, rule_id, rule_version, organization_id, strength, demand_tier, verification_status, effective_from, expires_at, reason_code) "
                 "values (%s,'MAN-01','1',%s,2,'D3','verified',now(),now()+interval '90 days','r')", (ev, ids["Nordlys Bank ASA"]))
    conn.execute("update events set verification_status='verified' where id=%s", (ev,))
    assert qualify_candidates(conn, now=NOW) == {"qualified": 1, "rejected": 1, "waiting": 0}
    c = {r["organization_id"]: r for r in conn.execute("select * from new_company_candidates").fetchall()}
    assert c[__import__("uuid").UUID(ids["Nordlys Bank ASA"])]["decided_by"] == "system:auto-qualify"
    small = c[__import__("uuid").UUID(ids["Tiny Pay Ltd"])]
    assert small["status"] == "rejected" and small["reason"] == "too_small" and "too small" in small["icp_note"]
    targets_now = {str(r["id"]) for r in conn.execute(f"select o.id from organizations o where {target_sql('o')}").fetchall()}
    assert targets_now == {ids["Nordlys Bank ASA"]}
    assert [str(r["organization_id"]) for r in targets(conn)] == [ids["Nordlys Bank ASA"]]        # the rotating check of every target's pages
    # a person can still remove it
    conn.execute("update new_company_candidates set status='rejected' where organization_id=%s", (ids["Nordlys Bank ASA"],))
    assert not conn.execute(f"select 1 from organizations o where {target_sql('o')}").fetchone()


def test_company_facts_looks_at_our_own_accounts_before_new_companies_and_caps_them(conn, monkeypatch):
    from ri.research.company_facts import due
    review = str(conn.execute("insert into organizations(display_name, list_eligibility, segment) values ('Review Bank','Review','Banking') returning id").fetchone()["id"])
    for n in ("Nordlys Bank ASA", "Fjellheim Sparebank", "Vestkyst Kreditt Bank"):
        _finding(conn, n, f"{n} appointed a new CTO", etype="technology_leader_appointed")
    promote_candidates(conn, now=NOW)
    monkeypatch.setenv("RI_DISCOVERY_FACTS_PER_DAY", "2")
    rows = due(conn, 10)
    assert rows[0]["id"] == review and len(rows) == 3 and all(r["tier"] == 4 for r in rows[1:])
    conn.execute("insert into scheduler_lanes(lane, last_run_at, last_result) values ('scan_rotation', now(), %s)", (jb({"sprint_left": 400}),))
    assert [r["id"] for r in due(conn, 10)] == [review]                    # our own accounts are behind: new companies wait


# ------------------------------------------------------------------------------------------------ visible on Buying signals
def test_a_company_found_in_the_news_is_marked_new_on_buying_signals_and_can_be_filtered(conn, world):  # noqa: F811
    c, h = world["c"], world["h"]
    oid = str(conn.execute("insert into organizations(display_name, country_code, segment, canonical_domain) values "
                           "('Nordlys Pay','NO','Payments','nordlyspay.example') returning id").fetchone()["id"])
    conn.execute("insert into new_company_candidates(organization_id, origin, status, decided_by) values (%s,'discovery','qualified','system:auto-qualify')", (oid,))
    event(conn, oid, "Nordlys Pay", "funding", days=4)
    conn.commit()
    body = c.get("/api/buying-signals", headers=h("bdm")).json()
    found = {x["organization"]["name"]: x["organization"]["discovered_at"] for x in body["companies"]}
    assert found["Nordlys Pay"] and found["Kestrel Pay"] is None and body["totals"]["discovered"] == 1
    only = c.get("/api/buying-signals?discovered=30", headers=h("bdm")).json()
    assert [x["organization"]["name"] for x in only["companies"]] == ["Nordlys Pay"] and only["discovered"] == 30
    assert c.get("/api/buying-signals?discovered=31", headers=h("bdm")).status_code == 422
