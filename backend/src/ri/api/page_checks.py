"""Checking companies' own pages on demand: one company, a selection, or every company of a filtered list ("Check pages now").

A page check reads a company's careers page, job boards, newsroom, blog, investor page and feeds (``sources.account_scan``). It costs
nothing: public pages through the safe client, robots.txt honoured, one request a second per host. Only new items go on to the AI
reading, under the existing monthly limit and its reserve. So page checks have their own, high daily limit per person
(``DAILY_PAGE_CHECK_LIMIT``), separate from the paid web search (Exa), which keeps ``api.intel.DAILY_SCAN_LIMIT`` (60 a person a day) and
the monthly budgets.

Where the work runs: a list or a selection is queued as ``scan_rotation.NOW_KIND`` jobs, which the worker's page-watch lane takes before
the daily rotation (``jobs.queue.claim(prefer=...)``), so a list of 2,000 never holds up anyone's single button press (interactive lane)
or the feeds and syncs (background lane). A single company's button keeps the interactive lane (``account_scan``): it is one company and
a person is waiting for it.

Rules
  * org scope: only companies the person may see (``access.org_scope_sql``, through the list's own query);
  * at most ``LIST_CAP`` (2,000) companies per list check, in the list's order; companies without a website are left out (nothing to read);
  * a company with a page check already waiting or running (any scan kind) is not queued twice;
  * the person's daily limit counts companies queued in the last 24 hours (one audit entry per request, with the count);
  * one list check at a time per person: a second press while the first runs answers 409.

Progress (``progress``): the person's latest list check (kept for ``SHOW_HOURS``): how many companies, how many done, failed, still
waiting, and the new items found so far, from the jobs of its correlation id (indexed, migration 0091; one aggregate row per read).
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import HTTPException

from ..access import Principal
from ..audit import audit
from ..db import Conn, q1, qa
from ..jobs.queue import enqueue
from ..sources.scan_rotation import IN_FLIGHT, KEY_PREFIX, NOW_KIND, SCAN_KINDS

DAILY_PAGE_CHECK_LIMIT = 2000      # companies a person may have checked in 24 hours (free fetching; the AI limit still applies inside)
LIST_CAP = 2000                    # companies one "Check pages now" on a list queues at most
AUDIT_OP = "page_check_requested"
SHOW_HOURS = 6                     # a list check is shown on the page this long after it was asked for
DONE = ("completed",)
FAILED = ("permanent_failed", "quarantined", "cancelled", "requires_approval")
IN_PROGRESS = ("claimed", "fetching", "parsing", "verifying", "committing")


def used(conn: Conn, email: str) -> int:
    """Companies this person asked to check in the last 24 hours (one audit entry per request, with its count)."""
    r = q1(conn, "SELECT coalesce(sum(coalesce((detail->>'count')::int, 1)), 0) AS n FROM audit_events "
                 "WHERE actor=%s AND operation=%s AND at > now() - interval '24 hours'", (email, AUDIT_OP))
    return int((r or {"n": 0})["n"])


def left(conn: Conn, email: str) -> int:
    return max(0, DAILY_PAGE_CHECK_LIMIT - used(conn, email))


def busy(conn: Conn, org_ids: list[str]) -> set[str]:
    """Companies among these with a page check waiting or running (any scan kind)."""
    if not org_ids:
        return set()
    return {str(r["oid"]) for r in qa(conn, "SELECT DISTINCT payload->>'organization_id' AS oid FROM jobs WHERE kind = ANY(%s) AND status = ANY(%s) "
                                            "AND payload->>'organization_id' = ANY(%s)", (list(SCAN_KINDS), list(IN_FLIGHT), org_ids))}


def queue(conn: Conn, p: Principal, org_ids: list[str], *, source: str, filters: dict[str, Any] | None = None) -> dict[str, Any]:
    """Queue page checks on the page-watch lane for these companies (already in scope, in order, with a website). Never more than the
    person has left today; companies with a check waiting or running are skipped. One audit entry with the count."""
    now = datetime.now(timezone.utc)
    # the rotation's own lock for the day: it and every person's check queue one after another, so a company is never queued twice at once
    conn.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (f"{KEY_PREFIX}:{now.date().isoformat()}",))
    room = left(conn, p.email)
    if room <= 0:
        raise HTTPException(429, f"Daily limit reached ({DAILY_PAGE_CHECK_LIMIT:,} page checks per person). It resets 24 hours after the first one.")
    skip = busy(conn, org_ids)
    todo = [o for o in org_ids if o not in skip]
    over = max(0, len(todo) - room)
    todo = todo[:room]
    stamp = now.strftime("%Y%m%dT%H%M%S%f")
    corr = f"page-check:{source}:{stamp}"
    queued = 0
    for oid in todo:
        _, created = enqueue(conn, NOW_KIND, {"organization_id": oid, "requested_by": p.email}, idempotency_key=f"{corr}:{oid}",
                             correlation_id=corr, max_attempts=2)
        queued += int(created)
    audit(conn, actor=p.email, operation=AUDIT_OP, record_type="organization", record_id=source,
          detail={"count": queued, "source": source, "correlation_id": corr, "already_queued": len(skip), "over_limit": over,
                  **({"filters": filters} if filters else {})})
    return {"queued": queued, "already_queued": len(skip), "over_limit": over, "correlation_id": corr, "left_today": max(0, room - queued)}


def progress(conn: Conn, p: Principal) -> dict[str, Any] | None:
    """The person's latest list check: how far it has got. None when there is none in the last ``SHOW_HOURS``."""
    last = q1(conn, "SELECT at, detail FROM audit_events WHERE actor=%s AND operation=%s AND record_id='list' AND at > now() - make_interval(hours => %s) "
                    "ORDER BY at DESC, id DESC LIMIT 1", (p.email, AUDIT_OP, SHOW_HOURS))
    if not last:
        return None
    corr = (last["detail"] or {}).get("correlation_id")
    r = q1(conn, "SELECT count(*) AS total, count(*) FILTER (WHERE status = ANY(%s)) AS done, count(*) FILTER (WHERE status = ANY(%s)) AS failed, "
                 "count(*) FILTER (WHERE status = ANY(%s)) AS reading, "
                 "coalesce(sum(CASE WHEN status='completed' AND (result->>'documents') ~ '^[0-9]+$' THEN (result->>'documents')::int ELSE 0 END), 0) AS new_items "
                 "FROM jobs WHERE correlation_id=%s", (list(DONE), list(FAILED), list(IN_PROGRESS), corr)) or {}
    total, done, failed = int(r.get("total") or 0), int(r.get("done") or 0), int(r.get("failed") or 0)
    waiting = max(0, total - done - failed)
    return {"at": last["at"], "total": total, "done": done, "failed": failed, "reading": int(r.get("reading") or 0), "waiting": waiting,
            "new_items": int(r.get("new_items") or 0), "running": waiting > 0, "already_queued": int((last["detail"] or {}).get("already_queued") or 0),
            "over_limit": int((last["detail"] or {}).get("over_limit") or 0), "poll_seconds": 5 if waiting else 0}


def status(conn: Conn, p: Principal) -> dict[str, Any]:
    """What the Accounts page needs: the latest list check, today's allowance and the list cap."""
    return {"check": progress(conn, p), "left_today": left(conn, p.email), "daily_limit": DAILY_PAGE_CHECK_LIMIT, "list_cap": LIST_CAP}
