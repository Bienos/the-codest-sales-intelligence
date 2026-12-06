"""USP check: for one candidate offer, the three circles of "how to find a USP" crossed with what the app already holds.

* WHAT CUSTOMERS WANT: research answers (build 3) whose words name the offer, counted team-wide (conversations, companies, audience
  groups, and how many were tagged a pain, a value anchor, a gap or how they choose). Quotes show only from accounts the reader may see.
* WHAT COMPETITORS DO WELL: tracked firms whose own words name it: their profile (services, models, homepage headline, one-liner,
  strengths), their confirmed moves of the last MOVE_YEARS years (offer, positioning, pricing, vertical, results) and the case studies the
  case reader took from their site in the last CASE_YEARS years. Each hit links to its source.
* WHAT WE DO WELL: active case studies in the proof library that name it, and our own row in the tracker (services and models).

Matching is by search words, not by a model: the candidate's own words (``offer_candidates.usp_terms``), else the words of the offer it is
linked to (``terms`` in rules/offers.yaml), else the candidate's name. A word of four letters or fewer must match a whole word ("PoC"); a
longer one matches the start of a word, so "prototyp" finds prototype, prototyping and prototypy. Every count names the rows behind it.

The verdict is plain rules over three levels per circle (see ``verdict``); the team's own "How unique it is" score from the offer matrix is
compared with how many firms already say it. The USP sits where customers want it, we can show it, and competitors do not say it.
"""
from __future__ import annotations

import re
from datetime import date
from typing import Any

from . import offers
from .access import Principal, org_scope_sql
from .competitors import assign_tiers
from .db import Conn, qa

MAX_TERMS = 12
MOVE_YEARS = 2
CASE_YEARS = 3
MOVE_TYPES = ("offer", "positioning", "pricing", "vertical", "results")
CUSTOMER_TAGS = ("pain", "value_anchor", "gap", "choosing")
CROWDED = 3                 # this many tracked firms saying it (or two of tier 1) makes it common, not a differentiator
STRONG_DEMAND = 3           # conversations
HITS_PER_FIRM = 3
QUOTES = 5
STOP = {"offer", "offers", "service", "services", "short", "start", "review", "with", "from", "that", "this", "your", "their", "first", "team",
        "teams", "new", "the", "and", "for"}


def default_terms(name: str, offer_key: str | None) -> list[str]:
    """The words a candidate is searched by when nobody has set them: the linked offer's, else its name and its longer words."""
    o = offers.load()
    linked = (o["offers"].get(offer_key or "") or o["entry_offers"].get(offer_key or "") or {}).get("terms")
    if linked:
        return [str(t) for t in linked][:MAX_TERMS]
    words = [w for w in re.findall(r"[^\W\d_][\w-]*", name.lower()) if len(w) >= 6 and w not in STOP]
    return list(dict.fromkeys([" ".join(name.split()), *words]))[:MAX_TERMS]


def clean_terms(terms: list[str]) -> list[str]:
    out: list[str] = []
    for t in terms:
        t = " ".join(str(t).split())[:60]
        if len(t) >= 2 and t.lower() not in {x.lower() for x in out}:
            out.append(t)
    return out[:MAX_TERMS]


def matcher(terms: list[str]) -> re.Pattern[str] | None:
    parts = []
    for t in clean_terms(terms):
        body = r"[\s-]+".join(re.escape(w) for w in re.split(r"[\s-]+", t))
        parts.append(rf"\b{body}\b" if len(t) <= 4 else rf"\b{body}")
    return re.compile("|".join(parts), re.I) if parts else None


def snippet(text: str, rx: re.Pattern[str], width: int = 90) -> str | None:
    """The words around the first match, or None when the text does not match."""
    text = " ".join((text or "").split())
    m = rx.search(text)
    if not m:
        return None
    a, b = max(0, m.start() - width), min(len(text), m.end() + width)
    return ("…" if a else "") + text[a:b] + ("…" if b < len(text) else "")


