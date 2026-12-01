"""Buying signals on the people pages: each person sees the buying signals of their company, the ones relevant to them first.

A person's company signals are the platform's live checked signals there and the owner's own workbook signals (``ri.research_signals``,
"your research", less those that repeat a checked one), over the last ``PEOPLE_DAYS`` days. Each signal says whether it is relevant to the
person, and why (``relevance``), strongest reason first:

* ``named``: the signal row names them (Deep buying signals "Decision maker", Tier 1 Priority Accounts "Target decision maker", or a name in
  the Relevant Buyer Persona), matched by first and last name;
* ``alignment``: their "signal alignment" from the Tier 1 Buying committee tab (or the Leads Master List's "Relevant Buying Signal") shares
  words with what the signal says (two words, or one distinctive one such as a system's name);
* ``role``: their title, persona, committee role or buying role fits the buyer the signal names (its Relevant Buyer Persona) or the
  rule's ``buyer_roles`` (rules/signal_rules.yaml), read as plain role words (a CTO is a technology buyer);
* otherwise none: the company's strongest recent signals are shown as context.

``person_facts`` reads what the workbooks say about the person (committee role, signal alignment, verification note, persona, seniority,
buying role, whether a Tier 1 row names them as the decision maker), so the pages can show it beside the signals.

Everything here reads; nothing is written, nothing is called outside the database. Callers check access (``contacts.read`` and the
account's row scope) before asking.
"""
from __future__ import annotations

import re
import unicodedata
from datetime import datetime, timezone
from typing import Any, Iterable

from . import research_signals
from .db import Conn, qa

PEOPLE_DAYS = 180
MAX_SHOWN = 12
LEVELS = ("named", "alignment", "role")
FACT_KEYS = ("workbook", "committee_role", "signal_alignment", "verification_note", "persona", "seniority", "buying_role", "decision_maker", "signal")

# Role words: what a title or a buyer description says about the part of the business, in one canonical word each. Words that only say
# how senior someone is ("head", "director", "chief") say nothing about which signal is theirs.
_ROLE_ALIAS = {
    "cto": "technology", "cio": "technology", "it": "technology", "tech": "technology", "technical": "technology", "technology": "technology",
    "information": "technology", "engineering": "engineering", "engineer": "engineering", "engineers": "engineering", "software": "engineering",
    "development": "engineering", "developer": "engineering", "delivery": "delivery", "pmo": "delivery", "programme": "programme", "program": "programme",
    "programmes": "programme", "transformation": "transformation", "change": "transformation", "digital": "digital", "cdo": "data", "data": "data",
    "analytics": "data", "ai": "ai", "ml": "ai", "ciso": "security", "security": "security", "cyber": "security", "procurement": "procurement",
    "purchasing": "procurement", "sourcing": "procurement", "vendor": "procurement", "supplier": "procurement", "payments": "payments",
    "payment": "payments", "cards": "cards", "lending": "lending", "credit": "lending", "product": "product", "products": "product",
    "platform": "platform", "platforms": "platform", "architecture": "architecture", "architect": "architecture", "cloud": "cloud",
    "infrastructure": "infrastructure", "operations": "operations", "coo": "operations", "ops": "operations", "risk": "risk", "fraud": "risk",
    "compliance": "risk", "quality": "quality", "qa": "quality", "testing": "quality", "innovation": "innovation", "partner": "partnerships",
    "partnerships": "partnerships", "alliance": "partnerships", "alliances": "partnerships", "sponsor": "sponsor", "cfo": "finance", "finance": "finance",
}
# Words of a "signal alignment" that are too common in this trade to show two things are about the same work.
_GENERIC = {"programme", "program", "platform", "digital", "transformation", "engineering", "banking", "bank", "technology", "services", "service",
            "software", "systems", "system", "business", "change", "project", "projects", "strategy", "growth", "development", "delivery", "team",
            "teams", "data", "group", "company", "customer", "customers", "solutions", "solution", "modernisation", "modernization"}


def _fold(text: Any) -> str:
    t = unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", t).strip().casefold()


def _tokens(text: Any) -> list[str]:
    return re.findall(r"[a-z0-9]+", _fold(text))


def is_named(name: Any, field: Any) -> bool:
    """Whether a field ("Jane Doe, CTO", "Decision maker: J. Doe") names this person: their first and last name both appear in it."""
    parts = [t for t in _tokens(name) if len(t) >= 2]
    words = set(_tokens(field))
    if not parts or not words:
        return False
    if len(parts) == 1:
        return len(parts[0]) >= 4 and parts[0] in words
    return parts[0] in words and parts[-1] in words


