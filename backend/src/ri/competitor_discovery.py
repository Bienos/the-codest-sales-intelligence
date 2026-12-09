"""Competitor discovery, first slice (CI v3 Phase 5.1; docs/implementation/competitive-intelligence-v3-plan.md): firms we do not track yet,
found in what we already hold, checked for free, and promoted into the tracker by a person.

1. Harvest (database only). Three sources, strongest first:
   * ``supplier_edges``: a supplier named in a verified finding about one of our accounts, as an integrator, prime contractor or partner
     (product vendors are left out). Its website comes from its own company record when it has one.
   * ``vendor_intel``: suppliers that account vendor research classed as an engineering partner, a system integrator or a staffing firm, each
     with its quote and page. The website is the host of a page the supplier wrote itself (its own customer story or release), never a
     page by anyone else.
   * ``awards``: firms that won at least ``MIN_AWARDS`` relevant public IT contracts (a repeat supplier, not a one-off). Names only.
   Each firm is one candidate (its website's host when known, else its normalized name) with every place it was seen. A firm we already
   track (same host, or one of its names) is marked ``known`` and linked to it; our own firm is never a candidate.
2. Qualify (free, bounded). Up to ``QUALIFY_PER_RUN`` candidates with a website a run, oldest first: its homepage is read through the safe
   fetcher, outside any transaction, and its text is searched for what an IT engineering service provider says about itself (custom software,
   dedicated teams, nearshore, software house... in English, Polish and German) and for what a product vendor, recruiter or marketing agency
   says. The phrases found are kept as quotes. Two or more distinct service phrases and nothing pointing elsewhere: ``qualified``; one, or
   mixed: ``review``; none: ``rejected`` (looked at again after ``REVISIT_DAYS``; a person's rejection is never undone by this check). A site that does not answer is tried again later, and
   rejected as unreachable after ``MAX_ATTEMPTS``. A name without a website waits for a person to give its website.
3. Promote (a person). ``promote`` adds a candidate to the tracker (``competitors.add_competitor``, research pending), only while the
   universe is below ``RI_COMPETITOR_UNIVERSE_MAX`` (default 250, the plan's first stage after the 84 seeded firms). Nothing is promoted
   automatically in this slice.

Evidence and inference stay apart: a candidate says where it was seen and what its homepage says, nothing more. Unknown country or size stays
unknown. Switch: ``RI_COMPETITOR_DISCOVERY=off`` stops harvest and qualification (the check then reports ``skipped``).
"""
from __future__ import annotations

import html as htmllib
import os
import re
from datetime import datetime, timedelta
from typing import Any, Callable
from urllib.parse import urlparse

from .db import Conn, jb, q1, qa

MIN_AWARDS = 2
QUALIFY_PER_RUN = 20
REVISIT_DAYS = 180
RETRY_DAYS = 7
MAX_ATTEMPTS = 3
EXCERPT = 200
SUPPLIER_ROLES = ("si", "prime", "partner")
ROLE_WORDS = {"si": "systems integrator", "prime": "prime contractor", "partner": "partner"}   # how an excerpt names the role
INTEL_CATEGORIES = ("engineering_partner", "system_integrator", "staffing_msp")
SOURCES = ("supplier_edges", "vendor_intel", "awards", "manual")
ORIGINS = {"pl": "PL", "ua": "UA", "us": "US"}           # the tracker's origin codes; any other European host is EU (see origin_of)
EU_TLDS = {"de", "uk", "ie", "nl", "be", "fr", "es", "pt", "it", "at", "ch", "se", "no", "dk", "fi", "ee", "lv", "lt", "cz", "sk", "hu", "ro",
           "bg", "hr", "si", "rs", "gr", "lu", "eu"}

