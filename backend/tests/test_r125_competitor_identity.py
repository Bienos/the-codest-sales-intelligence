"""Competitor identity (migration 0124): each tracked firm links to its company in the company graph through the shared resolver. Registry
numbers link; a name alone never does; nothing is created; a person's decision sticks and can be undone; companies a person may not see are
never named; the shared read model carries counts only, for managers."""
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from ri import competitor_identity as ci
from ri import competitor_readmodel as rm
from ri import competitors as ct
from ri.api.app import create_app
from ri.api.auth import make_dev_token
from ri.config import Settings
from ri.db import Database

SECRET = "x" * 32
NOW = datetime(2026, 12, 1, 6, 0, tzinfo=timezone.utc)


def org(conn, name, domain=None, country=None, ids=()):
    oid = str(conn.execute("insert into organizations(display_name, canonical_domain, country_code) values (%s,%s,%s) returning id",
                           (name, domain, country)).fetchone()["id"])
    for scheme, juris, ident in ids:
        conn.execute("insert into organization_identifiers(organization_id, scheme, jurisdiction, identifier) values (%s,%s,%s,%s)", (oid, scheme, juris, ident))
    return oid


def link(conn, key):
    return conn.execute("select organization_id, link_status, link_reason, link_candidates, link_rejected, linked_by from competitors where key=%s",
                        (key,)).fetchone()


def test_identifiers_are_read_in_the_registry_form():
    assert ci.identifiers({"track": {"krs": ["435101", "0000762910"], "ukCompany": "13904248"}}) == [
        ("KRS", "PL", "0000435101"), ("KRS", "PL", "0000762910"), ("COMPANIES_HOUSE", "GB", "13904248")]
    assert ci.identifiers({"track": {"ukCompany": "sc123456"}}) == [("COMPANIES_HOUSE", "GB", "SC123456")]
    assert ci.identifiers({}) == [] and ci.domain_of("https://www.tsh.io/x") == "tsh.io" and ci.domain_of(None) is None


def test_a_registry_number_links_and_a_name_alone_never_does(conn):
    ct.load_seed(conn)
    tsh = org(conn, "TSH Sp. z o.o.", ids=[("KRS", "PL", "0000435101")])          # The Software House's KRS number, another display name
    ng = org(conn, "Netguru", domain="netguru.com", country="PL")                   # same name, same website
    org(conn, "10Clouds", country="PL")                                             # same name, no website: a person decides
    orgs_before = conn.execute("select count(*) n from organizations").fetchone()["n"]
    out = ci.link_all(conn, now=NOW)
    assert link(conn, "the-software-house")["organization_id"] and str(link(conn, "the-software-house")["organization_id"]) == tsh
    assert link(conn, "the-software-house")["link_reason"] == "registry_number" and link(conn, "the-software-house")["linked_by"] == "auto"
    assert str(link(conn, "netguru")["organization_id"]) == ng and link(conn, "netguru")["link_reason"] == "exact_name_and_website"
    r = link(conn, "10clouds")
    assert r["link_status"] == "review" and r["link_reason"] == "name_only" and r["organization_id"] is None and len(r["link_candidates"]) == 1
    assert out["linked"] == 2 and out["review"] == 1 and out["unlinked"] == 84 - 3              # 84 rivals; our own row is never linked
    assert conn.execute("select count(*) n from organizations").fetchone()["n"] == orgs_before        # nothing is ever created
    assert conn.execute("select count(*) n from audit_events where operation='competitor_identity_linked' and actor='system'").fetchone()["n"] == 2
    assert ci.link_all(conn, now=NOW)["linked"] == 0                              # linked firms are not looked at again


def test_contradictions_and_a_company_already_taken_wait_for_a_person(conn):
    ct.load_seed(conn)
    a = org(conn, "Miquido A", ids=[("KRS", "PL", "0000651969")])                   # Miquido's two KRS numbers in two companies
    b = org(conn, "Miquido B", ids=[("KRS", "PL", "0000762910")])
    ci.link_all(conn, now=NOW)
    r = link(conn, "miquido")
    assert r["link_status"] == "review" and r["link_reason"] == "contradictory_ids" and {str(x) for x in r["link_candidates"]} == {a, b}
    tsh = org(conn, "TSH", ids=[("KRS", "PL", "0000435101")])
    conn.execute("update competitors set organization_id=%s, link_status='linked', linked_by='p@x' where key='netguru'", (tsh,))   # a person's earlier link
    ci.link_all(conn, now=NOW, keys=["the-software-house"])
    r = link(conn, "the-software-house")
    assert r["link_status"] == "review" and r["link_reason"] == "company_linked_to_another_firm"   # one firm per company


def test_a_persons_decision_sticks_and_reset_undoes_it(conn):
    ct.load_seed(conn)
    wrong = org(conn, "10Clouds", country="PL")
    right = org(conn, "10Clouds Sp. z o.o.", country="PL")
    ci.link_all(conn, now=NOW)
    out = ci.decide(conn, "10clouds", action="reject", actor="ra@x")
    assert out["before"]["status"] == "review" and out["after"]["status"] == "rejected" and out["after"]["rejected"] == [wrong]
    ci.link_all(conn, now=NOW)
    assert link(conn, "10clouds")["link_status"] == "rejected"                    # a rejected company is never proposed again
    with pytest.raises(ci.IdentityError):
        ci.decide(conn, "10clouds", action="reject", actor="ra@x")               # nothing left to reject
    ci.decide(conn, "10clouds", action="link", actor="ra@x", organization_id=right)
    r = link(conn, "10clouds")
    assert r["link_status"] == "linked" and str(r["organization_id"]) == right and r["link_reason"] == "manual" and r["linked_by"] == "ra@x"
    with pytest.raises(ci.IdentityError):
        ci.decide(conn, "netguru", action="link", actor="ra@x", organization_id=right)          # already this firm's company
    with pytest.raises(KeyError):
        ci.decide(conn, "netguru", action="link", actor="ra@x", organization_id=wrong, scope="FALSE")   # a company the person may not see
    ci.decide(conn, "10clouds", action="reset", actor="ra@x")
    assert link(conn, "10clouds")["link_status"] == "unlinked" and link(conn, "10clouds")["link_rejected"] == []
    ci.link_all(conn, now=NOW)
    assert link(conn, "10clouds")["link_status"] == "review"                      # the automation looks again (it never links on a name)


