"""Competitor discovery, first slice (ri/competitor_discovery.py): firms we do not track, found in what we already hold, checked on their own
homepage for free, and promoted into the tracker only by a person and only below the universe limit. All names and sites are made up."""
import json
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from ri import competitor_discovery as cd
from ri import competitor_watch as cw
from ri import competitors as ct
from ri.api.app import create_app
from ri.api.auth import make_dev_token
from ri.config import Settings
from ri.db import Database

NOW = datetime(2026, 12, 9, 9, 0, tzinfo=timezone.utc)
SECRET = "x" * 32
SERVICES = "<html><head><title>Orbitwave</title><script>var x='free trial';</script></head><body><h1>Custom software development</h1>" \
           "<p>We provide dedicated development teams from our nearshore centres.</p></body></html>"
ONE_HINT = "<html><body><p>Software house from Gdańsk.</p></body></html>"
PRODUCT = "<html><body><p>The analytics platform. Start your free trial. Custom software for nobody.</p></body></html>"
NOTHING = "<html><body><p>Fresh bread every morning.</p></body></html>"


def _org(conn, name, domain=None):
    return conn.execute("INSERT INTO organizations(display_name, canonical_domain) VALUES (%s,%s) RETURNING id", (name, domain)).fetchone()["id"]


def _seed_sources(conn, tracked_name):
    bank = _org(conn, "Example Bank")
    sup = _org(conn, "Orbitwave Sp. z o.o.", "orbitwave.example.pl")
    conn.execute("INSERT INTO supplier_edges(supplier_name, supplier_org_id, buyer_org_id, supplier_role, scope_text, relation) VALUES "
                 "('Orbitwave', %s, %s, 'si', 'mobile banking rebuild', 'contracted'), ('Corebank Platform', NULL, %s, 'vendor', 'core system', 'contracted'), "
                 "(%s, NULL, %s, 'partner', 'QA', 'mentioned')", (sup, bank, bank, tracked_name, bank))
    content = {"vendors": [
        {"name": "Kestrel Engineering", "category": "engineering_partner", "relationship": "current",
         "evidence": [{"by": "vendor", "source_url": "https://www.kestrel-eng.example.de/cases/bank", "quote": "Kestrel built the bank's app"}]},
        {"name": "Stormlight Integrators", "category": "system_integrator", "relationship": "current",
         "evidence": [{"by": "press", "source_url": "https://news.example.com/a", "quote": "Stormlight leads the integration"}]},
        {"name": "Ledger Cloud", "category": "core_platform", "evidence": [{"by": "vendor", "source_url": "https://ledger.example.com/x", "quote": "q"}]},
    ]}
    conn.execute("INSERT INTO account_vendor_intel(organization_id, requested_by, status, content, finished_at) VALUES (%s,'test','done',%s,now())",
                 (bank, json.dumps(content)))
    for i, (w, n) in enumerate((("Fjordbyte AS", 2), ("Once Only Ltd", 1))):
        for j in range(n):
            conn.execute("INSERT INTO awarded_contracts(notice_id, buyer_name, winners, winner_country, awarded_on, end_basis, relevant, official_url) "
                         "VALUES (%s,'Agency',%s,'NO',%s,'assumed',true,'https://notices.example.eu/n')", (f"n{i}{j}", [w], f"2026-0{j + 1}-01"))


def test_harvest_finds_new_firms_once_and_knows_the_ones_we_track(conn):
    ct.load_seed(conn)
    tracked = next(c for c in cw.tracked(conn) if c["tier"] == 1)
    _seed_sources(conn, tracked["name"])
    first = cd.harvest(conn, NOW)
    again = cd.harvest(conn, NOW + timedelta(days=1))
    rows = {r["name"]: r for r in conn.execute("SELECT * FROM competitor_candidates").fetchall()}
    assert set(rows) == {"Orbitwave", "Kestrel Engineering", "Stormlight Integrators", "Fjordbyte AS", tracked["name"]}   # no product vendors, no one-off winner
    assert rows["Orbitwave"]["domain"] == "orbitwave.example.pl"                                   # from its own company record
    assert rows["Kestrel Engineering"]["domain"] == "kestrel-eng.example.de"                      # from a page it wrote itself
    assert rows["Stormlight Integrators"]["domain"] is None and rows["Stormlight Integrators"]["reason"] == "no_website"   # a press page is not its site
    assert rows["Fjordbyte AS"]["country"] == "NO" and rows["Fjordbyte AS"]["domain"] is None
    assert rows[tracked["name"]]["status"] == "known" and rows[tracked["name"]]["competitor_key"] == tracked["key"]
    assert first["new"] == 5 and again["new"] == 0 and again["seen"] == again["sightings"]           # every sighting recorded once
    n = conn.execute("SELECT count(*) AS n FROM competitor_candidate_sightings").fetchone()["n"]
    cd.harvest(conn, NOW + timedelta(days=2))
    assert conn.execute("SELECT count(*) AS n FROM competitor_candidate_sightings").fetchone()["n"] == n


