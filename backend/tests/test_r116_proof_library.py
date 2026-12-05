"""Build 14: the proof library, indexed by segment, size, named system and signal, and the two best-matched proofs on a company's page.
Wording only from the claims register; the client named only where cleared. Companies and clients are invented."""
from __future__ import annotations

from test_r29_buying_signals import company
from test_r36_today import world  # noqa: F401 - fixture used by name

from ri import proof_library as P
from ri.db import jb

def _signal(conn, org, rule, systems=None):
    key = f"pl-{org}-{rule}"
    conn.execute("insert into events(event_key,event_type,subject_org_id,summary,extraction_model_version,verification_status,attrs) "
                 "values (%s,'programme_announced',%s,'s','t','verified',%s)", (key, org, jb({"named_systems": systems} if systems else {})))
    eid = conn.execute("select id from events where event_key=%s", (key,)).fetchone()["id"]
    conn.execute("insert into signals(event_id, rule_id, rule_version, organization_id, strength, demand_tier, verification_status, effective_from, expires_at, reason_code) "
                 "values (%s,%s,'1.0.0',%s,2,'D3','verified', now() - interval '2 days', now() + interval '60 days', 'r')", (eid, rule, org))


def _proof(c, h, **kw):
    body = {"title": "Core banking migration", "approved_audience": "internal_only", **kw}
    r = c.post("/api/proof-library", json=body, headers=h("mkt"))
    assert r.status_code == 200, r.text
    return r.json()["id"]


def test_the_library_starts_empty_and_marketing_keeps_it(world, conn):  # noqa: F811
    c, h = world["c"], world["h"]
    r = c.get("/api/proof-library", headers=h("bdm"))
    assert r.status_code == 200 and r.json()["items"] == [] and r.json()["total"] == 0 and r.json()["can_manage"] is False
    opts = r.json()["options"]
    assert [s["key"] for s in opts["segments"]] == ["fs", "software", "commerce", "specialist", "banks"]
    assert {x["id"] for x in opts["claims"]} >= {"CLM-001", "CLM-002"} and "CLM-006" not in {x["id"] for x in opts["claims"]}
    assert c.post("/api/proof-library", json={"title": "x", "approved_audience": "internal_only"}, headers=h("bdm")).status_code == 403
    assert c.get("/api/proof-library", headers=h("analyst")).status_code == 403          # neither drafts nor keeps the library
    # what cannot be saved
    bad = {"title": "x", "approved_audience": "internal_only"}
    assert "may never appear" in c.post("/api/proof-library", json={**bad, "claim_ids": ["CLM-006"]}, headers=h("mkt")).json()["detail"]
    assert "unknown signal rule" in c.post("/api/proof-library", json={**bad, "trigger_rules": ["XYZ-99"]}, headers=h("mkt")).json()["detail"]
    assert "unknown segment" in c.post("/api/proof-library", json={**bad, "segments": ["retail"]}, headers=h("mkt")).json()["detail"]
    assert "approved it" in c.post("/api/proof-library", json={**bad, "approved_audience": "external_approved"}, headers=h("mkt")).json()["detail"]
    pid = _proof(c, h, segments=["banks", "fs"], size_bands=["5000_plus"], named_systems=["Temenos", " temenos "], trigger_rules=["prg-01"],
                 claim_ids=["CLM-001", "CLM-002"], client_name="Hidden Bank")
    got = c.get("/api/proof-library", headers=h("mkt")).json()["items"][0]
    assert got["id"] == pid and [s["key"] for s in got["segments"]] == ["fs", "banks"] and got["named_systems"] == ["Temenos"]
    assert got["trigger_rules"] == ["PRG-01"] and got["client_name"] == "Hidden Bank"
    assert [(x["id"], x["use"], bool(x["text"])) for x in got["claims"]] == [("CLM-001", "usable", True), ("CLM-002", "clearance", False)]
    # a seller sees the work, not the client of a proof that is not cleared
    seen = c.get("/api/proof-library", headers=h("bdm")).json()["items"][0]
    assert seen["client_name"] is None and seen["source_doc"] is None
    assert conn.execute("select count(*) n from audit_events where operation='proof_asset_created' and record_id=%s", (pid,)).fetchone()["n"] == 1


