"""What each source costs and what it brings, and the daily pause of generic feeds that cost money and bring nothing.

Per source, over the last 30 or 90 days: pages and items read, how many of those were skipped for free (the word check, the name check, the
same article from a sister feed), AI calls, tokens and cost (``provider_usage``: the AI reading and Exa, by ``source_id``), findings, verified
buying signals and the cost of one signal. Shown in Library, Sources (``GET /api/library/source-yield``).

The daily lane ``source_autopause`` pauses a GENERIC news or regulator feed (source family ``attention`` or ``regulatory``) that has been read
for at least ``PAUSE_WINDOW_DAYS`` days, cost AI money in that time and brought no verified signal. Never tenders, job boards, a company's own
newsroom or careers pages, page checks, registries, vendors or web search. The pause is the same as a review's: the status, the plain reason
in the source's config (``review_note``, shown in Library and Administration) and an audit entry, so the daily source test never switches it
on again by itself. An administrator switches it on again in Library, Sources (``POST /api/admin/sources/{id}/resume``); after that it is
not paused again for ``PAUSE_WINDOW_DAYS`` days.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from .db import Conn, jb, q1, qa

PAUSE_WINDOW_DAYS = 60
PAUSE_FAMILIES = ("attention", "regulatory")
AUTO_ACTOR = "system:source-yield"
SKIPPED = ("skipped_not_relevant", "skipped_no_account", "same_article_as_another_source")
WINDOWS = (30, 90)


def _job_source(provider: str | None) -> str | None:
    from .api.intel import JOB_PROVIDER_SOURCE
    if not provider:
        return None
    return JOB_PROVIDER_SOURCE.get(provider) or f"ats-{provider}".replace("lever_eu", "lever")


def figures(conn: Conn, days: int, now: datetime | None = None) -> dict[str, dict[str, Any]]:
    """source_id -> read, skipped_free, ai_calls, tokens, cost_usd, events, signals over the last `days` days. Five grouped queries."""
    from .api.intel import JOB_EVENT_TYPES
    now = now or datetime.now(timezone.utc)
    since = now - timedelta(days=days)
    out: dict[str, dict[str, Any]] = {}

    def row(sid: str) -> dict[str, Any]:
        return out.setdefault(sid, {"read": 0, "skipped_free": 0, "ai_calls": 0, "tokens": 0, "cost_usd": 0.0, "events": 0, "signals": 0})
    for r in qa(conn, "SELECT source_id, count(*) AS n, count(*) FILTER (WHERE raw_meta->>'triage' = ANY(%s)) AS skipped FROM source_documents "
                      "WHERE fetched_at >= %s GROUP BY source_id", (list(SKIPPED), since)):
        x = row(r["source_id"]); x["read"] = int(r["n"]); x["skipped_free"] = int(r["skipped"])
    for r in qa(conn, "SELECT source_id, count(*) FILTER (WHERE provider='anthropic') AS calls, "
                      "coalesce(sum(coalesce(tokens_in,0) + coalesce(tokens_out,0)) FILTER (WHERE provider='anthropic'), 0) AS tokens, "
                      "coalesce(sum(cost_usd), 0) AS cost FROM provider_usage WHERE at >= %s AND source_id IS NOT NULL GROUP BY source_id", (since,)):
        x = row(r["source_id"]); x["ai_calls"] = int(r["calls"]); x["tokens"] = int(r["tokens"]); x["cost_usd"] = float(r["cost"])
    for r in qa(conn, "SELECT d.source_id, count(DISTINCT e.id) AS events FROM source_documents d JOIN event_documents ed ON ed.document_id=d.id "
                      "JOIN events e ON e.id=ed.event_id WHERE e.first_observed_at >= %s AND NOT e.is_historical_replay GROUP BY d.source_id", (since,)):
        row(r["source_id"])["events"] = int(r["events"])
    for r in qa(conn, "SELECT d.source_id, count(DISTINCT s.id) AS n FROM source_documents d JOIN event_documents ed ON ed.document_id=d.id "
                      "JOIN signals s ON s.event_id=ed.event_id WHERE s.verification_status='verified' AND s.status <> 'blocked' AND s.created_at >= %s "
                      "GROUP BY d.source_id", (since,)):
        row(r["source_id"])["signals"] = int(r["n"])
    # job findings name their board instead of a stored page (the same mapping as the Library's "What it brought")
    for r in qa(conn, "SELECT e.attrs->>'provider' AS provider, count(DISTINCT e.id) AS events, count(DISTINCT s.id) FILTER (WHERE s.verification_status='verified' "
                      "AND s.status <> 'blocked' AND s.created_at >= %(since)s) AS signals FROM events e LEFT JOIN signals s ON s.event_id=e.id "
                      "WHERE e.event_type = ANY(%(types)s) AND e.first_observed_at >= %(since)s AND NOT e.is_historical_replay "
                      "AND NOT EXISTS (SELECT 1 FROM event_documents x WHERE x.event_id=e.id) GROUP BY 1", {"since": since, "types": list(JOB_EVENT_TYPES)}):
        sid = _job_source(r["provider"])
        if sid:
            x = row(sid); x["events"] += int(r["events"]); x["signals"] += int(r["signals"])
    return out


def per_signal(cost: float, signals: int) -> float | None:
    return round(cost / signals, 4) if signals else None


def auto_paused(cfg: dict[str, Any] | None) -> dict[str, Any] | None:
    a = (cfg or {}).get("auto_paused")
    return a if isinstance(a, dict) else None


def table(conn: Conn, days: int = 30, now: datetime | None = None) -> dict[str, Any]:
    """Every source that is not internal, with its figures; sorted by cost per signal, most expensive first: a source that cost money and
    brought no signal first (by cost), then by cost per signal, then the free ones by what they brought."""
    now = now or datetime.now(timezone.utc)
    fig = figures(conn, days, now)
    rows = qa(conn, "SELECT source_id, display_name, source_family, source_tier, collection_method, status, config FROM sources "
                    "WHERE collection_method <> 'internal' OR source_family = 'verification' ORDER BY source_id")
    items = []
    for s in rows:
        f = fig.get(s["source_id"]) or {"read": 0, "skipped_free": 0, "ai_calls": 0, "tokens": 0, "cost_usd": 0.0, "events": 0, "signals": 0}
        if s["status"] not in ("active", "degraded", "paused") and not any(f.values()):
            continue                     # never switched on and never read: nothing to show
        ap = auto_paused(s["config"])
        items.append({"source_id": s["source_id"], "name": s["display_name"], "family": s["source_family"], "tier": s["source_tier"],
                      "status": s["status"], **f, "cost_usd": round(f["cost_usd"], 4), "cost_per_signal": per_signal(f["cost_usd"], f["signals"]),
                      "auto_paused": bool(ap) and s["status"] == "paused", "pause_reason": ((s["config"] or {}).get("review_note") if s["status"] == "paused" else None),
                      "can_pause_automatically": s["source_family"] in PAUSE_FAMILIES})

    def order(x: dict[str, Any]) -> tuple:
        if x["cost_usd"] > 0 and not x["signals"]:
            return (0, -x["cost_usd"], x["name"])
        if x["cost_usd"] > 0:
            return (1, -(x["cost_per_signal"] or 0), x["name"])
        return (2, -x["signals"], -x["read"], x["name"])
    items.sort(key=order)
    month = month_figures(conn, now)
    cost = sum(x["cost_usd"] for x in items)
    sig = sum(x["signals"] for x in items)
    return {"days": days, "items": items, "totals": {"read": sum(x["read"] for x in items), "skipped_free": sum(x["skipped_free"] for x in items),
                                                    "ai_calls": sum(x["ai_calls"] for x in items), "cost_usd": round(cost, 4), "signals": sig,
                                                    "cost_per_signal": per_signal(cost, sig)},
            "this_month": month, "pause_rule": {"window_days": PAUSE_WINDOW_DAYS, "families": list(PAUSE_FAMILIES)}}


def month_figures(conn: Conn, now: datetime) -> dict[str, Any]:
    """This calendar month: items set aside for free before any AI read, and items the AI read (with what that cost)."""
    start = datetime(now.year, now.month, 1, tzinfo=timezone.utc)
    d = q1(conn, "SELECT count(*) FILTER (WHERE raw_meta->>'triage' = ANY(%s)) AS skipped, "
                 "count(*) FILTER (WHERE raw_meta->>'triage'='skipped_no_account') AS no_account FROM source_documents WHERE fetched_at >= %s",
           (list(SKIPPED), start)) or {}
    u = q1(conn, "SELECT count(*) AS calls, coalesce(sum(coalesce((detail->>'batch')::int, 1)), 0) AS items, coalesce(sum(cost_usd), 0) AS cost "
                 "FROM provider_usage WHERE provider='anthropic' AND operation='extract' AND at >= %s", (start,)) or {}
    return {"skipped_free": int(d.get("skipped") or 0), "skipped_no_account": int(d.get("no_account") or 0), "ai_calls": int(u.get("calls") or 0),
            "ai_items": int(u.get("items") or 0), "ai_cost_usd": round(float(u.get("cost") or 0), 4)}


def pause_candidates(conn: Conn, now: datetime) -> list[dict[str, Any]]:
    """Switched-on generic feeds read for the whole window, that cost AI money in it and brought no verified signal, and that no person
    switched on again in that window."""
    since = now - timedelta(days=PAUSE_WINDOW_DAYS)
    fig = figures(conn, PAUSE_WINDOW_DAYS, now)
    out = []
    for s in qa(conn, "SELECT s.source_id, s.display_name FROM sources s WHERE s.status IN ('active','degraded') AND s.source_family = ANY(%s) "
                      "AND EXISTS (SELECT 1 FROM source_documents d WHERE d.source_id=s.source_id AND d.fetched_at <= %s) "
                      "AND NOT EXISTS (SELECT 1 FROM audit_events a WHERE a.record_type='source' AND a.record_id=s.source_id "
                      "                AND a.operation IN ('activate_source','resume_source') AND a.at >= %s) ORDER BY s.source_id",
                  (list(PAUSE_FAMILIES), since, since)):
        f = fig.get(s["source_id"]) or {}
        if (f.get("ai_calls") or f.get("cost_usd")) and not f.get("signals"):
            out.append({**s, **f})
    return out


def note_for(f: dict[str, Any], now: datetime) -> str:
    cost = f"${float(f.get('cost_usd') or 0):.2f}"
    calls = int(f.get("ai_calls") or 0)
    return (f"Paused automatically on {now:%-d %b %Y}: in the last {PAUSE_WINDOW_DAYS} days it cost {cost} in {calls} AI "
            f"{'read' if calls == 1 else 'reads'} and brought no verified buying signal. An administrator can switch it on again in Library, Sources.")


def run_daily(conn: Conn, now: datetime | None = None) -> dict[str, Any]:
    """The lane step: pause every candidate, with its reason. Returns how many were paused and their ids."""
    from .sources.registry import REVIEW_TODO, pause
    now = now or datetime.now(timezone.utc)
    paused = []
    for f in pause_candidates(conn, now):
        note = note_for(f, now)
        conn.execute("UPDATE sources SET status='paused', config = coalesce(config, '{}'::jsonb) || %s::jsonb WHERE source_id=%s",
                     (jb({"review_note": note, "auto_paused": {"at": now.isoformat(), "reason": note, "cost_usd": round(float(f.get("cost_usd") or 0), 4),
                                                               "ai_calls": int(f.get("ai_calls") or 0), "window_days": PAUSE_WINDOW_DAYS},
                          "auto": {"state": "paused", "eligible": False, "reason": note, "todo": REVIEW_TODO, "at": now.isoformat()}}), f["source_id"]))
        pause(conn, f["source_id"], AUTO_ACTOR, note)
        paused.append(f["source_id"])
    return {"paused": len(paused), "sources": ", ".join(paused)[:300]}


def resume(conn: Conn, source_id: str, actor: str) -> dict[str, Any]:
    """Switch a paused source on again (an administrator in Library, Sources). It must have been certified before (it was live), so it
    goes back to exactly how it ran; the pause note goes, and the audit entry keeps the daily pause from pausing it again for 60 days."""
    from .audit import audit
    s = q1(conn, "SELECT source_id, status, certification, config FROM sources WHERE source_id=%s", (source_id,))
    if not s:
        raise KeyError(source_id)
    if s["status"] != "paused":
        raise ValueError("only a paused source can be switched on again here")
    if not s["certification"]:
        raise ValueError("this source has never been switched on: test it in Administration, Sources first")
    conn.execute("UPDATE sources SET status='active', config = coalesce(config, '{}'::jsonb) - 'review_note' - 'auto_paused' - 'auto' WHERE source_id=%s", (source_id,))
    conn.execute("UPDATE source_health SET state='healthy', detail=NULL, updated_at=now() WHERE source_id=%s AND state='paused'", (source_id,))
    audit(conn, actor=actor, operation="activate_source", record_type="source", record_id=source_id, detail={"resumed": True, "was": auto_paused(s["config"])})
    return {"source_id": source_id, "status": "active"}
