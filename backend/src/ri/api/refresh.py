"""How fresh the buying signals are, and "Refresh now".

Sources are checked by themselves. The scheduler (``python -m ri.cli schedule``, a cron job) wakes every few minutes and queues one
``source_run`` job for every switched-on source whose own interval (``sources.poll_interval_s``) has passed since its last attempt
(``ri.scheduler.due_sources``). The worker then reads the source, keeps what is new, turns it into events and matches them to the signal
rules. This module only reads that state for the Buying signals page and, when someone asks, queues the same ``source_run`` jobs early.

GET /api/signals/freshness  (accounts.read)
    When the sources behind buying signals were last checked, when the next automatic check is due, whether a check is running now,
    and whether this person may press "Refresh now" (and if not, why, in a code the page turns into words).
    For the latest check by hand (``manual``, kept for ``GIVE_UP_HOURS``): every feed it re-reads (``manual.feeds``: name, group, state and,
    once done, the new items and signals that run produced, from the job's own result), so the page can show what the check is doing.
    Also the collection that does not run through the registry sources (``collection``): the check of each account's own pages
    (accounts scanned in the last 7 days, 24 hours and since midnight UTC, pages watched by kind, the last scan, scans waiting, the rotation's
    progress, its cadence: every watched company daily, a site with nothing to watch weekly, and the worker's page-watch threads) and
    the web searches this month. ``collecting`` is true when any of it is running, so the page does not say that nothing is switched on
    while scans and searches bring signals in; ``last_collected_at`` is the latest of the three. ``blocked: no_sources`` still means only
    that "Refresh now" has no registry source to queue.

POST /api/signals/refresh  (research.request)
    Queues a ``source_run`` for each source that feeds buying signals and is worth checking now. Limits:

    * once per ``COOLDOWN_MINUTES`` for the whole workspace (there is one queue and one set of sources), counted from the last refresh
      that queued work; a press inside the wait answers 429 with Retry-After;
    * only sources that are switched on (the scheduler's own ``SCHEDULED_STATUSES``), that feed buying signals (``SIGNAL_SOURCE_TYPES``),
      and that are free to read: never a search or internal source, never an Exa or Apollo one;
    * a source checked in the last ``RECENT_MINUTES``, already queued or running, or waiting to retry after an error is left alone;
    * every other eligible source is queued, the longest-unchecked first. ``MAX_SOURCES`` is only a safety cap far above the number of
      sources (about 150 in the registry), against a misconfiguration; it is not a working limit;
    * nothing is queued while the background worker is silent (the jobs would only wait), and the cooldown does not start then.

    Budget: the button adds no new kind of paid work. It queues only ``source_run`` jobs, the same jobs the scheduler queues. The model
    that reads new articles runs inside those jobs under the existing hard monthly cap, where background reading stops at 70% of the cap
    (``BudgetedExtractor.reserve_fraction``) so seller checks keep the rest. Unchanged pages are not read again (documents are kept by
    content), so pulling a run forward reads what the next scheduled run would have read anyway. When the reading budget is used up
    the pages are still fetched and wait, marked for reading, until there is budget again. No Exa search, AI research or Apollo lookup
    is started from here.
"""
from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse

from ..access import Principal
from ..db import Conn, q1, qa

COOLDOWN_MINUTES = 15
RECENT_MINUTES = 30
MAX_SOURCES = 300                   # safety cap only (1 Dec 2026: was 60, which left most switched-on feeds out of a check by hand)
WORKER_SILENT_MINUTES = 15          # the same threshold the rest of the app uses for "the worker is alive"
SCHEDULER_SILENT_MINUTES = 20       # the same threshold as the self-test (ri.canary)
GIVE_UP_HOURS = 3                   # a refresh whose jobs have not all finished by then is no longer shown as running
DEFAULT_TICK_SECONDS = 300          # render.yaml runs the scheduler every 5 minutes; ri.scheduler.TICK_SECONDS wins when it exists
SIGNAL_SOURCE_TYPES = ("news", "event", "vendor", "jobs", "procurement", "company_site")
PAID_PROVIDERS = ("exa", "apollo")
NEVER_COLLECTION = ("search", "internal")
ACTIVE = ("scheduled", "retryable_failed", "claimed", "fetching", "parsing", "verifying", "committing")
IN_PROGRESS = ("claimed", "fetching", "parsing", "verifying", "committing")
PERMISSION = "research.request"
AUDIT_TYPE, AUDIT_ID, AUDIT_OP = "buying_signals", "refresh", "signals_refresh"


