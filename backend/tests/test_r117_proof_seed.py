"""The proof library's starting case studies (rules/proof_seed.yaml), loaded by `ri.cli seed`.

The seed is safe to run on every deploy: it inserts once, refreshes only rows it still owns, never touches a row a person edited or withdrew,
never clears a case for clients, and never stores the names the brand rules block."""
from __future__ import annotations

import re

import yaml
from test_r29_buying_signals import company
from test_r36_today import world  # noqa: F401 - fixture used by name
from test_r116_proof_library import _signal

from ri import proof_library as P

# names and internal details that would identify the two anonymised clients
NEVER_IN_SEED = ("mufg", "mitsubishi", "allegro", "cv3", "maple capital", "endema", "cp2", "mtc trade", "cyprus", "toronto", "investor services")


def test_the_seed_file_is_valid_and_keeps_the_rules():
    rows, errs = P.seed_rows()
    assert errs == [] and len(rows) == 28
    raw = P.SEED_PATH.read_text(encoding="utf-8").casefold()
    for name in NEVER_IN_SEED + tuple(n.casefold() for n in yaml.safe_load((P.RULES / "brand_claims.yaml").read_text())["blocked_names"]):
        assert not re.search(rf"\b{re.escape(name)}\b", raw), name
    by = {r["seed_key"]: r for r in rows}
    cleared = {k for k, r in by.items() if r["approved_audience"] == "external_approved"}
    assert len(cleared) == 19 and all(by[k]["source_doc"].startswith(P.PUBLIC_SOURCE) and by[k]["approved_by"] for k in cleared)
    assert not cleared & {"c12-bright", "c15-yogobe"} and not any(k.startswith(("b0", "g0")) for k in cleared)   # disputed, unpublished, anonymised
    assert all("figure" in (by[k]["restrictions"] or "") for k in cleared)                # cleared, but never with a website figure
    assert all(r["approved_by"] is None for r in rows if r["approved_audience"] != "external_approved")
    assert by["b01-tier1-bank-multidisciplinary"]["client_name"] is None and by["b02-enterprise-marketplace-workstreams"]["client_name"] is None
    assert by["b01-tier1-bank-multidisciplinary"]["approved_audience"] == "internal_only"
    assert {k for k, r in by.items() if r["approved_audience"] == "restricted"} == {"g04-onventis", "g05-gft-partner-route"}
    assert all(r["restrictions"] for r in rows if r["client_name"])                       # every named case says how it may be used
    assert "hsbc" not in raw                                                             # a bank we may prospect is never stored as a client


def test_a_bad_entry_is_skipped_and_reported(tmp_path):
    p = tmp_path / "seed.yaml"
    p.write_text(yaml.safe_dump({"proofs": [
        {"key": "ok", "title": "Fine", "audience": "internal_only", "segments": ["fs"]},
        {"key": "cleared", "title": "Cleared", "audience": "external_approved"},
        {"key": "private", "title": "Private", "audience": "external_approved", "approved_by": "Sales", "approval_owner": "Sales", "source": "internal notes"},
        {"key": "public", "title": "Public", "audience": "external_approved", "approved_by": "Sales", "approval_owner": "Sales",
         "source": "https://thecodest.co/en/case-studies/x/"},
        {"key": "named", "title": "Work for Allegro", "audience": "internal_only"},
        {"key": "ok", "title": "Again", "audience": "internal_only"},
        {"key": "rule", "title": "Bad rule", "audience": "internal_only", "rules": ["XYZ-99"]}]}))
    rows, errs = P.seed_rows(p)
    assert [r["seed_key"] for r in rows] == ["ok", "public"] and rows[1]["approved_by"] == "Sales"
    assert len(errs) == 5 and any("who approved it" in e for e in errs) and any("blocked client" in e for e in errs)
    assert any(e.startswith("private:") and "already published" in e for e in errs)
    assert any("repeated key" in e for e in errs) and any("unknown signal rule" in e for e in errs)


def test_seeding_twice_is_safe_and_a_persons_edit_wins(world, conn):  # noqa: F811
    c, h = world["c"], world["h"]
    first = P.load_seed(conn); conn.commit()
    assert first == {"inserted": 28, "refreshed": 0, "kept_as_edited": 0, "skipped": []}
    assert P.load_seed(conn)["refreshed"] == 28; conn.commit()
    assert conn.execute("select count(*) n from proof_assets where seed_key is not null").fetchone()["n"] == 28

    # Marketing edits one case in the app: the seed never overwrites it
    pid = str(conn.execute("select id from proof_assets where seed_key='c03-avobis'").fetchone()["id"])
    r = c.put(f"/api/proof-library/{pid}", json={"title": "Avobis, edited by Marketing", "approved_audience": "limited_audience", "segments": ["fs"]},
              headers=h("mkt"))
    assert r.status_code == 200, r.text
    # and withdraws another: the seed never brings it back
    wid = str(conn.execute("select id from proof_assets where seed_key='c10-agora-performance'").fetchone()["id"])
    assert c.post(f"/api/proof-library/{wid}/withdraw", headers=h("mkt")).status_code == 200
    again = P.load_seed(conn); conn.commit()
    assert again["kept_as_edited"] == 2 and again["refreshed"] == 26 and again["inserted"] == 0
    rows = {x["seed_key"]: x for x in conn.execute("select seed_key, title, status from proof_assets where seed_key in ('c03-avobis','c10-agora-performance')").fetchall()}
    assert rows["c03-avobis"]["title"] == "Avobis, edited by Marketing" and rows["c10-agora-performance"]["status"] == "withdrawn"


def test_a_bank_sees_the_anonymised_bank_case_without_a_name(world, conn):  # noqa: F811
    c, h = world["c"], world["h"]
    P.load_seed(conn)
    oid = company(conn, "Seeded Bank", segment="Banking", employees=20000)
    _signal(conn, oid, "CAP-01")
    conn.commit()
    got = P.match(conn, str(oid))
    assert got["library_size"] == 26                                                     # the two restricted cases are never matched or counted
    top = got["items"][0]
    assert top["title"].startswith("Tier-1 financial group") and top["client_name"] is None
    assert {w["kind"] for w in top["why"]} >= {"trigger", "segment", "size"}
    # a seller browsing the library sees the work, never a client name of a case that is not cleared, and never a restricted case
    seen = c.get("/api/proof-library", headers=h("bdm")).json()
    assert seen["total"] == 26 and all(x["client_name"] is None for x in seen["items"] if not x["client_cleared"])
    named = {x["client_name"] for x in seen["items"] if x["client_cleared"] and x["client_name"]}
    assert {"SupplierPlus", "Helpling", "Pixie"} <= named and not named & {"Bright (e-book platform)", "Yogobe", "Folkefinans"}
    assert not any("Onventis" in (x["internal_note"] or "") or x["title"].startswith("Partner route") for x in seen["items"])
