"""Competitor tracker: who we compete with, what they changed, and where we meet them (docs/product/competitor-tracker.md).

Rows hold evidence; everything judged from them is worked out here on every read, so a number on the page always matches the rows behind it:

* TIERS. Firms marked as reference are tier 3. Of the rest, the seven with the highest overlap score are tier 1 and the others tier 2.
* OVERLAP (0-100) says who is likely to meet us in a deal, not who is better: same buyers (financial-services score, 30), same way of selling
  (closeness to us on the people-to-outcomes axis, 30), same markets (5 for each of the UK, DACH, the Nordics and Poland), similar size (20).
  Each part is rounded and the total is their sum, so the parts shown always add up.
* PATTERNS count firms that meet a rule (homepage headline mentions AI, sells fixed steps, shows ISO 27001 ...). The briefing text uses
  placeholders such as {fs2} that become "22 of 36" from the same counts.
* WHERE WE MEET THEM: tracked firms named as a supplier at an account by vendor intelligence or in supplier edges (scoped to the accounts the
  person may see), public contract awards they won (TED), and Pipedrive deals that name them (head-to-head, counts only).

The seed (rules/competitors_seed.json) is research from public sources. Loading it never overwrites a row a person has edited.
"""
from __future__ import annotations

import json
import math
import re
import statistics
import time
from datetime import date
from pathlib import Path
from typing import Any

from .db import Conn, jb, q1, qa
from .research.vendor_intel import canon, name_key


def watch_status(conn: Conn) -> dict[str, Any]:
    from .competitor_watch import watch_status as ws
    return ws(conn)

SEED_PATH = Path(__file__).resolve().parents[2] / "rules" / "competitors_seed.json"
PL_PATH = Path(__file__).resolve().parents[2] / "rules" / "competitors_pl.json"     # English text of the seed -> Polish, for the Polish UI
# Values that are names, quotes, links or codes: never translated (a homepage headline is quoted word for word).
NO_TRANSLATE = {"certCheck", "certRegisters", "name", "names", "aliases", "certs", "clients", "hero", "url", "source", "key", "id", "origin", "grade", "type", "status", "verdict",
                "date", "asOf", "seedAsOf", "trend", "strength", "markets", "edited_by", "added_by", "defaultCompare", "watch", "overlap", "can", "updated_at", "cases", "checkedAt"}
_PL: dict[str, str] | None = None


def _pl() -> dict[str, str]:
    global _PL
    if _PL is None:
        try:
            _PL = json.loads(PL_PATH.read_text(encoding="utf-8"))
        except FileNotFoundError:
            _PL = {}
    return _PL


def translate(x: Any, lang: str, _key: str | None = None) -> Any:
    """Swap every known English string for its Polish version; anything not in the dictionary (a fact a person typed) stays as it is."""
    if lang != "pl":
        return x
    if isinstance(x, str):
        return _pl().get(x, x)
    if isinstance(x, dict):
        return {k: (v if k in NO_TRANSLATE else translate(v, lang, k)) for k, v in x.items()}
    if isinstance(x, list):
        return [translate(v, lang, _key) for v in x]
    return x
MOVE_TYPES = ("positioning", "offer", "pricing", "vertical", "market", "ma_buy", "ma_sold", "capital", "leadership", "hiring", "partner", "client", "content",
              "results", "award")
GRADES = ("official", "reported", "estimate")
OUR_MARKETS = ("UK", "DACH", "Nordics", "PL")
TIER1_SIZE = 7
MIN_DECIDED = 5                 # win rate is shown only after this many decided deals against a firm
ROLES = ("incumbent", "shortlisted", "won_against", "lost_to", "unknown")
# Profile fields a person may change from the page or the API; anything else stays as the research left it.
EDITABLE = {"name", "url", "hq", "founded", "archetype", "ownership", "headcount", "revenue", "hero", "oneLiner", "relevance", "fitNote", "services", "models",
            "entryOffer", "offers", "ai", "fs", "markets", "offices", "clutch", "clients", "certs", "pos", "strengths", "weaknesses", "howWeWin", "questions",
            "quickDismiss", "jobs", "aliases", "plDelivery"}
FACT_FIELDS = {"ownership", "headcount", "revenue", "hero", "jobs"}
COLLECTED = ("jobs", "hero", "clutch", "roleMix", "aws")            # facts the weekly collection keeps current (ri/competitor_watch.py)       # each is {value, source, asOf, grade}


# ------------------------------------------------------------------ loading the seed
def _move_row(key: str, m: dict[str, Any]) -> tuple:
    return (key, str(m["date"]), m["type"], m["headline"], m.get("detail") or None, (m.get("sowhat") or "").strip() or None, m["source"], m["grade"],
            int(m["impact"]))


def load_seed(conn: Conn, path: Path = SEED_PATH) -> dict[str, int]:
    """Idempotent. Inserts new firms and moves; refreshes rows still owned by the seed; leaves rows a person edited alone."""
    seed = json.loads(Path(path).read_text(encoding="utf-8"))
    out = {"competitors": 0, "moves": 0, "market": 0}
    for c in [seed["us"], *seed["competitors"]]:
        is_us = c is seed["us"]
        profile = {k: v for k, v in c.items() if k != "moves"}
        had = conn.execute("SELECT profile FROM competitors WHERE key=%s", (c["key"],)).fetchone()
        for f in COLLECTED:              # what the weekly collection measured since the seed was written stays
            mine = ((had or {}).get("profile") or {}).get(f) or {}
            if str(mine.get("asOf") or "") > str((profile.get(f) or {}).get("asOf") or ""):
                profile[f] = mine
        r = conn.execute(
            "INSERT INTO competitors(key, name, is_us, reference, origin, profile, updated_by) VALUES (%s,%s,%s,%s,%s,%s,'seed') "
            "ON CONFLICT (key) DO UPDATE SET name=EXCLUDED.name, reference=EXCLUDED.reference, origin=EXCLUDED.origin, profile=EXCLUDED.profile, updated_at=now() "
            "WHERE competitors.updated_by='seed' RETURNING key",
            (c["key"], c["name"], is_us, bool(c.get("reference")), c["origin"], jb(profile))).fetchone()
        out["competitors"] += 1 if r else 0
        for m in c.get("moves") or []:
            r = conn.execute(
                "INSERT INTO competitor_moves(competitor_key, happened_on, move_type, headline, detail, so_what, source_url, grade, impact, status, added_by, reviewed_by, reviewed_at) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,'confirmed','seed','seed',now()) ON CONFLICT (competitor_key, happened_on, headline) DO NOTHING RETURNING id",
                _move_row(c["key"], m)).fetchone()
            out["moves"] += 1 if r else 0
    docs = {"market": seed["market"], "copy": seed["copy"], "method": seed["method"],
            "meta": {"asOf": seed["asOf"], "moveTypes": seed["moveTypes"], "defaultCompare": seed["defaultCompare"]}}
    for name, content in docs.items():
        r = conn.execute("INSERT INTO competitor_market(name, content, updated_by) VALUES (%s,%s,'seed') ON CONFLICT (name) DO UPDATE SET content=EXCLUDED.content, "
                         "updated_at=now() WHERE competitor_market.updated_by='seed' RETURNING name", (name, jb(content))).fetchone()
        out["market"] += 1 if r else 0
    from .competitor_financials import sync_entities          # the registered companies behind each firm (KRS, Companies House)
    out["entities"] = sync_entities(conn)["added"]
    conn.commit()
    return out


