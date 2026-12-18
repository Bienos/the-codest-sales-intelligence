"""The sidebar's counts (GET /api/nav/counts): items left on today's list, new buying signals and tenders closing soon, read without
counting as a visit, kept for two minutes and cleared when an item is marked."""
from test_r36_today import world  # noqa: F401  (fixture)

from ri.api import today as td


def _sync_threads(monkeypatch):
    """Run the background read at once, so a test can read the counts it stored."""
    monkeypatch.setattr(td.threading, "Thread", lambda target, args, **kw: type("T", (), {"start": lambda self: target(*args)})())


def _counts(c, headers):
    """A cold read answers {"pending": true} at once and reads in the background; the next read has the counts."""
    first = c.get("/api/nav/counts", headers=headers)
    assert first.status_code == 200, first.text
    return first.json() if not first.json().get("pending") else c.get("/api/nav/counts", headers=headers).json()


def test_counts_match_the_brief_and_do_not_count_as_a_visit(world, conn, monkeypatch):  # noqa: F811
    c, h = world["c"], world["h"]
    td._nav_cache.clear()
    _sync_threads(monkeypatch)
    n = _counts(c, h("bdm"))
    assert set(n) == {"today", "signals", "tenders", "done", "next"} and n["done"] == 0
    assert conn.execute("select count(*) n from product_events where event='today_viewed'").fetchone()["n"] == 0    # not a visit
    b = c.get("/api/today/brief", headers=h("bdm")).json()
    assert n["today"] == len(b["actions"]) and n["tenders"] == len(b["week"]["deadlines"]) and n["signals"] == b["week"]["new"].get("signal", 0)
    assert n["today"] > 0
    # marking an item clears the cache: the next read has one item fewer
    a = b["actions"][0]
    assert c.post("/api/today/brief/items", json={"key": a["key"], "outcome": "done", "kind": a["kind"]}, headers=h("bdm")).status_code == 200
    after = _counts(c, h("bdm"))
    assert after["today"] == n["today"] - 1 and after["done"] == 1 and n["next"] == (a.get("organization") or {}).get("name")


def test_counts_need_a_sign_in(world):  # noqa: F811
    assert world["c"].get("/api/nav/counts").status_code == 401


def test_older_counts_answer_at_once_and_are_read_again_in_the_background(world, monkeypatch):  # noqa: F811
    import time
    c, h = world["c"], world["h"]
    td._nav_cache.clear()
    with monkeypatch.context() as m:
        _sync_threads(m)
        fresh = _counts(c, h("bdm"))
    key = next(iter(td._nav_cache))
    stale = {**fresh, "today": 999}
    td._nav_cache[key] = (time.monotonic() - td.NAV_TTL_S - 1, stale)      # past its two minutes, well inside NAV_STALE_S
    started = []
    monkeypatch.setattr(td.threading, "Thread", lambda target, args, **kw: type("T", (), {"start": lambda self: started.append(args)})())
    assert c.get("/api/nav/counts", headers=h("bdm")).json()["today"] == 999       # the last read, at once
    assert len(started) == 1
    assert c.get("/api/nav/counts", headers=h("bdm")).json()["today"] == 999       # one background read per person at a time
    assert len(started) == 1
    td._refresh_nav(*started[0])                                                   # the background read stores the new counts
    assert c.get("/api/nav/counts", headers=h("bdm")).json()["today"] == fresh["today"]
    assert key not in td._nav_refreshing


def test_a_cold_read_answers_at_once_and_starts_one_background_read(world, monkeypatch):  # noqa: F811
    c, h = world["c"], world["h"]
    td._nav_cache.clear()
    started = []
    monkeypatch.setattr(td.threading, "Thread", lambda target, args, **kw: type("T", (), {"start": lambda self: started.append(args)})())
    assert c.get("/api/nav/counts", headers=h("bdm")).json() == {"pending": True}      # no brief is built inside the request
    assert c.get("/api/nav/counts", headers=h("bdm")).json() == {"pending": True}
    assert len(started) == 1                                                            # one background read per person at a time
    td._refresh_nav(*started[0])
    assert "today" in c.get("/api/nav/counts", headers=h("bdm")).json()
