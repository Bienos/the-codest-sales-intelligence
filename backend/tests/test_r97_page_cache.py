"""The page cache behind Buying signals (ri.page_cache): the same answer as a fresh read, filters answered from the kept rows, a change made
through the API shows at once, news written behind the API's back shows after the TTL or on ``fresh=1``, and two people never share."""
import pytest
from test_r29_buying_signals import _names, event, world  # noqa: F401  (the fixture is used by name)

from ri import page_cache
from ri.page_cache import PageCache, is_change


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


# ------------------------------------------------------------------ pure
def test_entries_expire_and_the_oldest_goes_first():
    clock = Clock()
    c = PageCache(ttl=120, max_entries=2, clock=clock)
    c.put("a", 1, c.generation)
    assert c.get("a") == 1
    clock.t += 121
    assert c.get("a") is None                                  # past its time
    c.put("a", 1, c.generation); c.put("b", 2, c.generation); c.get("a"); c.put("c", 3, c.generation)   # noqa: E702
    assert c.get("b") is None and c.get("a") == 1 and c.get("c") == 3      # "b" was used least recently


def test_a_read_started_before_a_change_is_not_kept():
    c = PageCache(ttl=120)
    before = c.generation
    c.clear()                                                  # someone changed something while the slow read ran
    c.put("k", "old", before)
    assert c.get("k") is None
    c.put("k", "new", c.generation)
    assert c.get("k") == "new"


def test_what_counts_as_a_change():
    assert is_change("POST", "/api/accounts/x/watch", 200)
    assert is_change("DELETE", "/api/accounts/x/watch", 200)
    assert not is_change("GET", "/api/buying-signals", 200)
    assert not is_change("POST", "/api/accounts/x/watch", 404)              # refused: nothing changed
    assert not is_change("POST", "/api/auth/session", 200)                  # renewing a sign-in
    assert not is_change("POST", "/api/telemetry/source-opened", 200)


# ------------------------------------------------------------------ on the endpoint
@pytest.fixture()
def on(monkeypatch):
    c = PageCache(ttl=120)
    monkeypatch.setattr(page_cache, "cache", c)
    return c


def _strip(body):
    """Leaves out what differs between two reads a moment apart, none of it the page's content: the clock time of the weekly buckets
    in the picture at the top, and the side cards' snapshot span."""
    out = {k: v for k, v in body.items() if k not in ("movers", "pulse")}
    out["movers"] = {k: v for k, v in body["movers"].items() if k != "history"}
    out["pulse"] = {**body["pulse"], "weeks": [{k: v for k, v in w.items() if k not in ("start", "end")} for w in body["pulse"]["weeks"]]}
    return out


@pytest.mark.parametrize("q", ["", "rule=PRG-06", "family=COM", "sort=newest", "verdict=core", "sector=banks", "sort=heat&family=PRG"])
def test_the_cached_page_is_the_same_as_a_fresh_read(world, on, q):
    c, h = world["c"], world["h"]
    warm = c.get("/api/buying-signals", headers=h("bdm"))                  # fills the cache with the unfiltered view
    assert warm.headers["X-Page-Cache"] == "miss" and "app;dur=" in warm.headers["Server-Timing"]
    cached = c.get(f"/api/buying-signals?{q}", headers=h("bdm"))
    assert cached.headers["X-Page-Cache"] == "hit"                          # a filter click reads nothing again
    fresh = c.get(f"/api/buying-signals?{q}&fresh=true", headers=h("bdm"))
    assert fresh.headers["X-Page-Cache"] == "miss"
    assert _strip(cached.json()) == _strip(fresh.json())


def test_filters_never_change_what_is_kept(world, on):
    c, h = world["c"], world["h"]
    first = c.get("/api/buying-signals", headers=h("bdm")).json()
    c.get("/api/buying-signals?family=COM", headers=h("bdm"))                # reorders each company's signals on its own copy
    c.get("/api/buying-signals?sort=newest", headers=h("bdm"))
    again = c.get("/api/buying-signals", headers=h("bdm"))
    assert again.headers["X-Page-Cache"] == "hit" and _strip(again.json()) == _strip(first)


def test_news_from_the_worker_shows_on_a_fresh_read_and_a_change_through_the_api_at_once(world, on, conn):
    c, h, o = world["c"], world["h"], world["o"]
    assert "Quiet Bank" not in _names(c.get("/api/buying-signals", headers=h("bdm")).json())
    event(conn, o["quiet"], "Quiet Bank", "payments", days=2)                # the worker found news (written straight to the database)
    conn.commit()
    assert "Quiet Bank" not in _names(c.get("/api/buying-signals", headers=h("bdm")).json())     # kept for up to two minutes
    assert "Quiet Bank" in _names(c.get("/api/buying-signals?fresh=true", headers=h("bdm")).json())   # the page asks again after a check

    body = c.get("/api/buying-signals", headers=h("bdm")).json()
    assert not next(x for x in body["companies"] if x["organization"]["name"] == "Quiet Bank")["organization"]["watched"]
    assert c.post(f"/api/accounts/{o['quiet']}/watch", headers=h("bdm")).status_code == 200
    r = c.get("/api/buying-signals", headers=h("bdm"))
    assert r.headers["X-Page-Cache"] == "miss"                              # the star emptied the cache
    assert next(x for x in r.json()["companies"] if x["organization"]["name"] == "Quiet Bank")["organization"]["watched"]


def test_two_people_never_share_a_kept_page(world, on):
    c, h = world["c"], world["h"]
    seller = c.get("/api/buying-signals", headers=h("bdm"))
    admin = c.get("/api/buying-signals", headers=h("admin"))
    assert admin.headers["X-Page-Cache"] == "miss"
    assert "Owned Elsewhere" not in _names(seller.json())                    # another seller's account
    assert "Owned Elsewhere" in _names(admin.json())
    assert "Owned Elsewhere" not in _names(c.get("/api/buying-signals", headers=h("bdm")).json())
