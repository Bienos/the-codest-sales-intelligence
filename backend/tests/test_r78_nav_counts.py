"""The sidebar's counts (GET /api/nav/counts): items left on today's list, new buying signals and tenders closing soon, read without
counting as a visit, kept for two minutes and cleared when an item is marked."""
from test_r36_today import world  # noqa: F401  (fixture)

from ri.api import today as td


def test_counts_match_the_brief_and_do_not_count_as_a_visit(world, conn):  # noqa: F811
    c, h = world["c"], world["h"]
    td._nav_cache.clear()
    r = c.get("/api/nav/counts", headers=h("bdm"))
    assert r.status_code == 200, r.text
    n = r.json()
    assert set(n) == {"today", "signals", "tenders", "done", "next"} and n["done"] == 0
    assert conn.execute("select count(*) n from product_events where event='today_viewed'").fetchone()["n"] == 0    # not a visit
    b = c.get("/api/today/brief", headers=h("bdm")).json()
    assert n["today"] == len(b["actions"]) and n["tenders"] == len(b["week"]["deadlines"]) and n["signals"] == b["week"]["new"].get("signal", 0)
    assert n["today"] > 0
    # marking an item clears the cache: the next read has one item fewer
    a = b["actions"][0]
    assert c.post("/api/today/brief/items", json={"key": a["key"], "outcome": "done", "kind": a["kind"]}, headers=h("bdm")).status_code == 200
    after = c.get("/api/nav/counts", headers=h("bdm")).json()
    assert after["today"] == n["today"] - 1 and after["done"] == 1 and n["next"] == (a.get("organization") or {}).get("name")


def test_counts_need_a_sign_in(world):  # noqa: F811
    assert world["c"].get("/api/nav/counts").status_code == 401
