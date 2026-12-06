"""Account score. Several different kinds of signal on one account are worth more than the same kind repeated, and a stop rule ends the story.

Provisional weights, not win probabilities. Every number is explained by the signals listed beside it.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from .db import Conn, jb, qa

GROUPS = {"SRC": "buying route", "CAP": "capacity", "MAN": "new leader", "PRG": "funded programme", "COM": "business event", "REG": "deadline", "REL": "relationship",
          "VEN": "competitor's client"}
# Rules whose family for the convergence bonus is not their prefix. SRC-08 (a competitor's case study names the account: it already buys
# outsourced engineering; "VEN-01" in docs/research/buying-signals-research-2026-11-29.md) and SRC-09 (that competitor is in trouble; "VEN-02") are a
# fit and route story of their own, not a buying route like a tender: on its own the account stays in "watch" (strength 1), and with a
# real trigger from another family (hiring, a programme, a new leader) it adds a family, so the score gets the convergence bonus.
# SRC-10 (their own job ad names an outside engineering partner, 4 Dec 2026) says the same thing in the company's own words: the same family.
GROUP_OF = {"SRC-08": "VEN", "SRC-09": "VEN", "SRC-10": "VEN"}


def group_of(rule_id: str) -> str:
    return GROUP_OF.get(rule_id, rule_id[:3])
DEMAND = {"D1": 1.5, "D2": 1.3, "D3": 1.1, "D4": 1.0}
HOT, WARM = 9.0, 4.0
WEAK_CAP = 3.9        # an account with only "weak on their own" signals scores below WARM: band "watch", never "now"

_WEAK: dict[str, frozenset[str]] = {}


def weak_alone_rules() -> frozenset[str]:
    """Rules that count only as a second signal (``weak_alone: true`` in rules/signal_rules.yaml; build 12, Growth Playbook 11): funding with
    no roadmap, generic product or AI news with no named owner, cost or annual-report priorities with no owner, a fit with no trigger. Size
    is never a signal at all (it is the lead list's priority). Read from the file once per process: it changes only with a release."""
    if "ids" not in _WEAK:
        from .signals.engine import load_rules
        _WEAK["ids"] = frozenset(r["id"] for r in load_rules() if r.get("weak_alone") and r.get("kind") != "negative")
    return _WEAK["ids"]


def band_for(score: float, stopped: bool) -> str:
    if stopped or score <= 0:
        return "none"
    return "hot" if score >= HOT else "warm" if score >= WARM else "watch"


def freshness(eff: datetime, exp: datetime | None, now: datetime) -> float:
    """1.0 when new, falling to 0.25 as the signal's own window runs out."""
    if exp is None or exp <= eff:
        return 0.6
    left = (exp - now).total_seconds() / (exp - eff).total_seconds()
    return max(0.25, min(1.0, left))


def score_account(signals: list[dict[str, Any]], *, stopped: bool, downgraded: bool, now: datetime, weak: frozenset[str] | None = None) -> dict[str, Any]:
    """``weak``: the rules that count only as a second signal (default: ``weak_alone_rules()``). When every rule on the account is one of
    them, the score is capped below WARM, so the band is "watch" however many there are; one other signal lifts the cap."""
    weak = weak_alone_rules() if weak is None else weak
    best: dict[str, float] = {}           # one contribution per rule: a rule firing three times is still one rule
    detail: dict[str, dict[str, Any]] = {}
    for s in signals:
        w = float(s["strength"]) * DEMAND.get(s["demand_tier"], 1.0) * freshness(s["effective_from"], s["expires_at"], now)
        if w > best.get(s["rule_id"], 0):
            best[s["rule_id"]] = w
            detail[s["rule_id"]] = {"rule_id": s["rule_id"], "strength": s["strength"], "weight": round(w, 2), "expires_at": s["expires_at"].isoformat() if s["expires_at"] else None}
            if s["rule_id"] in weak:
                detail[s["rule_id"]]["weak_alone"] = True
    groups = sorted({group_of(r) for r in best})
    bonus = 1 + 0.25 * min(max(len(groups) - 1, 0), 3)
    raw = sum(best.values()) * bonus * (0.5 if downgraded else 1.0)
    weak_only = bool(best) and all(r in weak for r in best)
    if weak_only:
        raw = min(raw, WEAK_CAP)
    score = 0.0 if stopped else round(raw, 1)
    top = sorted(detail.values(), key=lambda d: -d["weight"])[:5]
    return {"score": score, "band": band_for(score, stopped), "groups": groups, "signal_count": len(best), "top": top, "bonus": bonus, "weak_only": weak_only}


FULL_RECOMPUTE_S = 3600        # a signal fades with time, so even with nothing new the scores are worked out again once an hour


def _fingerprint(conn: Conn, now: datetime) -> str:
    """One short answer for 'what would the scores be built from': computed inside the database, so the (thousands of) signal rows are never sent over."""
    r = conn.execute(
        "SELECT md5(coalesce((SELECT string_agg(concat_ws('|', id, organization_id, rule_id, strength, demand_tier, effective_from, expires_at), ',' ORDER BY id) FROM signals "
        "WHERE organization_id IS NOT NULL AND status='active' AND (expires_at IS NULL OR expires_at > %s)), '') || '#' || "
        "coalesce((SELECT string_agg(concat_ws('|', id, scope_id, effect), ',' ORDER BY id) FROM negative_findings "
        "WHERE scope_type='account' AND status='active' AND (expires_at IS NULL OR expires_at > %s)), '')) AS fp", (now, now)).fetchone()
    return str(r["fp"])  # type: ignore[index]


def recompute_scores(conn: Conn, now: datetime | None = None) -> dict[str, Any]:
    """Every tick used to read every active signal (about 185 rows a call, 2,700 calls) to write the same scores back. Now the signals are read
    only when they changed, or once an hour for the slow fade of their freshness."""
    now = now or datetime.now(timezone.utc)
    fp = _fingerprint(conn, now)
    try:
        with conn.transaction():
            prev = conn.execute("SELECT last_result FROM scheduler_lanes WHERE lane='score'").fetchone()
    except Exception:  # noqa: BLE001 - a database without the lane table: always recompute
        prev = None
    last = (prev or {}).get("last_result") or {}
    if last.get("score_fp") == fp and last.get("score_full_at"):
        try:
            if (now - datetime.fromisoformat(last["score_full_at"])).total_seconds() < FULL_RECOMPUTE_S:
                return {"scored": int(last.get("scored") or 0), "cleared": 0, "score_fp": fp, "score_full_at": last["score_full_at"], "score_skipped": 1}
        except ValueError:
            pass
    out = _recompute(conn, now)
    return {**out, "score_fp": fp, "score_full_at": now.isoformat()}


def _recompute(conn: Conn, now: datetime) -> dict[str, int]:
    rows = qa(conn, "SELECT s.organization_id, s.rule_id, s.strength, s.demand_tier, s.effective_from, s.expires_at FROM signals s "
                    "WHERE s.organization_id IS NOT NULL AND s.status='active' AND (s.expires_at IS NULL OR s.expires_at > %s)", (now,))
    by_org: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        by_org.setdefault(str(r["organization_id"]), []).append(r)
    neg = qa(conn, "SELECT scope_id, effect FROM negative_findings WHERE scope_type='account' AND status='active' AND (expires_at IS NULL OR expires_at > %s)", (now,))
    stops = {n["scope_id"] for n in neg if n["effect"] == "stop"}
    downs = {n["scope_id"] for n in neg if n["effect"] == "downgrade"}
    n = 0
    for oid, sigs in by_org.items():
        r = score_account(sigs, stopped=oid in stops, downgraded=oid in downs, now=now)
        last = max(s["effective_from"] for s in sigs)
        conn.execute("INSERT INTO account_scores(organization_id, score, band, groups, signal_count, top, stopped, downgraded, last_signal_at, computed_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) "
                     "ON CONFLICT (organization_id) DO UPDATE SET score=EXCLUDED.score, band=EXCLUDED.band, groups=EXCLUDED.groups, signal_count=EXCLUDED.signal_count, top=EXCLUDED.top, "
                     "stopped=EXCLUDED.stopped, downgraded=EXCLUDED.downgraded, last_signal_at=EXCLUDED.last_signal_at, computed_at=EXCLUDED.computed_at",
                     (oid, r["score"], r["band"], r["groups"], r["signal_count"], jb(r["top"]), oid in stops, oid in downs, last, now))
        n += 1
    gone = conn.execute("DELETE FROM account_scores WHERE organization_id <> ALL(%s::uuid[]) RETURNING 1", (list(by_org) or ["00000000-0000-0000-0000-000000000000"],)).fetchall()
    return {"scored": n, "cleared": len(gone)}
