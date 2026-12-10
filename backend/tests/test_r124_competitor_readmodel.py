"""Competitor read model (migration 0123): the overview and the paginated list are precomputed, rebuilt only when inputs change, never built
on a read, agree with the tracker, hold no account- or deal-scoped data, and are small whatever the number of firms."""
import json
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from ri import competitor_readmodel as rm
from ri import competitor_watch as cw
from ri import competitors as ct
from ri.api.app import create_app
from ri.api.auth import make_dev_token
from ri.config import Settings
from ri.db import Database

SECRET = "x" * 32
NOW = datetime(2026, 12, 1, 6, 0, tzinfo=timezone.utc)


def test_rebuild_matches_the_tracker_and_skips_when_nothing_changed(conn):
    ct.load_seed(conn)
    out = rm.rebuild(conn)
    assert out["firms"] == 84 and out["written"] == 84
    assert rm.rebuild(conn) == {"skipped": True, "watermark": out["watermark"]}
    d = ct.tracker(conn)
    items = rm.firms(conn, limit=200)["items"]
    by = {i["key"]: i for i in items}
    for c in d["competitors"]:                                                   # same tiers and overlap as the page: one source of truth
        assert by[c["key"]]["tier"] == c["tier"] and by[c["key"]]["overlap"] == c["overlap"]["total"]
    ov = rm.overview(conn, can_manage=True)["overview"]
    assert ov["firms"] == 84 and sum(ov["byTier"].values()) == 84 and sum(ov["byOrigin"].values()) == 84


def test_an_input_change_marks_it_stale_and_queues_one_rebuild_that_rewrites_only_what_changed(conn):
    ct.load_seed(conn)
    rm.rebuild(conn)
    assert rm.overview(conn, can_manage=False)["stale"] is False and rm.schedule(conn, NOW) == 0
    key = next(c["key"] for c in cw.tracked(conn) if c["tier"] == 3)
    cw.remember(conn, key, "homepage", "New line", NOW)
    conn.commit()
    assert rm.overview(conn, can_manage=False)["stale"] is True                  # the reader is told, nothing is built on the read
    assert rm.schedule(conn, NOW) == 1 and rm.schedule(conn, NOW) == 0           # one job per watermark, however many ticks
    out = rm.rebuild(conn)
    assert out["written"] == 1                                                   # only the firm whose row changed is rewritten
    assert rm.overview(conn, can_manage=False)["stale"] is False


def test_a_copy_from_an_earlier_formula_is_served_as_outdated_until_rebuilt(conn):
    ct.load_seed(conn)
    rm.rebuild(conn)
    conn.execute("update competitor_read_model_state set formula_version = formula_version - 1")
    conn.commit()
    out = rm.overview(conn, can_manage=False)
    assert out["status"] == "outdated" and out["stale"] is True and out["overview"]["firms"] == 84
    assert rm.schedule(conn, NOW) == 1
    rm.rebuild(conn)
    assert rm.overview(conn, can_manage=False)["status"] == "ready"


def test_a_retired_firm_leaves_the_list(conn):
    ct.load_seed(conn)
    rm.rebuild(conn)
    conn.execute("update competitors set retired_at=now(), updated_at=now() where key='neontri'")
    conn.commit()
    assert rm.rebuild(conn)["removed"] == 1
    assert "neontri" not in {i["key"] for i in rm.firms(conn, limit=200)["items"]}


def test_keyset_pages_cover_every_firm_once_and_filters_count_correctly(conn):
    ct.load_seed(conn)
    rm.rebuild(conn)
    seen, cursor = [], None
    while True:
        page = rm.firms(conn, limit=20, cursor=cursor)
        assert len(page["items"]) <= 20 and page["total"] == 84
        seen += [i["key"] for i in page["items"]]
        cursor = page["nextCursor"]
        if not cursor:
            break
    assert len(seen) == len(set(seen)) == 84
    pl = rm.firms(conn, origin="PL", limit=200)
    assert pl["total"] == 50 and {i["origin"] for i in pl["items"]} == {"PL"}
    t1 = rm.firms(conn, tier=1, limit=200)
    assert t1["total"] == len(t1["items"]) and all(i["tier"] == 1 for i in t1["items"])
    assert rm.firms(conn, q="neon")["items"][0]["key"] == "neontri"
    assert rm.firms(conn, q="%")["total"] == 0                                   # wildcards are literal
    with pytest.raises(ValueError):
        rm.firms(conn, cursor="not-a-cursor")


