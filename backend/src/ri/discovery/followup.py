"""Exa as a follow-up, not a sweep: one targeted web search for an account whose first free signal just fired (lane ``exa_followup``).

Why (1 Dec 2026): free sources (job boards and careers pages, tenders, the company's own newsroom) bring most verified signals, at no cost.
A free signal at one of our accounts (a hiring signal CAP-*, say) means the company is warm; what turns it into a conversation is a CORE
signal (``rules/signal_verdicts.yaml``): funding with a stated build, a new technology leader, a named programme or a vendor chosen. So when
a target account gets a fresh verified signal that is not core, and it has no active core signal, it gets ONE Exa search over the last
``WINDOW_DAYS`` days for exactly those. What the search finds goes through the normal page check (``verification_requests`` and the
``verify_url`` job), never straight to a finding. Signals stack at warm companies instead of being spread over the whole list.

Limits: one search per company per ``WINDOW_DAYS`` days; at most ``PER_RUN`` an hour and ``exa_followup_per_day`` a day
(``RI_EXA_FOLLOWUP_PER_DAY``, default 15; 0 switches it off); only inside the automatic share of the Exa budget (60%, the line every
automatic search stops at) and never while the page check could not read what is found. Money: at about $0.007 a search, at most about
$0.10 a day.

The search is kept as a saved search with theme ``account_followup``, switched off (``enabled = false``) so the daily general run never
repeats it on its own; its ``last_run_at`` is the per-company memory.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Any

from ..db import Conn, q1, qa
from ..jobs.queue import enqueue
from ..target_market import target_sql

KIND = "exa_followup"
THEME = "account_followup"
REQUESTED_BY = "system:exa-followup"
WINDOW_DAYS = 30                 # the search covers the last 30 days, and a company is searched at most once in 30 days
FRESH_DAYS = 3                   # a free signal this new is "just fired"
PER_RUN = 5
PAGES_PER_SEARCH = 3             # new pages sent to the page check from one search
QUERY = ('"{name}" funding raised, new CTO, CIO or chief digital officer appointed, technology programme or platform migration launched, '
         'or technology vendor selected')


def per_day(settings: Any = None) -> int:
    if settings is None:
        from ..config import Settings
        settings = Settings.from_env(require_auth=False)
    return max(0, int(getattr(settings, "exa_followup_per_day", 15) or 0))


def _core() -> list[str]:
    from ..signal_verdicts import table
    return sorted(rid for rid, v in table().items() if v["verdict"] == "core")


def _plan_id(org_id: str) -> str:
    from ..sources.util import sha
    return sha("account-followup", str(org_id))[:16]


def has_core(conn: Conn, org_id: str, now: datetime) -> bool:
    return bool(q1(conn, "SELECT 1 FROM signals WHERE organization_id=%s AND status='active' AND verification_status='verified' AND rule_id = ANY(%s) "
                         "AND (expires_at IS NULL OR expires_at > %s) LIMIT 1", (org_id, _core(), now)))


def searched_recently(conn: Conn, org_id: str, now: datetime) -> bool:
    """A follow-up search ran, or was queued, for this company in the last WINDOW_DAYS days."""
    since = now - timedelta(days=WINDOW_DAYS)
    return bool(q1(conn, "SELECT 1 FROM discovery_plans WHERE plan_id=%s AND last_run_at > %s", (_plan_id(org_id), since))
                or q1(conn, "SELECT 1 FROM jobs WHERE kind=%s AND payload->>'organization_id'=%s AND created_at > %s LIMIT 1", (KIND, str(org_id), since)))


def candidates(conn: Conn, now: datetime, limit: int) -> list[dict[str, Any]]:
    """Target accounts whose verified free signal fired in the last FRESH_DAYS days, with no active core signal and no follow-up search in
    the last WINDOW_DAYS days; the newest signal first."""
    core = _core()
    since = now - timedelta(days=WINDOW_DAYS)
    rows = qa(conn, f"""
        SELECT o.id, o.display_name, o.country_code, (array_agg(s.rule_id ORDER BY s.created_at DESC))[1] AS rule_id, max(s.created_at) AS newest
        FROM organizations o JOIN signals s ON s.organization_id=o.id
        WHERE {target_sql('o')} AND s.status='active' AND s.verification_status='verified' AND NOT (s.rule_id = ANY(%(core)s))
          AND s.created_at >= %(fresh)s AND (s.expires_at IS NULL OR s.expires_at > %(now)s)
          AND NOT EXISTS (SELECT 1 FROM signals c WHERE c.organization_id=o.id AND c.status='active' AND c.verification_status='verified'
                          AND c.rule_id = ANY(%(core)s) AND (c.expires_at IS NULL OR c.expires_at > %(now)s))
          AND NOT EXISTS (SELECT 1 FROM discovery_plans p WHERE p.organization_id=o.id AND p.theme=%(theme)s AND p.last_run_at > %(since)s)
          AND NOT EXISTS (SELECT 1 FROM jobs j WHERE j.kind=%(kind)s AND j.payload->>'organization_id' = o.id::text AND j.created_at > %(since)s)
        GROUP BY o.id, o.display_name, o.country_code
        ORDER BY max(s.created_at) DESC, o.id LIMIT %(limit)s""",       # noqa: S608 - target_sql builds fixed SQL
              {"core": core, "fresh": now - timedelta(days=FRESH_DAYS), "now": now, "theme": THEME, "since": since, "kind": KIND, "limit": limit})
    return [{"organization_id": str(r["id"]), "name": r["display_name"], "rule_id": r["rule_id"]} for r in rows]


def queued_today(conn: Conn, now: datetime) -> int:
    day = datetime(now.year, now.month, now.day, tzinfo=timezone.utc)
    return int((q1(conn, "SELECT count(*) AS n FROM jobs WHERE kind=%s AND created_at >= %s AND created_at < %s", (KIND, day, day + timedelta(days=1))) or {"n": 0})["n"])


def schedule(conn: Conn, now: datetime | None = None, settings: Any = None) -> dict[str, Any]:
    """The lane step: queue up to PER_RUN follow-up searches within the day's allowance. ``held_by``: off, not_set_up, exa_budget, daily_limit."""
    from ..scheduler import exa_budget_set
    from .run import DEFAULT_EST, _share_stop
    now = now or datetime.now(timezone.utc)
    if settings is None:
        from ..config import Settings
        settings = Settings.from_env(require_auth=False)
    limit = per_day(settings)
    today = queued_today(conn, now)
    out: dict[str, Any] = {"queued": 0, "queued_today": today}
    if limit <= 0:
        out["held_by"] = "off"
        return out
    if not exa_budget_set(conn):
        out["held_by"] = "not_set_up"
        return out
    est = float(getattr(settings, "exa_est_cost_per_search", None) or DEFAULT_EST)
    from ..research.web_search import CLAUDE_EST_COST, budget_provider
    if budget_provider() != "exa":
        est = CLAUDE_EST_COST
    if _share_stop(conn, float(getattr(settings, "discovery_auto_budget_share", 0.6) or 0.6), est, budget_provider()):
        out["held_by"] = "exa_budget"
        return out
    room = min(PER_RUN, limit - today)
    if room <= 0:
        out["held_by"] = "daily_limit"
        return out
    bucket = now.toordinal() // WINDOW_DAYS
    for c in candidates(conn, now, room):
        _, created = enqueue(conn, KIND, {"organization_id": c["organization_id"], "rule_id": c["rule_id"]},
                             idempotency_key=f"{KIND}:{c['organization_id']}:{bucket}", max_attempts=2, correlation_id=REQUESTED_BY)
        out["queued"] += int(created)
    out["queued_today"] += out["queued"]
    return out


