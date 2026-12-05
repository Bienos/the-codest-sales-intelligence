"""The Signal library's directory: every kind of buying signal as one square, with what the page needs beside the rule text.

For each rule row of ``legacy_signals``: its verdict and evidence grade (rules/signal_verdicts.yaml), the questions to check first
(``commercial_questions`` in rules/signal_rules.yaml), the sales play and the one-line angle used in campaigns, how many companies the
reader can see show it now (active, verified, not expired), and, for people who read accounts, its measured outcome (ri/signal_outcomes.measured).
Nothing here is written; the counts are of companies, never of people or money."""
from __future__ import annotations

from typing import Any

from . import signal_verdicts
from .access import Principal, org_scope_sql
from .db import Conn, qa


def live_counts(conn: Conn, p: Principal) -> dict[str, int]:
    """Companies the reader can see that show each kind of signal now: active and verified, not expired, from a verified, live event."""
    where, params = org_scope_sql(p, "o.id")
    rows = qa(conn, f"""
        SELECT s.rule_id, count(DISTINCT s.organization_id) AS n
        FROM signals s JOIN events e ON e.id=s.event_id JOIN organizations o ON o.id=s.organization_id
        WHERE s.status='active' AND s.verification_status='verified' AND (s.expires_at IS NULL OR s.expires_at > now())
          AND e.verification_status='verified' AND e.lifecycle_status='active' AND NOT e.is_historical_replay AND ({where})
        GROUP BY 1""", params)       # noqa: S608
    return {r["rule_id"]: int(r["n"]) for r in rows}


# --------------------------------------------------------------------------------------------- coverage: is every kind of signal really being found?
# Which collectors can produce each kind: "sources" (feeds, tender portals, competitor and relationship data: a source in the registry that names
# the rule, or the kinds of finding they produce), "scan" (each account's own newsroom, careers and supplier pages and its job boards:
# sources.account_scan), "search" (a saved Exa web search for the rule, including the weekly market search), "registry" (an official
# register in the registry that names the rule, such as Companies House for MAN-01).
SCAN_EVENT_TYPES = frozenset({
    "engineering_job_opened", "contractor_job_opened", "job_hard_to_fill", "programme_announced", "vendor_selected", "implementation_launched",
    "product_launch", "market_launch", "technology_leader_appointed", "funding_announced", "acquisition_announced", "licence_granted",
    "integration_release", "cost_programme", "supplier_panel_opened", "procurement_published", "programme_delayed", "supplier_exit", "job_mentions_external_vendor"})
SOURCE_EVENT_TYPES = frozenset({"procurement_published", "procurement_amended", "procurement_awarded", "relationship_changed", "competitor_client_case",
                                "competitor_in_trouble", "regulatory_change", "supplier_exit", "job_mentions_external_vendor"})
COLLECTORS = ("sources", "scan", "search", "registry")
QUIET_DAYS = 60                  # an active core rule with no finding in this many days is shown as "Not found in 60 days"
FOUND_DAYS = 30


def collectors(conn: Conn) -> dict[str, list[str]]:
    """For each active rule, which kinds of collector can produce it (in the fixed order of COLLECTORS)."""
    from .signals.engine import load_rules
    found: dict[str, set[str]] = {}
    for s in qa(conn, "SELECT source_family, signal_rule_ids FROM sources WHERE status IN ('active','degraded') AND cardinality(signal_rule_ids) > 0"):
        kind = "registry" if s["source_family"] == "registry" else "search" if s["source_family"] == "discovery" else "sources"
        for rid in s["signal_rule_ids"] or []:
            found.setdefault(rid, set()).add(kind)
    for r in qa(conn, "SELECT DISTINCT signal_rule_id FROM discovery_plans WHERE enabled"):
        found.setdefault(r["signal_rule_id"], set()).add("search")
    for rule in load_rules():
        if rule.get("status") != "active":
            continue
        types = set(rule.get("required_event_types") or [])
        if types & SCAN_EVENT_TYPES:
            found.setdefault(rule["id"], set()).add("scan")
        if types & SOURCE_EVENT_TYPES:
            found.setdefault(rule["id"], set()).add("sources")
    return {rid: [c for c in COLLECTORS if c in kinds] for rid, kinds in found.items()}