# ------------------------------------------------------------------ scores worked out from the rows
def rnd(v: float) -> int:
    """Round half up, the same rule as the page's Math.round."""
    return int(math.floor(v + 0.5 + 1e-9))


def _n(c: dict[str, Any]) -> int | None:
    n = (c.get("headcount") or {}).get("n")
    return n if isinstance(n, (int, float)) else None


def overlap(c: dict[str, Any], us: dict[str, Any]) -> dict[str, int]:
    fs = ((c.get("fs") or {}).get("score") or 0) / 3 * 30
    y, uy = (c.get("pos") or {}).get("y", 5), (us.get("pos") or {}).get("y", 5)
    md = max(0.0, 1 - abs(float(y) - float(uy)) / 6) * 30
    mk = len([m for m in OUR_MARKETS if m in (c.get("markets") or [])]) / 4 * 20
    n = _n(c)
    sz = (0.5 if n is None else 1 if n < 500 else 0.6 if n < 2000 else 0.25 if n < 6000 else 0) * 20
    parts = {"buyers": rnd(fs), "selling": rnd(md), "markets": rnd(mk), "size": rnd(sz)}
    return {**parts, "total": sum(parts.values())}


def assign_tiers(comps: list[dict[str, Any]], us: dict[str, Any]) -> dict[str, int]:
    """Reference firms are tier 3; the seven highest overlap scores among the rest are tier 1. Ties: higher finance score, then closer size."""
    un = _n(us) or 150
    live = [c for c in comps if not c.get("reference")]
    ranked = sorted(live, key=lambda c: (-overlap(c, us)["total"], -((c.get("fs") or {}).get("score") or 0), abs((_n(c) or 1000) - un), c["name"]))
    tiers = {c["key"]: 3 for c in comps if c.get("reference")}
    for i, c in enumerate(ranked):
        tiers[c["key"]] = 1 if i < TIER1_SIZE else 2
    return tiers


def _certs(c: dict[str, Any]) -> str:
    return " ".join(c.get("certs") or [])


RULES: dict[str, tuple[str, Any]] = {
    "hero_ai": ("Homepage headline mentions AI or agents", lambda c: bool(re.search(r"\bAI\b|agentic|artificial intelligence", (c.get("hero") or {}).get("value") or "", re.I))),
    "beyond_hours": ("Publicly offer something other than hours: fixed scope, sprints, pods, outcomes, managed service",
                     lambda c: bool(re.search(r"fixed|outcome|subscription|sprint|pod|packaged|managed", " ".join(c.get("models") or []), re.I))),
    "fs2": ("Financial services is a lead industry (score 2 or 3)", lambda c: ((c.get("fs") or {}).get("score") or 0) >= 2),
    "security": ("Show ISO 27001, SOC 2 or DORA readiness where we looked", lambda c: bool(re.search(r"ISO 27001|ISO/IEC 27001|SOC 2|DORA", _certs(c)))),
    "ai_badge": ("Show an AI model vendor partner badge (Anthropic, OpenAI)", lambda c: bool(re.search(r"Claude|Anthropic|OpenAI", _certs(c)))),
    "nordics": ("Target the Nordics", lambda c: "Nordics" in (c.get("markets") or [])),
    "entry": ("Sell a named, fixed-length first step (sprint, workshop, assessment)", lambda c: bool(c.get("entryOffer"))),
    "ma": ("Bought, sold or merged in the last two years", None),        # needs the moves; worked out in indicators()
}


def indicators(comps: list[dict[str, Any]], moves_by_key: dict[str, list[dict[str, Any]]], as_of: str) -> dict[str, dict[str, Any]]:
    n = len(comps)
    out: dict[str, dict[str, Any]] = {}
    for key, (label, fn) in RULES.items():
        if fn is None:
            year = int(as_of[:4]) - 2
            names = [c["name"] for c in comps if any(m["move_type"] in ("ma_buy", "ma_sold") and m["happened_on"][:7] >= f"{year}{as_of[4:7]}"
                                                     for m in moves_by_key.get(c["key"], []))]
            out[key] = {"label": label, "count": len(names), "of": n, "names": names}
            continue
        names = [c["name"] for c in comps if fn(c)]
        out[key] = {"label": label, "count": len(names), "of": n, "names": names}
    known = [c for c in comps if (c.get("revenue") or {}).get("trend") in ("up", "down", "flat")]
    down = [c["name"] for c in known if c["revenue"]["trend"] == "down"]
    out["down"] = {"label": "Revenue fell in the latest reported year (of those with data)", "count": len(down), "of": len(known), "names": down}
    foreign = [c for c in comps if c.get("origin") != "PL"]
    pl = [c["name"] for c in foreign if c.get("plDelivery")]
    out["pl_delivery"] = {"label": "Non-Polish firms with their own delivery in Poland", "count": len(pl), "of": len(foreign), "names": pl}
    return out


MEASURES: list[tuple[str, str, float | None]] = [          # (key, label, fixed maximum or None for "largest seen")
    ("headcount", "Headcount", None), ("reviews", "Clutch reviews", None), ("rating", "Clutch rating", 5), ("fs", "Financial-services focus", 3),
    ("ai", "AI in the offer", 3), ("markets", "Our four markets covered", 4), ("proof", "Proof points shown", 4),
    ("regulatory", "Regulated-buyer certificates shown", 5), ("cloud", "AWS partner tier", 3),
    ("rate", "Clutch hourly rate, from ($)", None), ("minimum", "Clutch minimum project ($)", None), ("airoles", "AI or data share of open roles (%)", 100),
    ("roles", "Open roles on justjoin.it", None), ("moves", "Moves in the last 12 months", None)]
# Measures that say how big, how busy or how priced a firm is: shown and compared, never counted as better or worse.
NEUTRAL = {"headcount", "roles", "moves", "rate", "minimum", "airoles"}
PROOF = (("security", "ISO 27001, SOC 2 or DORA"), ("entry", "Named fixed-length first step"), ("beyond_hours", "Sells more than hours"),
         ("ai_badge", "AI vendor partner badge"))
# What a bank's third-party risk review asks for first (DORA, EBA outsourcing guidelines, PRA SS2/21), as shown on the firm's own pages.
REGULATORY = (("iso27001", "ISO 27001", r"ISO(?:/IEC)?\s*27001"), ("soc2", "SOC 2", r"SOC\s*2"), ("iso22301", "ISO 22301 (continuity)", r"ISO(?:/IEC)?\s*22301"),
              ("cyber", "Cyber Essentials", r"Cyber Essentials"), ("dora", "DORA or PCI DSS statement", r"\bDORA\b|PCI(?:\s|-)?DSS|PCI QSA"))
AWS_TIERS = {"premier": 3, "advanced": 2, "select": 1, "registered": 0, "validated": 0}