def ensure_plan(conn: Conn, org_id: str, name: str, country: str | None) -> dict[str, Any]:
    """The company's follow-up search, kept switched off so only this lane runs it."""
    pid = _plan_id(org_id)
    clean = re.sub(r'["“”„]', " ", name or "").strip()[:80]
    conn.execute("INSERT INTO discovery_plans(plan_id, signal_rule_id, theme, geography, language, recency_days, query, organization_id, enabled) "
                 "VALUES (%s,'ACCOUNT',%s,%s,'en',%s,%s,%s,false) ON CONFLICT (plan_id) DO UPDATE SET query=EXCLUDED.query",
                 (pid, THEME, country or "n/a", WINDOW_DAYS, QUERY.format(name=clean), org_id))
    return q1(conn, "SELECT * FROM discovery_plans WHERE plan_id=%s", (pid,)) or {}


def run(conn: Conn, exa: Any, payload: dict[str, Any], *, est: float | None = None, share: float | None = None, now: datetime | None = None) -> dict[str, Any]:
    """The job: one search for one company, unless it got a core signal meanwhile, was searched meanwhile, or found pages could not be read."""
    from ..sources.exa import SearchPlan
    from .run import DEFAULT_EST, _config, _coverage_hold, _search_plan
    now = now or datetime.now(timezone.utc)
    oid = str(payload["organization_id"])
    o = q1(conn, "SELECT id, display_name, country_code FROM organizations WHERE id=%s", (oid,))
    if not o:
        return {"skipped": "company not found"}
    if has_core(conn, oid, now):
        return {"skipped": "it has a core signal now"}
    p = q1(conn, "SELECT last_run_at FROM discovery_plans WHERE plan_id=%s", (_plan_id(oid),))
    if p and p["last_run_at"] and p["last_run_at"] > now - timedelta(days=WINDOW_DAYS):
        return {"skipped": "searched in the last 30 days"}
    hold = _coverage_hold(conn)
    if hold:
        return {"skipped": hold}
    plan_row = ensure_plan(conn, oid, o["display_name"], o["country_code"])
    conn.commit()
    plan = SearchPlan(plan_row["signal_rule_id"], THEME, plan_row["geography"], "en", "news_and_press", WINDOW_DAYS, plan_row["query"])
    share = share if share is not None else float(_config({})["auto_budget_share"])
    res = _search_plan(conn, exa, plan_row, plan, est=est if est is not None else DEFAULT_EST, now=now, room=PAGES_PER_SEARCH, domains={}, share=share,
                       requested_by=REQUESTED_BY)
    conn.commit()
    return {"searched": res["searched"], "pages_to_check": res["created"], "results": res["results"], "cost_usd": res["cost"], "stopped": res["stop"]}


def job(conn: Conn, job: dict[str, Any], *, discovery_factory=None) -> dict[str, Any]:
    cfg = discovery_factory(conn) if discovery_factory else None
    if cfg is None:
        return {"skipped": "Exa is not configured (no key or no budget cap)"}
    return run(conn, cfg["exa"], job["payload"], est=cfg.get("est_cost"))
