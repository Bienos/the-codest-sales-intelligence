"""Company profiles on demand: Exa company research only for an account that just got a new CORE buying signal (lane ``research_sprint``).

A profile (what they do, their tech stack and vendors, recent change programmes, how we could help, each line with its page) is what the
account page, the fit ranking and the outreach drafts are built from. Until 1 Dec 2026 this lane researched every P1 and P2 account in turn.
In the 30 days to 1 Dec that was the largest cost in the app (about $10.70 of $18: $7.06 of AI writing and $3.61 of Exa searches) and it
produced no signal at all. So now a profile is made only
  * when a person asks for it (the account page's "Research with Exa" button, ``api.profiles``; unchanged), or
  * by this lane, for a target account with a website that got a verified core signal (``rules/signal_verdicts.yaml``) in the last
    ``FRESH_DAYS`` days and whose profile is missing or older than ``STALE_DAYS`` days: the seller will open that account now.

An account is skipped while it has a profile queued or running, one finished in the last ``STALE_DAYS`` days, or one that failed in the last
``FAILED_PAUSE_DAYS``. The newest core signal goes first.

Money: one profile is about four Exa searches and one AI answer, about 7 US cents in all (production, Nov 2026). It runs only while
  * Exa research is set up (key and monthly cap; ``research.exa_search.configured``);
  * this month's Exa spend is under the automatic share of the cap (``discovery_auto_budget_share``, 60%), so sellers' own buttons keep the rest;
  * at least ``AI_RESERVE_FRACTION`` (30%) of this month's AI limit is left;
  * the last ``STOP_AFTER_FAILURES`` lane profiles did not all fail.
At most ``PER_RUN`` an hour and ``per_day()`` a day (``RI_PROFILE_AUTO_PER_DAY``, default ``PER_DAY`` = 10): at most about $0.70 a day.
"""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from typing import Any

from ..db import Conn, q1, qa
from ..jobs.queue import enqueue
from ..target_market import target_sql

REQUESTED_BY = "research-sprint"
KIND = "account_profile"
PER_RUN = 3
PER_DAY = 10                      # 1 Dec 2026: was 40 a day for every P1/P2 account; now only accounts with a new core signal
MAX_DAY = PER_RUN * 24           # the hourly lane cannot queue more than this in a day
MAX_IN_FLIGHT = 4
FRESH_DAYS = 3                    # a core signal this new counts as "just got one"
STALE_DAYS = 90                   # a profile older than this is made again when a new core signal arrives
FAILED_PAUSE_DAYS = 14
STOP_AFTER_FAILURES = 3
EST_COST_USD = 0.04
AI_RESERVE_FRACTION = 0.3
ENV = "RI_PROFILE_AUTO_PER_DAY"


def per_day() -> int:
    """``RI_PROFILE_AUTO_PER_DAY`` (0 to ``MAX_DAY``; 0 switches the automatic profiles off), else ``PER_DAY``. A value that is not a whole
    number is ignored. (The old ``RI_RESEARCH_SPRINT_PER_DAY`` is no longer read: it was set for the sweep of every P1 and P2 account.)"""
    raw = (os.environ.get(ENV) or "").strip()
    try:
        return max(0, min(MAX_DAY, int(raw))) if raw else PER_DAY
    except ValueError:
        return PER_DAY


def _settings():
    from ..config import Settings
    return Settings.from_env(require_auth=False)


def core_rule_ids() -> list[str]:
    from ..signal_verdicts import table
    return sorted(rid for rid, v in table().items() if v["verdict"] == "core")


def _waiting_sql() -> str:
    """Target accounts with a website, a fresh verified core signal, and no profile that is current, under way or recently failed."""
    return f"""
        FROM organizations o JOIN signals s ON s.organization_id=o.id
        WHERE {target_sql('o')} AND nullif(btrim(o.canonical_domain), '') IS NOT NULL
          AND s.status='active' AND s.verification_status='verified' AND s.rule_id = ANY(%(core)s)
          AND s.created_at >= %(fresh)s AND (s.expires_at IS NULL OR s.expires_at > %(now)s)
          AND NOT EXISTS (SELECT 1 FROM account_profiles ap WHERE ap.organization_id=o.id
                          AND (ap.status IN ('queued','running')
                               OR (ap.status='done' AND coalesce(ap.finished_at, ap.created_at) > %(stale)s)
                               OR (ap.status='failed' AND ap.created_at > %(failed)s)))"""   # noqa: S608 - target_sql builds fixed SQL


def _args(now: datetime) -> dict[str, Any]:
    return {"core": core_rule_ids(), "now": now, "fresh": now - timedelta(days=FRESH_DAYS), "stale": now - timedelta(days=STALE_DAYS),
            "failed": now - timedelta(days=FAILED_PAUSE_DAYS)}


def left(conn: Conn, now: datetime) -> dict[str, int]:
    """How many accounts with a fresh core signal still wait for a profile."""
    r = q1(conn, "SELECT count(DISTINCT o.id) AS n " + _waiting_sql(), _args(now))
    return {"waiting": int(r["n"]) if r else 0}


