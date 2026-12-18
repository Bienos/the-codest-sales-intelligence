"""Stale while refreshing (ri.page_cache.get_or_load): an older entry is answered at once and read again once in the background; people
asking for the same key at the same moment share one read; a change through the API still empties everything."""
import threading

from ri.page_cache import PageCache


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def test_fresh_then_stale_then_refreshed_in_the_background():
    clock, spawned, reads = Clock(), [], []
    c = PageCache(ttl=120, stale=1800, clock=clock, spawn=spawned.append)

    def load():
        reads.append(1)
        return {"n": len(reads)}
    assert c.get_or_load("k", load) == ({"n": 1}, "miss")
    assert c.get_or_load("k", load) == ({"n": 1}, "hit")
    clock.t += 300                                             # past the two minutes, well inside the stale window
    assert c.get_or_load("k", load) == ({"n": 1}, "stale")     # answered at once with what was kept
    assert c.get_or_load("k", load) == ({"n": 1}, "stale")
    assert len(spawned) == 1                                   # one background read per key at a time
    spawned[0]()
    assert c.get_or_load("k", load) == ({"n": 2}, "hit")


def test_too_old_reads_again_and_fresh_always_reads():
    clock = Clock()
    c = PageCache(ttl=120, stale=1800, clock=clock, spawn=lambda fn: None)
    n = iter(range(10))
    c.get_or_load("k", lambda: next(n))
    clock.t += 2000                                            # past the stale window: read in the request
    assert c.get_or_load("k", lambda: next(n)) == (1, "miss")
    assert c.get_or_load("k", lambda: next(n), fresh=True) == (2, "miss")


def test_a_change_drops_stale_entries_and_a_refresh_started_before_it_is_not_kept():
    clock, spawned = Clock(), []
    c = PageCache(ttl=120, stale=1800, clock=clock, spawn=spawned.append)
    c.get_or_load("k", lambda: "old")
    clock.t += 300
    assert c.get_or_load("k", lambda: "before the change") == ("old", "stale")
    c.clear()                                                  # someone changed something through the API
    spawned[0]()                                               # the background read finishes after the change: not stored
    assert c.get_or_load("k", lambda: "after the change") == ("after the change", "miss")


def test_two_requests_for_the_same_key_share_one_read():
    c = PageCache(ttl=120, stale=1800)
    started, release, reads = threading.Event(), threading.Event(), []

    def slow():
        reads.append(1)
        started.set()
        release.wait(5)
        return "page"
    out = {}
    t = threading.Thread(target=lambda: out.setdefault("a", c.get_or_load("k", slow)))
    t.start()
    started.wait(5)
    u = threading.Thread(target=lambda: out.setdefault("b", c.get_or_load("k", slow)))
    u.start()
    release.set()
    t.join(5)
    u.join(5)
    assert reads == [1] and out["a"] == ("page", "miss") and out["b"] == ("page", "wait")


def test_a_failed_read_lets_the_waiting_request_read_itself():
    c = PageCache(ttl=120, stale=1800)
    started, release = threading.Event(), threading.Event()

    def boom():
        started.set()
        release.wait(5)
        raise RuntimeError("database busy")
    errors, out = [], {}
    t = threading.Thread(target=lambda: _catch(errors, lambda: c.get_or_load("k", boom)))
    t.start()
    started.wait(5)
    u = threading.Thread(target=lambda: out.setdefault("b", c.get_or_load("k", lambda: "page")))
    u.start()
    release.set()
    t.join(5)
    u.join(5)
    assert errors and out["b"] == ("page", "miss")


def _catch(errors, fn):
    try:
        fn()
    except RuntimeError as exc:
        errors.append(exc)
