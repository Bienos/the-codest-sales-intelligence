"""Rotating check of EVERY ICP company's own pages (careers page, job boards, newsroom, blog, investor page, feeds, supplier page).

Why: until 1 Dec 2026 only target accounts were checked, every 14 days at best, and a careers page or newsroom was stored as one blob, so
a new job advert or press release was only "the page changed". Now every ICP company in the database is watched, item by item
(``sources.page_items``): new adverts feed the hiring rules, new posts go to the word check and the AI reading.

Which companies (``watch_sql``, the one definition)
  * a website (``canonical_domain``); a company, group or subsidiary (never a public body, ``target_market.commercial_sql``); not set
    aside by a person; not state-owned; not a seller (software houses, nearshore vendors, IT consultancies, integrators, agencies, GFT);
  * and either a target account (``target_market.target_sql``) or in one of the five ICP segments (``icp``) and not marked "Out of scope"
    by the lead list. Companies with an active "stop" finding are left out by the rotation, as before.

How often (``interval_days``), since 1 Dec 2026 every watched company every day
  * ``DEFAULT_RESCAN_DAYS`` (1): every watched company daily (``RI_SCAN_ROTATION_RESCAN_DAYS`` can lengthen it, never under
    ``MIN_RESCAN_DAYS`` = 1). The hot ones (``is_hot``: a target account that is P1 or P2 on the lead list, or got a buying signal in the last
    14 days) are daily too and go first each day;
  * ``EMPTY_RESCAN_DAYS`` (7): a company whose site showed nothing to watch (its pages are looked for again then);
  * inside a scan, an endpoint that failed 5 checks in a row rests for 14 days (``account_scan.paused``).
  Order: never checked first (P1, P2, P3, then target accounts, the master list, the account score), then the due hot ones, then whoever
  is most overdue.

New companies (``queue_new_company``): the places that add or link a company (sheet import, company-match review, a qualified candidate,
company facts that found the website or the sector, the Pipedrive link) call it; it queues the first look at once when the company is
watched and has never been looked at, at most ``NEW_MAX_QUEUED`` such jobs waiting at a time (a big import is then taken by this lane,
never-checked first, at the backlog pace).

What it skips
  * an account with a scan job already waiting or running (any scan kind, so a seller's button press or the daily check is never doubled);
  * an account whose scan job failed or was refused in the last ``FAILED_PAUSE_DAYS`` (3) days;
  * an account this lane already queued today (the idempotency key ``scan-rotation:<account>:<day>``).

Limits (``Limits``, settings ``RI_SCAN_ROTATION_*``) and the page-watch lane
  * The jobs run on the worker's own PAGE-WATCH lane (``PAGE_WATCH_KINDS``, ``RI_PAGE_WATCH_THREADS`` threads, default 6, each with its own
    database connection), never on the background lane, so feeds, AI reading and the Gmail and Lemlist syncs are never held up by scans.
    A person's "Check pages now" (``NOW_KIND``) is taken by that lane before the rotation's queue.
  * The step runs at every scheduler tick (5 minutes) and keeps the lane's queue topped up: ``per_run`` 120 a tick, ``max_queued`` 120 jobs
    waiting or running at once (6 threads x 300 s / about 15 s a company is about 120 a tick), ``per_day`` 2,000 accounts a UTC day.
    About 1,600 watched companies with a website: a full daily sweep takes about 70 to 90 minutes.
  * Cheap ticks: while the queue is full, or every due company is already queued and the next one falls due later (``idle_until``), a tick
    reuses the figures of the last full run (``full_at``, at most ``FULL_REFRESH_MINUTES`` old) and reads three counts instead of every
    watched company (database egress).
  * A scan reads each of a company's pages once (2 to 6 requests, plus robots.txt), one request per second per host at most across all
    threads (``account_scan.PoliteClient``, ``SHARED_PACER``). Looking for a company's pages (home page, sitemap, careers page, job-board
    guesses) happens once and then every 30 days.
  * Coverage sprint and backlog: while P1/P2 accounts or any watched company wait for their first check, at least the sprint or backlog pace.

Money and the AI
  * Reading pages costs nothing: public pages and public job-board interfaces only, through the safe client, robots.txt honoured.
  * New items are read by the AI through the existing ``BudgetedExtractor`` inside the ``account_scan`` job handler, only after the free
    word check, with the reserve the daily check uses (background reading stops at 70% of the monthly AI limit, ``AI_RESERVE_FRACTION``).
    The lane stops queueing at that point too. With no AI limit saved, accounts are still checked (items are kept for later reading).

The jobs run on the worker's PAGE-WATCH lane (``KIND``, ``NOW_KIND``); the handler is the same function as ``account_scan``.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from ..db import Conn, q1, qa
from ..icp import SELLER, SELLER_NAME, _pg
from ..jobs.queue import enqueue
from ..target_market import _kept, commercial_sql, in_icp_sql, target_sql

KIND = "account_scan_background"      # job kind: the rotation's account scan, on the worker's page-watch lane
NOW_KIND = "account_scan_now"         # job kind: a person's "Check pages now" (a list or a selection), page-watch lane, before the rotation
INTERACTIVE_KIND = "account_scan"     # job kind a seller's single button press and the daily / weekly checks use (interactive lane)
PAGE_WATCH_KINDS = (NOW_KIND, KIND)   # what the page-watch lane takes, in this order; the background lane never takes them
SCAN_KINDS = (INTERACTIVE_KIND, KIND, NOW_KIND)
DEFAULT_THREADS = 6                   # page-watch threads (RI_PAGE_WATCH_THREADS, 1-16), one database connection each
CORRELATION = "scan-rotation"
KEY_PREFIX = "scan-rotation"          # idempotency key: scan-rotation:<organization id>:<UTC day>
NEW_KEY = "page-watch-new"            # idempotency key of a new company's first look: page-watch-new:<organization id>
NEW_MAX_QUEUED = 25                   # first looks waiting at once; beyond that this lane takes them (never-checked first)

DEFAULT_PER_DAY = 2000                # accounts queued in a UTC day: every watched company (about 1,600) daily, with room to spare
DEFAULT_PER_RUN = 120                 # accounts per run; the step runs at every 5-minute tick
DEFAULT_MAX_QUEUED = 120              # jobs of this lane waiting or running at once: one tick's work for 6 threads at about 15 s a company
DEFAULT_RESCAN_DAYS = 1               # every watched company daily
HOT_RESCAN_DAYS = 1                   # P1/P2 targets and targets with a signal in the last HOT_SIGNAL_DAYS: daily, and first each day
HOT_SIGNAL_DAYS = 14
EMPTY_RESCAN_DAYS = 7                 # nothing found to watch on the site: look again weekly
MIN_RESCAN_DAYS = 1                   # a setting can lengthen the interval, never shorten it below this
FULL_REFRESH_MINUTES = 60             # a cheap tick reuses the last full run's figures at most this long
REDISCOVER_DAYS = 30                  # a company's pages are looked for again this often
SPRINT_PER_DAY = 150                  # while P1/P2 accounts wait for their first check
SPRINT_PER_RUN = 8
SPRINT_MAX_QUEUED = 16
BACKLOG_PER_DAY = 2000                # while any watched company has never been looked at: clear them all in about half a day,
BACKLOG_PER_RUN = 120                 # never-checked first (P1, P2, P3, targets...), then back to the normal pace
BACKLOG_MAX_QUEUED = 120
SPRINT_PRIORITIES = ("P1", "P2")
FAILED_PAUSE_DAYS = 3                 # an account whose scan failed is not queued again for this long
AI_RESERVE_FRACTION = 0.3             # the same reserve as jobs.handlers.account_scan sets on its extractor: stop at 70% of the monthly AI limit

IN_FLIGHT = ("scheduled", "claimed", "fetching", "parsing", "verifying", "committing", "retryable_failed", "requires_approval")
FAILED = ("permanent_failed", "quarantined")


def _int_env(name: str, default: int, low: int, high: int) -> int:
    try:
        return min(max(int(os.environ.get(name, default)), low), high)
    except (TypeError, ValueError):
        return default


def page_watch_threads() -> int:
    """Threads of the worker's page-watch lane (``RI_PAGE_WATCH_THREADS``, 1-16, default 6). Each holds one database connection."""
    return _int_env("RI_PAGE_WATCH_THREADS", DEFAULT_THREADS, 1, 16)


