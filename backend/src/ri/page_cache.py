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

The API runs as one process (``ri.cli serve``), so one in-memory cache is enough. It lives only in memory and is empty after a restart.
"""
from __future__ import annotations

import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Hashable
from typing import Any

TTL_SECONDS = 120
MAX_ENTRIES = 64          # a few people x a few views; each entry is a few hundred KB at most, well inside the API's 512 MB


class PageCache:
    def __init__(self, ttl: float = TTL_SECONDS, max_entries: int = MAX_ENTRIES, clock: Callable[[], float] = time.monotonic):
        self.ttl, self.max_entries, self._clock = ttl, max_entries, clock
        self._data: OrderedDict[Hashable, tuple[float, Any]] = OrderedDict()
        self._lock = threading.Lock()
        self._generation = 0
        self.hits = self.misses = 0

    @property
    def generation(self) -> int:
        """Changes on every ``clear``: take it before reading, hand it to ``put``."""
        with self._lock:
            return self._generation

    def get(self, key: Hashable) -> Any | None:
        with self._lock:
            item = self._data.get(key)
            if item is None or item[0] <= self._clock():
                if item is not None:
                    del self._data[key]
                self.misses += 1
                return None
            self._data.move_to_end(key)
            self.hits += 1
            return item[1]

    def put(self, key: Hashable, value: Any, generation: int) -> None:
        """Stores ``value`` unless the cache was cleared since ``generation`` was taken (the value may predate that change)."""
        with self._lock:
            if generation != self._generation:
                return
            self._data[key] = (self._clock() + self.ttl, value)
            self._data.move_to_end(key)
            while len(self._data) > self.max_entries:
                self._data.popitem(last=False)

    def clear(self) -> None:
        with self._lock:
            self._data.clear()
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