def tick_seconds() -> int:
    """How often the scheduler wakes. Read from ri.scheduler when it says so; otherwise the cron schedule in render.yaml (every 5 minutes)."""
    from .. import scheduler
    for name in ("TICK_SECONDS", "SCHEDULE_TICK_SECONDS"):
        v = getattr(scheduler, name, None)
        if isinstance(v, (int, float)) and v > 0:
            return int(v)
    fn = getattr(scheduler, "tick_seconds", None)
    if callable(fn):
        try:
            v = fn()
            if isinstance(v, (int, float)) and v > 0:
                return int(v)
        except Exception:  # noqa: BLE001  (a helper that fails must not break the page)
            pass
    return DEFAULT_TICK_SECONDS


def _scheduled_statuses() -> list[str]:
    from .. import scheduler
    return list(getattr(scheduler, "SCHEDULED_STATUSES", ("active", "degraded")))


def signal_sources(conn: Conn) -> list[dict[str, Any]]:
    """The switched-on, free sources that feed buying signals, with when each was last tried and when it is next due."""
    return qa(conn, """
        SELECT s.source_id, s.display_name, s.source_type, s.poll_interval_s, h.state, h.last_attempt_at, h.last_success_at,
               greatest(h.last_attempt_at, h.last_success_at) AS last_checked,
               coalesce(h.last_attempt_at + make_interval(secs => s.poll_interval_s), now()) AS due_at
        FROM sources s LEFT JOIN source_health h USING (source_id)
        WHERE s.status = ANY(%s) AND s.source_type = ANY(%s) AND s.collection_method <> ALL(%s)
          AND lower(s.provider) <> ALL(%s) AND lower(s.source_id) !~ %s
        ORDER BY h.last_attempt_at NULLS FIRST, s.source_id
        """, (_scheduled_statuses(), list(SIGNAL_SOURCE_TYPES), list(NEVER_COLLECTION), list(PAID_PROVIDERS), "(^|[^a-z])(exa|apollo)([^a-z]|$)"))


SCAN_KINDS = ("account_scan", "account_scan_background", "account_scan_now")
ENDPOINT_KINDS = ("feed", "newsroom", "careers", "job_board", "procurement")