@dataclass(frozen=True)
class Limits:
    per_day: int = DEFAULT_PER_DAY
    per_run: int = DEFAULT_PER_RUN
    max_queued: int = DEFAULT_MAX_QUEUED
    rescan_days: int = DEFAULT_RESCAN_DAYS

    @classmethod
    def from_env(cls) -> Limits:
        """``RI_SCAN_ROTATION_PER_DAY`` (0-5000, 0 queues nothing), ``..._PER_RUN`` (1-300), ``..._MAX_QUEUED`` (1-400), ``..._RESCAN_DAYS`` (1 or more)."""
        return cls(per_day=_int_env("RI_SCAN_ROTATION_PER_DAY", DEFAULT_PER_DAY, 0, 5000),
                   per_run=_int_env("RI_SCAN_ROTATION_PER_RUN", DEFAULT_PER_RUN, 1, 300),
                   max_queued=_int_env("RI_SCAN_ROTATION_MAX_QUEUED", DEFAULT_MAX_QUEUED, 1, 400),
                   rescan_days=_int_env("RI_SCAN_ROTATION_RESCAN_DAYS", DEFAULT_RESCAN_DAYS, MIN_RESCAN_DAYS, 365))


def watch_sql(alias: str = "o") -> str:
    """The companies whose own pages are watched (fixed SQL over an internal alias). Never NULL."""
    a = alias
    return (f"(nullif(btrim({a}.canonical_domain), '') IS NOT NULL AND {commercial_sql(a)} AND {_kept(a)} "
            f"AND coalesce({a}.company_ownership, 'unknown') <> 'state_owned' "
            f"AND NOT (coalesce({a}.segment, '') ~* '{_pg(SELLER)}' OR coalesce({a}.display_name, '') ~* '{SELLER_NAME}') "
            f"AND ({target_sql(a)} OR ({in_icp_sql(a)} AND coalesce(lower({a}.list_eligibility), '') <> 'out of scope')))")


