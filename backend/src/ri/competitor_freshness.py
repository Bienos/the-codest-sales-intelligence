"""How fresh the competitor tracker is, and "Check now" for one firm (docs/reviews/data-freshness-review.md).

The Competitors page used to say only "Data as of <month of the research seed>", although collectors check every firm every day or week. This
reads what they recorded (``competitor_watch``: last run and last error per firm and check; ``competitor_cases``) and answers:

* per check: what it reads, how often, when it last ran for any firm and for the oldest firm, how many firms it covers and how many failed;
* per firm: when it was last checked by anything, when each check ran, which are late (past twice their cadence) and whether a "Check now"
  is running;
* how many collected moves wait for review (they are not on the page until a person confirms them, so a long queue means the page is behind
  what was collected).

GET /api/competitors/freshness                 (competitors.read)
POST /api/competitors/{key}/refresh            (competitors.read + research.request)
    Queues ``competitor_refresh`` for that firm on the interactive lane: every per-firm check at once (competitor_watch.refresh_firm), then its
    case studies. Limits: one at a time per firm, once per COOLDOWN_MINUTES per firm, at most PER_HOUR presses per workspace an hour, and
    nothing while the worker is silent. Cost: at most one Exa news search (inside the monthly Exa cap) and a few model calls for new case
    studies (inside the monthly model cap); the rest are free public pages.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from .db import Conn, q1, qa

COOLDOWN_MINUTES = 30
PER_HOUR = 12
WORKER_SILENT_MINUTES = 15
ACTIVE = ("scheduled", "retryable_failed", "claimed", "fetching", "parsing", "verifying", "committing")
AUDIT_OP = "competitor_refresh"

# check -> (what people call it, what it reads, days between runs by tier 1/2/3; None: not run for that tier)
CHECKS: dict[str, tuple[str, str, tuple[int | None, int | None, int | None]]] = {
    "homepage": ("Homepage headline", "The first heading of their homepage", (7, 7, 30)),
    "news": ("News", "Pages from recent weeks that name them (web search)", (7, 30, None)),
    "sitemap": ("New pages on their site", "Their sitemap: new service, industry, case-study and pricing pages", (7, 7, 30)),
    "feed": ("Their blog and news feed", "Their own RSS or Atom feed", (7, 7, 30)),
    "cases": ("Case studies read", "Each case study: client, industry, country, what was built, technologies and languages", (7, 14, 30)),
    "careers": ("Open roles", "Their job system or NoFluffJobs: the mix of roles they hire for", (7, 7, 30)),
    "clutch": ("Clutch", "Rating, reviews and the latest review quotes", (30, 30, 30)),
    "krs": ("Polish register (KRS)", "Board members and the latest entry", (30, 30, 30)),
    "ch": ("UK Companies House", "Active officers", (30, 30, 30)),
    "aws": ("AWS partner listing", "Partner tier, certifications and competencies", (30, 30, 30)),
    "gdelt": ("GDELT news index", "News that names them (off unless switched on)", (7, 7, None)),
}
SHARED = {   # checks that read one shared list for every firm (kept under the key '_all')
    "awards": ("Public contract awards", "Awards won by a tracked firm, from the stored award notices", 1),
    "tenders": ("Tenders won (PL, UK)", "BZP, Contracts Finder and Find a Tender award notices", 1),
    "jobs": ("justjoin.it offers", "Active offers per firm on justjoin.it", 7),
    "partners": ("Vendor partner pages", "Partner lists of core-banking vendors", 30),
}


def _iso(t: datetime | None) -> str | None:
    return t.isoformat() if t else None


def sources_off_now() -> set[str]:
    from .competitor_watch import sources_off
    return set(sources_off())


def globally_off() -> set[str]:
    """Checks switched off for every firm: the owner's RI_COMPETITOR_SOURCES_OFF, and GDELT unless RI_GDELT_ENABLED is on."""
    from .competitor_sources import GDELT_ON
    from .competitor_watch import sources_off
    return set(sources_off()) | (set() if GDELT_ON() else {"gdelt"})


def _late(r: dict[str, Any] | None, days: int, now: datetime) -> bool:
    """Past twice its cadence since the last SUCCESS (migration 0122): a check that keeps failing is late, however recently it was tried.
    A check that was never attempted is not late yet (it is waiting for its first run)."""
    if not r or not r.get("last_run_at"):
        return False
    ok = r.get("last_success_at")
    since = ok or r.get("last_run_at")
    return now - since > timedelta(days=2 * days) or (ok is None and bool(r.get("consecutive_failures")) and r.get("consecutive_failures", 0) >= 3)