def collection(conn: Conn, now: datetime) -> dict[str, Any]:
    """What else collects buying signals besides the registry sources: the check of each account's own pages (newsroom, feeds, careers
    page, job boards, supplier page) and the web searches. Without these figures the page said "No sources switched on yet" while scans
    and searches were running. All cheap reads: account_endpoints (one row per watched page), the scan jobs waiting, this month's Exa
    usage, and the rotation lane's last result."""
    from .. import usage
    from ..sources import scan_rotation
    u = now.astimezone(timezone.utc)
    midnight = datetime(u.year, u.month, u.day, tzinfo=timezone.utc)
    ep = q1(conn, """
        SELECT count(*) AS endpoints, count(DISTINCT organization_id) AS accounts,
               count(DISTINCT organization_id) FILTER (WHERE last_scanned_at > %(d7)s) AS scanned_7d,
               count(DISTINCT organization_id) FILTER (WHERE last_scanned_at > %(d1)s) AS scanned_24h,
               count(DISTINCT organization_id) FILTER (WHERE last_scanned_at >= %(midnight)s) AS scanned_today,
               max(last_scanned_at) AS last_scan_at,
               count(*) FILTER (WHERE last_status = 'failed') AS failing,
               count(*) FILTER (WHERE kind='feed') AS feed, count(*) FILTER (WHERE kind='newsroom') AS newsroom,
               count(*) FILTER (WHERE kind='careers') AS careers, count(*) FILTER (WHERE kind='job_board') AS job_board,
               count(*) FILTER (WHERE kind='procurement') AS procurement
        FROM account_endpoints""", {"d7": now - timedelta(days=7), "d1": now - timedelta(hours=24), "midnight": midnight}) or {}
    queued = q1(conn, "SELECT count(*) AS n FROM jobs WHERE kind = ANY(%s) AND status = ANY(%s)", (list(SCAN_KINDS), list(ACTIVE))) or {"n": 0}
    exa = q1(conn, "SELECT count(*) FILTER (WHERE units > 0) AS searches, max(at) FILTER (WHERE units > 0) AS last_at, coalesce(sum(cost_usd), 0) AS cost "
                   "FROM provider_usage WHERE provider='exa' AND period=%s", (usage.period_now(),)) or {}
    lane = q1(conn, "SELECT last_run_at, last_result FROM scheduler_lanes WHERE lane='scan_rotation'")
    rot = (lane or {}).get("last_result") or {}
    pw = q1(conn, "SELECT extract(epoch FROM now()-at)/60 AS minutes FROM system_heartbeats WHERE component='worker-page-watch'")
    scans = {"accounts_scanned_7d": int(ep.get("scanned_7d") or 0), "accounts_scanned_24h": int(ep.get("scanned_24h") or 0),
             "accounts_scanned_today": int(ep.get("scanned_today") or 0),
             # the cadence: every watched company daily (the setting can lengthen it), a site with nothing to watch weekly
             "every_days": scan_rotation.Limits.from_env().rescan_days, "empty_every_days": scan_rotation.EMPTY_RESCAN_DAYS,
             "page_watch": {"threads": scan_rotation.page_watch_threads(), "running": bool(pw) and float(pw["minutes"]) < WORKER_SILENT_MINUTES},
             "accounts_watched": int(ep.get("accounts") or 0), "endpoints_watched": int(ep.get("endpoints") or 0),
             "endpoints_failing": int(ep.get("failing") or 0), "endpoints_by_kind": {k: int(ep.get(k) or 0) for k in ENDPOINT_KINDS},
             "last_scan_at": ep.get("last_scan_at"), "scans_queued": int(queued["n"]),
             "rotation": {k: rot.get(k) for k in ("queued_today", "targets_checked", "targets_total", "targets_without_website", "sprint_left", "held_by",
                                                  "checked_today", "due", "hot")}
             if rot else None}
    web = {"searches_this_month": int(exa.get("searches") or 0), "last_search_at": exa.get("last_at"),
           "cost_usd_this_month": round(float(exa.get("cost") or 0), 2)}
    return {"account_scans": scans, "web_search": web,
            "active": bool(scans["accounts_scanned_7d"] or scans["scans_queued"] or web["searches_this_month"])}


def _beat(conn: Conn, component: str) -> dict[str, Any] | None:
    return q1(conn, "SELECT at, detail, extract(epoch FROM now()-at)/60 AS minutes FROM system_heartbeats WHERE component=%s", (component,))


def _ai_reading(conn: Conn, worker: dict[str, Any] | None) -> str:
    """Whether new articles are being read by the model: on, paused (the background share of the monthly cap is used), or off (no key)."""
    can = ((worker or {}).get("detail") or {}).get("can") if worker else None
    if isinstance(can, dict) and not can.get("ai"):
        return "off"
    from .. import usage
    row = q1(conn, "SELECT cap, spent, reserved FROM provider_budgets WHERE provider='anthropic' AND kind='monthly' AND period=%s", (usage.period_now(),))
    if not row or float(row["cap"] or 0) <= 0:
        return "off"
    left = float(row["cap"]) - float(row["spent"] or 0) - float(row["reserved"] or 0)
    return "paused" if left < float(row["cap"]) * 0.3 else "on"


