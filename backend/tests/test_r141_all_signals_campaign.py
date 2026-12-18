"""One campaign across every buying signal: each company is written to about its own strongest live signal, leads carry their basket,
the strongest signals are kept first past the cap, and before approval each lead's signal is read again (expired ones are left out)."""
from test_r23_people_campaigns import market, settings  # noqa: F401  (pytest fixture)

from ri.db import q1, qa
from ri.outbound import signal_campaigns as sc


def test_every_signal_preview_covers_each_picked_rule_with_baskets(conn, market):  # noqa: F811
    c, h = market["c"], market["h"]
    picked = c.post("/api/signal-campaigns/preview", json={"rule_ids": ["COM-01", "PRG-06"]}, headers=h("bdm")).json()
    every = c.post("/api/signal-campaigns/preview", json={"all_signals": True}, headers=h("bdm"))
    assert every.status_code == 200, every.text
    d = every.json()
    assert d["companies"] >= picked["companies"]                                   # every outreach signal includes these two
    assert {i["company"] for i in picked["items"]} <= {i["company"] for i in d["items"]}
    assert all(i["signal"]["basket"] == sc.basket_of(i["signal"]["rule_id"]) for i in d["items"])
    assert sum(d["baskets"].values()) == d["reachable"] and "Business change" in d["baskets"]       # COM-01 at Kestrel
    assert not set(sc.NO_OUTREACH) & {i["signal"]["rule_id"] for i in d["items"]}
    assert c.post("/api/signal-campaigns/preview", json={}, headers=h("bdm")).status_code == 422     # nothing picked


def test_every_signal_campaign_is_saved_as_such_and_refreshed_before_approval(conn, market):  # noqa: F811
    c, h = market["c"], market["h"]
    r = c.post("/api/signal-campaigns", json={"all_signals": True, "per_account": 2}, headers=h("bdm"))
    assert r.status_code == 200, r.text
    cid = r.json()["id"]
    assert r.json()["baskets"]
    row = q1(conn, "select name, filters from signal_campaigns where id=%s", (cid,))
    assert row["name"] == sc.ALL_SIGNALS_NAME and row["filters"]["all_signals"] is True
    members = qa(conn, "select organization_id::text org, signal from signal_campaign_members where campaign_id=%s and included and person_id is not null", (cid,))
    assert members and all(m["signal"]["basket"] for m in members)
    # one company's signal expires after the draft was made: asking for approval leaves its people out, with the reason
    gone = members[0]["org"]
    conn.execute("update signals set status='expired' where organization_id=%s", (gone,))
    conn.commit()
    assert c.post(f"/api/signal-campaigns/{cid}/request-approval", headers=h("bdm")).status_code == 200
    left = qa(conn, "select included, exclusion from signal_campaign_members where campaign_id=%s and organization_id=%s and person_id is not null", (cid, gone))
    assert left and all(not m["included"] and "no longer live" in m["exclusion"] for m in left)
    others = qa(conn, "select included from signal_campaign_members where campaign_id=%s and organization_id<>%s and person_id is not null", (cid, gone))
    assert any(m["included"] for m in others) or not others


def test_past_the_cap_the_strongest_signals_are_kept(conn, market, monkeypatch):  # noqa: F811
    c, h = market["c"], market["h"]
    full = c.post("/api/signal-campaigns/preview", json={"all_signals": True}, headers=h("admin")).json()
    if full["companies"] < 2:
        return
    monkeypatch.setattr(sc, "MAX_MEMBERS", 1)
    cid = c.post("/api/signal-campaigns", json={"all_signals": True}, headers=h("admin")).json()["id"]
    kept = qa(conn, "select distinct organization_id::text org from signal_campaign_members where campaign_id=%s", (cid,))
    rules = sc.outreach_rule_ids(conn)
    best = min(sc.signal_accounts(conn, _admin(conn), rules, days=90), key=sc._best_first)
    assert [k["org"] for k in kept] == [best["organization_id"]]


def _admin(conn):
    from ri.access import Principal
    u = q1(conn, "select id from users where email='admin@x'")
    return Principal(user_id=str(u["id"]), email="admin@x", role="admin", team="", pipedrive_user_id=None)
