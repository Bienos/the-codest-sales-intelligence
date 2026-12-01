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


def enrich(conn: Conn, p: Principal, items: list[dict[str, Any]], *, outcomes: bool) -> list[dict[str, Any]]:
    """Adds the directory fields to each library row (in place) and returns the rows."""
    from .feed import _load
    from .outbound.signal_campaigns import ANGLES, NO_OUTREACH, play_for
    rules = _load()["rules"]
    live = live_counts(conn, p)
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
            "outreach": not negative and rid not in NO_OUTREACH,
            "outcome": (measured.get(rid) or {"rule_id": rid, "n": 0, "meetings": 0, "met": 0, "deals": 0, "in_crm": 0, "recent": 0, "rate": None,
                                              "enough": False, "useful": {"yes": 0, "no": 0}}) if outcomes and not negative else None,
        })
    return items