# What a firm selling IT engineering services says about itself, and what a firm selling something else says. Matched on the homepage text.
SERVICE = [
    ("custom software", r"\bcustom(?:[- ]built)? software\b"), ("software development services", r"\bsoftware development (?:services|company|partner)\b"),
    ("software house", r"\bsoftware house\b"), ("dedicated teams", r"\bdedicated (?:development |engineering |software )?teams?\b"),
    ("team augmentation", r"\b(?:team|staff) augmentation\b"), ("nearshore or offshore", r"\b(?:nearshor|offshor)(?:e|ing)\b"),
    ("outsourcing", r"\b(?:it|software) outsourcing\b|\boutsourcing (?:it|of software)\b"),
    ("engineering services", r"\b(?:software|product|digital) engineering (?:services|company|partner)\b"),
    ("build software for clients", r"\bwe (?:design and )?(?:build|develop|deliver) (?:custom |bespoke )?(?:software|applications|digital products)\b"),
    ("bespoke software", r"\bbespoke software\b"),
    ("tworzenie oprogramowania", r"\btworzeni\w* oprogramowania\b|\bfirma programistyczn\w*\b|\boprogramowani\w* na zam[óo]wienie\b"),
    ("outsourcing IT (PL)", r"\boutsourcing\w* (?:it|programist\w*|zespo[łl]\w*)\b"),
    ("Softwareentwicklung", r"\b(?:individual)?softwareentwicklung\b|\bindividualsoftware\b"),
]
OTHER = [
    ("product vendor", r"\b(?:start (?:your )?free trial|pricing plans?|per user per month|book a demo of our platform)\b"),
    ("recruitment agency", r"\b(?:recruitment agency|executive search|agencja rekrutacyjn\w*|personalvermittlung)\b"),
    ("marketing agency", r"\b(?:digital marketing agency|seo agency|advertising agency|agencja (?:marketingow|reklamow)\w*)\b"),
    ("reseller", r"\b(?:authori[sz]ed reseller|licen[cs]e reseller|value[- ]added reseller)\b"),
]


def enabled() -> bool:
    return os.environ.get("RI_COMPETITOR_DISCOVERY", "on").strip().lower() not in ("off", "0", "false", "no")


def universe_max() -> int:
    try:
        return max(0, int(os.environ.get("RI_COMPETITOR_UNIVERSE_MAX", "250")))
    except ValueError:
        return 250


def host_of(url: str | None) -> str | None:
    """The website's host, lower case, without ``www.``; None for anything that is not a public https/http address with a dot."""
    try:
        u = urlparse((url or "").strip())
    except ValueError:
        return None
    h = (u.hostname or "").lower().rstrip(".")
    if u.scheme not in ("http", "https") or not re.fullmatch(r"[a-z0-9.-]+\.[a-z]{2,}", h):
        return None
    return h[4:] if h.startswith("www.") else h


def origin_of(country: str | None, domain: str | None) -> str | None:
    """The tracker's origin code from a country code or the website's ending; None when neither says (a .com site from nowhere known)."""
    c = (country or "").strip().lower()
    if c in ("pl", "ua", "us"):
        return c.upper()
    if c in EU_TLDS or c == "gb":
        return "EU"
    tld = (domain or "").rsplit(".", 1)[-1]
    return ORIGINS.get(tld) or ("EU" if tld in EU_TLDS else None)


# ------------------------------------------------------------------ the universe we already have
def _tracked(conn: Conn) -> tuple[dict[str, str], dict[str, str], str | None]:
    """Hosts and name keys of every tracked firm (and ours), and our own key."""
    from .competitors import name_keys
    hosts: dict[str, str] = {}
    names: dict[str, str] = {}
    us = None
    for r in qa(conn, "SELECT key, name, is_us, profile FROM competitors WHERE retired_at IS NULL"):
        p = r["profile"] or {}
        if r["is_us"]:
            us = r["key"]
        if (h := host_of(p.get("url"))):
            hosts.setdefault(h, r["key"])
        for k in name_keys({"name": r["name"], "aliases": p.get("aliases") or []}):
            names.setdefault(k, r["key"])
    return hosts, names, us


def _known(hosts: dict[str, str], names: dict[str, str], name: str, domain: str | None) -> str | None:
    from .competitors import match_name
    if domain and domain in hosts:
        return hosts[domain]
    return match_name(names, name)