def _money(v: Any) -> int | None:
    """'$50–99/hr' -> 50, '$10,000+' -> 10000; None when Clutch did not say."""
    m = re.search(r"\$\s*([\d,]+)", str(v or ""))
    return int(m.group(1).replace(",", "")) if m else None


def _aws_tier(c: dict[str, Any]) -> int:
    """AWS partner tier from the AWS partner finder when it has run, else from the certificates the firm shows; 0 when none is shown."""
    a = c.get("aws") or {}
    if a.get("listed") and a.get("tier"):
        return AWS_TIERS.get(str(a["tier"]).lower(), 0)
    m = re.search(r"AWS\s+(Premier|Advanced|Select)", _certs(c), re.I)
    return AWS_TIERS[m.group(1).lower()] if m else 0


def regulatory(c: dict[str, Any]) -> dict[str, bool]:
    """What the firm can show a bank's third-party risk review. A register check a person recorded wins over what its own pages claim:
    a certificate not found (or expired) in the register counts as not shown, even when the page names it."""
    text = _certs(c)
    checks = c.get("certCheck") or {}
    out = {}
    for k, _, rx in REGULATORY:
        chk = checks.get(k)
        out[k] = chk["status"] == "valid" if chk else bool(re.search(rx, text, re.I))
    return out


def regulatory_basis(c: dict[str, Any]) -> dict[str, str | None]:
    """Per certificate: 'register' (a person checked the public register), 'page' (the firm's own pages name it) or None."""
    text = _certs(c)
    checks = c.get("certCheck") or {}
    return {k: "register" if k in checks else ("page" if re.search(rx, text, re.I) else None) for k, _, rx in REGULATORY}


CERT_STATUS = ("valid", "not_found", "expired")
# Where a seller can check each certificate; SOC 2 reports and DORA or PCI statements have no public register: ask the firm for them.
CERT_REGISTER = {"iso27001": "https://www.iafcertsearch.org/search/certified-entities?search={q}",
                 "iso22301": "https://www.iafcertsearch.org/search/certified-entities?search={q}",
                 "cyber": "https://iasme.co.uk/cyber-essentials/search-certificates/?search={q}"}


def record_cert_check(conn: Conn, key: str, standard: str, status: str, actor: str, *, cert_no: str | None = None, cert_body: str | None = None,
                      expires_on: str | None = None, note: str | None = None) -> None:
    if standard not in {k for k, _, _ in REGULATORY}:
        raise InvalidChange(f"unknown certificate {standard}")
    if status not in CERT_STATUS:
        raise InvalidChange(f"unknown status {status}")
    if status == "valid" and not (cert_no and cert_body):
        raise InvalidChange("a valid certificate needs its number and the body that issued it, as the register shows them")
    if not q1(conn, "SELECT 1 FROM competitors WHERE key=%s", [key]):
        raise KeyError(key)
    conn.execute("INSERT INTO competitor_cert_checks(competitor_key, standard, status, cert_no, cert_body, expires_on, note, checked_by) "
                 "VALUES (%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (competitor_key, standard) DO UPDATE SET status=EXCLUDED.status, "
                 "cert_no=EXCLUDED.cert_no, cert_body=EXCLUDED.cert_body, expires_on=EXCLUDED.expires_on, note=EXCLUDED.note, "
                 "checked_on=current_date, checked_by=EXCLUDED.checked_by",
                 [key, standard, status, cert_no, cert_body, expires_on, note, actor])


def cert_checks(conn: Conn) -> dict[str, dict[str, dict[str, Any]]]:
    out: dict[str, dict[str, dict[str, Any]]] = {}
    for r in qa(conn, "SELECT * FROM competitor_cert_checks"):
        exp = r["expires_on"]
        status = "expired" if r["status"] == "valid" and exp is not None and exp < date.today() else r["status"]
        out.setdefault(r["competitor_key"], {})[r["standard"]] = {
            "status": status, "certNo": r["cert_no"], "body": r["cert_body"], "expires": exp.isoformat() if exp else None, "note": r["note"],
            "checkedOn": r["checked_on"].isoformat(), "by": r["checked_by"]}
    return out


# Which fact each measure is read from, so a chart can mark how sure we are (grade) and how old the figure is (asOf).
EVIDENCE = {"headcount": "headcount", "reviews": "clutch", "rating": "clutch", "rate": "clutch", "minimum": "clutch", "fs": "fs", "ai": "ai",
            "cloud": "aws", "airoles": "roleMix", "roles": "jobs"}
STALE_MONTHS = 18


def _months(a: str, b: str) -> int | None:
    x, y = re.match(r"(\d{4})-?(\d{2})?", a or ""), re.match(r"(\d{4})-(\d{2})", b or "")
    if not x or not y:
        return None
    return (int(y.group(1)) - int(x.group(1))) * 12 + int(y.group(2)) - int(x.group(2) or 1)


def evidence(c: dict[str, Any], as_of: str) -> dict[str, dict[str, Any]]:
    """Per measure: the grade and date of the fact behind it, and whether it is older than STALE_MONTHS. Measures we work out ourselves
    (markets, proof points, certificates read from their pages, moves) carry no entry."""
    out = {}
    for k, field in EVIDENCE.items():
        f = c.get(field)
        if not isinstance(f, dict) or not (f.get("grade") or f.get("asOf")):
            continue
        age = _months(str(f.get("asOf") or ""), as_of)
        out[k] = {"grade": f.get("grade") or "reported", "asOf": f.get("asOf"), "stale": age is not None and age > STALE_MONTHS}
    return out


def scorecard(c: dict[str, Any], moves: list[dict[str, Any]], as_of: str) -> dict[str, Any]:
    """The numbers every comparison on the page is drawn from. None means not found, never zero."""
    num = lambda v: v if isinstance(v, (int, float)) and not isinstance(v, bool) else None    # noqa: E731
    cl = c.get("clutch") or {}
    flags = {k: bool(RULES[k][1](c)) for k, _ in PROOF}
    cut = f"{int(as_of[:4]) - 1}{as_of[4:10]}" if len(as_of) >= 7 else ""
    reg = regulatory(c)
    mix = c.get("roleMix") or {}
    return {"headcount": _n(c), "reviews": num(cl.get("reviews")), "rating": num(cl.get("rating")), "fs": num((c.get("fs") or {}).get("score")),
            "ai": num((c.get("ai") or {}).get("score")), "markets": len([m for m in OUR_MARKETS if m in (c.get("markets") or [])]),
            "proof": sum(flags.values()), "flags": flags, "regulatory": sum(reg.values()), "reg": reg, "regBasis": regulatory_basis(c), "cloud": _aws_tier(c),
            "rate": _money(cl.get("rate")), "minimum": _money(cl.get("min")),
            "airoles": round(100 * (mix.get("ai") or 0) / mix["total"]) if num(mix.get("total")) else None,
            "roles": num((c.get("jobs") or {}).get("n")),
            "moves": len([m for m in moves if str(m.get("happened_on") or m.get("date") or "") >= cut]) if cut else None,
            "ev": evidence(c, as_of)}


