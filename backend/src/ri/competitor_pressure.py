"""Competitors, "Pressure": how much pressure each rival is under, crossed with how many of the clients it names are on our list and how
many of those show a buying signal of their own. A rival under pressure whose clients are already moving is worth a call now.

Pressure (0 to 100) comes only from the rival's CONFIRMED moves of the last WINDOW_DAYS that mean trouble, dated to the day or month:
* cuts        layoffs, redundancies, restructuring, closed offices, leaving a market        (ri/competitor_trouble.py)
* distress    falling revenue or demand, a loss, a profit warning; an investigation, a restatement, a lawsuit or fine
* leadership  an interim chief, a resignation, a founder replaced (a routine "X becomes CEO" is not trouble)
* delivery    a failed or cancelled project, a lost or terminated contract, an outage or breach at a client
* ownership   the rival was sold or merged, a sale process failed; buying another firm counts at half weight (integration)

Each move scores its kind's base points x impact (high 1, medium 0.8, low 0.5) x grade (official 1, reported 0.85, estimate 0.6)
x recency (1 today, falling evenly to 0.25 at WINDOW_DAYS). Within a kind the second move counts half, the third a quarter, and so on,
so ten articles about one layoff do not read as ten layoffs. The sum is capped at 100. A rival with no such move scores 0 and says
"no trouble recorded": nothing is inferred from silence.

Clients are the ones "Their clients" lists (ri/competitor_cases.their_clients): our accounts a rival names in its own case studies,
only those inside the reader's row scope, with each account's OWN live, verified buying signals (never SRC-08/SRC-09, the rival's case
study or its trouble). Never used in outreach: a rival's trouble and its clients are for the seller's judgement, not for a message.
"""
from __future__ import annotations

import re
from datetime import date, datetime, timezone
from typing import Any

from .competitor_trouble import move_date, trouble_kind
from .db import Conn, qa

WINDOW_DAYS = 180
HIGH = 30                       # at or above: "under pressure" (one fresh, official, high-impact layoff or investigation gets there alone)
BASE = {"cuts": 35, "investigation": 40, "demand": 30, "delivery": 30, "leadership": 25, "ownership": 25}
KIND = {"cuts": "cuts", "investigation": "distress", "demand": "distress", "delivery": "delivery", "leadership": "leadership", "ownership": "ownership"}
KINDS = ("cuts", "distress", "leadership", "delivery", "ownership")
LABEL = {
    "en": {"cuts": "Layoffs or restructuring", "distress": "Losses or financial distress", "leadership": "Leadership churn",
           "delivery": "Delivery failures", "ownership": "Acquisition or merger"},
    "pl": {"cuts": "Zwolnienia lub restrukturyzacja", "distress": "Straty lub kłopoty finansowe", "leadership": "Rotacja w zarządzie",
           "delivery": "Problemy z realizacją", "ownership": "Przejęcie lub fuzja"},
}
IMPACT = {3: 1.0, 2: 0.8, 1: 0.5}
GRADE = {"official": 1.0, "reported": 0.85, "estimate": 0.6}
QUADRANTS = ("call", "watch", "steady", "quiet")
_DELIVERY = re.compile(r"project (failed|failure|cancel+ed|scrapped|abandoned)|contract (terminated|cancel+ed|scrapped|lost)|"
                       r"\b(lost|loses) (\w+ ){0,3}(contract|client|account|tender)s?\b|"
                       r"terminates? (the |its )?(contract|agreement) with|outage|data breach|\bbreach at\b|missed (deadline|go-live|milestone)|"
                       r"go-live (delayed|postponed)|delivery (problem|failure|issue)s?|failed (migration|implementation|rollout|delivery)", re.I)
_MERGER = re.compile(r"\bmerges? with\b|\bmerger\b", re.I)


def pressure_kind(move_type: str, headline: str) -> tuple[str, float] | None:
    """(kind, base points) of a move, or None when it is not trouble. Reuses SRC-09's reading of trouble, then adds delivery failures
    and mergers. Buying another firm counts at half weight: it is integration work, not distress."""
    k = trouble_kind(move_type, headline)
    if k:
        return KIND[k], BASE[k]
    if _DELIVERY.search(headline or ""):
        return "delivery", BASE["delivery"]
    if _MERGER.search(headline or ""):
        return "ownership", BASE["ownership"]
    if move_type == "ma_buy":
        return "ownership", BASE["ownership"] * 0.5
    return None


def recency(age_days: int) -> float:
    return max(0.25, 1 - 0.75 * age_days / WINDOW_DAYS)


def score_moves(moves: list[dict[str, Any]], today: date) -> tuple[int, list[dict[str, Any]], list[dict[str, Any]], int]:
    """(score, parts per kind, evidence newest first, other confirmed moves in the window) from a rival's confirmed moves."""
    ev: list[dict[str, Any]] = []
    other = 0
    for m in moves:
        d = move_date(m["happened_on"])
        if not d:
            continue
        age = (today - d).days
        if age < 0 or age > WINDOW_DAYS:
            continue
        pk = pressure_kind(m["move_type"], m["headline"])
        if not pk:
            other += 1
            continue
        kind, base = pk
        raw = base * IMPACT.get(int(m["impact"]), 0.5) * GRADE.get(m["grade"], 0.6) * recency(age)
        ev.append({"id": str(m["id"]), "date": str(m["happened_on"]), "age_days": age, "kind": kind, "move_type": m["move_type"],
                   "headline": m["headline"], "source": m["source_url"], "grade": m["grade"], "impact": int(m["impact"]), "_raw": raw})
    parts: list[dict[str, Any]] = []
    for kind in KINDS:
        mine = sorted((e for e in ev if e["kind"] == kind), key=lambda e: -e["_raw"])
        if not mine:
            continue
        pts = 0.0
        for i, e in enumerate(mine):
            e["points"] = round(e["_raw"] * 0.5 ** i, 1)
            pts += e["points"]
        parts.append({"kind": kind, "points": round(pts, 1), "moves": len(mine)})
    total = min(100, round(sum(p["points"] for p in parts)))
    parts.sort(key=lambda p: -p["points"])
    for e in ev:
        e.pop("_raw", None)
    ev.sort(key=lambda e: (e["age_days"], -e["points"]))
    return total, parts, ev, other