# ------------------------------------------------------------------ harvest
def _sightings(conn: Conn) -> list[dict[str, Any]]:
    """Every place a possible competitor was seen, from what we hold."""
    out: list[dict[str, Any]] = []
    for r in qa(conn, "SELECT se.id, se.supplier_name, se.supplier_role, se.scope_text, o.canonical_domain, b.display_name AS buyer "
                      "FROM supplier_edges se JOIN organizations b ON b.id = se.buyer_org_id LEFT JOIN organizations o ON o.id = se.supplier_org_id "
                      "WHERE se.supplier_role = ANY(%s)", (list(SUPPLIER_ROLES),)):
        out.append({"source": "supplier_edges", "ref": str(r["id"]), "name": r["supplier_name"], "domain": host_of(f"https://{r['canonical_domain']}") if r["canonical_domain"] else None,
                    "country": None, "url": None, "excerpt": _clip(f"{ROLE_WORDS.get(r['supplier_role'], r['supplier_role'])} at {r['buyer']}" + (f": {r['scope_text']}" if r["scope_text"] else ""))})
    for r in qa(conn, "SELECT DISTINCT ON (organization_id) id, organization_id, content FROM account_vendor_intel "
                      "WHERE status='done' AND content IS NOT NULL ORDER BY organization_id, finished_at DESC NULLS LAST"):
        for v in (r["content"] or {}).get("vendors") or []:
            if not isinstance(v, dict) or v.get("category") not in INTEL_CATEGORIES or not (v.get("name") or "").strip():
                continue
            ev = [e for e in v.get("evidence") or [] if isinstance(e, dict)]
            own = next((e for e in ev if e.get("by") == "vendor" and host_of(e.get("source_url"))), None)
            first = own or next((e for e in ev if e.get("source_url")), None) or {}
            out.append({"source": "vendor_intel", "ref": f"{r['id']}:{v['name'].strip().lower()[:80]}", "name": v["name"].strip(),
                        "domain": host_of(own.get("source_url")) if own else None, "country": None, "url": first.get("source_url"),
                        "excerpt": _clip(first.get("quote") or v.get("role") or v.get("category"))})
    for r in qa(conn, "SELECT w AS name, count(*) AS n, max(winner_country) AS country, max(awarded_on) AS last, "
                      "(array_agg(notice_id ORDER BY awarded_on DESC NULLS LAST))[1] AS notice, (array_agg(official_url ORDER BY awarded_on DESC NULLS LAST))[1] AS url "
                      "FROM awarded_contracts, unnest(winners) AS w WHERE relevant GROUP BY w HAVING count(*) >= %s", (MIN_AWARDS,)):
        out.append({"source": "awards", "ref": r["notice"], "name": r["name"], "domain": None, "country": r["country"], "url": r["url"],
                    "excerpt": _clip(f"won {r['n']} relevant public IT contracts, the last on {r['last']}")})
    return out


def _clip(s: Any) -> str | None:
    t = " ".join(str(s or "").split())
    return (t[: EXCERPT - 1] + "…" if len(t) > EXCERPT else t) or None


def _upsert(conn: Conn, s: dict[str, Any], now: datetime, hosts: dict[str, str], names: dict[str, str], us: str | None) -> str:
    """Record one sighting; returns 'new' (a firm seen for the first time), 'seen' or 'skipped'."""
    from .research.vendor_intel import name_key
    name = " ".join(str(s["name"]).split())[:200]
    key = name_key(name)
    if len(name) < 2 or len(key) < 2:
        return "skipped"
    known = _known(hosts, names, name, s["domain"])
    if known and known == us:
        return "skipped"                                                     # ourselves
    row = q1(conn, "SELECT id, domain, status FROM competitor_candidates WHERE domain=%s", (s["domain"],)) if s["domain"] else None
    row = row or q1(conn, "SELECT id, domain, status FROM competitor_candidates WHERE name_key=%s ORDER BY domain IS NULL DESC, id LIMIT 1", (key,))
    fresh = row is None
    if fresh:
        row = q1(conn, "INSERT INTO competitor_candidates(name, name_key, domain, country, status, competitor_key, reason, first_seen_at, last_seen_at) "
                       "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id, domain, status",
                 (name, key, s["domain"], s["country"], "known" if known else "new", known, None if known or s["domain"] else "no_website", now, now))
    else:
        sets, args = ["last_seen_at = greatest(last_seen_at, %s)"], [now]
        if s["domain"] and not row["domain"] and not q1(conn, "SELECT 1 AS x FROM competitor_candidates WHERE domain=%s", (s["domain"],)):
            sets.append("domain = %s, reason = CASE WHEN reason = 'no_website' THEN NULL ELSE reason END")
            args.append(s["domain"])
        if s["country"]:
            sets.append("country = coalesce(country, %s)")
            args.append(s["country"])
        if known and row["status"] not in ("promoted", "known"):
            sets.append("status = 'known', competitor_key = %s")
            args.append(known)
        conn.execute(f"UPDATE competitor_candidates SET {', '.join(sets)} WHERE id = %s", (*args, row["id"]))     # noqa: S608 (fixed text)
    assert row is not None
    conn.execute("INSERT INTO competitor_candidate_sightings(candidate_id, source, source_ref, url, excerpt, seen_at) VALUES (%s,%s,%s,%s,%s,%s) "
                 "ON CONFLICT (candidate_id, source, source_ref) DO NOTHING", (row["id"], s["source"], s["ref"], s["url"], s["excerpt"], now))
    return "new" if fresh else "seen"