def measure_stats(cards: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for key, label, fixed in MEASURES:
        vals = sorted(v for v in (x.get(key) for x in cards) if isinstance(v, (int, float)))
        out.append({"key": key, "label": label, "max": fixed, "neutral": key in NEUTRAL,
                    "t1": {"n": len(vals), "min": vals[0] if vals else None, "max": vals[-1] if vals else None, "median": _median(vals)}})
    return out


def _median(vals: list[Any]) -> float | None:
    v = [x for x in vals if isinstance(x, (int, float))]
    return statistics.median(v) if v else None


def standing(us: dict[str, Any], t1: list[dict[str, Any]], ind_rules: dict[str, Any] = RULES) -> list[dict[str, Any]]:
    """The Codest against the tier 1 median, on things public data can measure."""
    def verdict(a: Any, b: Any) -> str:
        if a is None or b is None:
            return "level"
        return "ahead" if a > b else "behind" if a < b else "level"
    mk = lambda c: len([m for m in OUR_MARKETS if m in (c.get("markets") or [])])     # noqa: E731
    fmt = lambda v: "–" if v is None else f"{v:g}"                                     # noqa: E731
    rows = []
    ur = (us.get("clutch") or {}).get("reviews")
    m = _median([(c.get("clutch") or {}).get("reviews") for c in t1])
    last = (us.get("clutch") or {}).get("latest")
    rows.append({"what": "Clutch reviews", "basis": "Count on Clutch." + (f" Ours: last review {last}." if last else ""), "us": fmt(ur), "them": fmt(m), "verdict": verdict(ur, m)})
    for label, field, basis in (("Financial-services focus", "fs", "Rubric 0–3 (Method)."), ("AI in the offer", "ai", "Rubric 0–3 (Method).")):
        u = (us.get(field) or {}).get("score")
        m = _median([(c.get(field) or {}).get("score") for c in t1])
        rows.append({"what": label, "basis": basis, "us": fmt(u), "them": fmt(m), "verdict": verdict(u, m)})
    m = _median([mk(c) for c in t1])
    rows.append({"what": "Our four markets covered", "basis": "UK, DACH, Nordics, Poland.", "us": fmt(mk(us)), "them": fmt(m), "verdict": verdict(mk(us), m)})
    for label, key, basis in (("Named, fixed-length first step", "entry", "A priced or time-boxed sprint, workshop or assessment."),
                              ("Security or DORA proof on the site", "security", "ISO 27001, SOC 2, DORA.")):
        fn = ind_rules[key][1]
        n = len([c for c in t1 if fn(c)])
        ours = fn(us)
        rows.append({"what": label, "basis": basis, "us": "Yes" if ours else "No", "them": f"{n} of {len(t1)}",
                     "verdict": "ahead" if ours and n < len(t1) else "behind" if not ours and n > len(t1) / 2 else "level"})
    m = _median([_n(c) for c in t1])
    un = _n(us)
    rows.append({"what": "Headcount", "basis": "Latest public figure. Size is not a score: smaller means faster starts, larger means deeper benches.",
                 "us": f"~{un}" if un else "–", "them": f"~{m:g}" if m else "–", "verdict": "level",
                 "label": "Smaller" if un and m and m > un * 2 else "Larger" if un and m and un > m * 2 else "Similar"})
    return rows


def fill(text: str, subs: dict[str, str]) -> str:
    """Replaces {key} placeholders; an unknown placeholder is left visible rather than guessed."""
    return re.sub(r"\{([A-Za-z0-9_]+)\}", lambda mt: subs.get(mt.group(1), mt.group(0)), text or "")


# ------------------------------------------------------------------ where we meet them
def name_keys(c: dict[str, Any]) -> set[str]:
    out: set[str] = set()
    for n in [c.get("name"), *(c.get("aliases") or [])]:
        if not n:
            continue
        out.add(name_key(n))
        out.update(name_key(v) for v in canon(n)[2])
    return {k for k in out if len(k) >= 3}


def match_name(match: dict[str, str], name: str) -> str | None:
    """The tracked firm a company name refers to, also when it is a legal name ('STX NEXT S.A.', 'Software Mind sp. z o.o.', 'Endava Ltd'):
    its own name keys first, then its first words."""
    for k in name_keys({"name": name}):
        if k in match:
            return match[k]
    words = re.sub(r"[^a-z0-9 ]+", " ", (name or "").lower()).split()
    for n in range(min(4, len(words)), 0, -1):
        k = name_key(" ".join(words[:n]))
        if len(k) >= 4 and k in match:
            return match[k]
    return None


def _matcher(comps: list[dict[str, Any]]) -> dict[str, str]:
    m: dict[str, str] = {}
    for c in comps:
        for k in name_keys(c):
            m.setdefault(k, c["key"])
    return m


_WINNER_KEYS: dict[str, tuple[float, dict[str, str]]] = {}   # the award winners' name keys, by a fingerprint of the table (one entry)
WINNER_KEYS_MAX_AGE = 3600      # seconds: read the names again at least this often, whatever the fingerprint says


def winner_keys(conn: Conn) -> dict[str, str]:
    """Every distinct winner of a relevant public award, with its name key. About 6,500 names (a second and a half of database time) that the
    tracker, its digest and each competitor page all need, and that change only when an award collector runs.

    The fingerprint is the table's newest ``updated_at``: one probe of an index (migration 0133). Every write sets it, the relevance
    rescoring included. It used to hash every relevant award, 1.7 s on production on each read. ``updated_at`` is the writing transaction's
    start time, so a long transaction that commits after a later one can leave it unchanged; the names are therefore read again at least
    every ``WINNER_KEYS_MAX_AGE`` seconds as well."""
    f = q1(conn, "SELECT max(updated_at) AS at FROM awarded_contracts") or {}
    fp = str(f.get("at") or "")
    hit = _WINNER_KEYS.get(fp)
    if hit is None or time.monotonic() - hit[0] > WINNER_KEYS_MAX_AGE:
        keys = {r["w"]: name_key(r["w"]) for r in qa(conn, "SELECT DISTINCT unnest(winners) AS w FROM awarded_contracts WHERE relevant")}
        _WINNER_KEYS.clear()
        _WINNER_KEYS[fp] = (time.monotonic(), keys)
        return keys
    return hit[1]


def presence(conn: Conn, comps: list[dict[str, Any]], scope_sql: str, scope_args: list[Any], *, key: str | None = None) -> dict[str, dict[str, Any]]:
    """Per firm: target accounts (that this person may see) where it is named as a supplier, and public contract awards it won."""
    match = _matcher(comps)
    out: dict[str, dict[str, Any]] = {c["key"]: {"accounts": [], "awards": []} for c in comps}
    seen: set[tuple[str, str]] = set()
    rows = qa(conn, f"SELECT DISTINCT ON (v.organization_id) v.organization_id, o.display_name, v.content, v.finished_at FROM account_vendor_intel v "
                    f"JOIN organizations o ON o.id=v.organization_id WHERE v.status='done' AND v.content IS NOT NULL AND ({scope_sql}) "
                    f"ORDER BY v.organization_id, v.created_at DESC", scope_args)
    for r in rows:
        for v in (r["content"] or {}).get("vendors") or []:
            k = match.get(name_key(v.get("name")))
            if not k or (key and k != key) or (k, str(r["organization_id"])) in seen:
                continue
            seen.add((k, str(r["organization_id"])))
            ev = (v.get("evidence") or [{}])[0]
            out[k]["accounts"].append({"organization_id": str(r["organization_id"]), "name": r["display_name"], "relationship": v.get("relationship"),
                                       "role": v.get("role"), "source": ev.get("source_url"), "quote": ev.get("quote"), "date": ev.get("date"), "via": "vendor_intel"})
    for r in qa(conn, f"SELECT se.supplier_name, se.buyer_org_id, o.display_name, se.relation, se.scope_text FROM supplier_edges se JOIN organizations o ON o.id=se.buyer_org_id "
                      f"WHERE ({scope_sql})", scope_args):
        k = match.get(name_key(r["supplier_name"]))
        if not k or (key and k != key) or (k, str(r["buyer_org_id"])) in seen:
            continue
        seen.add((k, str(r["buyer_org_id"])))
        out[k]["accounts"].append({"organization_id": str(r["buyer_org_id"]), "name": r["display_name"], "relationship": r["relation"], "role": r["scope_text"],
                                   "source": None, "quote": None, "date": None, "via": "finding"})
    winners = {w: match.get(k) for w, k in winner_keys(conn).items()}
    hits = {w: k for w, k in winners.items() if k and (not key or k == key)}
    if hits:
        for r in qa(conn, "SELECT notice_id, buyer_name, buyer_country, winners, awarded_on, expected_end, end_basis, official_url FROM awarded_contracts "
                          "WHERE relevant AND winners && %s::text[] ORDER BY awarded_on DESC NULLS LAST", (list(hits),)):
            for k in {hits[w] for w in r["winners"] if w in hits}:
                out[k]["awards"].append({"notice_id": r["notice_id"], "buyer": r["buyer_name"], "country": r["buyer_country"],
                                         "awarded_on": r["awarded_on"].isoformat() if r["awarded_on"] else None,
                                         "expected_end": r["expected_end"].isoformat() if r["expected_end"] else None, "end_basis": r["end_basis"], "url": r["official_url"]})
    return out


def head_to_head(conn: Conn) -> dict[str, Any]:
    """Counts only (no deal names), from deals that name a tracked firm. Won and lost follow the deal's own status in Pipedrive; a role the seller
    recorded fills in when the deal is not synced."""
    rows = qa(conn, "SELECT dc.crm_deal_id, dc.competitor_key, dc.role, dc.reason, d.status FROM deal_competitors dc LEFT JOIN crm_deals d ON d.crm_id=dc.crm_deal_id")
    total = len({r["crm_deal_id"] for r in rows})
    per: dict[str, dict[str, Any]] = {}
    for r in rows:
        s = per.setdefault(r["competitor_key"], {"met": 0, "won": 0, "lost": 0, "reasons": {}})
        s["met"] += 1
        won = r["status"] == "won" or (r["status"] is None and r["role"] == "won_against")
        lost = r["status"] == "lost" or (r["status"] is None and r["role"] == "lost_to")
        s["won"] += won
        s["lost"] += lost
        if lost and r["reason"]:
            s["reasons"][r["reason"]] = s["reasons"].get(r["reason"], 0) + 1
    out = {}
    for k, s in per.items():
        decided = s["won"] + s["lost"]
        share = s["met"] / total if total else 0
        rate = s["won"] / decided if decided >= MIN_DECIDED else None
        out[k] = {"met": s["met"], "won": s["won"], "lost": s["lost"], "share": round(share, 3), "win_rate": None if rate is None else round(rate, 3),
                  "threat": None if rate is None else round(share / max(rate, 0.05), 2),
                  "top_lost_reason": max(s["reasons"], key=s["reasons"].get) if s["reasons"] else None}
    # Compete KPIs: how we do when a rival is named, against how we do overall, and how many decided deals carry a name at all.
    by_deal: dict[Any, str | None] = {}
    for r in rows:
        st = r["status"] or {"won_against": "won", "lost_to": "lost"}.get(r["role"])
        if st in ("won", "lost") or r["crm_deal_id"] not in by_deal:
            by_deal[r["crm_deal_id"]] = st
    c_won = sum(1 for v in by_deal.values() if v == "won")
    c_lost = sum(1 for v in by_deal.values() if v == "lost")
    allr = q1(conn, "SELECT count(*) FILTER (WHERE status='won') AS won, count(*) FILTER (WHERE status='lost') AS lost FROM crm_deals") or {}
    a_won, a_lost = int(allr.get("won") or 0), int(allr.get("lost") or 0)
    named = q1(conn, "SELECT count(DISTINCT d.crm_id) AS n FROM crm_deals d JOIN deal_competitors dc ON dc.crm_deal_id=d.crm_id WHERE d.status IN ('won','lost')") or {}
    rate = lambda w, l: round(w / (w + l), 3) if w + l >= MIN_DECIDED else None    # noqa: E731
    kpis = {"competitive": {"deals": total, "won": c_won, "lost": c_lost, "win_rate": rate(c_won, c_lost)},
            "overall": {"won": a_won, "lost": a_lost, "win_rate": rate(a_won, a_lost)},
            "named_share": round(int(named.get("n") or 0) / (a_won + a_lost), 3) if a_won + a_lost else None}
    return {"deals": total, "by_competitor": out, "min_decided": MIN_DECIDED, "kpis": kpis}


# ------------------------------------------------------------------ the whole tracker, as the page reads it
def _move_out(m: dict[str, Any]) -> dict[str, Any]:
    return {"id": str(m["id"]), "date": m["happened_on"], "type": m["move_type"], "headline": m["headline"], "detail": m["detail"], "sowhat": m["so_what"],
            "source": m["source_url"], "grade": m["grade"], "impact": m["impact"], "status": m["status"], "added_by": m["added_by"],
            "auto": bool(m.get("reviewed_by") and str(m["reviewed_by"]).startswith("auto:"))}       # published by a fixed rule, not reviewed by a person


def confirmed_moves(conn: Conn, key: str) -> list[dict[str, Any]]:
    """One firm's confirmed moves as its page lists them (the same rows as ``tracker``: confirmed, newest first, shaped by ``_move_out``), with
    who confirmed each: ``auto`` means a rule published it (reviewed_by 'auto:...') and no person reviewed it. Used by a followed competitor
    (ri.saved_searches)."""
    rows = qa(conn, "SELECT * FROM competitor_moves WHERE status='confirmed' AND competitor_key=%s ORDER BY happened_on DESC, created_at DESC", (key,))
    return [_move_out(m) for m in rows]            # "auto": a rule published it, no person reviewed it


# What each view of the tracker reads (frontend/src/pages/Competitors.tsx, CompetitorVisuals.tsx, CompetitorExtras.tsx), so a view is sent only
# that: the same build as GET /api/competitors, with the top-level lists it uses and every firm cut to its fields (ours is sent whole).
# SELLER is what the Competitors page header reads for every view (homeFromTracker); the parts shown elsewhere (Market trends' patterns,
# the method and the review queue in Administration) do not build that header. Checked by rendering each view from the slice and from the
# whole tracker and comparing the page (docs/implementation/competitive-intelligence-v3-progress.md, 2026-12-09).
SELLER_FIRM = ("key", "id", "name", "tier", "origin", "overlap", "hq", "oneLiner", "headcount", "revenue", "clutch", "moves", "markets", "cases", "checkedAt")
SELLER_TOP = ("moveTypes", "us", "headToHead", "waiting")
ALWAYS_TOP = ("empty", "asOf", "seedAsOf", "can")
VIEWS: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "changed": (SELLER_FIRM, SELLER_TOP),
    "map": ((*SELLER_FIRM, "ai", "archetype", "certs", "clients", "founded", "fs", "hero", "jobs", "models", "offers", "ownership", "pos", "presence",
             "quickDismiss", "score", "track", "url"),
            (*SELLER_TOP, "alternatives", "briefing", "defaultCompare", "landscapeNotes", "measures", "proofLabels")),
    "deals": ((*SELLER_FIRM, "howWeWin", "presence", "questions", "quickDismiss", "score", "weaknesses"), (*SELLER_TOP, "measures", "regulatoryLabels")),
    "patterns": (("key", "id", "name", "tier", "clutch", "watch"), ("us", "bellwethers", "buyers", "deals", "patterns", "rates")),
    "method": (("key", "id", "name", "tier", "ai", "fs", "overlap", "questions"), ("us", "method")),
    "review": (("key", "id", "name", "tier", "markets", "watch"), ("us", "moveTypes", "watch")),
}


