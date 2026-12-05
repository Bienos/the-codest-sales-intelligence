"""Build 5, the Champions screen's API: the list is limited to what the reader may see, and a seller marks someone a past champion or not
one. People and companies are invented."""
from __future__ import annotations

from test_r28_profiles import env, org, person  # noqa: F401 - fixtures used by name


def test_the_list_is_scoped_and_a_seller_marks_someone_a_champion_or_not(conn, env):  # noqa: F811
    c, h, o, p = env["c"], env["h"], env["o"], env["p"]
    r = c.get("/api/champions", headers=h("bdm")).json()
    assert r["items"] == [] and r["can_mark"] is True
    assert r["recheck"] == {"enabled": False, "provider_ready": False, "provider": None, "unit": "credits", "cap": 100.0, "used": 0.0, "every_days": 30}   # ships switched off
    # mark Ada (at Kestrel Pay, open to everyone) and Fay (at Harbour Bank, another seller's account)
    assert c.put(f"/api/people/{p['ada']}/champion", json={"mark": True}, headers=h("bdm")).json()["client_org_id"] == o["open"]
    assert c.put(f"/api/people/{p['fay']}/champion", json={"mark": True}, headers=h("bdm")).status_code == 404     # not visible to this seller
    assert c.put(f"/api/people/{p['fay']}/champion", json={"mark": True}, headers=h("bdm2")).status_code == 200
    assert c.put(f"/api/people/{p['ada']}/champion", json={"mark": True}, headers=h("analyst")).status_code == 403  # analysts do not mark
    names = lambda who: [x["name"] for x in c.get("/api/champions", headers=h(who)).json()["items"]]  # noqa: E731
    assert names("bdm") == ["Ada Clarke"] and sorted(names("bdm2")) == ["Ada Clarke", "Fay Dahl"]
    [ada] = c.get("/api/champions", headers=h("bdm")).json()["items"]
    assert ada["status"] == "at_client" and ada["reasons"] == ["marked"] and ada["client"]["name"] == "Kestrel Pay Ltd"
    assert ada["owner"] == "bdm"                                      # who knew them: the seller who marked them, with no deal owner
    # the champion's client can be another company the seller may see
    assert c.put(f"/api/people/{p['dan']}/champion", json={"mark": True, "client_org_id": o["theirs"]}, headers=h("bdm")).status_code == 404
    dan = c.put(f"/api/people/{p['dan']}/champion", json={"mark": True, "client_org_id": o["theirs"]}, headers=h("bdm2")).json()
    assert dan["client_org_id"] == o["theirs"] and dan["champion"]["client"] == "Harbour Bank"
    assert {x["name"]: x["status"] for x in c.get("/api/champions", headers=h("bdm2")).json()["items"]}["Dan Nowak"] == "moved"
    # unmarking: null goes back to what Pipedrive says (nothing here); every change is audited
    assert c.put(f"/api/people/{p['ada']}/champion", json={"mark": None}, headers=h("bdm")).json()["champion"] is None
    assert names("bdm") == ["Dan Nowak"]                              # Dan now works at Kestrel Pay, which this seller may see
    assert conn.execute("select count(*) n from audit_events where operation='champion_marked'").fetchone()["n"] == 4
