"""11 Dec 2026 (CI v3 Phase 6.4): demand against supply by sector and market, and white-space hypotheses.

Demand counts only the reader's accounts and their own buying signals; supply counts rivals with a recent case study whose client is in
the cell; unknown sector or country is counted apart, never as a sector. White space is a hypothesis with its counterevidence. No network."""
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from test_r65_competitors import api  # noqa: F401  (fixture)

from ri import market_segments as ms

NOW = datetime.now(timezone.utc)


def _org(conn, name, segment, cc, *, signal=False, old_signal=False):
    oid = conn.execute("INSERT INTO organizations(display_name, segment, country_code) VALUES (%s,%s,%s) RETURNING id", (name, segment, cc)).fetchone()["id"]
    for when in ([NOW - timedelta(days=5)] if signal else []) + ([NOW - timedelta(days=200)] if old_signal else []):
        ev = conn.execute("INSERT INTO events(event_key, event_type, summary, extraction_model_version) VALUES (%s,'programme_announced',%s,'t') RETURNING id",
                          (uuid4().hex, name)).fetchone()["id"]
        conn.execute("INSERT INTO signals(event_id, rule_id, rule_version, organization_id, strength, demand_tier, status, verification_status, effective_from, "
                     "reason_code, created_at) VALUES (%s,'PRG-01','1',%s,2,'D3','active','verified',%s,'test',%s)", (ev, oid, when, when))
    return str(oid)


def _case(conn, key, industry, cc, *, year=None, services=()):
    conn.execute("INSERT INTO competitor_cases(competitor_key, url, url_hash, status, client_industry, client_country, year, services) "
                 "VALUES (%s,%s,%s,'read',%s,%s,%s,%s)", (key, f"https://{key}.example/case/{uuid4().hex[:6]}", uuid4().hex, industry, cc, year, list(services)))


def test_keyword_groups_and_unknowns():
    assert ms.sector_of("UK retail and specialist bank") == "banking" and ms.sector_of("Insurtech / broker SaaS") == "insurance"
    assert ms.sector_of("Payments / digital wallet") == "payments" and ms.sector_of("Meal-kit food delivery") == "retail"
    assert ms.sector_of("Road maintenance") == "industry" and ms.sector_of("Knitting circles") == "other"
    assert ms.sector_of(None) is None and ms.sector_of("  ") is None                       # unknown, not "other"
    assert ms.region_of("gb") == "UK" and ms.region_of("CH") == "DACH" and ms.region_of("CZ") == "EU" and ms.region_of("SG") == "other"
    assert ms.region_of(None) is None
    assert ms.services_of(["iOS development", "UX audit", "Team extension", "CI/CD pipeline"]) == {"mobile", "design", "team", "cloud"}


def test_matrix_counts_scoped_demand_recent_supply_and_finds_white_space(conn):
    from ri import competitors as ct
    ct.load_seed(conn)
    for i in range(4):                                        # UK insurers: 3 with a recent signal, 1 quiet
        _org(conn, f"UK Insurer {i}", "Insurance", "GB", signal=i < 3)
    _org(conn, "Old signal insurer", "Insurance", "GB", old_signal=True)       # outside the 90 days: not demand
    _org(conn, "No segment", None, "GB", signal=True)                          # unknown sector: not in any cell
    for i in range(3):                                        # UK banks: 3 signals, but two rivals show work there
        _org(conn, f"UK Bank {i}", "Banking", "GB", signal=True)
    _case(conn, "software-mind", "Retail banking", "GB", year=NOW.year - 1, services=["Mobile app", "QA"])
    _case(conn, "neontri", "Digital banking", "GB", year=NOW.year)
    _case(conn, "neontri", "Insurance", "GB", year=NOW.year - 6)                # too old to count as supply now
    _case(conn, "neontri", "Insurance", None, year=NOW.year)                    # no country: counted apart
    m = ms.matrix(conn, "TRUE", [], with_demand=True)
    rows = {r["sector"]: {c["region"]: c for c in r["cells"]} for r in m["rows"]}
    ins, bank = rows["insurance"]["UK"], rows["banking"]["UK"]
    assert ins["demand"] == {"accounts": 5, "withSignal": 3} and ins["supply"]["rivals"] == 0
    assert bank["demand"] == {"accounts": 3, "withSignal": 3} and bank["supply"]["rivals"] == 2
    assert m["coverage"]["older"] == 1 and m["coverage"]["noCountry"] == 1
    svc = {r["sector"]: r["services"] for r in m["rows"]}["banking"]
    assert {s["service"] for s in svc} == {"mobile", "qa"}
    ws = m["whiteSpace"]
    assert [(w["sector"], w["region"]) for w in ws] == [("insurance", "UK")]       # banking has two rivals: contested, not white space
    codes = {a["code"] for a in ws[0]["against"]}
    assert {"cases_partial", "cases_no_country", "signal_not_need"} <= codes and ws[0]["status"] == "hypothesis"

    hidden = ms.matrix(conn, "FALSE", [], with_demand=True)                      # nothing in scope: no demand anywhere
    assert all(not (c["demand"] or {}).get("accounts") for r in hidden["rows"] for c in r["cells"]) and hidden["whiteSpace"] == []
    nodemand = ms.matrix(conn, "TRUE", [], with_demand=False)
    assert nodemand["whiteSpace"] == [] and all(c["demand"] is None for r in nodemand["rows"] for c in r["cells"])


def test_api_segments_demand_follows_the_role(api, conn):
    c, auth = api
    r = c.get("/api/competitors/segments", headers=auth("bdm"))
    assert r.status_code == 200 and r.json()["withDemand"] is True and r.json()["version"] == ms.VERSION
    assert c.get("/api/competitors/segments", headers=auth("mkt")).json()["withDemand"] is False      # marketing cannot read accounts
    assert c.get("/api/competitors/segments", headers=auth("comp")).status_code == 403


def test_our_proof_maps_icp_segment_keys_not_keywords(conn):
    for title, segs, status in (("FS proof", ["fs"], "active"), ("Bank and FS proof", ["banks", "fs"], "active"), ("Specialist", ["specialist"], "active"),
                                ("Commerce", ["commerce"], "active"), ("Withdrawn FS", ["fs"], "withdrawn")):
        conn.execute("INSERT INTO proof_assets(title, approved_audience, segments, status) VALUES (%s,'internal_only',%s,%s)", (title, segs, status))
    ours = ms._ours(conn)
    assert ours["banking"] == 2 and ours["insurance"] == 2 and ours["payments"] == 2       # "fs" covers every financial sector; one count per asset
    assert ours["retail"] == 1 and "software" not in ours and "other" not in ours           # "specialist" names no sector; withdrawn is left out
