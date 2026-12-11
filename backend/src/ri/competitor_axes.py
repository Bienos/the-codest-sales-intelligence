"""Interpretable score axes per competitor (CI v3 Phase 6.2, spec 10.2). No single "winner" score: separate axes, each with its formula
version, explicit heuristic weights, the raw inputs it used and the inputs it could not use. Unknown is never zero: an axis whose inputs
are mostly unknown has no value (None) and says why; a part we know nothing about is left out of the scale instead of scoring 0.

Axes (version ``VERSION``; all weights are heuristics, not calibrated on deal outcomes yet):
* overlap      who they sell to, how, where and at what size, from the profile (the parts of ``competitors.overlap``), as a share of the
               points the KNOWN parts could give. ``competitors.overlap`` itself (which sets tiers) is unchanged.
* momentum     confirmed changes in the last 90 days that show activity (offer, client, partner, hiring, market, award...), not news
               volume: content posts and pressure moves are left out. Unknown while the firm has never been checked.
* capability   evidence we hold of delivery: read case studies (named clients, financial services), security certifications, AI partner
               badges. A case study or certificate we did not find is not a weakness: with no case-study read yet, the axis has no value.
* pressure     ``competitor_pressure`` (cuts, investigations, delivery trouble, leadership and ownership changes; 180 days, decayed).
* coverage     how much of the firm's source plan was checked successfully: separate from every performance axis.
* threat, opportunity: need our deals and segment demand, which the shared read model does not hold (no account scope): no value here.
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from typing import Any

from .competitor_pressure import score_moves

VERSION = "axes-1"
OVERLAP_MAX = {"buyers": 30, "selling": 30, "markets": 20, "size": 20}       # the maximum of each part of competitors.overlap
ACTIVE_TYPES = ("positioning", "offer", "pricing", "vertical", "market", "ma_buy", "capital", "hiring", "partner", "client", "results", "award")
MOMENTUM_DAYS = 90
MOMENTUM_PER_MOVE = 20                     # points per confirmed active move in 90 days, capped at 100
CAPABILITY_W = {"finance_case": 15, "named_case": 6, "security_cert": 15, "ai_partner": 10}
CAPABILITY_CAP = {"finance_case": 3, "named_case": 5}
SECURITY = re.compile(r"ISO ?/?(IEC )?27001|SOC ?2", re.I)
AI_PARTNER = re.compile(r"Anthropic|Claude|OpenAI", re.I)


def _axis(value: float | None, weights: dict[str, Any], inputs: dict[str, Any], unknown: list[str], note: str | None = None) -> dict[str, Any]:
    return {"value": None if value is None else int(round(value)), "version": VERSION, "weights": weights, "inputs": inputs,
            "unknown": unknown, **({"note": note} if note else {})}


def overlap(c: dict[str, Any], parts: dict[str, int]) -> dict[str, Any]:
    known = {"buyers": (c.get("fs") or {}).get("score") is not None, "selling": (c.get("pos") or {}).get("y") is not None,
             "markets": bool(c.get("markets")), "size": isinstance((c.get("headcount") or {}).get("n"), (int, float))}
    use = [k for k, ok in known.items() if ok]
    unknown = [k for k, ok in known.items() if not ok]
    if len(use) < 2:
        return _axis(None, OVERLAP_MAX, {k: parts.get(k) for k in use}, unknown, "Too little of the profile is known")
    return _axis(100 * sum(parts.get(k) or 0 for k in use) / sum(OVERLAP_MAX[k] for k in use), OVERLAP_MAX,
                 {k: parts.get(k) for k in use}, unknown)


def _day(v: Any) -> date | None:
    try:
        return date.fromisoformat(str(v)[:10])
    except ValueError:
        return None


def momentum(c: dict[str, Any], checked: bool, today: date) -> dict[str, Any]:
    w = {"per_move": MOMENTUM_PER_MOVE, "days": MOMENTUM_DAYS, "types": list(ACTIVE_TYPES)}
    if not checked:
        return _axis(None, w, {}, ["moves"], "Never checked")
    cut = today - timedelta(days=MOMENTUM_DAYS)
    moves = [m for m in c.get("moves") or [] if m.get("type") in ACTIVE_TYPES and (d := _day(m.get("date"))) and cut <= d <= today]
    by: dict[str, int] = {}
    for m in moves:
        by[m["type"]] = by.get(m["type"], 0) + 1
    return _axis(min(100, MOMENTUM_PER_MOVE * len(moves)), w, {"moves": len(moves), "byType": by}, [])


def capability(c: dict[str, Any], cases: dict[str, Any], cases_checked: bool) -> dict[str, Any]:
    w = {**CAPABILITY_W, "caps": CAPABILITY_CAP}
    certs = c.get("certs")
    unknown = [k for k, ok in (("cases", cases_checked), ("certs", certs is not None)) if not ok]
    if not cases_checked:
        return _axis(None, w, {}, unknown, "Case studies not read yet")
    fin, named = int(cases.get("finance") or 0), int(cases.get("named") or 0)
    text = " ".join(certs or [])
    sec, ai = bool(SECURITY.search(text)), bool(AI_PARTNER.search(text))
    pts = (min(fin, CAPABILITY_CAP["finance_case"]) * CAPABILITY_W["finance_case"] + min(named, CAPABILITY_CAP["named_case"]) * CAPABILITY_W["named_case"]
           + (CAPABILITY_W["security_cert"] if sec else 0) + (CAPABILITY_W["ai_partner"] if ai else 0))
    return _axis(min(100, pts), w, {"financeCases": fin, "namedCases": named, "cases": int(cases.get("n") or 0),
                                    **({"securityCert": sec, "aiPartner": ai} if certs is not None else {})}, unknown)


def pressure(c: dict[str, Any], checked: bool, today: date) -> dict[str, Any]:
    w = {"formula": "competitor_pressure.score_moves", "window_days": 180}
    if not checked:
        return _axis(None, w, {}, ["moves"], "Never checked")
    rows = [{"id": m.get("id"), "happened_on": m.get("date"), "move_type": m.get("type"), "headline": m.get("headline") or "",
             "impact": m.get("impact") or 1, "grade": m.get("grade") or "estimate", "source_url": m.get("source")} for m in c.get("moves") or []]
    total, parts, ev, _ = score_moves(rows, today)
    return _axis(total, w, {"parts": parts, "evidence": [{k: e[k] for k in ("date", "kind", "headline", "source")} for e in ev[:5]]}, [])


def coverage(fresh: dict[str, Any], sources: dict[str, Any]) -> dict[str, Any]:
    checks = fresh.get("checks") or {}
    off = set(fresh.get("switchedOff") or [])
    live = {k: v for k, v in checks.items() if k not in off}
    ok = sum(1 for v in live.values() if v.get("completeness") == "complete")
    planned = int(sources.get("active") or 0) + len(sources.get("missing") or [])
    inputs = {"checksOk": ok, "checks": len(live), "late": len(fresh.get("late") or []), "sourcesActive": int(sources.get("active") or 0),
              "sourcesMissing": len(sources.get("missing") or [])}
    if not live:
        return _axis(None, {"checks": 0.7, "sources": 0.3}, inputs, ["checks"], "Never checked")
    src = (int(sources.get("active") or 0) / planned) if planned else 1.0
    return _axis(100 * (0.7 * ok / len(live) + 0.3 * src), {"checks": 0.7, "sources": 0.3}, inputs, [])


def axes(c: dict[str, Any], fresh: dict[str, Any], cases: dict[str, Any], sources: dict[str, Any], now: datetime) -> dict[str, Any]:
    today = now.date()
    checks = fresh.get("checks") or {}
    checked = bool(fresh.get("checkedAt"))
    cases_checked = "cases" in checks and checks["cases"].get("completeness") in ("complete", "partial")
    parts = {k: v for k, v in (c.get("overlap") or {}).items() if k != "total"}
    return {"version": VERSION,
            "overlap": overlap(c, parts),
            "momentum": momentum(c, checked, today),
            "capability": capability(c, cases, cases_checked),
            "pressure": pressure(c, checked, today),
            "coverage": coverage(fresh, sources),
            "threat": _axis(None, {}, {}, ["deals"], "Needs our deal history, shown where deals are visible"),
            "opportunity": _axis(None, {}, {}, ["segment demand"], "Worked out per market segment, not per firm")}
