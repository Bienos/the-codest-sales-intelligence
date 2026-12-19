"""A small in-memory cache for the expensive part of read-heavy pages (Buying signals first).

Why: the Buying signals page used to read everything again (about ten queries, the slowest over a second on a busy database) for every
click, though the filters (kind, family, sector, sort, core only, new companies) only reshape rows already read. The expensive part is now
read once per person and view and kept here for a short while; every filter click reuses it.

How it stays correct:

* entries live ``TTL_SECONDS`` at most, so news from the background worker shows within that time even if nothing else happens;
* the page asks for a fresh read (``fresh=1``) when the signal check it watches has finished, or when the person retries;
* any successful change made through the API (a POST, PATCH, PUT or DELETE other than sign-in and telemetry: a star, a dismissal, an
  edited contact, an administrator's change) clears the whole cache (``app.py``), so what someone just did shows at once;
* a read that started before such a change is not stored (``generation``), so it cannot bring old data back;
* entries are per person (role, team, CRM user, permissions): two people never share one, because who may see which account differs.

Speed (``get_or_load``, December 2026): production reads of these pages took tens of seconds on a busy database, and nearly every visit was a
miss. So:

* an entry older than ``ttl`` but younger than ``stale`` is answered at once and read again in one background thread (stale while
  refreshing); a change through the API still empties everything, so this never shows anyone data from before their own change;
* people asking for the same key at the same moment (the Today page and the sidebar both build Buying signals) wait for one read
  instead of starting one each.

The API runs as one process (``ri.cli serve``), so one in-memory cache is enough. It lives only in memory and is empty after a restart.
"""
from __future__ import annotations

import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Hashable
from typing import Any

TTL_SECONDS = 120
STALE_SECONDS = 30 * 60   # past TTL_SECONDS and inside this: answered at once and read again in the background
MAX_ENTRIES = 64          # a few people x a few views; each entry is a few hundred KB at most, well inside the API's 512 MB


class PageCache:
    def __init__(self, ttl: float = TTL_SECONDS, max_entries: int = MAX_ENTRIES, clock: Callable[[], float] = time.monotonic,
                 stale: float = STALE_SECONDS, spawn: Callable[[Callable[[], None]], None] | None = None):
        self.ttl, self.max_entries, self._clock = ttl, max_entries, clock
        self.stale = max(stale, ttl)
        self._data: OrderedDict[Hashable, tuple[float, Any]] = OrderedDict()     # key -> (expires at, value)
        self._stored: dict[Hashable, float] = {}                                   # key -> when it was stored (for stale answers)
        self._lock = threading.Lock()
        self._generation = 0
        self._loading: dict[Hashable, threading.Event] = {}                        # key -> set when the read in flight finishes
        self._spawn = spawn or (lambda fn: threading.Thread(target=fn, name="page-cache-refresh", daemon=True).start())
        self.hits = self.misses = self.stale_hits = 0

    @property
    def generation(self) -> int:
        """Changes on every ``clear``: take it before reading, hand it to ``put``."""
        with self._lock:
            return self._generation

    def get(self, key: Hashable) -> Any | None:
        """The value while it is fresh (younger than ``ttl``), else None. A stale value is kept for ``get_or_load``."""
        with self._lock:
            item = self._data.get(key)
            if item is None or item[0] <= self._clock():
                self.misses += 1
                return None
            self._data.move_to_end(key)
            self.hits += 1
            return item[1]

    def peek(self, key: Hashable) -> tuple[Any, bool] | None:
        """What is kept for ``key`` without reading anything: ``(value, fresh)`` while the entry is younger than ``ttl`` (fresh) or than
        ``stale`` (not fresh: usable while a new read runs), else None. For callers that must never wait for a read (Today)."""
        with self._lock:
            item = self._data.get(key)
            if item is None:
                return None
            now = self._clock()
            if item[0] > now:
                return item[1], True
            stored = self._stored.get(key)
            return (item[1], False) if stored is not None and now - stored < self.stale else None

    def get_or_load(self, key: Hashable, load: Callable[[], Any], *, fresh: bool = False) -> tuple[Any, str]:
        """The value for ``key`` and how it was answered: ``hit`` (fresh), ``stale`` (older than ``ttl``, younger than ``stale``: answered
        now, read again in the background), ``wait`` (another request was reading it: its result) or ``miss`` (read here). ``fresh``
        always reads (and still lets others wait for that read)."""
        while True:
            with self._lock:
                now = self._clock()
                item = self._data.get(key)
                age = now - self._stored[key] if item is not None and key in self._stored else None
                if not fresh and item is not None and item[0] > now:
                    self._data.move_to_end(key)
                    self.hits += 1
                    return item[1], "hit"
                if not fresh and item is not None and age is not None and age < self.stale:
                    self.stale_hits += 1
                    start = key not in self._loading
                    if start:
                        self._loading[key] = threading.Event()
                    value = item[1]
                    if start:
                        generation = self._generation
                        self._spawn(lambda g=generation: self._load_background(key, load, g))
                    return value, "stale"
                waiting = self._loading.get(key)
                if waiting is None:
                    self._loading[key] = threading.Event()
                    generation = self._generation
                    self.misses += 1
                    break
            waiting.wait(timeout=120)
            with self._lock:
                item = self._data.get(key)
                if item is not None and item[0] > self._clock():
                    self.hits += 1
                    return item[1], "wait"
            fresh = True                           # the read we waited for failed, timed out or was dropped by a change: read ourselves
        return self._load_into(key, load, generation), "miss"

    def _load_background(self, key: Hashable, load: Callable[[], Any], generation: int) -> None:
        try:
            self._load_into(key, load, generation)
        except Exception:  # noqa: BLE001  (logged in _load_into; the stale value stays until it ages out)
            pass

    def _load_into(self, key: Hashable, load: Callable[[], Any], generation: int) -> Any:
        try:
            value = load()
            self.put(key, value, generation)
            return value
        except Exception:
            import logging
            logging.getLogger("ri.page_cache").exception("page cache read failed for %s", key[0] if isinstance(key, tuple) and key else key)
            raise
        finally:
            with self._lock:
                ev = self._loading.pop(key, None)
            if ev is not None:
                ev.set()

    def put(self, key: Hashable, value: Any, generation: int) -> None:
        """Stores ``value`` unless the cache was cleared since ``generation`` was taken (the value may predate that change)."""
        with self._lock:
            if generation != self._generation:
                return
            self._data[key] = (self._clock() + self.ttl, value)
            self._stored[key] = self._clock()
            self._data.move_to_end(key)
            while len(self._data) > self.max_entries:
                old, _ = self._data.popitem(last=False)
                self._stored.pop(old, None)

    def clear(self) -> None:
        with self._lock:
            self._data.clear()
            self._stored.clear()
            self._generation += 1

    def __len__(self) -> int:
        with self._lock:
            return len(self._data)


cache = PageCache()

# Changes that do not alter what any page shows: signing in, renewing a session, product telemetry.
_NOT_A_CHANGE = ("/api/auth/", "/api/telemetry/")


def is_change(method: str, path: str, status: int) -> bool:
    """Whether a finished request changed data that a cached page may show."""
    return method in ("POST", "PATCH", "PUT", "DELETE") and status < 400 and not path.startswith(_NOT_A_CHANGE)