def view_of(data: dict[str, Any], view: str) -> dict[str, Any]:
    """The tracker as one seller view reads it: the top-level lists it uses and every firm cut to its fields (ours is sent whole)."""
    firm, top = VIEWS[view]
    keep = set(firm)
    out = {k: data[k] for k in (*ALWAYS_TOP, *top) if k in data}
    out["competitors"] = [{k: v for k, v in c.items() if k in keep} for c in data.get("competitors") or []]
    out["view"] = view
    return out


def tracker(conn: Conn, scope_sql: str = "TRUE", scope_args: list[Any] | None = None, lang: str = "en") -> dict[str, Any]:
    docs = {r["name"]: r["content"] for r in qa(conn, "SELECT name, content FROM competitor_market")}
    rows = qa(conn, "SELECT key, name, is_us, reference, origin, profile, updated_by, updated_at FROM competitors WHERE retired_at IS NULL ORDER BY name")
    if not rows:
        return {"empty": True}
    moves = qa(conn, "SELECT * FROM competitor_moves WHERE status='confirmed' ORDER BY happened_on DESC, created_at DESC")
    by_key: dict[str, list[dict[str, Any]]] = {}
    for m in moves:
        by_key.setdefault(m["competitor_key"], []).append(m)

    def prof(r: dict[str, Any]) -> dict[str, Any]:
        return {**r["profile"], "key": r["key"], "id": r["key"], "name": r["name"], "origin": r["origin"], "reference": r["reference"],
                "edited_by": None if r["updated_by"] == "seed" else r["updated_by"], "updated_at": r["updated_at"].isoformat()}
    us_row = next((r for r in rows if r["is_us"]), None)
    us = prof(us_row) if us_row else {"key": "us", "id": "us", "name": "The Codest", "origin": "PL", "pos": {"x": 5, "y": 5}}
    comps = [prof(r) for r in rows if not r["is_us"]]
    checks = cert_checks(conn)
    for c in [us, *comps]:
        c["certCheck"] = checks.get(c["key"], {})
    tiers = assign_tiers(comps, us)
    meta = docs.get("meta") or {}
    as_of = max([meta.get("asOf") or "", *(m["happened_on"] for m in moves)]) or meta.get("asOf") or ""
    pres = presence(conn, comps, scope_sql, scope_args or [])
    h2h = head_to_head(conn)
    for c in comps:
        c["tier"] = tiers[c["key"]]
        c["overlap"] = overlap(c, us)
        c["moves"] = [_move_out(m) for m in by_key.get(c["key"], [])]
        c["presence"] = {"accounts": len(pres[c["key"]]["accounts"]), "awards": len(pres[c["key"]]["awards"])}
        c["h2h"] = h2h["by_competitor"].get(c["key"])
        c["score"] = scorecard(c, by_key.get(c["key"], []), as_of)
        if c["tier"] == 1:
            o = c["overlap"]
            fit = translate((c.get("fitNote") or "").strip(), lang)
            if lang == "pl":
                why = f"Zbieżność {o['total']} na 100 (klienci {o['buyers']}/30, sposób sprzedaży {o['selling']}/30, rynki {o['markets']}/20, wielkość {o['size']}/20)."
            else:
                why = f"Overlap {o['total']} of 100 (buyers {o['buyers']}/30, way of selling {o['selling']}/30, markets {o['markets']}/20, size {o['size']}/20)."
            c["tierWhy"] = f"{fit} {why}".strip()
    us["tier"] = 0
    _attach_history(conn, [us, *comps])
    per: dict[str, dict[str, Any]] = {}
    for w in qa(conn, "SELECT competitor_key, check_name, last_run_at, last_error FROM competitor_watch WHERE competitor_key <> '_all'"):
        per.setdefault(w["competitor_key"], {})[w["check_name"]] = {"at": w["last_run_at"].isoformat() if w["last_run_at"] else None, "error": w["last_error"]}
    from .competitor_cases import summaries as case_summaries
    cases = case_summaries(conn, scope_sql, scope_args or [])
    for c in comps:
        c["watch"] = per.get(c["key"], {})
        ats = [w["at"] for w in c["watch"].values() if w.get("at")]
        c["checkedAt"] = max(ats) if ats else None            # the last time any collector looked at this firm
        c["cases"] = cases.get(c["key"])
    us["moves"] = [_move_out(m) for m in by_key.get(us["key"], [])]
    us["score"] = {**scorecard(us, by_key.get(us["key"], []), as_of), "moves": None}        # our own moves are not tracked here
    ind = indicators(comps, by_key, meta.get("asOf") or as_of)
    t1 = [c for c in comps if c["tier"] == 1]
    subs = {k: f"{v['count']} {'z' if lang == 'pl' else 'of'} {v['of']}" for k, v in ind.items()}
    subs["N"] = str(len(comps))
    m = _median([(c.get("clutch") or {}).get("reviews") for c in t1])
    subs["t1_reviews"] = f"{m:g}" if m is not None else ("brak danych" if lang == "pl" else "unknown")
    copy = translate(docs.get("copy") or {}, lang)          # templates are translated before their numbers go in
    patterns = []
    for p in copy.get("patterns") or []:
        p = dict(p)
        k = p.pop("indicatorKey", None)
        if k:
            p["indicator"] = ind.get(k) or {"label": k, "count": 0, "of": 0}
        patterns.append(p)
    market = docs.get("market") or {}
    return translate({"asOf": as_of, "seedAsOf": meta.get("asOf"), "moveTypes": meta.get("moveTypes") or {t: {"label": t} for t in MOVE_TYPES},
            "defaultCompare": [k for k in meta.get("defaultCompare") or [] if k in tiers][:4], "us": us, "competitors": comps,
            "lede": fill(copy.get("lede") or "", subs), "briefing": [{k: fill(v, subs) for k, v in b.items()} for b in copy.get("briefing") or []],
            "landscapeNotes": copy.get("landscapeNotes") or [], "patterns": patterns, "indicators": ind, "standing": standing(us, t1),
            "bellwethers": market.get("bellwethers") or [], "alternatives": market.get("alternatives") or [], "buyers": market.get("buyers") or [],
            "deals": market.get("deals") or [], "rates": market.get("rates") or [], "method": docs.get("method") or {}, "headToHead": h2h,
            "measures": measure_stats([c["score"] for c in comps if c["tier"] == 1]), "proofLabels": dict(PROOF), "regulatoryLabels": {k: label for k, label, _ in REGULATORY}, "certRegisters": CERT_REGISTER,
            "watch": watch_status(conn)}, lang)