def coverage(conn: Conn, now: Any = None) -> dict[str, dict[str, Any]]:
    """For each kind of signal: companies with a new finding of it in the last 30 days, the last time it was found, which collectors can produce
    it, and ``quiet`` (an active core rule with no finding in 60 days). Counted across the whole workspace: it says whether the platform finds
    this kind at all, not what one reader may see (numbers only, never a company)."""
    from datetime import datetime, timedelta, timezone

    from .signals.engine import load_rules
    now = now or datetime.now(timezone.utc)
    rows = {r["rule_id"]: r for r in qa(conn, """
        SELECT rule_id, count(DISTINCT organization_id) FILTER (WHERE created_at > %s) AS found_30, max(created_at) AS last_found
        FROM signals WHERE rule_id NOT LIKE 'NEG-%%' GROUP BY 1""", (now - timedelta(days=FOUND_DAYS),))}
    cols = collectors(conn)
    out: dict[str, dict[str, Any]] = {}
    for rule in load_rules():
        rid = rule["id"]
        if rule.get("kind") == "negative":
            continue
        r = rows.get(rid) or {}
        active = rule.get("status") == "active"
        last = r.get("last_found")
        core = signal_verdicts.of(rid)["verdict"] == "core"
        out[rid] = {"found_30": int(r.get("found_30") or 0), "last_found": last, "collectors": cols.get(rid, []), "active": active,
                    "quiet": bool(active and core and (last is None or last < now - timedelta(days=QUIET_DAYS)))}
    return out


def quiet_core_rules(conn: Conn, now: Any = None) -> dict[str, Any]:
    """The scheduler's health step ``signal_coverage``: active core rules with no finding in 60 days, logged as a warning so a kind of signal
    that has stopped being found is noticed. Returns numbers and the rule ids (no company)."""
    import logging
    cov = coverage(conn, now)
    quiet = sorted(rid for rid, c in cov.items() if c["quiet"])
    if quiet:
        logging.getLogger(__name__).warning("signal coverage: %d active core rules found nothing in %d days: %s", len(quiet), QUIET_DAYS, ", ".join(quiet))
    return {"core_rules": sum(1 for rid, c in cov.items() if c["active"] and signal_verdicts.of(rid)["verdict"] == "core"),
            "quiet": len(quiet), "quiet_rules": ",".join(quiet), "found_30": sum(c["found_30"] for c in cov.values())}


def enrich(conn: Conn, p: Principal, items: list[dict[str, Any]], *, outcomes: bool) -> list[dict[str, Any]]:
    """Adds the directory fields to each library row (in place) and returns the rows."""
    from .feed import _load
    from .outbound.signal_campaigns import ANGLES, NO_OUTREACH, play_for
    rules = _load()["rules"]
    live = live_counts(conn, p)
    cov = coverage(conn)
    measured: dict[str, dict[str, Any]] = {}
    if outcomes:
        from .signal_outcomes import measured as measure
        measured = {r["rule_id"]: r for r in measure(conn)["rules"]}
    for it in items:
        rid = it["rule_id"]
        rule = rules.get(rid) or {}
        v = signal_verdicts.of(rid)
        negative = rid.startswith("NEG-")
        it.update({
            "family": rid[:3],
            "verdict": None if negative else v["verdict"], "evidence_grade": None if negative else v["evidence"], "evidence_note": None if negative else v["note"],
            "commercial_questions": [str(q) for q in (rule.get("commercial_questions") or [])],
            "play": None if negative else play_for(rid),
            "angle": ANGLES.get(rid),
            "live": live.get(rid, 0),
            "coverage": None if negative else {k: v for k, v in (cov.get(rid) or {"found_30": 0, "last_found": None, "collectors": [], "active": False,
                                                                                    "quiet": False}).items()},
            "outreach": not negative and rid not in NO_OUTREACH,
            "outcome": (measured.get(rid) or {"rule_id": rid, "n": 0, "meetings": 0, "met": 0, "deals": 0, "in_crm": 0, "recent": 0, "rate": None,
                                              "enough": False, "useful": {"yes": 0, "no": 0}}) if outcomes and not negative else None,
        })
    return items