def role_words(*texts: Any) -> set[str]:
    out: set[str] = set()
    for t in texts:
        for w in _tokens(str(t or "").replace("_", " ")):
            if w in _ROLE_ALIAS:
                out.add(_ROLE_ALIAS[w])
    return out


def _signal_text(s: dict[str, Any]) -> str:
    ev = s.get("evidence") or {}
    return " ".join(str(x) for x in (s.get("summary"), s.get("summary_en"), s.get("label"), s.get("why") if s.get("why_specific") else None,
                                      ev.get("quote"), (s.get("tender") or {}).get("title")) if x)


def alignment_overlap(alignment: Any, s: dict[str, Any]) -> list[str]:
    """The words a person's signal alignment shares with a signal: two or more, or one distinctive one (not a word every bank uses)."""
    shared = sorted(research_signals.words(alignment) & research_signals.words(_signal_text(s)))
    if len(shared) >= 2:
        return shared
    return shared if shared and shared[0] not in _GENERIC and len(shared[0]) >= 5 else []


def _buyer_roles(rule_id: str) -> list[str]:
    try:
        from .feed import _load
        return [str(r) for r in ((_load()["rules"].get(rule_id) or {}).get("buyer_roles") or [])]
    except Exception:  # noqa: BLE001  (the rule file is a help, never a reason to fail)
        return []


def relevance(person: dict[str, Any], s: dict[str, Any]) -> dict[str, Any] | None:
    """Why this signal matters to this person in particular (see the module notes), or None when it is context only."""
    name = person.get("name")
    for field in (s.get("decision_maker"), s.get("persona")):
        if field and is_named(name, field):
            return {"level": "named", "detail": str(field)}
    alignment = person.get("signal_alignment") or person.get("signal")
    if alignment:
        shared = alignment_overlap(alignment, s)
        if shared:
            return {"level": "alignment", "detail": str(alignment), "words": shared[:4]}
    mine = role_words(person.get("title"), person.get("persona"), person.get("committee_role"), person.get("buying_role"), person.get("lane"))
    wanted_persona = role_words(s.get("persona"))
    hit = mine & wanted_persona
    if hit:
        return {"level": "role", "detail": str(s.get("persona")), "words": sorted(hit)}
    roles = _buyer_roles(s.get("rule_id") or "")
    hit = mine & role_words(*roles)
    if hit:
        return {"level": "role", "detail": ", ".join(r.replace("_", " ") for r in roles), "words": sorted(hit)}
    return None


def _ts(v: Any) -> float:
    return v.timestamp() if isinstance(v, datetime) else 0.0


def _strong_key(s: dict[str, Any]) -> tuple:
    """Strongest first: an open tender or outside demand, a core kind, the strength, then the newest."""
    return (not (s.get("tender") or s.get("demand_tier") in ("D1", "D2")), s.get("verdict") != "core", -int(s.get("strength") or 1), -_ts(s.get("happened")))