def test_the_identity_view_names_only_companies_the_person_may_see(conn):
    ct.load_seed(conn)
    org(conn, "10Clouds", country="PL")
    ci.link_all(conn, now=NOW)
    seen = next(f for f in ci.queue(conn, "TRUE", [])["firms"] if f["key"] == "10clouds")
    assert seen["candidates"][0]["name"] == "10Clouds" and seen["hiddenCandidates"] == 0
    hidden = ci.queue(conn, "FALSE", [], status="review")
    assert [f["key"] for f in hidden["firms"]] == ["10clouds"] and hidden["firms"][0]["candidates"] == [] and hidden["firms"][0]["hiddenCandidates"] == 1
    assert hidden["counts"]["review"] == 1


def test_a_company_a_rival_links_to_is_kept_by_the_identity_cleanup(conn):
    from ri.identity.review import _drop_created_org
    ct.load_seed(conn)
    oid = org(conn, "Netguru", domain="netguru.com", country="PL")
    ci.link_all(conn, now=NOW)
    assert _drop_created_org(conn, oid) is False
    assert conn.execute("select 1 from organizations where id=%s", (oid,)).fetchone()


def test_the_daily_check_runs_the_identity_pass_without_a_network_call(conn):
    from ri import competitor_watch as cw
    ct.load_seed(conn)
    org(conn, "TSH", ids=[("KRS", "PL", "0000435101")])

    def no_network(url):
        raise AssertionError("identity must not fetch")
    out = cw.run_check(conn, "identity", fetch=no_network, now=NOW)
    assert out["links"]["linked"] == 1 and "identity" in cw.CHECK_ORDER


# ------------------------------------------------------------------ the API and the shared read model
def _user(conn, email, role):
    conn.execute("insert into users(email, display_name, role, team) values (%s,%s,%s,'t1')", (email, email.split("@")[0], role))


@pytest.fixture()
def api(conn, db_url):
    ct.load_seed(conn)
    for email, role in (("ra@x", "research_analyst"), ("bdm@x", "bdm"), ("mkt@x", "marketing")):
        _user(conn, email, role)
    conn.commit()
    db = Database(db_url, max_size=4)
    app = create_app(Settings(env="development", auth_mode="dev", dev_auth_secret=SECRET), db=db)
    yield TestClient(app), (lambda who: {"Authorization": f"Bearer {make_dev_token(SECRET, who + '@x')}"})
    db.close()


def test_api_identity_access_decisions_and_audit(api, conn):
    c, h = api
    wrong = org(conn, "10Clouds", country="PL")
    right = org(conn, "Ten Clouds Poland", country="PL")
    conn.commit()
    ci.link_all(conn, now=NOW)
    for who in ("bdm", "mkt"):                                                    # identity decisions are for people who manage identity
        assert c.get("/api/competitors/identity", headers=h(who)).status_code == 403
        assert c.post("/api/competitors/10clouds/identity", json={"action": "reset"}, headers=h(who)).status_code == 403
    q = c.get("/api/competitors/identity?status=review", headers=h("ra")).json()
    assert [f["key"] for f in q["firms"]] == ["10clouds"] and q["firms"][0]["candidates"][0]["id"] == wrong
    assert c.post("/api/competitors/10clouds/identity", json={"action": "link"}, headers=h("ra")).status_code == 422
    assert c.post("/api/competitors/10clouds/identity", json={"action": "link", "organization_id": "not-a-uuid"}, headers=h("ra")).status_code == 422
    assert c.post("/api/competitors/nope/identity", json={"action": "reset"}, headers=h("ra")).status_code == 404
    assert c.post("/api/competitors/10clouds/identity", json={"action": "link", "organization_id": "00000000-0000-0000-0000-000000000000"},
                  headers=h("ra")).status_code == 404
    r = c.post("/api/competitors/10clouds/identity", json={"action": "link", "organization_id": right}, headers=h("ra"))
    assert r.status_code == 200 and r.json()["status"] == "linked" and r.json()["organization_id"] == right
    assert c.post("/api/competitors/netguru/identity", json={"action": "link", "organization_id": right}, headers=h("ra")).status_code == 409
    a = conn.execute("select actor, detail from audit_events where operation='competitor_identity_link' and record_id='10clouds'").fetchone()
    assert a["actor"] == "ra@x" and a["detail"]["organization_id"] == right


def test_the_shared_read_model_has_link_counts_for_managers_only(api, conn):
    c, h = api
    org(conn, "TSH", ids=[("KRS", "PL", "0000435101")])
    conn.commit()
    ci.link_all(conn, now=NOW)
    rm.rebuild(conn)
    assert c.get("/api/competitors/overview", headers=h("mkt")).json()["overview"]["identity"]["linked"] == 1
    body = c.get("/api/competitors/overview", headers=h("bdm")).json()
    assert "identity" not in body["overview"]
    page = c.get("/api/competitors/list?limit=200", headers=h("bdm")).json()
    assert all("identity" not in i and "organization" not in str(i) for i in page["items"])     # which rival is in our graph is not shared