def _last_manual(conn: Conn) -> dict[str, Any] | None:
    return q1(conn, "SELECT at, actor, detail FROM audit_events WHERE record_type=%s AND record_id=%s AND operation=%s ORDER BY at DESC, id DESC LIMIT 1",
              (AUDIT_TYPE, AUDIT_ID, AUDIT_OP))


FAILED = ("permanent_failed", "quarantined", "requires_approval", "cancelled")
# The groups the page lists a check's feeds under, in this order, from the source's type (``sources.source_type``).
FEED_GROUPS = ("news", "vendor", "regulator", "tenders", "jobs", "blogs")
_GROUP_OF = {"news": "news", "event": "news", "vendor": "vendor", "regulator": "regulator", "standards_body": "regulator",
             "procurement": "tenders", "jobs": "jobs", "company_site": "blogs"}


def feed_state(status: str) -> str:
    """A job's status in the four words the page uses: waiting (queued, or waiting to retry), reading, done or failed."""
    return "done" if status == "completed" else "failed" if status in FAILED else "reading" if status in IN_PROGRESS else "waiting"


def _feed(r: dict[str, Any]) -> dict[str, Any]:
    """One feed of a check by hand. ``new``/``changed`` are the documents the run stored, ``signals`` the signals it produced (the
    ``source_run`` job's own result); all three are null until the run is done, and for a run that was skipped (``skipped`` says why)."""
    res = r["result"] if isinstance(r["result"], dict) else {}
    state = feed_state(r["status"])
    done = state == "done" and "skipped" not in res

    def n(k: str) -> int | None:
        return int(res.get(k) or 0) if done else None
    return {"source_id": r["sid"], "name": r["display_name"] or r["sid"], "group": _GROUP_OF.get(r["source_type"] or "", "news"), "state": state,
            "new": n("new"), "changed": n("changed"), "signals": n("signals"), "skipped": res.get("skipped") if state == "done" else None,
            "error": (r["last_error_class"] or "failed") if state == "failed" else None}


def _manual_progress(conn: Conn, last: dict[str, Any] | None, p: Principal, now: datetime) -> dict[str, Any] | None:
    if not last:
        return None
    detail = last["detail"] or {}
    ids, corr = detail.get("job_ids"), detail.get("correlation_id")
    recent = last["at"] > now - timedelta(hours=GIVE_UP_HOURS)
    # one row per job of the check (a few hundred at most: MAX_SOURCES); by primary key, because the jobs table keeps every job ever run
    # and this is read every few seconds while a check runs. An older check (past GIVE_UP_HOURS) is only counted.
    cols = ("j.status, j.payload->>'source_id' AS sid, j.result, j.last_error_class, s.display_name, s.source_type" if recent
            else "j.status, NULL AS sid, NULL::jsonb AS result, NULL AS last_error_class, NULL AS display_name, NULL AS source_type")
    base = f"SELECT {cols} FROM jobs j LEFT JOIN sources s ON s.source_id = j.payload->>'source_id' "     # noqa: S608 - fixed SQL
    rows = qa(conn, base + "WHERE j.id = ANY(%s::uuid[])", (ids,)) if ids else qa(conn, base + "WHERE j.correlation_id=%s", (corr,)) if corr else []
    total = len(rows)
    waiting = sum(1 for r in rows if r["status"] in ACTIVE)
    feeds = sorted((_feed(r) for r in rows), key=lambda f: (FEED_GROUPS.index(f["group"]), f["name"].casefold())) if recent else []
    return {"at": last["at"], "by_me": last["actor"] == p.email, "jobs": total, "done": total - waiting,
            "failed": sum(1 for r in rows if r["status"] in FAILED),
            "in_progress": sum(1 for r in rows if r["status"] in IN_PROGRESS), "running": bool(waiting) and recent,
            "feeds": feeds, "new": sum(f["new"] or 0 for f in feeds), "signals": sum(f["signals"] or 0 for f in feeds)}