# ------------------------------------------------------------------ the data, loaded once for every candidate on the page
def load(conn: Conn, p: Principal, today: date | None = None) -> dict[str, Any]:
    today = today or date.today()
    rows = qa(conn, "SELECT key, name, is_us, reference, profile FROM competitors WHERE retired_at IS NULL ORDER BY name")
    us_row = next((r for r in rows if r["is_us"]), None)
    comps = [{**r["profile"], "key": r["key"], "name": r["name"], "reference": r["reference"]} for r in rows if not r["is_us"]]
    us = {**(us_row["profile"] if us_row else {}), "key": "us", "name": us_row["name"] if us_row else "The Codest"}
    tiers = assign_tiers(comps, us) if comps else {}
    moves = qa(conn, "SELECT competitor_key, happened_on, move_type, headline, detail, source_url, grade FROM competitor_moves "
                     "WHERE status='confirmed' AND move_type = ANY(%s) AND left(happened_on, 4)::int >= %s ORDER BY happened_on DESC",
               (list(MOVE_TYPES), today.year - MOVE_YEARS))
    cases = qa(conn, "SELECT competitor_key, url, title, built, services, outcomes, client_industry, finance, "
                     "coalesce(published_on, make_date(year, 1, 1), read_at::date) AS dated FROM competitor_cases "
                     "WHERE status='read' AND coalesce(published_on, make_date(year, 1, 1), read_at::date) >= %s ORDER BY dated DESC",
               (date(today.year - CASE_YEARS, today.month, 1),))
    scope, args = org_scope_sql(p, "c.organization_id")
    answers = qa(conn, f"""
        SELECT a.conversation_id::text AS conversation_id, a.question_key, a.answer, a.quote, a.theme, a.tags, c.audience_group, c.held_at,
               c.organization_id::text AS org, o.display_name AS company, ({scope}) AS visible
        FROM research_answers a JOIN research_conversations c ON c.id = a.conversation_id LEFT JOIN organizations o ON o.id = c.organization_id
        WHERE c.status = 'held' ORDER BY c.held_at DESC NULLS LAST LIMIT 5000""", args)      # noqa: S608 - scope is built from fixed SQL
    manage = p.can("proof.manage")
    proofs = qa(conn, "SELECT id::text, title, service_tags, named_systems, approved_audience, client_name, effective_date FROM proof_assets "
                      "WHERE status='active' AND (approved_audience <> 'restricted' OR %s) ORDER BY effective_date DESC NULLS LAST", (manage,))
    return {"comps": comps, "tiers": tiers, "us": us, "moves": moves, "cases": cases, "answers": answers, "proofs": proofs, "manage": manage}


def _profile_hits(c: dict[str, Any], rx: re.Pattern[str]) -> list[dict[str, Any]]:
    src = (c.get("hero") or {}).get("source") or c.get("url")
    out = []
    fields = [("headline", [(c.get("hero") or {}).get("value")]), ("services", c.get("services")), ("models", c.get("models")),
              ("one_liner", [c.get("oneLiner")]), ("strengths", c.get("strengths"))]
    for field, values in fields:
        for v in values or []:
            s = snippet(str(v or ""), rx)
            if s:
                out.append({"kind": "profile", "field": field, "text": s, "url": src, "date": (c.get("hero") or {}).get("asOf")})
                break
    return out


def competitors(data: dict[str, Any], rx: re.Pattern[str]) -> list[dict[str, Any]]:
    by: dict[str, list[dict[str, Any]]] = {}
    for c in data["comps"]:
        by.setdefault(c["key"], []).extend(_profile_hits(c, rx))
    for m in data["moves"]:
        s = snippet(f"{m['headline']}. {m['detail'] or ''}", rx)
        if s:
            by.setdefault(m["competitor_key"], []).append({"kind": "move", "field": m["move_type"], "text": s, "url": m["source_url"],
                                                          "date": m["happened_on"], "grade": m["grade"]})
    for k in data["cases"]:
        s = snippet(" ".join([k["title"] or "", k["built"] or "", *k["services"], *k["outcomes"]]), rx)
        if s:
            by.setdefault(k["competitor_key"], []).append({"kind": "case", "field": k["client_industry"], "text": s, "url": k["url"],
                                                          "date": k["dated"].isoformat() if k["dated"] else None, "finance": k["finance"]})
    names = {c["key"]: c["name"] for c in data["comps"]}
    firms = [{"key": key, "name": names.get(key, key), "tier": data["tiers"].get(key, 2), "hits": len(hits), "cases": sum(h["kind"] == "case" for h in hits),
              "evidence": hits[:HITS_PER_FIRM]} for key, hits in by.items() if hits and key in names]
    firms.sort(key=lambda f: (f["tier"], -f["hits"], f["name"].lower()))
    return firms


