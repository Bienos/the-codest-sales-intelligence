"""Wake a worker lane when a job is ready, instead of asking the database every few seconds (Supabase bills every byte it sends back).

Migration 0091 sends ``NOTIFY ri_jobs, '<kind>'`` when a job becomes ready. One listening connection per worker process receives it and wakes
the lane that runs that kind. Nothing depends on a notification arriving:

* while notifications work, an idle lane still looks on its own every ``CHECK_S`` seconds (jobs that wait for a later ``run_after``,
  leases that ran out, anything missed);
* the listener is only trusted once the migration's trigger exists, and proves it works by sending itself a probe when it connects and again every ``PROBE_S`` seconds; when a probe does not come
  back (a lost connection, a pooler that does not pass notifications), it reconnects and, until it works again, the lanes go back to the
  old quick polling (``poll_s`` given by the caller).
"""
from __future__ import annotations

import threading
import time
import uuid
from collections.abc import Callable, Iterable

CHANNEL = "ri_jobs"
CHECK_S = 60.0          # an idle lane looks on its own at least this often while notifications work
PROBE_S = 60.0          # the listener checks it still hears itself this often (a pooler can silently drop an idle connection)
PROBE_WAIT_S = 10.0
RETRY_S = 15.0


class Waker:
    def __init__(self, url: str, route: Callable[[str], str], lanes: Iterable[str], *, connect: Callable[[str], object] | None = None,
                 max_idle: dict[str, float] | None = None):
        self.url = url
        self.route = route                                   # job kind -> lane name
        self.events = {name: threading.Event() for name in lanes}
        self.max_idle = max_idle or {}                       # per lane: the longest it sleeps while notifications work (people waiting get a short one)
        self.live = False                                    # True while notifications are known to arrive
        self._connect = connect or _connect
        self._stop = threading.Event()

    # ------------------------------------------------------------------ lanes
    def wait(self, lane: str, poll_s: float) -> None:
        """Called by an idle lane. Returns when a job for it may be ready, or after the fallback interval."""
        ev = self.events[lane]
        ev.wait(min(self.max_idle.get(lane, CHECK_S), CHECK_S) if self.live else poll_s)
        ev.clear()

    def wake_all(self) -> None:
        for ev in self.events.values():
            ev.set()

    def notify(self, kind: str) -> None:
        ev = self.events.get(self.route(kind))
        if ev is not None:
            ev.set()

    # ------------------------------------------------------------------ listener
    def start(self) -> threading.Thread:
        t = threading.Thread(target=self._run, name="job-waker", daemon=True)
        t.start()
        return t

    def stop(self) -> None:
        self._stop.set()

    def _run(self) -> None:
        while not self._stop.is_set():
            conn = None
            try:
                conn = self._connect(self.url)
                conn.execute(f"LISTEN {CHANNEL}")
                while not self._stop.is_set():
                    if not conn.execute("SELECT 1 FROM pg_trigger WHERE tgname='jobs_wake'").fetchone():        # type: ignore[attr-defined]
                        raise ConnectionError("migration 0091 is not applied yet: jobs do not send notifications")
                    if not self._probe(conn):
                        raise ConnectionError("notifications are not arriving")
                    if not self.live:
                        self.live = True
                        print("job waker: listening for new jobs")
                        self.wake_all()                      # look once now: anything that arrived before we listened
                    self._listen(conn, PROBE_S)
            except Exception as exc:  # noqa: BLE001 - the lanes fall back to polling; never let this thread die
                if self.live:
                    print(f"job waker: {type(exc).__name__}: {exc}; polling until it works again")
                self.live = False
                self.wake_all()
                self._stop.wait(RETRY_S)
            finally:
                try:
                    if conn is not None:
                        conn.close()                             # type: ignore[attr-defined]
                except Exception:  # noqa: BLE001
                    pass

    def _probe(self, conn: object) -> bool:
        token = f"probe:{uuid.uuid4().hex}"
        conn.execute("SELECT pg_notify(%s, %s)", (CHANNEL, token))            # type: ignore[attr-defined]
        deadline = time.monotonic() + PROBE_WAIT_S
        while time.monotonic() < deadline:
            for n in conn.notifies(timeout=max(0.1, deadline - time.monotonic())):     # type: ignore[attr-defined]
                if n.payload == token:
                    return True
                self._deliver(n.payload)
            # the generator ended at its timeout
        return False

    def _listen(self, conn: object, seconds: float) -> None:
        end = time.monotonic() + seconds
        while not self._stop.is_set() and time.monotonic() < end:
            for n in conn.notifies(timeout=max(0.1, end - time.monotonic())):         # type: ignore[attr-defined]
                self._deliver(n.payload)

    def _deliver(self, payload: str) -> None:
        if payload.startswith("probe:"):
            return
        self.notify(payload)


def _connect(url: str) -> object:
    import psycopg
    return psycopg.connect(url, autocommit=True, prepare_threshold=None)