def test_unknown_stays_unknown(conn):
    ct.load_seed(conn)
    conn.execute("update competitors set profile = profile - 'headcount' - 'revenue' where key='neontri'")
    conn.commit()
    rm.rebuild(conn)
    item = next(i for i in rm.firms(conn, limit=200)["items"] if i["key"] == "neontri")
    assert item["headcount"] is None and item["revenue"] is None                 # never shown as zero
    assert item["freshness"]["checkedAt"] is None


def test_rows_and_overview_carry_what_the_competitors_home_shows_as_the_tracker_has_it(conn):
    ct.load_seed(conn)
    rm.rebuild(conn)
    d = ct.tracker(conn)
    by = {i["key"]: i for i in rm.firms(conn, limit=200)["items"]}
    newest = lambda ms: sorted(ms, key=lambda m: str(m["date"]), reverse=True)                # noqa: E731  (stable, as the page's sort)
    for c in d["competitors"]:
        i = by[c["key"]]
        assert i["oneLiner"] == (c.get("oneLiner") or None) and i["hq"] == (c.get("hq") or None)
        assert (i["clutch"] or {}) == {k: c["clutch"][k] for k in ("rating", "reviews", "rate", "min") if (c.get("clutch") or {}).get(k) not in (None, "")}
        top = newest([m for m in c["moves"] if m["impact"] >= 2])
        assert (i["moves"]["latestMatter"] or {}).get("headline") == (top[0]["headline"] if top else None)
        if (c.get("revenue") or {}).get("trend"):
            assert i["revenue"]["trend"] == c["revenue"]["trend"]
    ov = rm.overview(conn, can_manage=False)["overview"]
    moves = [m for c in d["competitors"] for m in c["moves"]]
    assert ov["moves"]["total"] == len(moves) and ov["moves"]["matter"] == sum(1 for m in moves if m["impact"] >= 2)
    page_top = newest([{**m, "c": c["key"]} for c in d["competitors"] for m in c["moves"] if m["impact"] >= 2 and m["sowhat"]])[:3]
    assert [(m["competitor"], m["id"]) for m in ov["forUs"]] == [(m["c"], m["id"]) for m in page_top] and all(m["sowhat"] for m in ov["forUs"])
    assert ov["moveTypes"]["pricing"]["label"] and ov["price"]["us"].get("min")
    assert {f["key"] for f in ov["price"]["firms"]} == {c["key"] for c in d["competitors"] if c["tier"] in (1, 2)}


def test_overlap_order_pages_like_the_page_and_refuses_a_cursor_from_the_other_order(conn):
    ct.load_seed(conn)
    rm.rebuild(conn)
    seen, cursor = [], None
    while True:
        page = rm.firms(conn, limit=17, cursor=cursor, sort="overlap")
        seen += page["items"]
        cursor = page["nextCursor"]
        if not cursor:
            break
    assert len({i["key"] for i in seen}) == len(seen) == 84
    order = [(i["tier"], -i["overlap"], i["name"].lower(), i["key"]) for i in seen]
    assert order == sorted(order)                                    # tier, then highest overlap first, then name whatever its case
    by_name = rm.firms(conn, limit=5)["nextCursor"]
    with pytest.raises(ValueError):
        rm.firms(conn, cursor=by_name, sort="overlap")
    with pytest.raises(ValueError):
        rm.firms(conn, sort="size")


def test_polish_is_looked_up_on_the_read_and_keys_stay(conn):
    ct.load_seed(conn)
    rm.rebuild(conn)
    en = {i["key"]: i for i in rm.firms(conn, limit=200)["items"]}
    pl = {i["key"]: i for i in rm.firms(conn, limit=200, lang="pl")["items"]}
    assert en.keys() == pl.keys()
    changed = [k for k in en if en[k]["oneLiner"] and pl[k]["oneLiner"] != en[k]["oneLiner"]]
    assert changed and all(pl[k]["oneLiner"] == ct.translate(en[k]["oneLiner"], "pl") for k in en)
    k = changed[0]
    assert pl[k]["freshness"] == en[k]["freshness"] and pl[k]["sources"] == en[k]["sources"] and pl[k]["score"] == en[k]["score"]
    ov_pl = rm.overview(conn, can_manage=False, lang="pl")["overview"]
    assert ov_pl["moveTypes"]["pricing"]["label"] == ct.translate(rm.overview(conn, can_manage=False)["overview"]["moveTypes"]["pricing"]["label"], "pl")