# ------------------------------------------------------------------ quarterly snapshots: who moved since last quarter
MOVER_OVERLAP = 10              # an overlap change this large (out of 100) counts as a move
MOVER_POS = 1.5                 # so does a shift this large on either map axis (0 to 10)


def quarter_of(when: Any) -> str:
    return f"{when.year}-Q{(when.month - 1) // 3 + 1}"


def snapshot(conn: Conn, now: Any) -> dict[str, int]:
    """Store this quarter's tier, overlap, map position and scorecard for every tracked firm and for us, once. Later runs in the same
    quarter add nothing; a firm added mid-quarter is caught by the next run."""
    qtr = quarter_of(now)
    have = {r["competitor_key"] for r in qa(conn, "SELECT competitor_key FROM competitor_snapshots WHERE quarter=%s", [qtr])}
    keys = {r["key"] for r in qa(conn, "SELECT key FROM competitors WHERE retired_at IS NULL")}
    if not keys - have:
        return {"taken": 0}
    d = tracker(conn)
    if d.get("empty"):
        return {"taken": 0}
    n = 0
    for c in [d["us"], *d["competitors"]]:
        if c["key"] in have:
            continue
        pos = c.get("pos") or {}
        clamp = (lambda v: None if v is None else max(0.0, min(10.0, float(v))))
        n += conn.execute("INSERT INTO competitor_snapshots(competitor_key, quarter, tier, overlap, pos_x, pos_y, score) VALUES (%s,%s,%s,%s,%s,%s,%s) "
                          "ON CONFLICT DO NOTHING", [c["key"], qtr, c.get("tier", 0), (c.get("overlap") or {}).get("total"),
                                                     clamp(pos.get("x")), clamp(pos.get("y")), jb(c.get("score") or {})]).rowcount
    return {"taken": n}


