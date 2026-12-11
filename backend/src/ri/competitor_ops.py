"""Running competitor intelligence (CI v3 Phase 1 remainder; docs/implementation/competitive-intelligence-v3-plan.md): one view for the people
who keep it working.

* Coverage: per source, how many firms it covers and how many are late, failing or read only in part, and the firms behind those numbers.
  Read from the read model (ri/competitor_readmodel.py), so it costs nothing on the busy tables and says when it was built.
* Runs: per daily check (job ``competitor_check``, one per check a day) and per other competitor job, over the last days: how many finished,
  failed or needed a retry, the typical and slowest time of a finished run, and the last problem. Read from ``jobs``, which keeps only a
  job's last attempt: a retried job counts once, with the time of its last attempt.
* Spend: what competitor work cost this month and last, from ``budget_ledger``. The budget gauges read ``provider_budgets.spent``, which
  ``budget.settle`` keeps within the cap; the ledger's settle entries hold the full charge (finding 9 of the plan). So both are shown, and
  the difference is what the cap hid. Amounts stay in the budget's own unit (tokens for Anthropic, US dollars for Exa).

Database only, no network; every query is bounded (a window, a list of kinds or periods, a row limit).
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from .db import Conn, q1, qa

WINDOW_DAYS = (7, 30)
ATTENTION_MAX = 200
RUNS: dict[str, str] = {           # the daily checks (competitor_watch.CHECK_ORDER) as people know them
    "identity": "Matching rivals to CRM companies", "tenders": "Tenders won and contract awards", "jobs": "justjoin.it offers",
    "homepage": "Homepage headline", "sitemap": "New pages on their site", "feed": "Their blog and news feed", "careers": "Open roles",
    "clutch": "Clutch", "registers": "Company registers (KRS, Companies House)", "aws": "AWS partner listing", "partners": "Vendor partner pages",
    "news": "News", "gdelt": "GDELT news index", "discovery": "New firms from what we hold",
}
OTHER_KINDS: dict[str, str] = {
    "competitor_refresh": "Check now (one firm, asked for by a person)", "competitor_cases": "Case studies read",
    "competitor_readmodel": "Overview and list rebuilt", "competitor_watch": "Weekly check of every source (legacy mode)",
}
SPEND: dict[str, str] = {"competitor_cases": "Reading case studies", "competitor_news": "News search", "competitor_discovery": "Search for new firms"}
BUDGETS = (("anthropic", "monthly"), ("exa", "monthly"), ("claude_search", "monthly"))      # the budgets competitor work draws on
_RUNNING = ("scheduled", "claimed", "fetching", "parsing", "verifying", "committing")
_FAILED = ("permanent_failed", "quarantined")


def _iso(t: Any) -> str | None:
    return t.isoformat() if hasattr(t, "isoformat") else t


def _num(v: Any) -> float | None:
    return None if v is None else round(float(v), 2)


def _brief(result: Any) -> dict[str, Any]:
    """The numbers a run reported (firms read, pages, errors...), at most eight, without nested detail or its own time (shown as a time)."""
    if not isinstance(result, dict):
        return {}
    return dict(list((k, v) for k, v in result.items() if isinstance(v, (int, float)) and not isinstance(v, bool) and k not in ("seconds", "build_ms"))[:8])


# ------------------------------------------------------------------ coverage (read model)
def coverage(conn: Conn, *, limit: int = ATTENTION_MAX) -> dict[str, Any]:
    st = q1(conn, "SELECT overview, computed_at FROM competitor_read_model_state")
    cov = ((st or {}).get("overview") or {}).get("coverage")
    issue = ("(jsonb_array_length(coalesce(item->'freshness'->'late', '[]')) > 0 OR jsonb_array_length(coalesce(item->'freshness'->'failing', '[]')) > 0 "
             "OR jsonb_array_length(coalesce(item->'freshness'->'partial', '[]')) > 0)")
    rows = qa(conn, f"SELECT competitor_key, name, tier, item->'freshness' AS f FROM competitor_read_model WHERE {issue} "      # noqa: S608 (fixed text)
                    "ORDER BY tier, lower(name), competitor_key LIMIT %s", (limit,))
    total = q1(conn, f"SELECT count(*) AS n FROM competitor_read_model WHERE {issue}")                                       # noqa: S608
    firms = [{"key": r["competitor_key"], "name": r["name"], "tier": r["tier"], "late": (r["f"] or {}).get("late") or [],
              "failing": (r["f"] or {}).get("failing") or [], "partial": (r["f"] or {}).get("partial") or [],
              "checkedAt": (r["f"] or {}).get("checkedAt"), "lastAttemptAt": (r["f"] or {}).get("lastAttemptAt")} for r in rows]
    return {"dataAsOf": _iso((st or {}).get("computed_at")), "checks": (cov or {}).get("checks") or [], "shared": (cov or {}).get("shared") or [],
            "summary": {k: (cov or {}).get(k) for k in ("checked", "neverChecked", "withLateChecks", "withFailingChecks")},
            "attention": firms, "attentionTotal": int((total or {}).get("n") or 0)}


# ------------------------------------------------------------------ runs (jobs)
def runs(conn: Conn, *, now: datetime, days: int = 30) -> dict[str, Any]:
    """Per check and per other competitor job kind. A job's time is what it measured itself (``seconds``; ``build_ms`` for rebuilds), else
    the time from its last claim to its last update."""
    kinds = ["competitor_check", *OTHER_KINDS]
    since = now - timedelta(days=days)
    rows = qa(conn, """
        SELECT kind, check_name,
               count(*) FILTER (WHERE status='completed') AS done,
               count(*) FILTER (WHERE status = ANY(%s)) AS failed,
               count(*) FILTER (WHERE status='retryable_failed') AS retrying,
               count(*) FILTER (WHERE status = ANY(%s)) AS waiting,
               count(*) FILTER (WHERE status='completed' AND attempts > 1) AS retried,
               percentile_cont(0.5) WITHIN GROUP (ORDER BY dur) FILTER (WHERE status='completed') AS typical,
               max(dur) FILTER (WHERE status='completed') AS slowest,
               max(updated_at) FILTER (WHERE status='completed') AS last_done,
               max(updated_at) FILTER (WHERE status = ANY(%s)) AS last_failed
        FROM (SELECT kind, status, attempts, updated_at,
                     CASE WHEN kind='competitor_check' THEN payload->>'check' END AS check_name,
                     CASE WHEN jsonb_typeof(result->'seconds')='number' THEN (result->>'seconds')::float
                          WHEN jsonb_typeof(result->'build_ms')='number' THEN (result->>'build_ms')::float / 1000
                          ELSE extract(epoch FROM updated_at - coalesce(claimed_at, created_at)) END AS dur
              FROM jobs WHERE kind = ANY(%s) AND (updated_at > %s OR status IN ('scheduled','retryable_failed'))) j
        GROUP BY kind, check_name""", (list(_FAILED), list(_RUNNING), list(_FAILED), kinds, since))
    last_err = {(r["kind"], r["check_name"]): r for r in qa(conn, """
        SELECT DISTINCT ON (kind, check_name) kind, check_name, last_error, last_error_class, updated_at
        FROM (SELECT kind, CASE WHEN kind='competitor_check' THEN payload->>'check' END AS check_name, last_error, last_error_class, updated_at
              FROM jobs WHERE kind = ANY(%s) AND updated_at > %s AND status IN ('permanent_failed','quarantined','retryable_failed')
                AND last_error IS NOT NULL) e
        ORDER BY kind, check_name, updated_at DESC""", (kinds, since))}
    last_ok = {(r["kind"], r["check_name"]): r["result"] for r in qa(conn, """
        SELECT DISTINCT ON (kind, check_name) kind, check_name, result
        FROM (SELECT kind, CASE WHEN kind='competitor_check' THEN payload->>'check' END AS check_name, result, updated_at
              FROM jobs WHERE kind = ANY(%s) AND updated_at > %s AND status='completed') c
        ORDER BY kind, check_name, updated_at DESC""", (kinds, since))}

    def item(r: dict[str, Any] | None, kind: str, name: str | None, label: str) -> dict[str, Any]:
        r = r or {}
        e = last_err.get((kind, name)) or {}
        failing = bool(r.get("failed")) and (r.get("last_done") is None or (r.get("last_failed") and r["last_failed"] > r["last_done"]))
        return {"kind": kind, "check": name, "label": label, "done": int(r.get("done") or 0), "failed": int(r.get("failed") or 0),
                "retrying": int(r.get("retrying") or 0), "waiting": int(r.get("waiting") or 0), "retried": int(r.get("retried") or 0),
                "typicalSeconds": _num(r.get("typical")), "slowestSeconds": _num(r.get("slowest")),
                "lastDone": _iso(r.get("last_done")), "lastFailed": _iso(r.get("last_failed")), "failing": failing,
                "error": (" ".join(str(e.get("last_error") or "").split())[:240] or None), "errorClass": e.get("last_error_class"),
                "lastResult": _brief(last_ok.get((kind, name)))}
    by = {(r["kind"], r["check_name"]): r for r in rows}
    checks = [item(by.get(("competitor_check", k)), "competitor_check", k, label) for k, label in RUNS.items()]
    checks += [item(r, "competitor_check", r["check_name"], r["check_name"] or "?") for (k, n), r in by.items()      # a check not in the list above
               if k == "competitor_check" and n not in RUNS]
    other = [item(by.get((k, None)), k, None, label) for k, label in OTHER_KINDS.items()]
    return {"days": days, "checks": checks, "other": other}


# ------------------------------------------------------------------ spend (budget_ledger)
def _months(now: datetime) -> list[str]:
    first = now.replace(day=1)
    return [first.strftime("%Y-%m"), (first - timedelta(days=1)).strftime("%Y-%m")]


def spend(conn: Conn, *, now: datetime) -> dict[str, Any]:
    months = _months(now)
    # Each competitor call: its reservation (or refusal) and, joined by key, the charge it settled at or its release.
    rows = qa(conn, r"""
        SELECT r.provider, r.kind, r.period, split_part(r.purpose, ' ', 1) AS operation,
               count(*) FILTER (WHERE r.entry='reserve') AS calls,
               count(*) FILTER (WHERE r.entry='denied') AS denied,
               coalesce(sum(r.amount) FILTER (WHERE r.entry='reserve'), 0) AS reserved,
               coalesce(sum(s.amount), 0) AS charged,
               count(s.id) AS settled,
               count(x.id) AS released,
               coalesce(sum(greatest(s.amount - r.amount, 0)), 0) AS above_reserved,
               count(*) FILTER (WHERE r.entry='reserve' AND r.amount > 0 AND s.id IS NULL AND x.id IS NULL) AS open
        FROM budget_ledger r
        LEFT JOIN budget_ledger s ON r.entry='reserve' AND s.idempotency_key = 'settle:' || r.idempotency_key
        LEFT JOIN budget_ledger x ON r.entry='reserve' AND x.idempotency_key = 'release:' || r.idempotency_key
        WHERE r.entry IN ('reserve','denied') AND r.period = ANY(%s) AND split_part(coalesce(r.purpose, ''), ' ', 1) LIKE 'competitor\_%%'
        GROUP BY 1, 2, 3, 4 ORDER BY 3 DESC, 1, 4""", (months,))
    units = {(r["provider"], r["kind"], r["period"]): r for r in qa(conn, "SELECT provider, kind, period, cap, spent, reserved, unit FROM provider_budgets "
                                                                        "WHERE period = ANY(%s)", (months,))}
    charged = {(r["provider"], r["kind"], r["period"]): r["n"] for r in qa(conn, "SELECT provider, kind, period, sum(amount) AS n FROM budget_ledger "
                                                                                "WHERE entry='settle' AND period = ANY(%s) GROUP BY 1, 2, 3", (months,))}
    uses = [{"period": r["period"], "provider": r["provider"], "kind": r["kind"], "operation": r["operation"],
             "label": SPEND.get(r["operation"], r["operation"]), "unit": (units.get((r["provider"], r["kind"], r["period"])) or {}).get("unit"),
             "calls": int(r["calls"]), "denied": int(r["denied"]), "settled": int(r["settled"]), "released": int(r["released"]), "open": int(r["open"]),
             "reserved": _num(r["reserved"]), "charged": _num(r["charged"]), "aboveReserved": _num(r["above_reserved"])} for r in rows]
    budgets = []
    for period in months:
        for provider, kind in BUDGETS:
            b = units.get((provider, kind, period))
            true = charged.get((provider, kind, period))
            if not b and true is None:
                continue
            cap = float(b["cap"]) if b else None
            total = float(true or 0)
            budgets.append({"period": period, "provider": provider, "kind": kind, "unit": (b or {}).get("unit"), "cap": _num(cap),
                            "gauge": _num(b["spent"]) if b else None, "reservedNow": _num(b["reserved"]) if b else None,
                            "charged": _num(total), "hiddenByCap": _num(max(total - float(b["spent"]), 0)) if b else None,
                            "overCap": _num(max(total - cap, 0)) if cap is not None else None,
                            "competitor": _num(sum(u["charged"] or 0 for u in uses if (u["provider"], u["kind"], u["period"]) == (provider, kind, period)))})
    return {"months": months, "budgets": budgets, "uses": uses}


def operations(conn: Conn, *, now: datetime, days: int = 30, with_spend: bool) -> dict[str, Any]:
    if days not in WINDOW_DAYS:
        raise ValueError(f"days must be one of {WINDOW_DAYS}")
    return {"now": _iso(now), "coverage": coverage(conn), "runs": runs(conn, now=now, days=days),
            "spend": spend(conn, now=now) if with_spend else None}