def targets(conn: Conn, now: datetime | None = None) -> list[dict[str, Any]]:
    """Every watched company (``watch_sql`` without the website test, so the companies still waiting for a website are counted), with the
    time of its last check, whether it is hot, how many pages it has and when they were last looked for. One query; about 2,000 rows."""
    now = now or datetime.now(timezone.utc)
    watched = watch_sql("o").replace("nullif(btrim(o.canonical_domain), '') IS NOT NULL AND ", "", 1)
    return qa(conn, f"""
        SELECT o.id AS organization_id, o.display_name, nullif(btrim(o.canonical_domain), '') AS website, o.list_priority, o.in_master_list,
               sc.score, coalesce(sc.stopped, false) AS stopped, GREATEST(c.last_at, e.last_at) AS last_checked_at,
               {target_sql('o')} AS is_target, coalesce(e.n, 0) AS endpoints, d.discovered_at,
               EXISTS (SELECT 1 FROM signals s WHERE s.organization_id = o.id AND s.status = 'active' AND s.created_at > %(hot)s) AS recent_signal
        FROM organizations o
        LEFT JOIN account_scores sc ON sc.organization_id = o.id
        LEFT JOIN (SELECT organization_id, max(updated_at) AS last_at FROM account_source_coverage GROUP BY 1) c ON c.organization_id = o.id
        LEFT JOIN (SELECT organization_id, max(last_scanned_at) AS last_at, count(*) AS n FROM account_endpoints GROUP BY 1) e ON e.organization_id = o.id
        LEFT JOIN page_watch_discovery d ON d.organization_id = o.id
        WHERE {watched}
        """, {"hot": now - timedelta(days=HOT_SIGNAL_DAYS)})   # noqa: S608 - watch_sql builds fixed SQL


def is_hot(r: dict[str, Any]) -> bool:
    """A target account that is P1 or P2 on the lead list, or got a buying signal in the last ``HOT_SIGNAL_DAYS``: first each day."""
    return bool(r.get("is_target") and (r.get("list_priority") in SPRINT_PRIORITIES or r.get("recent_signal")))


def interval_days(r: dict[str, Any], rescan_days: int = DEFAULT_RESCAN_DAYS) -> int:
    """How often this company's pages are read (see the module doc)."""
    normal = max(rescan_days, MIN_RESCAN_DAYS)
    if r.get("last_checked_at") is not None and not r.get("endpoints"):
        return max(EMPTY_RESCAN_DAYS, normal)
    if is_hot(r):
        return min(HOT_RESCAN_DAYS, normal)
    return normal


