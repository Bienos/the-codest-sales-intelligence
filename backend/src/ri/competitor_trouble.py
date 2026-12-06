"""A competitor in trouble at a known client (rule SRC-09; "VEN-02" in docs/research/buying-signals-research-2026-11-29.md, gap 3).

When a tracked competitor has a CONFIRMED move that means trouble for its clients (an ownership change, an investigation or restatement,
cuts or a market exit, a sudden change at the top, falling demand), every account of ours that the app knows buys from that competitor
gets an event ``competitor_in_trouble``; the extension rule SRC-09 turns it into a strength-2 signal for 120 days from the move. A client
whose supplier is in trouble re-checks the supplier, which is when a second supplier gets a hearing.

What counts as trouble (``trouble_kind``), judged from the move's type and words, only for moves a person confirmed with medium or high
impact, dated to the day or month (a move dated only by year cannot be judged recent):
* ownership     the competitor was sold, or a sale or investor process changed or failed
* investigation an investigation, restatement, audit finding, withdrawn guidance, lawsuit or fine
* cuts          layoffs, redundancies, restructuring, closed offices, leaving a market
* leadership    an interim chief, a resignation, a founder replaced (a routine "X becomes CEO" is not trouble)
* demand        falling revenue or demand, a loss, a profit warning

Who is a known client, from what the app already holds (exact links only, never a fuzzy guess):
* case_study    the competitor's own case study names the account (ri/competitor_cases.py, confidence high or medium, page within 24 months)
* vendor_intel  the account's supplier research names the competitor as a current, recent or ending supplier (not "past")
* finding       a supplier record (supplier_edges) from findings names the competitor

Never used in outreach (signal_campaigns.NO_OUTREACH): a rival's trouble is for the seller's judgement, not for an email. The scheduler lane
``competitor_trouble`` runs ``emit`` hourly; it is idempotent (one event per move and account), so new links and new moves are picked up.
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone
from typing import Any

from .db import Conn, q1, qa

EVENT_TYPE = "competitor_in_trouble"
WINDOW_DAYS = 120
_WORDS: list[tuple[str, re.Pattern[str]]] = [
    ("investigation", re.compile(r"investigat|restat|lacked economic substance|audit (finding|qualif)|guidance (withdrawn|cut)|withdr[ae]w\w* guidance|"
                                 r"lawsuit|sued|\bfine[ds]?\b|sanction|regulator", re.I)),
    ("cuts", re.compile(r"layoff|lay[- ]offs|redundanc|job cuts|cuts? (\d+ )?(jobs|staff|people|roles)|restructur|closes? (its |an? )?office|"
                        r"exits? (the )?(market|uk|dach|nordic|poland|germany)|withdraws? from", re.I)),
    ("ownership", re.compile(r"\bacquired by\b|\bsold to\b|(?-i:\b[Jj]oins [A-Z])|sale .{0,40}(falls through|collapsed|failed|abandoned)|take control|"
                             r"strategic investor|change of (ownership|control)", re.I)),
    ("demand", re.compile(r"reduced significantly|demand (fell|fall|drop|declin|reduc)|revenue (down|fell|declin)|\bdown \d+%|profit warning|"
                          r"\bnet loss\b|\bloss of\b|clients paused", re.I)),
    ("leadership", re.compile(r"\binterim (ceo|cfo|cto)|resign|steps? down|stepped down|departs|ousted|replaces (co-?)?founder|"
                              r"replaces .{0,40} as ceo|cfo (left|resigned)", re.I)),
]


def trouble_kind(move_type: str, headline: str) -> str | None:
    """The kind of trouble a confirmed move shows, or None. A sold competitor is always an ownership change."""
    if move_type == "ma_sold":
        return "ownership"
    for kind, pat in _WORDS:
        if pat.search(headline or ""):
            return kind
    return None


def move_date(happened_on: Any) -> date | None:
    """'2026-10-28' or '2026-10' (the first of the month); a year alone is too vague to judge as recent."""
    s = str(happened_on or "")
    m = re.match(r"^(\d{4})-(\d{2})(?:-(\d{2}))?$", s)
    if not m:
        return None
    try:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3) or 1))
    except ValueError:
        return None


def known_clients(conn: Conn, key: str, now: datetime) -> dict[str, str]:
    """{organization_id: basis} for the accounts the app knows buy from this competitor (see the module docstring)."""
    from . import competitors as ct
    from .competitor_watch import tracked
    comps = [c for c in tracked(conn) if c["key"] == key]
    out: dict[str, str] = {}
    for r in qa(conn, "SELECT DISTINCT organization_id FROM competitor_cases WHERE competitor_key=%s AND status='read' AND organization_id IS NOT NULL "
                      "AND confidence IN ('high','medium') AND coalesce(published_on, make_date(coalesce(year, 1900), 7, 1)) >= %s",
                (key, (now - timedelta(days=730)).date())):
        out[str(r["organization_id"])] = "case_study"
    if comps:
        pres = ct.presence(conn, comps, "TRUE", [], key=key)[key]["accounts"]
        for a in pres:
            if a["via"] == "vendor_intel" and a.get("relationship") == "past":
                continue
            out.setdefault(a["organization_id"], a["via"])
    return out


def troubled_moves(conn: Conn, now: datetime) -> list[dict[str, Any]]:
    """Confirmed medium/high-impact moves of the last WINDOW_DAYS that show trouble, with their kind and date."""
    out = []
    for m in qa(conn, "SELECT m.*, c.name AS firm FROM competitor_moves m JOIN competitors c ON c.key=m.competitor_key "
                      "WHERE m.status='confirmed' AND m.impact >= 2 AND NOT c.is_us AND c.retired_at IS NULL"):
        d = move_date(m["happened_on"])
        kind = trouble_kind(m["move_type"], m["headline"])
        if d and kind and timedelta(0) <= now.date() - d <= timedelta(days=WINDOW_DAYS):
            out.append({**m, "kind": kind, "date": d})
    return out


SUMMARY_PL = {"ownership": "zmiana właściciela", "investigation": "dochodzenie lub korekta wyników", "cuts": "cięcia lub wyjście z rynku",
              "leadership": "nagła zmiana na szczycie", "demand": "spadek popytu lub wyników"}


def emit(conn: Conn, now: datetime | None = None) -> dict[str, int]:
    """One event per troubled move and known client, then the normal path (verification, rules: SRC-09). Idempotent."""
    from .events.store import add_claim, store_event
    from .ingest.process import finish_event
    now = now or datetime.now(timezone.utc)
    made = signals = 0
    moves = troubled_moves(conn, now)
    for m in moves:
        clients = known_clients(conn, m["competitor_key"], now)
        for org, basis in clients.items():
            if q1(conn, "SELECT 1 FROM events WHERE event_type=%s AND subject_org_id=%s AND attrs->>'move_id'=%s", (EVENT_TYPE, org, str(m["id"]))):
                continue
            name = (q1(conn, "SELECT display_name FROM organizations WHERE id=%s", (org,)) or {}).get("display_name")
            when = datetime(m["date"].year, m["date"].month, m["date"].day, tzinfo=timezone.utc)
            attrs = {"competitor": m["firm"], "competitor_key": m["competitor_key"], "move_id": str(m["id"]), "move_headline": m["headline"],
                     "move_type": m["move_type"], "trouble_kind": m["kind"], "move_date": m["date"].isoformat(), "impact": int(m["impact"]),
                     "grade": m["grade"], "source_url": m["source_url"], "client_basis": basis,
                     "source_tier": "S1" if m["grade"] == "official" else "S3",
                     # its own reason (never an outreach line: SRC-09 is on signal_campaigns.NO_OUTREACH), so the AI fit job does not spend on it
                     "fit": {"level": "possible", "service": "team_extension", "basis": "competitor_trouble",
                             "reason": f"{m['firm']}, one of their suppliers, is in trouble ({m['kind']}): {m['headline']} A client re-checks its supplier "
                                       "at such a time. Context for the conversation; never name the competitor or its trouble."},
                     "summary_pl": f"{m['firm']}, dostawca {name or 'tej firmy'}, ma kłopoty ({SUMMARY_PL[m['kind']]}).", "summary_pl_checked": True}
            claim = add_claim(conn, subject=m["firm"], predicate="competitor_move_confirmed",
                              obj={"move_id": str(m["id"]), "headline": m["headline"], "source_url": m["source_url"], "client": name, "basis": basis},
                              doc_id=None, anchor=m["headline"], valid_from=when)
            eid, created = store_event(conn, event_type=EVENT_TYPE, subject_name=name, subject_org_id=org,
                                       summary=f"{m['firm']}, a supplier of {name or 'this account'}, is in trouble: {m['headline']}", attrs=attrs,
                                       key_parts=(str(m["id"]), org, EVENT_TYPE), event_at=when, pub_at=when, claim_ids=[claim], document_ids=[],
                                       origin_group=f"competitor_move:{m['id']}")
            if created:
                made += 1
                signals += len(finish_event(conn, eid, now=now)["signals"])
    return {"moves": len(moves), "events": made, "signals": signals}


def schedule(conn: Conn, now: datetime) -> dict[str, int]:
    """The lane: cheap (database only), so it runs the work itself instead of queueing a job."""
    return emit(conn, now)