def harvest(conn: Conn, now: datetime) -> dict[str, int]:
    hosts, names, us = _tracked(conn)
    out = {"sightings": 0, "new": 0, "seen": 0, "skipped": 0}
    for s in _sightings(conn):
        out["sightings"] += 1
        out[_upsert(conn, s, now, hosts, names, us)] += 1
    return out


# ------------------------------------------------------------------ qualify
def page_text(html: str) -> str:
    """Visible text of a page: scripts, styles and tags removed, entities decoded, whitespace collapsed. Remote markup is data, never code."""
    t = re.sub(r"(?is)<(script|style|noscript|svg|template)\b.*?</\1\s*>", " ", html[:2_000_000])
    title = " ".join(re.findall(r"(?is)<title[^>]*>(.*?)</title>", t)[:1])
    meta = " ".join(re.findall(r'(?is)<meta[^>]+name=["\']description["\'][^>]+content=["\']([^"\']*)', t)[:1])
    t = re.sub(r"(?s)<[^>]+>", " ", t)
    parts = [" ".join(htmllib.unescape(x).split()) for x in (title, meta, t)]
    return ". ".join(x for x in parts if x)


def read_page(text: str) -> dict[str, Any]:
    """The service and other phrases on a page, each with one quote around it."""
    low = text.lower()

    def found(rules: list[tuple[str, str]]) -> list[dict[str, str]]:
        hits = []
        for label, rx in rules:
            m = re.search(rx, low)
            if m:
                a, b = max(0, m.start() - 80), min(len(text), m.end() + 80)
                hits.append({"label": label, "quote": _clip(text[a:b]) or ""})
        return hits
    service, other = found(SERVICE), found(OTHER)
    verdict = ("qualified" if len(service) >= 2 and not other else "review" if service else "rejected")
    return {"verdict": verdict, "service": service, "other": other, "reason": None if service else ("other_business" if other else "no_services_evidence")}


def qualify(conn: Conn, fetch: Callable[[str], str], now: datetime, limit: int = QUALIFY_PER_RUN) -> dict[str, int]:
    """Read the homepage of the candidates due a check (oldest first). ``fetch`` is the guarded fetcher: it commits before each network call."""
    due = qa(conn, "SELECT id, domain FROM competitor_candidates WHERE domain IS NOT NULL AND ("
                   " (status = 'new' AND (revisit_at IS NULL OR revisit_at <= %s)) OR (status = 'rejected' AND revisit_at <= %s AND reason <> 'unreachable' AND decided_by IS NULL))"
                   " ORDER BY checked_at NULLS FIRST, first_seen_at, id LIMIT %s", (now, now, limit))
    out = {"checked": 0, "qualified": 0, "review": 0, "rejected": 0, "unreachable": 0}
    for c in due:
        url = f"https://{c['domain']}/"
        try:
            text = page_text(fetch(url))
        except Exception as exc:  # noqa: BLE001  (one site that does not answer never stops the others)
            r = conn.execute("UPDATE competitor_candidates SET attempts = attempts + 1, checked_at = %s, "
                             "status = CASE WHEN attempts + 1 >= %s THEN 'rejected' ELSE status END, "
                             "reason = CASE WHEN attempts + 1 >= %s THEN 'unreachable' ELSE 'not_answering' END, revisit_at = %s, "
                             "check_result = %s WHERE id = %s AND status IN ('new','rejected') RETURNING status",
                             (now, MAX_ATTEMPTS, MAX_ATTEMPTS, now + timedelta(days=RETRY_DAYS), jb({"url": url, "error": type(exc).__name__}), c["id"])).fetchone()
            out["checked"] += 1
            if r and r["status"] == "rejected":
                out["unreachable"] += 1
            continue
        got = read_page(text)
        revisit = now + timedelta(days=REVISIT_DAYS) if got["verdict"] == "rejected" else None
        conn.execute("UPDATE competitor_candidates SET status = %s, reason = %s, revisit_at = %s, checked_at = %s, attempts = 0, check_result = %s "
                     "WHERE id = %s AND status IN ('new','rejected')",                    # a person's decision made meanwhile is never overwritten
                     (got["verdict"], got["reason"], revisit, now, jb({"url": url, "service": got["service"], "other": got["other"]}), c["id"]))
        out["checked"] += 1
        out[got["verdict"]] += 1
    return out