def candidates(conn: Conn, now: datetime, limit: int) -> list[str]:
    return [str(r["id"]) for r in qa(conn, "SELECT o.id, max(s.created_at) AS newest, max(s.strength) AS strength " + _waiting_sql() +
                                           " GROUP BY o.id ORDER BY max(s.created_at) DESC, max(s.strength) DESC, o.id LIMIT %(limit)s",
                                     {**_args(now), "limit": limit})]


def _ai_share_left(conn: Conn, now: datetime) -> float | None:
    r = q1(conn, "SELECT cap, spent, reserved FROM provider_budgets WHERE provider='anthropic' AND kind='monthly' AND period=%s", (now.strftime("%Y-%m"),))
    if not r or float(r["cap"]) <= 0:
        return None
    return (float(r["cap"]) - float(r["spent"]) - float(r["reserved"])) / float(r["cap"])


def _exa_share_stop(conn: Conn, now: datetime, share: float) -> bool:
    b = q1(conn, "SELECT cap, reserved, spent FROM provider_budgets WHERE provider='exa' AND kind='monthly' AND period=%s", (now.strftime("%Y-%m"),))
    if not b or float(b["cap"]) <= 0:
        return False             # no row yet this month: the research job sets the cap itself and the budget check refuses what does not fit
    return float(b["reserved"]) + float(b["spent"]) + EST_COST_USD > float(b["cap"]) * share


def repeated_failures(conn: Conn) -> bool:
    """True when the last ``STOP_AFTER_FAILURES`` lane profiles that say anything about the lane all failed. A failure that passes (429,
    timeout, 5xx, a dropped connection) or that belongs to one company's address (no such host, an expired certificate) says nothing about
    the next company, so it is skipped: on 1 Dec 2026 the lane sat on "repeated_failures" with 115 P1 and 520 P2 accounts waiting."""
    from ..jobs.errors import holds_a_lane
    rows = qa(conn, "SELECT status, error FROM account_profiles WHERE requested_by=%s AND status IN ('done','failed') "
                    "ORDER BY coalesce(finished_at, created_at) DESC LIMIT %s", (REQUESTED_BY, STOP_AFTER_FAILURES * 10))
    telling = [r["status"] for r in rows if r["status"] == "done" or holds_a_lane(None, r["error"])][:STOP_AFTER_FAILURES]
    return len(telling) == STOP_AFTER_FAILURES and all(s == "failed" for s in telling)


def schedule(conn: Conn, now: datetime | None = None, settings: Any = None) -> dict[str, Any]:
    """The lane step. Numbers only, plus ``held_by`` when something stopped it: off, not_set_up, repeated_failures, exa_budget, ai_budget,
    daily_limit or queue_busy."""
    from .exa_search import configured
    now = now or datetime.now(timezone.utc)
    st = settings or _settings()
    day_start = datetime(now.year, now.month, now.day, tzinfo=timezone.utc)
    today = int((q1(conn, "SELECT count(*) AS n FROM account_profiles WHERE requested_by=%s AND created_at >= %s", (REQUESTED_BY, day_start)) or {"n": 0})["n"])
    out: dict[str, Any] = {"queued": 0, "queued_today": today, **left(conn, now)}
    if not out["waiting"]:
        return out
    limit = per_day()
    if limit <= 0:
        out["held_by"] = "off"
        return out
    if not configured(st, conn)["ready"]:
        out["held_by"] = "not_set_up"
        return out
    if repeated_failures(conn):
        out["held_by"] = "repeated_failures"
        return out
    if _exa_share_stop(conn, now, float(getattr(st, "discovery_auto_budget_share", 0.6) or 0.6)):
        out["held_by"] = "exa_budget"
        return out
    share = _ai_share_left(conn, now)
    if share is not None and share < AI_RESERVE_FRACTION:
        out["held_by"] = "ai_budget"
        return out
    busy = int((q1(conn, "SELECT count(*) AS n FROM account_profiles WHERE requested_by=%s AND status IN ('queued','running')", (REQUESTED_BY,)) or {"n": 0})["n"])
    room = min(PER_RUN, limit - today, MAX_IN_FLIGHT - busy)
    if room <= 0:
        out["held_by"] = "daily_limit" if limit - today <= 0 else "queue_busy"
        return out
    for oid in candidates(conn, now, room):
        rid = str(conn.execute("INSERT INTO account_profiles(organization_id, requested_by) VALUES (%s,%s) RETURNING id", (oid, REQUESTED_BY)).fetchone()["id"])  # type: ignore[index]
        enqueue(conn, KIND, {"profile_id": rid}, idempotency_key=f"{KIND}:{rid}", correlation_id=REQUESTED_BY, max_attempts=1)
        out["queued"] += 1
    out["queued_today"] += out["queued"]
    out["waiting"] = max(0, out["waiting"] - out["queued"])
    return out