def customers(data: dict[str, Any], rx: re.Pattern[str]) -> dict[str, Any]:
    hits = []
    for a in data["answers"]:
        if rx.search(" ".join([a["answer"] or "", a["quote"] or "", a["theme"] or ""])):
            hits.append(a)
    convs = {a["conversation_id"] for a in hits}
    tags = {t: len({a["conversation_id"] for a in hits if t in (a["tags"] or [])}) for t in CUSTOMER_TAGS}
    groups: dict[str, int] = {}
    for g, cid in {(a["audience_group"], a["conversation_id"]) for a in hits}:
        groups[g] = groups.get(g, 0) + 1
    shown = [a for a in hits if a["visible"]]
    shown.sort(key=lambda a: (not a["quote"], not (set(a["tags"] or []) & {"value_anchor", "pain"}), -(a["held_at"].timestamp() if a["held_at"] else 0)))
    quotes = [{"conversation_id": a["conversation_id"], "question_key": a["question_key"], "text": a["quote"] or snippet(a["answer"], rx, 140),
               "word_for_word": bool(a["quote"]), "tags": list(a["tags"] or []), "company": a["company"], "audience_group": a["audience_group"],
               "held_at": a["held_at"].isoformat() if a["held_at"] else None} for a in shown[:QUOTES]]
    return {"conversations": len(convs), "companies": len({a["org"] for a in hits if a["org"]}), "groups": groups, "tags": tags,
            "quotes": quotes, "hidden": len({a["conversation_id"] for a in hits if not a["visible"]})}


def ours(data: dict[str, Any], rx: re.Pattern[str]) -> dict[str, Any]:
    proofs = []
    for r in data["proofs"]:
        s = snippet(" · ".join([r["title"], *r["service_tags"], *r["named_systems"]]), rx)
        if s:
            cleared = r["approved_audience"] == "external_approved"
            proofs.append({"id": r["id"], "title": r["title"], "audience": r["approved_audience"], "cleared": cleared, "text": s,
                           "client_name": r["client_name"] if cleared or data["manage"] else None,
                           "effective_date": r["effective_date"].isoformat() if r["effective_date"] else None})
    us = data["us"]
    said = [s for v in [*(us.get("services") or []), *(us.get("models") or []), (us.get("hero") or {}).get("value")] if (s := snippet(str(v or ""), rx))]
    return {"proofs": proofs, "cleared": sum(p["cleared"] for p in proofs), "we_say": said[:3]}


def levels(cust: dict[str, Any], firms: list[dict[str, Any]], us: dict[str, Any]) -> dict[str, str]:
    t1 = sum(f["tier"] == 1 for f in firms)
    return {"customers": "strong" if cust["conversations"] >= STRONG_DEMAND else "some" if cust["conversations"] else "none",
            "competitors": "crowded" if len(firms) >= CROWDED or t1 >= 2 else "few" if firms else "none",
            "us": "proven" if us["cleared"] or len(us["proofs"]) >= 2 else "some" if us["proofs"] or us["we_say"] else "none"}


def verdict(lv: dict[str, str], team_usp: float | None, n_firms: int) -> dict[str, Any]:
    """Where the candidate sits on the three circles, and what to do next. Plain rules; every word of it is backed by a count above."""
    want, rival, can = lv["customers"] != "none", lv["competitors"] != "none", lv["us"] != "none"
    if want and can and lv["competitors"] == "crowded":
        key = "table_stakes"
    elif want and can:
        key = "usp_strong" if lv["customers"] == "strong" and lv["us"] == "proven" and not rival else "usp"
    elif want:
        key = "gap"
    elif can:
        key = "unasked"
    else:
        key = "unknown"
    todo = []
    if lv["customers"] != "strong":
        todo.append("ask_buyers")
    if lv["us"] != "proven":
        todo.append("add_proof")
    if lv["competitors"] == "crowded":
        todo.append("sharpen")
    warn = None
    if team_usp is not None and team_usp >= 4 and lv["competitors"] == "crowded":
        warn = "team_high_crowded"
    elif team_usp is not None and team_usp <= 2 and lv["competitors"] == "none" and want:
        warn = "team_low_open"
    return {"key": key, "todo": todo, "warn": warn, "team_usp": team_usp, "firms": n_firms}


def check(data: dict[str, Any], cand: dict[str, Any], team_usp: float | None = None) -> dict[str, Any]:
    own = list(cand.get("usp_terms") or [])
    terms = clean_terms(own) or default_terms(cand["name"], cand.get("offer_key"))
    rx = matcher(terms)
    if rx is None:      # pragma: no cover - a name always gives one term
        return {"terms": [], "custom_terms": False}
    firms, cust, us = competitors(data, rx), customers(data, rx), ours(data, rx)
    lv = levels(cust, firms, us)
    return {"terms": terms, "custom_terms": bool(clean_terms(own)), "tracked": len(data["comps"]), "levels": lv,
            "verdict": verdict(lv, team_usp, len(firms)), "customers": cust, "competitors": firms, "us": us}