def _beat_minutes(conn: Conn, component: str) -> float | None:
    r = q1(conn, "SELECT extract(epoch FROM now()-at)/60 AS m FROM system_heartbeats WHERE component=%s", (component,))
    return float(r["m"]) if r and r["m"] is not None else None


def active_refreshes(conn: Conn) -> dict[str, dict[str, Any]]:
    rows = qa(conn, "SELECT payload->>'key' AS key, status, created_at FROM jobs WHERE kind='competitor_refresh' AND status = ANY(%s)", (list(ACTIVE),))
    return {r["key"]: {"status": r["status"], "since": _iso(r["created_at"])} for r in rows}


def _last_press(conn: Conn, key: str) -> datetime | None:
    r = q1(conn, "SELECT max(at) AS at FROM audit_events WHERE operation=%s AND record_type='competitor' AND record_id=%s", (AUDIT_OP, key))
    return r["at"] if r else None


def freshness(conn: Conn, can_refresh: bool, firms_of: str = "all") -> dict[str, Any]:
    """``firms_of``: "all" (every firm's detail, as before), "none" (only the totals the strip shows) or one firm's key. ``refreshing``
    always lists the firms a "Check now" is running for, so a page that asked for no firm still sees one end."""
    from .competitor_watch import tracked
    now = q1(conn, "SELECT now() AS t")["t"]  # type: ignore[index]
    comps = tracked(conn, lean=True)                 # key and tier only: no battlecard text
    tiers = {c["key"]: c["tier"] for c in comps}
    rows = qa(conn, "SELECT competitor_key, check_name, last_run_at, last_error, last_success_at, last_complete_success_at, completeness, "
                    "consecutive_failures, next_retry_at FROM competitor_watch")
    per: dict[str, dict[str, dict[str, Any]]] = {}
    for r in rows:
        per.setdefault(r["competitor_key"], {})[r["check_name"]] = r
    # a source a person switched off for a firm (ri/competitor_sourceplan.py) is not late or failing: it is not read any more
    off: set[tuple[str, str]] = {(r["competitor_key"], r["check_name"]) for r in qa(conn, "SELECT competitor_key, check_name FROM competitor_source_overrides")}
    # ...and a source switched off for every firm: by the owner (RI_COMPETITOR_SOURCES_OFF), or GDELT while RI_GDELT_ENABLED is off. Its old
    # errors and its age are not a failure or a delay: it is not read at all
    listed = set(off) | {(c["key"], name) for name in sources_off_now() for c in comps}    # shown per firm: a person's or the owner's choice
    off |= {(c["key"], name) for name in globally_off() for c in comps}                   # GDELT disabled is a platform default: not listed
    checks = []
    for name, (label, what, days) in CHECKS.items():
        switched = sum(1 for c in comps if days[c["tier"] - 1] and (c["key"], name) in off)
        firms = [c for c in comps if days[c["tier"] - 1] and (c["key"], name) not in off]
        ran = [per.get(c["key"], {}).get(name) for c in firms]
        oks = [r["last_success_at"] for r in ran if r and r["last_success_at"]]
        late = sum(1 for c, r in zip(firms, ran, strict=True) if _late(r, days[c["tier"] - 1], now))
        checks.append({"key": name, "label": label, "what": what, "everyDays": [d for d in days], "firms": len(firms), "covered": len(oks),
                       "newest": _iso(max(oks, default=None)), "oldest": _iso(min(oks, default=None)), "late": late,
                       "errors": sum(1 for r in ran if r and r["last_error"]),
                       "failing": sum(1 for r in ran if r and r["completeness"] == "failed"),
                       "partial": sum(1 for r in ran if r and r["completeness"] == "partial"),
                       "attempted": sum(1 for r in ran if r and r["last_run_at"]), "switchedOff": switched})
    shared = []
    for name, (label, what, days) in SHARED.items():
        r = per.get("_all", {}).get(name)
        shared.append({"key": name, "label": label, "what": what, "everyDays": days, "at": _iso(r["last_success_at"]) if r else None,
                       "attemptedAt": _iso(r["last_run_at"]) if r else None, "completeness": r["completeness"] if r else None,
                       "late": _late(r, days, now), "error": r["last_error"] if r else None})
    running = active_refreshes(conn)
    presses = {r["record_id"]: r["at"] for r in qa(conn, "SELECT record_id, max(at) AS at FROM audit_events WHERE operation=%s AND record_type='competitor' "
                                                         "AND at > now() - make_interval(mins => %s) GROUP BY record_id", (AUDIT_OP, COOLDOWN_MINUTES))}
    firms: dict[str, Any] = {}
    for c in comps:
        if firms_of != "all" and c["key"] != firms_of:
            continue
        mine = per.get(c["key"], {})
        mine_off = sorted(k for k in CHECKS if (c["key"], k) in listed)
        skip = {k for k in CHECKS if (c["key"], k) in off}
        ats = [r["last_success_at"] for r in mine.values() if r["last_success_at"]]
        late = [k for k, (_, _, days) in CHECKS.items() if (d := days[c["tier"] - 1]) and k not in skip and _late(mine.get(k), d, now)]
        last_press = presses.get(c["key"])
        cool = last_press + timedelta(minutes=COOLDOWN_MINUTES) if last_press and last_press + timedelta(minutes=COOLDOWN_MINUTES) > now else None
        firms[c["key"]] = {"checkedAt": _iso(max(ats, default=None)), "oldestCheck": _iso(min(ats, default=None)),
                           "checks": {k: {"at": _iso(r["last_success_at"]), "attemptedAt": _iso(r["last_run_at"]), "completeness": r["completeness"],
                                          "failures": r["consecutive_failures"], "retryAt": _iso(r["next_retry_at"]), "error": r["last_error"]}
                                      for k, r in mine.items()},
                           "late": late, "errors": sorted(k for k, r in mine.items() if r["last_error"] and k not in skip), "switchedOff": mine_off,
                           "refreshing": running.get(c["key"]), "cooldownUntil": _iso(cool), "tier": tiers[c["key"]]}
    waiting = q1(conn, "SELECT count(*) AS n, min(created_at) AS oldest FROM competitor_moves WHERE status='candidate'") or {}
    confirmed = q1(conn, "SELECT max(reviewed_at) AS t FROM competitor_moves WHERE status='confirmed' AND added_by <> 'seed'")
    worker = _beat_minutes(conn, "worker")
    from .competitor_cases import status as cases_status
    return {"now": _iso(now), "checks": checks, "shared": shared, "firms": firms, "refreshing": sorted(k for k in running if k in tiers),
            "review": {"waiting": int(waiting.get("n") or 0), "oldest": _iso(waiting.get("oldest")),
                       "lastConfirmed": _iso((confirmed or {}).get("t"))},
            "cases": cases_status(conn), "worker": worker is not None and worker < WORKER_SILENT_MINUTES,
            "canRefresh": can_refresh, "cooldownMinutes": COOLDOWN_MINUTES}