def run(conn: Conn, fetch: Callable[[str], str], now: datetime) -> dict[str, Any]:
    """The daily ``discovery`` check: harvest (database), then qualify a bounded batch (network, outside transactions)."""
    if not enabled():
        return {"skipped": "off"}
    h = harvest(conn, now)
    conn.commit()
    q = qualify(conn, fetch, now)
    return {"sightings": h["sightings"], "new_candidates": h["new"], **{f"pages_{k}": v for k, v in q.items()}}


# ------------------------------------------------------------------ people decide
class Refused(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status, self.message = status, message


def universe(conn: Conn) -> int:
    return int((q1(conn, "SELECT count(*) AS n FROM competitors WHERE retired_at IS NULL AND NOT is_us") or {}).get("n") or 0)


def _key_for(conn: Conn, name: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:56] or "firm"
    key, n = base, 1
    while q1(conn, "SELECT 1 AS x FROM competitors WHERE key=%s", (key,)):
        n += 1
        key = f"{base}-{n}"
    return key


def promote(conn: Conn, cid: int, *, actor: str, origin: str | None = None, name: str | None = None) -> dict[str, Any]:
    from .competitors import add_competitor
    c = q1(conn, "SELECT * FROM competitor_candidates WHERE id=%s FOR UPDATE", (cid,))
    if not c:
        raise Refused(404, "no such candidate")
    if c["status"] in ("promoted", "known"):
        raise Refused(409, "this firm is already tracked")
    if not c["domain"]:
        raise Refused(422, "add the firm's website first")
    hosts, names, _ = _tracked(conn)
    if (k := _known(hosts, names, name or c["name"], c["domain"])):
        conn.execute("UPDATE competitor_candidates SET status='known', competitor_key=%s WHERE id=%s", (k, cid))
        raise Refused(409, "this firm is already tracked")
    cap = universe_max()
    if universe(conn) >= cap:
        raise Refused(409, f"the tracker holds its current limit of {cap} firms (RI_COMPETITOR_UNIVERSE_MAX)")
    org = origin or origin_of(c["country"], c["domain"])
    if org not in ("PL", "UA", "EU", "US"):
        raise Refused(422, "say where the firm is from (PL, UA, EU or US)")
    shown = " ".join((name or c["name"]).split())[:120]
    key = _key_for(conn, shown)
    add_competitor(conn, key=key, name=shown, origin=org, url=f"https://{c['domain']}/", actor=actor)
    conn.execute("UPDATE competitor_candidates SET status='promoted', competitor_key=%s, decided_by=%s, decided_at=now(), reason=NULL WHERE id=%s",
                 (key, actor, cid))
    return {"key": key, "name": shown, "origin": org}


def decide(conn: Conn, cid: int, *, action: str, actor: str, reason: str | None = None, website: str | None = None) -> dict[str, Any]:
    """reject (with a reason; looked at again after REVISIT_DAYS), review (keep for a person), website (set the website, then it is checked)."""
    c = q1(conn, "SELECT id, status, domain FROM competitor_candidates WHERE id=%s FOR UPDATE", (cid,))
    if not c:
        raise Refused(404, "no such candidate")
    if c["status"] in ("promoted", "known"):
        raise Refused(409, "this firm is already tracked")
    if action == "reject":
        if not reason or len(reason.strip()) < 3:
            raise Refused(422, "say why")
        conn.execute("UPDATE competitor_candidates SET status='rejected', reason=%s, revisit_at=now() + make_interval(days => %s), decided_by=%s, decided_at=now() "
                     "WHERE id=%s", (reason.strip()[:300], REVISIT_DAYS, actor, cid))
    elif action == "website":
        h = host_of(website)
        if not h:
            raise Refused(422, "give the firm's website, e.g. https://example.com")
        other = q1(conn, "SELECT id FROM competitor_candidates WHERE domain=%s AND id<>%s", (h, cid))
        if other:
            raise Refused(409, f"another candidate has this website (#{other['id']})")
        conn.execute("UPDATE competitor_candidates SET domain=%s, status='new', reason=NULL, revisit_at=NULL, attempts=0, decided_by=%s, decided_at=now() "
                     "WHERE id=%s", (h, actor, cid))
    else:
        raise Refused(422, "unknown action")
    return {"ok": True}


# ------------------------------------------------------------------ the review list
def listing(conn: Conn, *, status: str | None, limit: int = 100, offset: int = 0) -> dict[str, Any]:
    counts = {r["status"]: int(r["n"]) for r in qa(conn, "SELECT status, count(*) AS n FROM competitor_candidates GROUP BY status")}
    rows = qa(conn, "SELECT c.*, (SELECT count(*) FROM competitor_candidate_sightings s WHERE s.candidate_id=c.id) AS seen, "
                    "(SELECT array_agg(DISTINCT s.source) FROM competitor_candidate_sightings s WHERE s.candidate_id=c.id) AS sources "
                    "FROM competitor_candidates c WHERE (%s::text IS NULL OR c.status=%s) "
                    "ORDER BY CASE c.status WHEN 'qualified' THEN 0 WHEN 'review' THEN 1 WHEN 'new' THEN 2 ELSE 3 END, "
                    "(SELECT count(*) FROM competitor_candidate_sightings s WHERE s.candidate_id=c.id) DESC, c.id LIMIT %s OFFSET %s",
              (status, status, limit, offset))
    ids = [r["id"] for r in rows]
    sights: dict[int, list[dict[str, Any]]] = {}
    for s in qa(conn, "SELECT candidate_id, source, url, excerpt, seen_at FROM (SELECT *, row_number() OVER (PARTITION BY candidate_id ORDER BY seen_at DESC, id DESC) AS rn "
                      "FROM competitor_candidate_sightings WHERE candidate_id = ANY(%s)) x WHERE rn <= 3", (ids,)):
        sights.setdefault(s["candidate_id"], []).append({"source": s["source"], "url": s["url"], "excerpt": s["excerpt"], "seenAt": s["seen_at"].isoformat()})
    items = [{"id": r["id"], "name": r["name"], "domain": r["domain"], "country": r["country"], "status": r["status"], "reason": r["reason"],
              "origin": origin_of(r["country"], r["domain"]), "competitorKey": r["competitor_key"], "seen": int(r["seen"]), "sources": sorted(r["sources"] or []),
              "sightings": sights.get(r["id"], []), "check": r["check_result"], "checkedAt": r["checked_at"].isoformat() if r["checked_at"] else None,
              "revisitAt": r["revisit_at"].isoformat() if r["revisit_at"] else None, "decidedBy": r["decided_by"],
              "firstSeenAt": r["first_seen_at"].isoformat()} for r in rows]
    return {"counts": counts, "total": sum(counts.get(s, 0) for s in ([status] if status else counts)), "items": items,
            "universe": {"tracked": universe(conn), "max": universe_max()}, "enabled": enabled()}


def yield_by_source(conn: Conn) -> list[dict[str, Any]]:
    """Per source: how many firms it found, how many it found first, and what became of them."""
    rows = qa(conn, "SELECT s.source, count(DISTINCT c.id) AS firms, "
                    "count(DISTINCT c.id) FILTER (WHERE s.seen_at = (SELECT min(x.seen_at) FROM competitor_candidate_sightings x WHERE x.candidate_id=c.id)) AS first_found, "
                    "count(DISTINCT c.id) FILTER (WHERE c.status='qualified') AS qualified, count(DISTINCT c.id) FILTER (WHERE c.status='review') AS review, "
                    "count(DISTINCT c.id) FILTER (WHERE c.status='rejected') AS rejected, count(DISTINCT c.id) FILTER (WHERE c.status='promoted') AS promoted, "
                    "count(DISTINCT c.id) FILTER (WHERE c.status='known') AS known, count(DISTINCT c.id) FILTER (WHERE c.domain IS NULL) AS no_website "
                    "FROM competitor_candidate_sightings s JOIN competitor_candidates c ON c.id = s.candidate_id GROUP BY s.source ORDER BY s.source")
    return [{k: (int(v) if isinstance(v, int) else v) for k, v in r.items()} for r in rows]