def _attach_history(conn: Conn, firms: list[dict[str, Any]]) -> None:
    """Each firm gets its quarterly history and, when it differs enough from the last snapshot of an earlier quarter, a `mover` note."""
    now_q = quarter_of(date.today())
    hist: dict[str, list[dict[str, Any]]] = {}
    for r in qa(conn, "SELECT competitor_key, quarter, tier, overlap, pos_x, pos_y, score->'reviews' AS reviews FROM competitor_snapshots ORDER BY quarter"):
        hist.setdefault(r["competitor_key"], []).append({"quarter": r["quarter"], "tier": r["tier"], "overlap": r["overlap"], "x": r["pos_x"], "y": r["pos_y"],
                                                         "reviews": r["reviews"] if isinstance(r["reviews"], int) else None})
    for c in firms:
        h = hist.get(c["key"], [])
        c["history"] = h
        # Clutch shows no review dates, so recency is the reviews gained since the oldest snapshot of the last four earlier quarters.
        year_ago = f"{int(now_q[:4]) - 1}{now_q[4:]}"
        base = next((x for x in h if year_ago <= x["quarter"] < now_q and x["reviews"] is not None), None)
        now_reviews = (c.get("clutch") or {}).get("reviews")
        c["reviewsGained"] = {"n": now_reviews - base["reviews"], "since": base["quarter"]} if base and isinstance(now_reviews, int) else None
        prev = next((x for x in reversed(h) if x["quarter"] < now_q), None)
        c["mover"] = None
        if not prev:
            continue
        pos = c.get("pos") or {}
        d_over = None if prev["overlap"] is None or not c.get("overlap") else c["overlap"]["total"] - prev["overlap"]
        shift = max(abs((pos.get("x") or 0) - (prev["x"] or 0)), abs((pos.get("y") or 0) - (prev["y"] or 0))) if prev["x"] is not None else 0
        tier_moved = prev["tier"] != c.get("tier")
        if tier_moved or (d_over is not None and abs(d_over) >= MOVER_OVERLAP) or shift >= MOVER_POS:
            c["mover"] = {"since": prev["quarter"], "tierFrom": prev["tier"] if tier_moved else None, "overlap": d_over,
                          "from": {"x": prev["x"], "y": prev["y"]} if shift >= MOVER_POS else None}


# ------------------------------------------------------------------ changes people make
class InvalidChange(ValueError):
    """A change that would break the evidence rules; the API answers 422 with this text."""


def _check_fact(name: str, f: Any) -> None:
    if not isinstance(f, dict) or "value" not in f:
        raise InvalidChange(f"{name} needs a value")
    if f.get("value") not in (None, "", "Not found"):
        if not str(f.get("source") or "").startswith("https://"):
            raise InvalidChange(f"{name} needs an https source link")
        if f.get("grade") not in GRADES:
            raise InvalidChange(f"{name} needs a grade: official, reported or estimate")
        if not re.fullmatch(r"\d{4}(-\d{2}(-\d{2})?)?", str(f.get("asOf") or "")):
            raise InvalidChange(f"{name} needs the date of its source (YYYY, YYYY-MM or YYYY-MM-DD)")


def update_profile(conn: Conn, key: str, changes: dict[str, Any], actor: str) -> dict[str, Any]:
    unknown = set(changes) - EDITABLE - {"reference", "retired"}
    if unknown:
        raise InvalidChange("these fields cannot be changed here: " + ", ".join(sorted(unknown)))
    for f in FACT_FIELDS & set(changes):
        _check_fact(f, changes[f])
    if "pos" in changes:
        p = changes["pos"]
        if not (isinstance(p, dict) and all(isinstance(p.get(a), (int, float)) and 0 <= p[a] <= 10 for a in ("x", "y")) and str(p.get("why") or "").strip()):
            raise InvalidChange("a map placement needs x and y from 0 to 10 and a reason")
    row = conn.execute("SELECT profile, name FROM competitors WHERE key=%s FOR UPDATE", (key,)).fetchone()
    if not row:
        raise KeyError(key)
    before = row["profile"]
    profile = {**before, **{k: v for k, v in changes.items() if k in EDITABLE}}
    conn.execute("UPDATE competitors SET profile=%s, name=%s, reference=coalesce(%s::boolean, reference), retired_at=CASE WHEN %s::boolean IS NULL THEN retired_at WHEN %s::boolean THEN now() ELSE NULL END, "
                 "updated_by=%s, updated_at=now() WHERE key=%s",
                 (jb(profile), changes.get("name") or row["name"], changes.get("reference"), changes.get("retired"), changes.get("retired"), actor, key))
    from .competitor_observations import record
    for f in FACT_FIELDS & set(changes):                 # a fact a person entered, with its own source and date (who: in the audit trail)
        record(conn, key, f, changes[f], extractor="manual", observed_at=None)
    return {"before": {k: before.get(k) for k in changes}, "after": changes}