def test_it_is_small_whatever_the_page_size(conn):
    ct.load_seed(conn)
    rm.rebuild(conn)
    assert len(json.dumps(rm.overview(conn, can_manage=True), default=str)) < 30_000
    assert len(json.dumps(rm.firms(conn, limit=50), default=str)) < 80_000


# ------------------------------------------------------------------ the API: access and scope
def _user(conn, email, role, pd_id=None):
    conn.execute("insert into users(email, display_name, role, team, pipedrive_user_id) values (%s,%s,%s,'t1',%s)", (email, email.split("@")[0], role, pd_id))


@pytest.fixture()
def api(conn, db_url):
    ct.load_seed(conn)
    for email, role, pid in (("bdm@x", "bdm", 555), ("mkt@x", "marketing", None), ("comp@x", "compliance", None)):
        _user(conn, email, role, pid)
    oid = conn.execute("insert into organizations(display_name) values ('Kestrel Bank') returning id").fetchone()["id"]
    conn.execute("insert into crm_organizations(crm_id, organization_id, name, owner_id, link_status) values (1,%s,'Kestrel Bank',777,'linked')", (oid,))
    conn.execute("insert into crm_deals(crm_id, crm_org_id, title, status) values (10, 1, 'Secret Kestrel deal', 'open')")
    conn.execute("insert into deal_competitors(crm_deal_id, competitor_key, role, noted_by) values (10, 'neontri', 'lost_to', 't')")
    conn.commit()
    rm.rebuild(conn)
    db = Database(db_url, max_size=4)
    app = create_app(Settings(env="development", auth_mode="dev", dev_auth_secret=SECRET), db=db)
    c = TestClient(app)
    yield c, (lambda who: {"Authorization": f"Bearer {make_dev_token(SECRET, who + '@x')}"})
    db.close()


def test_api_access_scope_and_errors(api):
    c, h = api
    assert c.get("/api/competitors/overview", headers=h("comp")).status_code == 403          # no competitors.read
    assert c.get("/api/competitors/list", headers=h("comp")).status_code == 403
    ov = c.get("/api/competitors/overview", headers=h("bdm")).json()
    assert ov["status"] == "ready" and ov["overview"]["firms"] == 84 and "review" not in ov["overview"]    # queue size: reviewers only
    assert "review" in c.get("/api/competitors/overview", headers=h("mkt")).json()["overview"]
    page = c.get("/api/competitors/list?limit=200", headers=h("bdm")).json()
    body = json.dumps(page) + json.dumps(ov)
    assert "Kestrel" not in body and "lost_to" not in body                      # no account or deal data in the shared copy
    assert c.get("/api/competitors/list?cursor=zzz", headers=h("bdm")).status_code == 400
    assert c.get("/api/competitors/list?limit=500", headers=h("bdm")).status_code == 422
    assert c.get("/api/competitors/list?origin=XX", headers=h("bdm")).status_code == 422
    assert c.get("/api/competitors", headers=h("bdm")).status_code == 200                     # the existing route is unchanged
    assert ov["can"] == {"manage": False, "record": True}                                  # a seller records rivals, does not manage the list
    assert c.get("/api/competitors/list?sort=size", headers=h("bdm")).status_code == 422
    first = c.get("/api/competitors/list?limit=5", headers=h("bdm")).json()["nextCursor"]
    assert c.get(f"/api/competitors/list?sort=overlap&cursor={first}", headers=h("bdm")).status_code == 400
    assert c.get("/api/competitors/list?lang=pl&tier=1&sort=overlap", headers=h("bdm")).json()["sort"] == "overlap"


def test_our_record_is_counts_only(api):
    c, h = api
    assert c.get("/api/competitors/record", headers=h("comp")).status_code == 403
    r = c.get("/api/competitors/record", headers=h("bdm")).json()
    assert r["byCompetitor"]["neontri"] == {"met": 1, "won": 0, "lost": 0, "win_rate": None} and r["names"]["neontri"]    # the deal is still open
    body = json.dumps(r)
    assert "Kestrel" not in body and "lost_to" not in body and "reason" not in body             # no deal, account or reason text