def order(rows: list[dict[str, Any]], now: datetime, rescan_days: int = DEFAULT_RESCAN_DAYS) -> list[dict[str, Any]]:
    """Never checked first (P1, P2, P3, the rest; target accounts first; the master list; the account score; id), then the hot companies
    that are due, then the most overdue, then the rest by when they fall due."""
    prio = {"P1": 0, "P2": 1, "P3": 2}

    def key(r: dict[str, Any]):
        last = r["last_checked_at"]
        if last is None:
            return (0, prio.get(r.get("list_priority") or "", 3), not r.get("is_target"), not r.get("in_master_list"), -(r.get("score") or -1), str(r["organization_id"]))
        due = last + timedelta(days=interval_days(r, rescan_days))
        return (1, 0 if (due <= now and is_hot(r)) else 1, due.timestamp(), 0, 0, str(r["organization_id"]))
    return sorted(rows, key=key)


def scan_jobs(conn: Conn, now: datetime, day: str, failed_pause_days: int = FAILED_PAUSE_DAYS) -> tuple[set[str], set[str]]:
    """(accounts to leave alone because a scan job is waiting or running, or this lane already queued them today, whatever became of that job;
    accounts whose scan job failed or was refused in the last few days). Any scan kind counts."""
    busy: set[str] = set()
    failed: set[str] = set()
    for r in qa(conn, "SELECT payload->>'organization_id' AS oid, status, (kind=%s AND split_part(idempotency_key, ':', 3)=%s) AS today FROM jobs "
                      "WHERE kind = ANY(%s) AND (status = ANY(%s) OR (status = ANY(%s) AND updated_at > %s) OR (kind=%s AND split_part(idempotency_key, ':', 3)=%s))",
                (KIND, day, list(SCAN_KINDS), list(IN_FLIGHT), list(FAILED), now - timedelta(days=failed_pause_days), KIND, day)):
        if not r["oid"]:
            continue
        if r["today"] or r["status"] in IN_FLIGHT:
            busy.add(str(r["oid"]))
        else:
            failed.add(str(r["oid"]))
    return busy, failed


def queued_today(conn: Conn, day: str) -> int:
    return int((q1(conn, "SELECT count(*) AS n FROM jobs WHERE kind=%s AND split_part(idempotency_key, ':', 3)=%s", (KIND, day)) or {"n": 0})["n"])


def in_flight(conn: Conn) -> int:
    return int((q1(conn, "SELECT count(*) AS n FROM jobs WHERE kind=%s AND status = ANY(%s) AND correlation_id=%s", (KIND, list(IN_FLIGHT), CORRELATION)) or {"n": 0})["n"])


def ai_share_left(conn: Conn, now: datetime) -> float | None:
    """Share of this month's AI limit not yet used or reserved; None when no limit is saved (the AI is not set up on the worker)."""
    r = q1(conn, "SELECT cap, spent, reserved FROM provider_budgets WHERE provider='anthropic' AND kind='monthly' AND period=%s", (now.strftime("%Y-%m"),))
    if not r or float(r["cap"]) <= 0:
        return None
    return (float(r["cap"]) - float(r["spent"]) - float(r["reserved"])) / float(r["cap"])


def is_due(r: dict[str, Any], now: datetime, rescan_days: int = DEFAULT_RESCAN_DAYS) -> bool:
    last = r["last_checked_at"]
    return last is None or last <= now - timedelta(days=interval_days(r, rescan_days))


def pick(rows: list[dict[str, Any]], now: datetime, limit: int, *, rescan_days: int, busy: set[str], failed: set[str]) -> list[dict[str, Any]]:
    """The next accounts to check: rows are already in rotation order, so take the first ones that are due and not skipped."""
    out: list[dict[str, Any]] = []
    for r in rows:
        if len(out) >= limit:
            break
        if not is_due(r, now, rescan_days):
            continue            # checked recently (by this lane, the daily or weekly check, or a seller): not due
        oid = str(r["organization_id"])
        if oid in busy or oid in failed:
            continue
        out.append(r)
    return out


def account_work_behind(conn: Conn, now: datetime | None = None) -> bool:
    """Is the check of our own accounts behind? True while more never-checked P1 or P2 targets wait than today's sprint quota can still take,
    read from this lane's last run (no new query over the targets). Discovery of new companies (identity.discovery, the weekly market search,
    company facts for candidates) waits while it is, so our own accounts keep the worker and the budgets first."""
    now = now or datetime.now(timezone.utc)
    try:
        r = q1(conn, "SELECT last_result, last_run_at FROM scheduler_lanes WHERE lane='scan_rotation'")
    except Exception:  # noqa: BLE001 - no lane table yet: nothing is behind
        return False
    if not r or not r["last_result"] or not r["last_run_at"] or r["last_run_at"] < now - timedelta(hours=3):
        return False
    res = r["last_result"] or {}
    left, today = int(res.get("sprint_left") or 0), int(res.get("queued_today") or 0)
    return left > max(0, SPRINT_PER_DAY - today)