def freshness(conn: Conn, p: Principal) -> dict[str, Any]:
    now = q1(conn, "SELECT now() AS t")["t"]  # type: ignore[index]
    tick = tick_seconds()
    sources = signal_sources(conn)
    ids = [s["source_id"] for s in sources]
    jobs = q1(conn, """
        SELECT count(*) FILTER (WHERE status = ANY(%s)) AS in_progress,
               count(*) FILTER (WHERE status IN ('scheduled','retryable_failed') AND run_after <= now()) AS queued
        FROM jobs WHERE kind='source_run' AND status = ANY(%s) AND payload->>'source_id' = ANY(%s)""",
              (list(IN_PROGRESS), list(ACTIVE), ids)) or {"in_progress": 0, "queued": 0}
    worker, sched = _beat(conn, "worker"), _beat(conn, "scheduler")
    worker_ok = bool(worker) and float(worker["minutes"]) < WORKER_SILENT_MINUTES
    automatic = bool(sched) and float(sched["minutes"]) < SCHEDULER_SILENT_MINUTES

    last_checked = max((s["last_checked"] for s in sources if s["last_checked"]), default=None)
    next_check = None
    if automatic and sources:
        next_tick = sched["at"] + timedelta(seconds=tick)   # type: ignore[index]
        while next_tick <= now:
            next_tick += timedelta(seconds=tick)
        earliest = min(s["due_at"] for s in sources)
        if earliest <= next_tick:
            next_check = next_tick
        else:      # the first tick at or after the earliest source falls due
            next_check = next_tick + timedelta(seconds=tick * math.ceil((earliest - next_tick).total_seconds() / tick))
    due_next = sum(1 for s in sources if next_check and s["due_at"] <= next_check)

    last = _last_manual(conn)
    manual = _manual_progress(conn, last, p, now)
    cooldown_until = last["at"] + timedelta(minutes=COOLDOWN_MINUTES) if last and last["at"] + timedelta(minutes=COOLDOWN_MINUTES) > now else None
    running = bool(jobs["in_progress"] or jobs["queued"] or (manual and manual["running"]))
    intervals = [int(s["poll_interval_s"]) for s in sources]

    if not p.can(PERMISSION):
        blocked = "permission"
    elif not sources:
        blocked = "no_sources"
    elif not worker_ok:
        blocked = "worker"
    elif manual and manual["running"]:
        blocked = "running"
    elif cooldown_until:
        blocked = "cooldown"
    else:
        blocked = None
    more = collection(conn, now)
    latest = [t for t in (last_checked, more["account_scans"]["last_scan_at"], more["web_search"]["last_search_at"]) if t]
    return {
        "collection": more, "collecting": bool(sources) or more["active"], "last_collected_at": max(latest) if latest else None,
        "now": now, "tick_minutes": max(1, round(tick / 60)),
        "sources": {"watched": len(sources), "checked_24h": sum(1 for s in sources if s["last_checked"] and s["last_checked"] > now - timedelta(hours=24)),
                    "failing": sum(1 for s in sources if s["state"] in ("degraded", "failed", "blocked")),
                    "every_hours": [round(min(intervals) / 3600), round(max(intervals) / 3600)] if intervals else None},
        "last_checked_at": last_checked, "next_check_at": next_check, "due_next": due_next,
        "automatic": automatic, "worker": worker_ok, "ai_reading": _ai_reading(conn, worker),
        "running": running, "in_progress": int(jobs["in_progress"]), "queued": int(jobs["queued"]),
        "manual": manual, "cooldown_minutes": COOLDOWN_MINUTES, "cooldown_until": cooldown_until, "recent_minutes": RECENT_MINUTES,
        "can_refresh": blocked is None, "blocked": blocked,
        "poll_seconds": 5 if manual and manual["running"] else 20 if running else 60,
    }


