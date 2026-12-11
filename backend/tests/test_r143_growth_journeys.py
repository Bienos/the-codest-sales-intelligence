"""11 Dec 2026 (CI v3 Phase 6.5): growth journeys from filed accounts only.

A path is full-year revenue from valid standalone filings of a firm's main company (its own year and the year before as printed). A class
needs two years between first and last; cohorts are by starting band per currency and keep the firms that did not grow. Moves inside the
window are listed beside the path. Nothing from estimates; no network."""
import secrets
from datetime import date, datetime, timezone

from test_r65_competitors import api  # noqa: F401  (fixture)

from ri import competitors as ct
from ri import growth_journeys as gj

NOW = datetime(2026, 12, 11, tzinfo=timezone.utc)


def _entity(conn, key, reg, jur="PL"):
    return conn.execute("INSERT INTO competitor_legal_entities(competitor_key, jurisdiction, registry_id, role, source, added_by) "
                        "VALUES (%s,%s,%s,'main','manual','t') RETURNING id", (key, jur, reg)).fetchone()["id"]


def _filing(conn, ent, year, current, prior=None, *, cur="PLN", status="valid", scope="standalone"):
    fid = conn.execute("INSERT INTO competitor_filings(entity_id, period_start, period_end, full_year, scope, layout, standard, currency, unit_scale, "
                       "source_kind, doc_sha256, status, added_by) VALUES (%s,%s,%s,true,%s,'t','t',%s,1,'upload',%s,%s,'t') RETURNING id",
                       (ent, date(year, 1, 1), date(year, 12, 31), scope, cur, secrets.token_hex(32), status)).fetchone()["id"]
    for col, y, v in (("current", year, current), ("prior", year - 1, prior)):
        if v is not None:
            conn.execute("INSERT INTO competitor_financials(filing_id, metric, col, period_start, period_end, value, amount, unit, ref) "
                         "VALUES (%s,'revenue',%s,%s,%s,%s,%s,%s,'t')", (fid, col, date(y, 1, 1), date(y, 12, 31), v, v, cur))
    return fid


def _move(conn, key, when, headline, status="confirmed"):
    conn.execute("INSERT INTO competitor_moves(competitor_key, happened_on, move_type, headline, source_url, grade, impact, status, added_by) "
                 "VALUES (%s,%s,'market',%s,'https://example.com/m','official',1,%s,'t')", (key, when, headline, status))


def _seed(conn):
    ct.load_seed(conn)
    a = _entity(conn, "netguru", "0000990001")
    _filing(conn, a, 2021, 8_000_000, 6_000_000)
    _filing(conn, a, 2023, 20_000_000, 15_000_000)
    _filing(conn, a, 2024, 99_000_000, status="review")                   # not accepted: not on the path
    _filing(conn, a, 2024, 90_000_000, scope="consolidated")              # another scope: never mixed in
    b = _entity(conn, "neontri", "0000990002")
    _filing(conn, b, 2021, 9_200_000)
    _filing(conn, b, 2022, 9_400_000)
    _filing(conn, b, 2023, 9_000_000, 9_500_000)                          # prints 2022 differently: restated
    c = _entity(conn, "software-mind", "0000990003")
    _filing(conn, c, 2024, 300_000_000, 280_000_000)                      # two years only: no class
    d = _entity(conn, "stx-next", "12345678", "GB")
    _filing(conn, d, 2018, 5_000_000, cur="GBP")
    _filing(conn, d, 2020, 3_000_000, cur="GBP")                          # shrank, and nothing read since: stale
    _move(conn, "netguru", "2022-05", "Opens an office in Berlin")
    _move(conn, "netguru", "2019", "Before the window")
    _move(conn, "netguru", "2022-07", "Only suggested", status="candidate")


def test_paths_classes_and_cohorts(conn):
    _seed(conn)
    d = gj.journeys(conn, now=NOW)
    f = {r["key"]: r for r in d["firms"]}
    assert f["netguru"]["class"] == "grew" and f["netguru"]["cagr"] == 49.4 and f["netguru"]["yearsRead"] == 4 and f["netguru"]["years"] == 3 and f["netguru"]["startBand"] == "under 10m"
    assert f["netguru"]["endAmount"] == "20000000.00"                    # the review and consolidated filings are left out
    assert f["neontri"]["class"] == "flat" and f["neontri"]["from"] == "2021-12-31"
    assert f["software-mind"]["class"] is None and "fewer than 2 years" in f["software-mind"]["why"]
    assert f["stx-next"]["class"] == "shrank" and f["stx-next"]["stale"] is True and f["stx-next"]["currency"] == "GBP"
    pln = next(c for c in d["cohorts"] if c["currency"] == "PLN" and c["band"] == "under 10m")
    assert [x["key"] for x in pln["grew"]] == ["netguru"] and [x["key"] for x in pln["flat"]] == ["neontri"] and pln["shrank"] == []
    cov = d["coverage"]
    assert cov["withCompany"] >= 4 and (cov["withFiling"], cov["withSeries"], cov["withTrajectory"]) == (4, 4, 3)


def test_one_journey_lists_moves_inside_the_window_and_restatements(conn):
    _seed(conn)
    j = gj.journey(conn, "netguru", now=NOW)
    assert [m["headline"] for m in j["timeline"]] == ["Opens an office in Berlin"]      # outside the window and unconfirmed are left out
    assert [p["periodEnd"] for p in j["points"]] == ["2020-12-31", "2021-12-31", "2022-12-31", "2023-12-31"]
    assert j["points"][0]["basis"].startswith("the year before")
    n = gj.journey(conn, "neontri", now=NOW)
    y22 = next(p for p in n["points"] if p["periodEnd"] == "2022-12-31")
    assert y22["amount"] == "9400000.00" and y22["restatedTo"] == "9500000.00" and y22["basis"] == "its own statement"
    none = gj.journey(conn, "miquido", now=NOW)
    assert none["points"] == [] and none["class"] is None and none["timeline"] == []
    assert gj.journey(conn, "nobody", now=NOW) is None


def test_api_journeys(api, conn):
    c, auth = api
    r = c.get("/api/competitors/journeys", headers=auth("bdm"))
    assert r.status_code == 200 and r.json()["version"] == gj.VERSION and r.json()["cohorts"] == []
    assert c.get("/api/competitors/neontri/journey", headers=auth("mkt")).json()["why"] == "no full year of filed accounts read"
    us = conn.execute("SELECT key FROM competitors WHERE is_us").fetchone()["key"]
    assert c.get(f"/api/competitors/{us}/journey", headers=auth("bdm")).status_code == 404       # our own figures are not shown here
    assert c.get("/api/competitors/journeys", headers=auth("comp")).status_code == 403
