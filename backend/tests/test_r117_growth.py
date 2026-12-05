"""Build 13: the growth board for clients. Protect, Expand and Advocacy against Market (our signals), Client (Pipedrive) and Internal (the
owner's note). No money; suggestions for the owner only. Names are invented."""
from __future__ import annotations

from datetime import timedelta

from test_r64_forecast import NOW, api, seed_stages  # noqa: F401  (api is a fixture)
from test_r70_services_forecast import _delivery

from ri import growth as G
from ri.config import Settings
from ri.db import jb

S = Settings(pipedrive_pipeline_id=2, pipedrive_stage_id=7)


def _account(conn, name, crm_id, owner=555):
    acc = str(conn.execute("insert into organizations(display_name, canonical_domain, entity_type) values (%s,%s,'company') returning id",
                           (name, f"{name.lower()}.example")).fetchone()["id"])
    conn.execute("update crm_organizations set organization_id=%s, link_status='linked', owner_id=%s, owner_name='Bo Seller' where crm_id=%s", (acc, owner, crm_id))
    return acc


def _signal(conn, org, rule):
    key = f"g-{org}-{rule}"
    conn.execute("insert into events(event_key,event_type,subject_org_id,summary,extraction_model_version,verification_status,attrs) "
                 "values (%s,'programme_announced',%s,'s','t','verified',%s)", (key, org, jb({})))
    eid = conn.execute("select id from events where event_key=%s", (key,)).fetchone()["id"]
    conn.execute("insert into signals(event_id, rule_id, rule_version, organization_id, strength, demand_tier, verification_status, effective_from, expires_at, reason_code) "
                 "values (%s,%s,'1.0.0',%s,2,'D3','verified', now() - interval '2 days', now() + interval '60 days', 'r')", (eid, rule, org))


def _codes(cell):
    return [x["code"] if x["code"] != "signal" else x["rule_id"] for x in cell]


def test_the_nine_cells_come_from_signals_pipedrive_and_the_owners_note(conn):
    seed_stages(conn)
    _delivery(conn)
    bank, shop = _account(conn, "Bank", 1), _account(conn, "Shop", 2, owner=777)
    for rule in ("MAN-01", "CAP-01", "COM-06", "REL-02"):
        _signal(conn, bank, rule)
    conn.execute("insert into negative_findings(rule_id, rule_version, scope_type, scope_id, kind, effect) values ('NEG-07','1.0.0','account',%s,'soft_risk','downgrade')", (bank,))
    conn.execute("insert into job_postings(provider, board, job_id, organization_id, employer_name, title, open_status, first_seen_at, last_seen_at) "
                 "values ('greenhouse','bank','1',%s,'Bank','Senior Java Developer','open',now(),now())", (bank,))
    conn.execute("insert into client_growth_notes(organization_id, protect, expand, updated_by) values (%s,'Release quality slipped in October.', 'Their data team needs help.', 'bo@x')", (bank,))
    b = G.board(conn, S, NOW)
    assert [r["key"] for r in b["rows"]] == ["protect", "expand", "advocacy"] and [c["key"] for c in b["cols"]] == ["market", "client", "internal"]
    by = {c["name"]: c for c in b["clients"]}
    cells = by["Bank"]["cells"]
    assert _codes(cells["protect"]["market"]) == ["MAN-01", "negative"]                         # a new leader puts our place at risk
    assert _codes(cells["expand"]["market"]) == ["CAP-01", "hiring"]
    assert _codes(cells["advocacy"]["market"]) == ["COM-06"]                                     # their news: worth celebrating with them
    assert _codes(cells["protect"]["client"]) == ["ending", "on_hold"] and _codes(cells["expand"]["client"]) == ["open_roles"]
    assert cells["protect"]["internal"][0]["text"] == "Release quality slipped in October." and cells["advocacy"]["internal"] == []
    assert all("next" in x for row in cells.values() for col in ("market", "client") for x in row[col])
    assert "monthly" not in by["Bank"] and by["Bank"]["owner_id"] == 555                         # no money on the board
    assert b["totals"]["protect"]["market"] == 1 and b["totals"]["expand"]["client"] == 1
    # a client of more than a year with nothing at risk: ask for a reference; one marked as an advocate: ask for an introduction
    assert _codes(by["Shop"]["cells"]["advocacy"]["client"]) == []                                              # its work started 200 days ago
    c = {"signals": None, "flags": [], "work": [{"start": (NOW - timedelta(days=500)).date().isoformat()}]}
    assert _codes(G.cells(c, negatives=[], note=None, advocacy=None, today=NOW.date())["advocacy"]["client"]) == ["long_client"]
    assert _codes(G.cells({**c, "flags": ["ending_soon"]}, negatives=[], note=None, advocacy=None, today=NOW.date())["advocacy"]["client"]) == []
    assert _codes(G.cells(c, negatives=[], note=None, advocacy="intro", today=NOW.date())["advocacy"]["client"]) == ["advocate"]


def test_the_owner_or_a_manager_keeps_the_internal_note(api, conn):  # noqa: F811
    c, h = api
    seed_stages(conn)
    _delivery(conn)
    bank = _account(conn, "Bank", 1, owner=555)
    other = str(conn.execute("insert into organizations(display_name, canonical_domain, entity_type) values ('Prospect','prospect.example','company') returning id").fetchone()["id"])
    conn.commit()
    r = c.get("/api/growth", headers=h("bdm"))
    assert r.status_code == 200, r.text
    assert {x["name"] for x in r.json()["clients"]} == {"Bank", "Shop"} and r.json()["can_mine"] is True
    assert [x["name"] for x in c.get("/api/growth?mine=true", headers=h("bdm")).json()["clients"]] == ["Bank"]
    one = c.get(f"/api/growth/{bank}", headers=h("bdm")).json()
    assert one["client"]["name"] == "Bank" and one["can_edit"] is True
    assert c.get(f"/api/growth/{other}", headers=h("bdm")).json() == {"client": None, "rows": one["rows"], "cols": one["cols"], "can_edit": False}
    r = c.put(f"/api/growth/{bank}/note", json={"protect": "  Their sponsor is moving teams. ", "advocacy": "Happy CTO"}, headers=h("bdm"))
    assert r.status_code == 200, r.text
    cl = r.json()["client"]["cells"]
    assert cl["protect"]["internal"][0]["text"] == "Their sponsor is moving teams." and cl["advocacy"]["internal"][0]["by"] == "bdm@x"
    assert conn.execute("select count(*) n from audit_events where operation='client_growth_note_set' and record_id=%s", (bank,)).fetchone()["n"] == 1
    assert c.put(f"/api/growth/{other}/note", json={"protect": "x"}, headers=h("mgr")).status_code == 422          # not a client
    # another seller may not write it; a manager may, and clearing every row removes the note
    conn.execute("update crm_organizations set owner_id=999 where crm_id=1"); conn.commit()
    assert c.put(f"/api/growth/{bank}/note", json={"protect": "x"}, headers=h("bdm")).status_code == 403
    assert c.put(f"/api/growth/{bank}/note", json={"protect": "", "advocacy": None}, headers=h("mgr")).status_code == 200
    assert conn.execute("select count(*) n from client_growth_notes where organization_id=%s", (bank,)).fetchone()["n"] == 0