class Refused(Exception):
    def __init__(self, status: int, code: str, message: str, retry_after: int | None = None):
        super().__init__(message)
        self.status, self.code, self.message, self.retry_after = status, code, message, retry_after


def refresh(conn: Conn, key: str, actor: str) -> dict[str, Any]:
    """Queue every per-firm check for one firm now. Serialised per workspace so two presses never both pass the limits."""
    from .audit import audit
    from .jobs.queue import enqueue
    conn.execute("SELECT pg_advisory_xact_lock(hashtext('competitor-refresh'))")
    if not q1(conn, "SELECT 1 FROM competitors WHERE key=%s AND retired_at IS NULL AND NOT is_us", (key,)):
        raise Refused(404, "not_found", "No such competitor.")
    if key in active_refreshes(conn):
        raise Refused(409, "running", "A check of this firm is already running.")
    worker = _beat_minutes(conn, "worker")
    if worker is None or worker >= WORKER_SILENT_MINUTES:
        raise Refused(409, "worker", "The background worker is not running, so a check would only wait in the queue. Try again later.")
    now = q1(conn, "SELECT now() AS t")["t"]  # type: ignore[index]
    last = _last_press(conn, key)
    if last and last + timedelta(minutes=COOLDOWN_MINUTES) > now:
        wait = int((last + timedelta(minutes=COOLDOWN_MINUTES) - now).total_seconds()) + 1
        raise Refused(429, "cooldown", f"This firm was checked by hand less than {COOLDOWN_MINUTES} minutes ago. Try again in {max(1, wait // 60)} min.", wait)
    hour = q1(conn, "SELECT count(*) AS n FROM audit_events WHERE operation=%s AND at > now() - interval '1 hour'", (AUDIT_OP,))
    if int((hour or {}).get("n") or 0) >= PER_HOUR:
        raise Refused(429, "busy", f"{PER_HOUR} firms were checked by hand in the last hour. Try again later.", 900)
    stamp = now.strftime("%Y%m%dT%H%M%S")
    jid, _ = enqueue(conn, "competitor_refresh", {"key": key}, idempotency_key=f"competitor_refresh:{key}:{stamp}", max_attempts=1,
                     correlation_id=f"competitor-refresh:{key}:{stamp}")
    audit(conn, actor=actor, operation=AUDIT_OP, record_type="competitor", record_id=key, detail={"job_id": jid})
    return {"queued": True, "job_id": jid, "key": key}