def add_competitor(conn: Conn, *, key: str, name: str, origin: str, url: str, actor: str) -> None:
    profile = {"key": key, "name": name, "origin": origin, "url": url, "markets": [], "offers": [], "pos": {"x": 5, "y": 5, "why": "Not placed yet: research pending."},
               "fs": {"score": 0, "note": "Not researched yet."}, "ai": {"score": 0, "value": ""}, "oneLiner": "Added by hand; research pending."}
    conn.execute("INSERT INTO competitors(key, name, origin, profile, updated_by) VALUES (%s,%s,%s,%s,%s)", (key, name, origin, jb(profile), actor))


def add_move(conn: Conn, key: str, m: dict[str, Any], actor: str, *, confirm: bool) -> str:
    if m["type"] not in MOVE_TYPES:
        raise InvalidChange("unknown type of move")
    if confirm and int(m["impact"]) >= 2 and not (m.get("sowhat") or "").strip():
        raise InvalidChange("a medium or high impact move needs a 'So what' before it is confirmed")
    r = conn.execute(
        "INSERT INTO competitor_moves(competitor_key, happened_on, move_type, headline, detail, so_what, source_url, grade, impact, status, added_by, reviewed_by, reviewed_at) "
        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (competitor_key, happened_on, headline) DO NOTHING RETURNING id",
        (*_move_row(key, m), "confirmed" if confirm else "candidate", actor, actor if confirm else None, "now" if confirm else None)).fetchone()
    if not r:
        raise InvalidChange("this move is already recorded")
    if confirm:
        from .competitor_cards import from_move
        from_move(conn, str(r["id"]))
    return str(r["id"])


def review_move(conn: Conn, move_id: str, *, status: str, actor: str, impact: int | None = None, so_what: str | None = None) -> dict[str, Any]:
    m = conn.execute("SELECT * FROM competitor_moves WHERE id=%s FOR UPDATE", (move_id,)).fetchone()
    if not m:
        raise KeyError(move_id)
    imp = impact or m["impact"]
    sw = (so_what if so_what is not None else m["so_what"]) or None
    if status == "confirmed" and imp >= 2 and not (sw or "").strip():
        raise InvalidChange("a medium or high impact move needs a 'So what' before it is confirmed")
    conn.execute("UPDATE competitor_moves SET status=%s, impact=%s, so_what=%s, reviewed_by=%s, reviewed_at=now() WHERE id=%s", (status, imp, sw, actor, move_id))
    hero = (m.get("payload") or {}).get("hero")
    if status == "confirmed" and hero:          # a confirmed new homepage headline becomes the headline on record
        fact = {"value": hero, "source": (m["payload"].get("url") or m["source_url"]), "asOf": m["happened_on"], "grade": "official"}
        conn.execute("UPDATE competitors SET profile = jsonb_set(profile, '{hero}', %s) WHERE key=%s", (jb(fact), m["competitor_key"]))
        from .competitor_observations import record
        record(conn, m["competitor_key"], "hero", fact, extractor="collector:homepage+review", observed_at=m.get("created_at"))   # read then, confirmed now
    from . import competitor_cards as cards
    if status == "confirmed":
        cards.from_move(conn, move_id)
    elif m["status"] == "confirmed":
        cards.move_dismissed(conn, move_id, actor)
    return {"before": {"status": m["status"], "impact": m["impact"]}, "after": {"status": status, "impact": imp}}


def moves_queue(conn: Conn) -> list[dict[str, Any]]:
    return [{**_move_out(m), "competitor": m["competitor_key"], "name": m["name"]} for m in qa(
        conn, "SELECT m.*, c.name FROM competitor_moves m JOIN competitors c ON c.key=m.competitor_key WHERE m.status='candidate' ORDER BY m.created_at DESC LIMIT 200")]


def waiting_by_source(conn: Conn) -> list[dict[str, Any]]:
    """How many candidates wait from each source (a collector or the person who suggested them), largest first."""
    return [{"source": r["added_by"], "n": r["n"]} for r in qa(
        conn, "SELECT added_by, count(*) AS n FROM competitor_moves WHERE status='candidate' GROUP BY added_by ORDER BY n DESC, added_by")]


def dismiss_from_source(conn: Conn, source: str, actor: str) -> int:
    """Dismisses every waiting candidate from one source in one go (e.g. a backlog of news). Confirmed moves are never touched."""
    rows = conn.execute("UPDATE competitor_moves SET status='dismissed', reviewed_by=%s, reviewed_at=now() WHERE status='candidate' AND added_by=%s RETURNING id",
                        (actor, source)).fetchall()
    return len(rows)


def record_deal_competitor(conn: Conn, crm_deal_id: int, key: str, role: str, reason: str | None, actor: str) -> None:
    if role not in ROLES:
        raise InvalidChange("unknown role")
    conn.execute("INSERT INTO deal_competitors(crm_deal_id, competitor_key, role, reason, noted_by) VALUES (%s,%s,%s,%s,%s) ON CONFLICT (crm_deal_id, competitor_key) "
                 "DO UPDATE SET role=EXCLUDED.role, reason=EXCLUDED.reason, noted_by=EXCLUDED.noted_by, noted_at=now()", (crm_deal_id, key, role, reason or None, actor))


def from_pipedrive_deal(conn: Conn, deal: dict[str, Any], field_key: str) -> int:
    """Reads the competitor names a seller typed into a Pipedrive deal field (comma or semicolon separated) and records them against the deal.
    A lost deal with one named competitor is recorded as lost to it, with Pipedrive's lost reason. Names that match no tracked firm are ignored."""
    raw = deal.get(field_key)
    if raw is None and isinstance(deal.get("custom_fields"), dict):       # Pipedrive API v2 nests custom fields
        raw = deal["custom_fields"].get(field_key)
    if isinstance(raw, dict):
        raw = raw.get("value")
    if not raw or not isinstance(raw, str):
        return 0
    comps = [{"key": r["key"], "name": r["name"], **r["profile"]} for r in qa(conn, "SELECT key, name, profile FROM competitors WHERE NOT is_us AND retired_at IS NULL")]
    match = _matcher(comps)
    keys = list(dict.fromkeys(k for k in (match.get(name_key(p)) for p in re.split(r"[,;\n]", raw)) if k))
    status = deal.get("status")
    for k in keys:
        role = "won_against" if status == "won" else "lost_to" if status == "lost" and len(keys) == 1 else "unknown"
        record_deal_competitor(conn, int(deal["id"]), k, role, deal.get("lost_reason") if status == "lost" else None, "pipedrive")
    return len(keys)
