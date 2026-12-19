"""One search across everything: public tenders, awarded contracts, competitors and their confirmed moves, live buying signals and people,
next to accounts and events. Scope and permissions are those of the pages each hit opens. Names and notices are invented."""
from datetime import datetime, timedelta, timezone

from test_r3_opportunity import env  # noqa: F401  (fixture)
from test_r4_api import world  # noqa: F401  (fixture)

NOW = datetime.now(timezone.utc)


def _groups(c, h, who, q, **kw):
    r = c.get("/api/search", params={"q": q, **kw}, headers=h(who))
    assert r.status_code == 200, r.text
    return {g["key"]: g["items"] for g in r.json()["groups"]}


def _tender(conn, notice, title, buyer, *, status="open", days=20, org=None, source="procurement-ted"):
    return str(conn.execute(
        "INSERT INTO procurement_notices(source_id, notice_id, buyer_name, buyer_org_id, title, country, published_at, deadline_at, status, official_url) "
        "VALUES (%s,%s,%s,%s,%s,'POL',%s,%s,%s,%s) RETURNING id",
        (source, notice, buyer, org, title, NOW - timedelta(days=3), NOW + timedelta(days=days), status, f"https://example.invalid/{notice}")).fetchone()["id"])


def test_tenders_are_found_open_first_and_a_superseded_notice_is_never_listed(world):
    c, h = world["c"], world["h"]
    with world["app"].state.db.tx() as conn:
        open_id = _tender(conn, "T-1", "Core platform modernisation services", "Gmina Przykład")
        _tender(conn, "T-2", "Core platform modernisation services (old)", "Gmina Przykład", status="expired", days=-30)
        _tender(conn, "T-3", "Core platform modernisation services (correction)", "Gmina Przykład", status="superseded")
    items = _groups(c, h, "bdm", "modernisation")["tenders"]
    assert [i["title"] for i in items] == ["Core platform modernisation services", "Core platform modernisation services (old)"]
    assert items[0]["link"] == f"/tenders?notice={open_id}" and "open until" in items[0]["meta"] and "Gmina Przykład" in items[0]["meta"]
    assert _groups(c, h, "bdm", "T-1")["tenders"][0]["title"] == "Core platform modernisation services"          # by notice number
    assert "tenders" not in _groups(c, h, "bdm", "correction")                                                    # superseded: never


def test_a_tender_at_an_account_the_seller_may_not_see_is_left_out(world):
    c, h, env_ = world["c"], world["h"], world["env"]
    with world["app"].state.db.tx() as conn:
        _tender(conn, "T-9", "Payments hub rebuild", "Example Bank", org=env_["bank"])
        conn.execute("UPDATE crm_organizations SET owner_id=666 WHERE organization_id=%s", (env_["bank"],))      # another seller's account
    assert "tenders" not in _groups(c, h, "bdm", "payments hub")
    assert _groups(c, h, "bdm2", "payments hub")["tenders"][0]["title"] == "Payments hub rebuild"
    assert _groups(c, h, "analyst", "payments hub")["tenders"]                                                    # analysts see every account


def test_awards_competitors_moves_and_people_are_found_with_links_to_their_records(world):
    c, h, env_ = world["c"], world["h"], world["env"]
    from ri import competitors as ct
    with world["app"].state.db.tx() as conn:
        conn.execute("INSERT INTO awarded_contracts(notice_id, buyer_name, buyer_country, title, cpv, winners, awarded_on, end_basis, relevant, official_url) "
                     "VALUES ('A-1','Ministry of Examples','PL','Case management system development',ARRAY['72000000'],ARRAY['Vendor Alpha sp. z o.o.'],%s,'assumed',true,'https://example.invalid/a1')",
                     (NOW.date(),))
        conn.execute("INSERT INTO awarded_contracts(notice_id, buyer_name, buyer_country, title, cpv, winners, awarded_on, end_basis, relevant) "
                     "VALUES ('A-2','Ministry of Examples','PL','Case management licences',ARRAY['48000000'],ARRAY['Vendor Beta'],%s,'assumed',false)", (NOW.date(),))
        ct.load_seed(conn)
        key = conn.execute("SELECT key FROM competitors WHERE NOT is_us AND retired_at IS NULL ORDER BY key LIMIT 1").fetchone()["key"]
        name = conn.execute("SELECT name FROM competitors WHERE key=%s", (key,)).fetchone()["name"]
        conn.execute("INSERT INTO competitor_moves(competitor_key, happened_on, move_type, headline, source_url, grade, impact, status, added_by) "
                     "VALUES (%s,'2026-12-10','offer','Launches a quantum payments squad','https://example.invalid/m','official',1,'confirmed','test')", (key,))
        conn.execute("INSERT INTO competitor_moves(competitor_key, happened_on, move_type, headline, source_url, grade, impact, status, added_by) "
                     "VALUES (%s,'2026-12-11','offer','Launches a quantum lending squad','https://example.invalid/m2','official',1,'candidate','test')", (key,))
    g = _groups(c, h, "bdm", "case management")
    assert [i["title"] for i in g["awards"]] == ["Case management system development"] and "won by Vendor Alpha" in g["awards"][0]["meta"]
    assert g["awards"][0]["url"] == "https://example.invalid/a1"                                                  # the relevant award only; its notice opens
    g = _groups(c, h, "bdm", "quantum squad")
    assert [i["title"] for i in g["moves"]] == ["Launches a quantum payments squad"]                              # a candidate is not a published move
    assert g["moves"][0]["link"] == f"/competitors/rival/{key}?tab=moves"
    assert _groups(c, h, "bdm", name.split()[0])["competitors"][0]["link"] == f"/competitors/rival/{key}"
    person = _groups(c, h, "bdm", "buyer one")["people"][0]
    assert person["title"] == "Buyer One" and person["link"].startswith("/people/") and "Example Bank" in person["meta"] and env_["bank"]


def test_search_respects_permissions_and_hides_suppressed_people(world):
    c, h = world["c"], world["h"]
    with world["app"].state.db.tx() as conn:
        _tender(conn, "T-5", "Open data portal build", "Gmina Przykład")
        conn.execute("UPDATE people SET suppressed=true WHERE full_name='Buyer One'")
    g = _groups(c, h, "bdm", "buyer one")
    assert "people" not in g                                                                                      # suppressed: never offered for contact
    mkt = c.get("/api/search?q=portal", headers=h("mkt"))
    assert mkt.status_code == 403                                                                                  # marketing reads none of these


def test_live_signals_are_searchable_and_events_open_their_account(world):
    c, h, env_ = world["c"], world["h"], world["env"]
    g = _groups(c, h, "analyst", "Example Bank")
    assert g["accounts"] and g["accounts"][0]["link"] == f"/accounts/{env_['bank']}"
    for ev in g.get("events", []):
        assert ev["link"].startswith("/accounts/") or ev["link"].startswith("/feed?q=")                           # never the retired explorer page


def test_a_misspelt_name_offers_the_close_names_when_nothing_matches(world):
    c, h, env_ = world["c"], world["h"], world["env"]
    r = c.get("/api/search", params={"q": "Exampel Bank"}, headers=h("analyst")).json()
    keys = [g["key"] for g in r["groups"]]
    assert "accounts" not in keys and "similar" in keys
    similar = next(g for g in r["groups"] if g["key"] == "similar")
    assert any(i["link"] == f"/accounts/{env_['bank']}" for i in similar["items"])
    assert not any(g["key"] == "similar" for g in c.get("/api/search", params={"q": "Example Bank"}, headers=h("analyst")).json()["groups"])