def rediscover(r: dict[str, Any], now: datetime) -> bool:
    """Ask the scan to look for the company's pages again: it was checked before and its pages were last looked for over a month ago."""
    if r["last_checked_at"] is None:
        return False
    return r.get("discovered_at") is None or r["discovered_at"] < now - timedelta(days=REDISCOVER_DAYS)


FIGURES = ("targets_checked", "targets_total", "targets_without_website", "due", "hot", "sprint_left", "backlog_left", "checked_today", "full_at")


def _parse(v: Any) -> datetime | None:
    try:
        t = datetime.fromisoformat(str(v)) if v else None
    except ValueError:
        return None
    return t if t is None or t.tzinfo else t.replace(tzinfo=timezone.utc)


def _carry(conn: Conn, now: datetime) -> dict[str, Any] | None:
    """The last full run's figures, when a cheap tick may reuse them: run less than ``FULL_REFRESH_MINUTES`` ago and nobody asked for a run."""
    try:
        with conn.transaction():
            row = q1(conn, "SELECT last_result, run_requested_by FROM scheduler_lanes WHERE lane='scan_rotation'")
    except Exception:  # noqa: BLE001 - no lane table: always a full run
        return None
    res = (row or {}).get("last_result") or {}
    full = _parse(res.get("full_at"))
    if not full or now - full >= timedelta(minutes=FULL_REFRESH_MINUTES) or now < full:
        return None
    if row.get("run_requested_by") and row["run_requested_by"] != "system:more-work":     # a person pressed "Run now": a full run
        return None
    return res


def schedule(conn: Conn, now: datetime | None = None, limits: Limits | None = None) -> dict[str, Any]:
    """The lane step (every tick): queue the next accounts and say how far the rotation has got. Numbers only (the page prints each as
    "<n> <name>"), plus ``held_by`` when a limit stopped it: ``ai_budget``, ``daily_limit`` or ``queue_busy``. ``targets_checked`` /
    ``targets_total`` count every watched company (the name is kept for the pages that read it); ``checked_today`` those checked since
    midnight UTC. ``full_at``: when every watched company was last read; ``idle_until``: nothing more is due before then."""
    now = now or datetime.now(timezone.utc)
    limits = limits or Limits.from_env()
    day = now.astimezone(timezone.utc).date().isoformat()
    conn.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (f"{KEY_PREFIX}:{day}",))       # two ticks at once cannot both queue the same day's work

    def paced(sprint_left: int, backlog_left: int) -> Limits:
        lim = limits
        if sprint_left and lim.per_day > 0:
            lim = Limits(per_day=max(lim.per_day, SPRINT_PER_DAY), per_run=max(lim.per_run, SPRINT_PER_RUN),
                         max_queued=max(lim.max_queued, SPRINT_MAX_QUEUED), rescan_days=lim.rescan_days)
        if backlog_left and lim.per_day > 0:          # the first look at every watched company is not spread over days
            lim = Limits(per_day=max(lim.per_day, BACKLOG_PER_DAY), per_run=max(lim.per_run, BACKLOG_PER_RUN),
                         max_queued=max(lim.max_queued, BACKLOG_MAX_QUEUED), rescan_days=lim.rescan_days)
        return lim

    def held(out: dict[str, Any], lim: Limits) -> int:
        """Room for new jobs this tick; 0 with ``held_by`` set when a limit stops it."""
        share = ai_share_left(conn, now)
        if share is not None and share < AI_RESERVE_FRACTION:
            out["held_by"] = "ai_budget"            # the last 30% of the month's AI limit is kept for the sellers' own checks
            return 0
        room = min(lim.per_run, lim.per_day - out["queued_today"], lim.max_queued - in_flight(conn))
        if room <= 0:
            out["held_by"] = "daily_limit" if lim.per_day - out["queued_today"] <= 0 else "queue_busy"
            return 0
        return room

    carry = _carry(conn, now)
    if carry is not None:                           # a cheap tick: three counts, not every watched company
        out = {**{k: carry.get(k) for k in FIGURES if k in carry}, "queued": 0, "queued_today": queued_today(conn, day)}
        if not held(out, paced(int(carry.get("sprint_left") or 0), int(carry.get("backlog_left") or 0))):
            return out
        idle = _parse(carry.get("idle_until"))
        if idle and now < idle:
            out["idle_until"] = carry["idle_until"]
            return out

    rows = targets(conn, now)
    scannable = order([r for r in rows if r["website"] and not r["stopped"]], now, limits.rescan_days)
    u = now.astimezone(timezone.utc)
    midnight = datetime(u.year, u.month, u.day, tzinfo=timezone.utc)
    out = {"queued": 0, "queued_today": queued_today(conn, day),
           "targets_checked": sum(1 for r in scannable if r["last_checked_at"] is not None), "targets_total": len(scannable),
           "targets_without_website": sum(1 for r in rows if not r["website"] and not r["stopped"]),
           "due": sum(1 for r in scannable if is_due(r, now, limits.rescan_days)),
           "hot": sum(1 for r in scannable if is_hot(r)),
           "checked_today": sum(1 for r in scannable if r["last_checked_at"] is not None and r["last_checked_at"] >= midnight)}
    out["sprint_left"] = sum(1 for r in scannable if r["last_checked_at"] is None and r.get("list_priority") in SPRINT_PRIORITIES and r.get("is_target"))
    out["backlog_left"] = sum(1 for r in scannable if r["last_checked_at"] is None)
    out["full_at"] = now.isoformat()
    room = held(out, paced(out["sprint_left"], out["backlog_left"]))
    if room <= 0:
        return out

    busy, failed = scan_jobs(conn, now, day)
    picked = pick(scannable, now, room, rescan_days=limits.rescan_days, busy=busy, failed=failed)
    for r in picked:
        oid = str(r["organization_id"])
        _, created = enqueue(conn, KIND, {"organization_id": oid, "rediscover": rediscover(r, now), "rotation": True},
                             idempotency_key=f"{KEY_PREFIX}:{oid}:{day}", correlation_id=CORRELATION, max_attempts=2)
        out["queued"] += int(created)
    out["queued_today"] += out["queued"]
    if len(picked) < room:                          # every due company is queued: the next cheap ticks wait for the next one to fall due
        later = [r["last_checked_at"] + timedelta(days=interval_days(r, limits.rescan_days)) for r in scannable
                 if r["last_checked_at"] is not None and not is_due(r, now, limits.rescan_days)]
        out["idle_until"] = min([*later, now + timedelta(minutes=FULL_REFRESH_MINUTES)]).isoformat()
    return out