def test_homepage_check_quotes_what_it_found_and_never_counts_scripts():
    got = cd.read_page(cd.page_text(SERVICES))
    assert got["verdict"] == "qualified" and {h["label"] for h in got["service"]} >= {"custom software", "dedicated teams", "nearshore or offshore"}
    assert got["other"] == [] and all("Custom software" in h["quote"] or "dedicated" in h["quote"] or "nearshore" in h["quote"] for h in got["service"])
    assert cd.read_page(cd.page_text(ONE_HINT))["verdict"] == "review"
    product = cd.read_page(cd.page_text(PRODUCT))
    assert product["verdict"] == "review" and product["other"][0]["label"] == "product vendor"             # mixed: a person decides
    nothing = cd.read_page(cd.page_text(NOTHING))
    assert nothing["verdict"] == "rejected" and nothing["reason"] == "no_services_evidence"


def test_qualify_reads_due_sites_outside_transactions_and_retries_the_silent_ones(conn):
    ct.load_seed(conn)
    _seed_sources(conn, "Nobody Tracked")
    cd.harvest(conn, NOW)
    conn.execute("INSERT INTO competitor_candidates(name, name_key, domain) VALUES ('Quiet Site','quietsite','quiet.example.com'), ('Bakery','bakery','bakery.example.com')")
    conn.commit()
    pages = {"https://orbitwave.example.pl/": SERVICES, "https://kestrel-eng.example.de/": ONE_HINT, "https://bakery.example.com/": NOTHING}

    def fetch(url):
        assert conn.info.transaction_status.name == "IDLE"                                        # nothing held open while a site answers
        if url not in pages:
            raise TimeoutError(url)
        return pages[url]
    guarded = cw.guarded(conn, fetch)
    out = cd.qualify(conn, guarded, NOW)
    st = {r["name"]: r for r in conn.execute("SELECT * FROM competitor_candidates").fetchall()}
    assert out["checked"] == 4 and (st["Orbitwave"]["status"], st["Kestrel Engineering"]["status"], st["Bakery"]["status"]) == ("qualified", "review", "rejected")
    assert st["Orbitwave"]["check_result"]["service"] and st["Bakery"]["revisit_at"] == NOW + timedelta(days=cd.REVISIT_DAYS)
    assert st["Quiet Site"]["status"] == "new" and st["Quiet Site"]["reason"] == "not_answering" and st["Quiet Site"]["attempts"] == 1
    assert st["Stormlight Integrators"]["checked_at"] is None                                       # no website: waits for a person
    for i in range(1, cd.MAX_ATTEMPTS):
        cd.qualify(conn, guarded, NOW + timedelta(days=cd.RETRY_DAYS * i))
    q = conn.execute("SELECT status, reason FROM competitor_candidates WHERE name='Quiet Site'").fetchone()
    assert (q["status"], q["reason"]) == ("rejected", "unreachable")
    assert cd.qualify(conn, guarded, NOW + timedelta(days=400))["checked"] == 1                     # only the bakery comes back, after its revisit date


def test_a_person_promotes_within_the_limit_and_rejections_stick(conn, monkeypatch):
    ct.load_seed(conn)
    _seed_sources(conn, "Nobody Tracked")
    cd.harvest(conn, NOW)
    ids = {r["name"]: r["id"] for r in conn.execute("SELECT id, name FROM competitor_candidates").fetchall()}
    with pytest.raises(cd.Refused) as e:
        cd.promote(conn, ids["Stormlight Integrators"], actor="a@x")
    assert e.value.status == 422                                                                      # no website yet
    cd.decide(conn, ids["Stormlight Integrators"], action="website", actor="a@x", website="https://www.stormlight.example.co.uk/about")
    assert conn.execute("SELECT domain, status FROM competitor_candidates WHERE id=%s", (ids["Stormlight Integrators"],)).fetchone() == \
        {"domain": "stormlight.example.co.uk", "status": "new"}
    n = cd.universe(conn)
    monkeypatch.setenv("RI_COMPETITOR_UNIVERSE_MAX", str(n))
    with pytest.raises(cd.Refused) as e:
        cd.promote(conn, ids["Orbitwave"], actor="a@x")
    assert e.value.status == 409 and "limit" in e.value.message
    monkeypatch.setenv("RI_COMPETITOR_UNIVERSE_MAX", str(n + 1))
    out = cd.promote(conn, ids["Orbitwave"], actor="a@x")
    assert out == {"key": "orbitwave", "name": "Orbitwave", "origin": "PL"}                           # origin from the .pl site
    row = conn.execute("SELECT name, origin, profile FROM competitors WHERE key='orbitwave'").fetchone()
    assert row["origin"] == "PL" and row["profile"]["url"] == "https://orbitwave.example.pl/"
    assert cd.universe(conn) == n + 1
    with pytest.raises(cd.Refused):
        cd.promote(conn, ids["Orbitwave"], actor="a@x")                                               # already promoted
    cd.harvest(conn, NOW + timedelta(days=1))                                                         # seen again: stays promoted
    assert conn.execute("SELECT status FROM competitor_candidates WHERE id=%s", (ids["Orbitwave"],)).fetchone()["status"] == "promoted"
    cd.decide(conn, ids["Kestrel Engineering"], action="reject", actor="a@x", reason="a product studio, not services")
    conn.commit()
    cd.qualify(conn, cw.guarded(conn, lambda u: SERVICES), NOW + timedelta(days=400))
    k = conn.execute("SELECT status, reason FROM competitor_candidates WHERE id=%s", (ids["Kestrel Engineering"],)).fetchone()
    assert k == {"status": "rejected", "reason": "a product studio, not services"}                    # a person's rejection is not undone
    with pytest.raises(cd.Refused):
        cd.decide(conn, ids["Fjordbyte AS"], action="reject", actor="a@x", reason="")