def ordered(person: dict[str, Any], signals: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """The company's signals for this person: the relevant ones first (named, then alignment, then role), each group strongest first."""
    out = [{**s, "relevance": relevance(person, s)} for s in signals]
    out.sort(key=lambda s: (LEVELS.index(s["relevance"]["level"]) if s["relevance"] else len(LEVELS), *_strong_key(s)))
    return out


def summary(items: list[dict[str, Any]], names: dict[str, str] | None = None) -> dict[str, Any]:
    """The compact "Signals" cell of a people table: how many signals, how many relevant to the person, and the strongest kind."""
    if not items:
        return {"count": 0, "relevant": 0, "top": None}
    top = min(items, key=_strong_key)
    lead = items[0]
    def brief(s: dict[str, Any]) -> dict[str, Any]:
        return {"rule_id": s["rule_id"], "family": s["rule_id"][:3], "name": s.get("label") if s.get("origin") == research_signals.ORIGIN and s.get("label")
                else (names or {}).get(s["rule_id"]), "summary": s.get("summary"), "happened": s.get("happened"), "origin": s.get("origin") or "platform",
                "verdict": s.get("verdict"), "strength": s.get("strength")}
    return {"count": len(items), "relevant": sum(1 for s in items if s.get("relevance")), "top": brief(top),
            "lead": {**brief(lead), "relevance": lead.get("relevance")} if lead.get("relevance") else None}


# ------------------------------------------------------------------------------------------------ reading

def company_signals(conn: Conn, p: Any, org_ids: list[str], *, days: int = PEOPLE_DAYS, now: datetime | None = None
                    ) -> tuple[dict[str, list[dict[str, Any]]], dict[str, str]]:
    """Every company's live signals (checked and your research, nothing twice), newest first, and the names of the kinds seen. Two reads
    for any number of companies. The caller has checked the person may see these companies."""
    from .api.buying_signals import _rule_meta, _signals, platform_item

    now = now or datetime.now(timezone.utc)
    ids = sorted({str(i) for i in org_ids if i})
    if not ids:
        return {}, {}
    platform = [platform_item(r, now) for r in _signals(conn, p, days=days, q="", org_ids=ids)]
    mine = [research_signals.public(s) for v in research_signals.for_orgs(conn, ids, days=days, now=now).values() for s in v]
    every = platform + research_signals.dedupe(platform, mine)
    meta: dict[str, dict[str, Any]] = {}
    _rule_meta(conn, meta, {s["rule_id"] for s in every})
    out: dict[str, list[dict[str, Any]]] = {}
    for s in every:
        s.setdefault("origin", "platform")
        out.setdefault(str(s["organization_id"]), []).append(s)
    for v in out.values():
        v.sort(key=lambda s: -_ts(s.get("happened")))
    return out, {k: v["name"] for k, v in meta.items() if v.get("name")}


def person_facts(conn: Conn, pids: list[str]) -> dict[str, dict[str, Any]]:
    """Name, current title and company, and what the workbooks say about each person (``FACT_KEYS``), in one read."""
    ids = sorted({str(i) for i in pids if i})
    if not ids:
        return {}
    rows = qa(conn, """
        SELECT pe.id::text AS id, pe.full_name AS name, e.title, e.buyer_lane AS lane, e.organization_id::text AS org_id,
               (SELECT coalesce(jsonb_agg(ps.detail ORDER BY ps.first_seen_at), '[]'::jsonb) FROM person_sources ps
                 WHERE ps.person_id=pe.id AND ps.system='sheets') AS sheets
        FROM people pe
        LEFT JOIN LATERAL (SELECT * FROM employment e WHERE e.person_id=pe.id ORDER BY (e.valid_to IS NULL) DESC, e.observed_at DESC NULLS LAST LIMIT 1) e ON TRUE
        WHERE pe.id = ANY(%s::uuid[]) AND pe.erased_at IS NULL""", (ids,))
    out = {}
    for r in rows:
        facts: dict[str, Any] = {"id": r["id"], "name": r["name"], "title": r["title"], "lane": r["lane"], "org_id": r["org_id"]}
        for d in r["sheets"] or []:
            for k, v in (d or {}).items():
                v = re.sub(r"\s+", " ", str(v or "")).strip()
                if k in FACT_KEYS and v and v.casefold() not in ("unknown", "n/a", "-"):
                    facts[k] = v
        out[r["id"]] = facts
    return out


def for_people(conn: Conn, p: Any, pids: list[str], *, days: int = PEOPLE_DAYS, now: datetime | None = None,
               facts: dict[str, dict[str, Any]] | None = None) -> dict[str, dict[str, Any]]:
    """{person id: {"facts", "signals" (ordered for them, at most MAX_SHOWN), "summary"}} for people the caller may see."""
    facts = facts if facts is not None else person_facts(conn, pids)
    by_org, names = company_signals(conn, p, [f["org_id"] for f in facts.values() if f.get("org_id")], days=days, now=now)
    out = {}
    for pid, f in facts.items():
        items = ordered(f, by_org.get(f.get("org_id") or "", []))
        for s in items:
            s["kind_name"] = s.get("label") if s.get("origin") == research_signals.ORIGIN and s.get("label") else names.get(s["rule_id"])
        out[pid] = {"facts": f, "signals": items[:MAX_SHOWN], "total": len(items), "summary": summary(items, names)}
    return out


def public_facts(f: dict[str, Any]) -> dict[str, Any]:
    """What the pages show from the workbooks about a person."""
    return {k: f.get(k) for k in ("workbook", "committee_role", "signal_alignment", "verification_note", "persona", "seniority", "buying_role", "decision_maker")
            if f.get(k)}