def queue_new_company(conn: Conn, org_id: str | None) -> bool:
    """A company was just added or linked (or got its website or sector): queue its first look at its own pages, once, when it is watched
    (``watch_sql``) and was never looked at. Never raises: a failure here must not undo the import or the link that called it."""
    if not org_id:
        return False
    try:
        with conn.transaction():
            row = q1(conn, f"""SELECT o.id FROM organizations o WHERE o.id=%s AND {watch_sql('o')}
                               AND NOT EXISTS (SELECT 1 FROM account_endpoints e WHERE e.organization_id=o.id)
                               AND NOT EXISTS (SELECT 1 FROM page_watch_discovery d WHERE d.organization_id=o.id)
                               AND NOT EXISTS (SELECT 1 FROM account_scores sc WHERE sc.organization_id=o.id AND sc.stopped)""", (str(org_id),))   # noqa: S608
            if not row:
                return False
            if q1(conn, "SELECT 1 FROM jobs WHERE kind = ANY(%s) AND status = ANY(%s) AND payload->>'organization_id'=%s LIMIT 1",
                  (list(SCAN_KINDS), list(IN_FLIGHT), str(org_id))):
                return False            # a scan is already waiting (a person's button, the daily check)
            waiting = (q1(conn, "SELECT count(*) AS n FROM jobs WHERE kind=%s AND correlation_id=%s AND status = ANY(%s)", (KIND, NEW_KEY, list(IN_FLIGHT))) or {"n": 0})["n"]
            if int(waiting) >= NEW_MAX_QUEUED:
                return False            # a big import: the hourly lane takes the rest, never-checked first
            _, created = enqueue(conn, KIND, {"organization_id": str(org_id), "rediscover": False, "rotation": True, "new_company": True},
                                 idempotency_key=f"{NEW_KEY}:{org_id}", correlation_id=NEW_KEY, max_attempts=2)
            return bool(created)
    except Exception:  # noqa: BLE001 - bookkeeping only
        return False