def test_the_company_page_shows_the_two_best_matched_proofs(world, conn):  # noqa: F811
    c, h = world["c"], world["h"]
    oid = company(conn, "Matched Payments", segment="Payments", employees=1500)
    _signal(conn, oid, "PRG-01", ["Temenos T24", "Mambu"])
    _signal(conn, oid, "CAP-01")
    conn.commit()
    best = _proof(c, h, title="Ledger rebuild", approved_audience="external_approved", client_name="Northwind Pay", approval_owner="Marketing",
                  approved_by="Head of Sales", segments=["fs"], trigger_rules=["PRG-01", "CAP-01"], named_systems=["mambu"], size_bands=["1000_4999"],
                  claim_ids=["CLM-003"])
    second = _proof(c, h, title="QA for a card issuer", client_name="Quiet Issuer", segments=["fs"])
    _proof(c, h, title="Only the size fits", segments=["software"], size_bands=["1000_4999"])          # size alone never matches
    _proof(c, h, title="Restricted", approved_audience="restricted", segments=["fs"], trigger_rules=["PRG-01"])
    third = _proof(c, h, title="Third best", segments=["fs"], size_bands=["1000_4999"])
    page = c.get(f"/api/accounts/{oid}", headers=h("bdm")).json()["proofs"]
    assert page["library_size"] == 4                                                     # restricted is never matched or counted
    a, b = page["items"]
    assert (a["id"], b["id"]) == (best, third)                                           # 3+3+2+2+1 = 11, then segment and size 3
    assert a["client_name"] == "Northwind Pay" and a["client_cleared"] is True and a["claims"][0]["text"].startswith("We offer")
    assert [w["kind"] for w in a["why"]] == ["trigger", "trigger", "system", "segment", "size"]
    assert a["why"][2] == {"kind": "system", "name": "Mambu"}
    assert b["client_name"] is None and b["client_cleared"] is False
    f = P.account_facts(conn, oid)
    assert f["segment"] == "fs" and f["size"] == "1000_4999" and f["rules"] == {"PRG-01", "CAP-01"}
    # withdrawn: no longer matched, still listed for the keepers
    assert c.post(f"/api/proof-library/{best}/withdraw", headers=h("mkt")).status_code == 200
    assert [x["id"] for x in c.get(f"/api/accounts/{oid}", headers=h("bdm")).json()["proofs"]["items"]] == [third, second]
    assert [x["id"] for x in c.get("/api/proof-library?withdrawn=true", headers=h("mkt")).json()["items"]] == [best]
    assert c.put(f"/api/proof-library/{best}", json={"title": "x", "approved_audience": "internal_only"}, headers=h("mkt")).status_code == 409
    # filters
    assert [x["id"] for x in c.get("/api/proof-library?segment=software", headers=h("mkt")).json()["items"]] != []
    assert c.get("/api/proof-library?system=MAMBU", headers=h("mkt")).json()["items"] == []        # the only Mambu proof is withdrawn
    # an edit changes the match
    r = c.put(f"/api/proof-library/{second}", json={"title": "QA for a card issuer", "approved_audience": "internal_only", "segments": ["fs"],
                                                    "trigger_rules": ["CAP-01"]}, headers=h("mkt"))
    assert r.status_code == 200, r.text
    assert c.get(f"/api/accounts/{oid}", headers=h("bdm")).json()["proofs"]["items"][0]["id"] == second


def test_size_bands_and_scoring_rules():
    assert [P.size_band(n) for n in (None, 0, 999, 1000, 4999, 5000)] == [None, None, "under_1000", "1000_4999", "1000_4999", "5000_plus"]
    f = {"segment": "fs", "size": "5000_plus", "rules": {"SRC-01"}, "systems": {}}
    assert P.score({"segments": [], "size_bands": ["5000_plus"]}, f) == (0, [])
    pts, why = P.score({"segments": ["fs"], "size_bands": ["5000_plus"], "trigger_rules": ["SRC-01"]}, f)
    assert pts == 6 and [w["kind"] for w in why] == ["trigger", "segment", "size"]