def test_the_daily_check_runs_discovery_and_can_be_switched_off(conn, monkeypatch):
    ct.load_seed(conn)
    _seed_sources(conn, "Nobody Tracked")
    conn.commit()
    out = cw.run_check(conn, "discovery", fetch=lambda u: SERVICES, now=NOW)
    assert out["new_candidates"] == 5 and out["pages_checked"] == 2 and out["pages_qualified"] == 2
    monkeypatch.setenv("RI_COMPETITOR_DISCOVERY", "off")
    assert cw.run_check(conn, "discovery", fetch=lambda u: SERVICES, now=NOW)["skipped"] == "off"


# ------------------------------------------------------------------ the API
@pytest.fixture()
def api(conn, db_url):
    ct.load_seed(conn)
    _seed_sources(conn, "Nobody Tracked")
    cd.harvest(conn, NOW)
    for email, role in (("bdm@x", "bdm"), ("mkt@x", "marketing")):
        conn.execute("insert into users(email, display_name, role, team) values (%s,%s,%s,'t1')", (email, email.split("@")[0], role))
    conn.commit()
    db = Database(db_url, max_size=4)
    app = create_app(Settings(env="development", auth_mode="dev", dev_auth_secret=SECRET), db=db)
    yield TestClient(app), (lambda who: {"Authorization": f"Bearer {make_dev_token(SECRET, who + '@x')}"})
    db.close()


def test_api_lists_decides_promotes_and_audits(api, conn):
    c, h = api
    assert c.get("/api/competitors/candidates", headers=h("bdm")).status_code == 403
    d = c.get("/api/competitors/candidates", headers=h("mkt")).json()
    assert d["counts"]["new"] == 5 and d["total"] == 5 and d["universe"]["max"] == 250 and d["enabled"] is True
    by = {i["name"]: i for i in d["items"]}
    assert by["Orbitwave"]["sources"] == ["supplier_edges"] and by["Orbitwave"]["sightings"][0]["excerpt"] == "systems integrator at Example Bank: mobile banking rebuild"
    assert {y["source"]: y["firms"] for y in d["yield"]} == {"supplier_edges": 2, "vendor_intel": 2, "awards": 1}
    assert c.post(f"/api/competitors/candidates/{by['Fjordbyte AS']['id']}/promote", json={}, headers=h("mkt")).status_code == 422
    r = c.post(f"/api/competitors/candidates/{by['Orbitwave']['id']}/promote", json={"name": "Orbitwave"}, headers=h("mkt"))
    assert r.status_code == 200 and r.json()["key"] == "orbitwave"
    assert c.post(f"/api/competitors/candidates/{by['Kestrel Engineering']['id']}", json={"action": "reject", "reason": "no"}, headers=h("mkt")).status_code == 422
    assert c.post(f"/api/competitors/candidates/{by['Kestrel Engineering']['id']}", json={"action": "reject", "reason": "staffing only"},
                  headers=h("mkt")).status_code == 200
    ops = {r["operation"] for r in conn.execute("SELECT operation FROM audit_events WHERE actor='mkt@x'").fetchall()}
    assert {"competitor_added", "competitor_candidate_reject"} <= ops
    assert c.get("/api/competitors/candidates?status=rejected", headers=h("mkt")).json()["items"][0]["name"] == "Kestrel Engineering"
    assert c.get("/api/competitors/candidates?status=bogus", headers=h("mkt")).status_code == 422