def quadrant(score: int, with_signal: int) -> str:
    if score >= HIGH:
        return "call" if with_signal else "watch"
    return "steady" if with_signal else "quiet"


def _when(d: str, lang: str) -> str:
    mon = (["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"] if lang == "en" else
           ["sty", "lut", "mar", "kwi", "maj", "cze", "lip", "sie", "wrz", "paź", "lis", "gru"])
    m = re.match(r"^(\d{4})-(\d{2})", d or "")
    return f"{mon[int(m.group(2)) - 1]} {m.group(1)}" if m else d


def reason(item: dict[str, Any], lang: str = "en") -> str:
    """One short line: what the pressure is, and what their clients on our list are doing."""
    lab = LABEL[lang]
    ev = sorted(item["evidence"], key=lambda e: -e["points"])          # the weightiest trouble first, not merely the newest
    n, s = item["clients"], item["with_signal"]
    if lang == "pl":
        p = (f"{lab[ev[0]['kind']]} ({_when(ev[0]['date'], lang)})" + (f" i {len(ev) - 1} inne" if len(ev) > 1 else "")) if ev else \
            f"Brak zapisanych kłopotów w {WINDOW_DAYS} dni"
        c = (f"własny sygnał zakupowy u {s} z {n} ich klientów na naszej liście" if s else
             f"ich klienci na naszej liście: {n}, na razie bez własnego sygnału" if n else "żadnego ich klienta nie ma na naszej liście")
        return f"{p}; {c}."
    p = (f"{lab[ev[0]['kind']]} ({_when(ev[0]['date'], lang)})" + (f" and {len(ev) - 1} more" if len(ev) > 1 else "")) if ev else \
        f"No trouble recorded in {WINDOW_DAYS} days"
    c = (f"{s} of {n} named clients on our list show{'s' if s == 1 else ''} a buying signal of their own" if s else
         f"{n} named client{'' if n == 1 else 's'} on our list, none with a signal of their own yet" if n else "none of their named clients is on our list")
    return f"{p}; {c}."


def pressure(conn: Conn, scope_sql: str, scope_args: list[Any], *, lang: str = "en", now: datetime | None = None) -> dict[str, Any]:
    """Every rival that names at least one of the reader's accounts, or that had trouble in the last WINDOW_DAYS: its pressure score with
    the parts and evidence, its named clients on our list, how many show a signal of their own, and the top three of those."""
    from .competitor_cases import their_clients
    now = now or datetime.now(timezone.utc)
    today = now.date()
    firms = {r["key"]: r for r in qa(conn, "SELECT key, name, origin FROM competitors WHERE NOT is_us AND retired_at IS NULL")}
    moves: dict[str, list[dict[str, Any]]] = {}
    for m in qa(conn, "SELECT id, competitor_key, happened_on, move_type, headline, source_url, grade, impact FROM competitor_moves WHERE status='confirmed'"):
        if m["competitor_key"] in firms:
            moves.setdefault(m["competitor_key"], []).append(m)
    clients: dict[str, list[dict[str, Any]]] = {}
    for c in their_clients(conn, scope_sql, scope_args)["items"]:
        for r in c["rivals"]:
            if r["key"] in firms:
                clients.setdefault(r["key"], []).append(c)
    items = []
    for key, f in firms.items():
        score, parts, ev, other = score_moves(moves.get(key, []), today)
        mine = clients.get(key, [])
        if not ev and not mine:
            continue
        hot = [c for c in mine if c["has_signal"]]          # already newest signal first (their_clients' order)
        top = []
        for c in hot[:3]:
            s = next((x for x in c["signals"] if x["verdict"] == "core"), c["signals"][0])
            top.append({"organization_id": c["organization_id"], "name": c["name"], "country": c["country"], "signals": len(c["signals"]),
                        "signal": {"rule_id": s["rule_id"], "name": s["name"], "date": s["date"], "verdict": s["verdict"]}})
        item = {"key": key, "name": f["name"], "origin": f["origin"], "score": score, "level": "high" if score >= HIGH else "some" if score else "none",
                "parts": [{**p, "label": LABEL[lang][p["kind"]]} for p in parts], "evidence": [{**e, "label": LABEL[lang][e["kind"]]} for e in ev],
                "other_moves": other, "clients": len(mine), "with_signal": len(hot), "top_clients": top,
                "quadrant": quadrant(score, len(hot)), "last_trouble": ev[0]["date"] if ev else None}
        item["reason"] = reason(item, lang)
        items.append(item)
    items.sort(key=lambda i: (QUADRANTS.index(i["quadrant"]), -i["score"], -i["with_signal"], -i["clients"], i["name"].lower()))
    for n, i in enumerate(items, 1):
        i["rank"] = n
    return {"as_of": now.isoformat(), "window_days": WINDOW_DAYS, "high": HIGH, "items": items,
            "counts": {q: sum(1 for i in items if i["quadrant"] == q) for q in QUADRANTS},
            "kinds": [{"kind": k, "label": LABEL[lang][k]} for k in KINDS],
            "note": "Pressure comes only from confirmed moves with a source. Client names are each rival's own claims. Never mention the rival, "
                    "its trouble, or that they are its client."}