class RefreshRefused(Exception):
    def __init__(self, status: int, code: str, message: str, retry_after: int | None = None):
        super().__init__(message)
        self.status, self.code, self.message, self.retry_after = status, code, message, retry_after


def refresh(conn: Conn, p: Principal) -> dict[str, Any]:
    """Queue early checks of the sources behind buying signals. Serialised per workspace so two presses never both pass the cooldown."""
    from ..audit import audit
    from ..jobs.queue import enqueue

    conn.execute("SELECT pg_advisory_xact_lock(hashtext('signals-refresh'))")
    state = freshness(conn, p)
    if state["blocked"] == "no_sources":
        raise RefreshRefused(409, "no_sources", "No sources are switched on yet, so there is nothing to check.")
    if state["blocked"] == "worker":
        raise RefreshRefused(409, "worker", "The background worker is not running, so a check would only wait in the queue. Try again later.")
    if state["blocked"] == "running":
        raise RefreshRefused(409, "running", "A check is already running.")
    if state["blocked"] == "cooldown":
        wait = max(1, math.ceil((state["cooldown_until"] - state["now"]).total_seconds()))
        raise RefreshRefused(429, "cooldown", f"Sources were checked by hand less than {COOLDOWN_MINUTES} minutes ago. Try again in {math.ceil(wait / 60)} min.", wait)

    now = state["now"]
    busy = {r["sid"] for r in qa(conn, "SELECT DISTINCT payload->>'source_id' AS sid FROM jobs WHERE kind='source_run' AND status = ANY(%s)", (list(ACTIVE),))}
    picked, skipped = [], {"recent": 0, "queued": 0, "limit": 0}
    for s in signal_sources(conn):
        if s["source_id"] in busy:
            skipped["queued"] += 1                     # already queued, running, or backing off after an error: never jumped
        elif s["last_checked"] and s["last_checked"] > now - timedelta(minutes=RECENT_MINUTES):
            skipped["recent"] += 1
        elif len(picked) >= MAX_SOURCES:
            skipped["limit"] += 1
        else:
            picked.append(s["source_id"])
    if not picked:
        return {"queued": 0, "skipped": skipped, "freshness": state}

    stamp = now.strftime("%Y%m%dT%H%M%S")
    corr = f"signals-refresh:{stamp}"
    queued, job_ids = 0, []
    for sid in picked:
        jid, created = enqueue(conn, "source_run", {"source_id": sid}, idempotency_key=f"source_run:{sid}:refresh:{stamp}", max_attempts=2, correlation_id=corr)
        queued += int(created)
        job_ids.append(jid)
    audit(conn, actor=p.email, operation=AUDIT_OP, record_type=AUDIT_TYPE, record_id=AUDIT_ID,
          detail={"correlation_id": corr, "queued": queued, "job_ids": job_ids, "sources": picked, "skipped": skipped})
    return {"queued": queued, "skipped": skipped, "freshness": freshness(conn, p)}


def register_refresh(app: FastAPI) -> None:
    from .auth import require

    @app.get("/api/signals/freshness")
    def signals_freshness(request: Request, p: Principal = Depends(require("accounts.read"))):
        with request.app.state.db.tx() as conn:
            return freshness(conn, p)

    @app.post("/api/signals/refresh")
    def signals_refresh(request: Request, p: Principal = Depends(require(PERMISSION))):
        try:
            with request.app.state.db.tx() as conn:
                return refresh(conn, p)
        except RefreshRefused as exc:
            headers = {"Retry-After": str(exc.retry_after)} if exc.retry_after else None
            return JSONResponse({"detail": exc.message, "code": exc.code}, status_code=exc.status, headers=headers)

