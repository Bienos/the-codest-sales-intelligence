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

4. Search (paid, off until the owner gives it a budget; Phase 5.2). A fixed matrix of query families (service x delivery country in English,
   plus Polish and German local-language queries) is asked through Exa in its low-cost ``lite`` mode with ``category: company``, a few
   queries a day, never-asked and least-covered countries first. Each query is a row in ``competitor_discovery_queries`` keyed by a
   fingerprint of what is sent, with its runs, result count, new firms and cost; a query that found nothing new is asked half as often
   (30 days doubling to 180). Every company site found becomes a candidate (source ``search``) and goes through the same free homepage
   check; directories, social networks and job boards are excluded. The lane has its own monthly cap (``exa`` / ``competitor_discovery``,
   set from ``RI_COMPETITOR_DISCOVERY_SEARCH_USD``, default 0 = off) inside the shared Exa cap, so it can never use the sales research
   budget. The query's country is where we looked, not where the firm is: a candidate's country stays unknown until its website says.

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
SOURCES = ("supplier_edges", "vendor_intel", "awards", "manual", "search")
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


def run(conn: Conn, fetch: Callable[[str], str], now: datetime, search: Search | None = None) -> dict[str, Any]:
    """The daily ``discovery`` check: harvest (database), search (paid lane, when it has a budget), then qualify a bounded batch.
    Every network call happens outside a transaction (``fetch`` and ``search`` are the guarded callers)."""
    if not enabled():
        return {"skipped": "off"}
    h = harvest(conn, now)
    conn.commit()
    w = search_new(conn, search, now)
    conn.commit()
    q = qualify(conn, fetch, now)
    return {"sightings": h["sightings"], "new_candidates": h["new"], **w, **{f"pages_{k}": v for k, v in q.items()}}


# ------------------------------------------------------------------ search (paid lane)
Search = Callable[[str, dict[str, Any]], list[dict[str, Any]]]
LANE = ("exa", "competitor_discovery")             # provider_budgets (provider, kind); the period is the month
SEARCH_EST = 0.02                                  # reservation per query; Exa's lite search with short text bills $0.007-0.015, settled to what it reports
TTL_DAYS, TTL_MAX = 30, 180
COUNTRIES = (("PL", "Poland", "pl"), ("UA", "Ukraine", "ua"), ("RO", "Romania", "ro"), ("CZ", "Czechia", "cz"), ("PT", "Portugal", "pt"),
             ("ES", "Spain", "es"), ("LT", "Lithuania", "lt"), ("BG", "Bulgaria", "bg"), ("HR", "Croatia", "hr"), ("RS", "Serbia", "rs"),
             ("HU", "Hungary", "hu"), ("DE", "Germany", "de"))
FAMILIES = {   # templates, not claims; {country} is where we look
    "custom_software": "software house in {country} building custom software for foreign clients",
    "dedicated_teams": "{country} software development company providing dedicated development teams and team augmentation",
    "banking_payments": "independent software engineering consultancy in {country} delivering projects for banks and payments companies",
    "data_ai": "data engineering and AI implementation services company in {country}",
}
LOCAL = (   # local-language synonyms (family, country code, query)
    ("local_pl", "PL", "software house tworzenie oprogramowania na zamówienie dla klientów zagranicznych"),
    ("local_pl", "PL", "firma programistyczna outsourcing zespołów IT bankowość płatności"),
    ("local_de", "DE", "IT Dienstleister Individualsoftware Entwicklung Nearshore für Banken"),
    ("local_de", "DE", "Softwareentwicklung Dienstleister Nearshoring Teams Osteuropa"),
)
NOT_FIRMS = ("clutch.co", "goodfirms.co", "themanifest.com", "designrush.com", "sortlist.com", "techbehemoths.com", "upwork.com", "toptal.com",
             "linkedin.com", "facebook.com", "instagram.com", "x.com", "twitter.com", "youtube.com", "wikipedia.org", "crunchbase.com",
             "glassdoor.com", "indeed.com", "justjoin.it", "nofluffjobs.com", "pracuj.pl", "medium.com", "github.com", "g2.com", "gartner.com",
             "f6s.com", "zoominfo.com", "dnb.com", "owler.com", "rocketreach.co", "builtin.com", "ensun.io", "softwareworld.co")   # directories, networks, job boards


def search_cap_usd() -> float:
    try:
        return max(0.0, float(os.environ.get("RI_COMPETITOR_DISCOVERY_SEARCH_USD", "0") or 0))
    except ValueError:
        return 0.0


def searches_per_run() -> int:
    try:
        return max(0, min(20, int(os.environ.get("RI_COMPETITOR_DISCOVERY_SEARCHES", "3"))))
    except ValueError:
        return 3


def body_for(query: str) -> dict[str, Any]:
    """What is sent to Exa (checked against its search reference, Dec 2026): ``lite`` is its low-cost mode; ``category: company`` returns
    company sites and allows no date filters; ``excludeDomains`` keeps directories out; a short text is enough to name the firm."""
    return {"query": query, "type": "lite", "category": "company", "numResults": 10, "excludeDomains": list(NOT_FIRMS),
            "contents": {"text": {"maxCharacters": 300}}}


def fingerprint(body: dict[str, Any]) -> str:
    import hashlib
    import json
    return hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


def matrix() -> list[dict[str, Any]]:
    out = [{"family": fam, "cell": {"country": code}, "query": t.format(country=name)} for fam, t in FAMILIES.items() for code, name, _ in COUNTRIES]
    out += [{"family": fam, "cell": {"country": code, "language": fam[-2:]}, "query": q} for fam, code, q in LOCAL]
    for m in out:
        m["body"] = body_for(m["query"])
        m["fingerprint"] = fingerprint(m["body"])
    return out


def sync_queries(conn: Conn) -> None:
    """The matrix in code is the source of truth: new queries are added, ones no longer in it retired (their history kept)."""
    m = matrix()
    for q in m:
        conn.execute("INSERT INTO competitor_discovery_queries(fingerprint, family, cell, query, params) VALUES (%s,%s,%s,%s,%s) "
                     "ON CONFLICT (fingerprint) DO UPDATE SET retired_at = NULL WHERE competitor_discovery_queries.retired_at IS NOT NULL",
                     (q["fingerprint"], q["family"], jb(q["cell"]), q["query"], jb({k: v for k, v in q["body"].items() if k != "query"})))
    conn.execute("UPDATE competitor_discovery_queries SET retired_at = now() WHERE retired_at IS NULL AND NOT (fingerprint = ANY(%s))",
                 ([q["fingerprint"] for q in m],))


def lane(conn: Conn, now: datetime, *, apply: bool = False) -> dict[str, Any]:
    """This month's discovery search budget: the cap the owner set (``RI_COMPETITOR_DISCOVERY_SEARCH_USD``) and what is spent or held.
    Only the daily check writes the cap (``apply``); the review page only reads."""
    from . import budget
    period = now.strftime("%Y-%m")
    cap = search_cap_usd()
    if apply and cap > 0:
        budget.set_cap(conn, LANE[0], LANE[1], period, cap, "usd")
    r = q1(conn, "SELECT reserved, spent FROM provider_budgets WHERE provider=%s AND kind=%s AND period=%s", (*LANE, period))
    return {"period": period, "cap": cap, "spent": float(r["spent"]) if r else 0.0, "reserved": float(r["reserved"]) if r else 0.0, "on": cap > 0}


def _coverage(conn: Conn) -> dict[str, int]:
    """Firms we already know per country ending (tracked or candidates): the least covered countries are searched first."""
    hosts = [h for h in _tracked(conn)[0]] + [r["domain"] for r in qa(conn, "SELECT domain FROM competitor_candidates WHERE domain IS NOT NULL")]
    out = {code: 0 for code, _, _ in COUNTRIES}
    for code, _, tld in COUNTRIES:
        out[code] = sum(1 for h in hosts if h.endswith("." + tld))
    return out


def _due(conn: Conn, now: datetime, n: int) -> list[dict[str, Any]]:
    rows = qa(conn, "SELECT * FROM competitor_discovery_queries WHERE retired_at IS NULL AND (next_due_at IS NULL OR next_due_at <= %s)", (now,))
    cov = _coverage(conn)
    rows.sort(key=lambda r: (r["last_run_at"] is not None, cov.get((r["cell"] or {}).get("country"), 0), r["last_run_at"] or now, r["family"], r["fingerprint"]))
    picked: list[dict[str, Any]] = []
    for r in rows:                                   # one query per family first, so a run is not spent on one family
        if len(picked) < n and r["family"] not in {p["family"] for p in picked}:
            picked.append(r)
    picked += [r for r in rows if r not in picked][: n - len(picked)]
    return picked


def _firm_name(title: str | None, host: str) -> str:
    """The firm's name from the page title ("Acme | Custom software" -> "Acme"), else from its website."""
    first = re.split(r"\s+[|–—·:-]\s+|\s*\|\s*", title or "")[0].strip()
    if 2 <= len(first) <= 80 and first.lower() not in ("home", "homepage", "strona główna", "startseite", "welcome"):
        return first
    label = host.split(".")[0]
    return label[:1].upper() + label[1:]


def search_new(conn: Conn, search: Search | None, now: datetime) -> dict[str, Any]:
    """Ask the due queries (a few a run) and record each company site found as a candidate sighting. Off without a search client or a budget."""
    from . import budget
    from .competitor_watch import stops_search
    if search is None:
        return {"search": "no_client"}
    sync_queries(conn)
    ln = lane(conn, now, apply=True)
    conn.commit()
    if not ln["on"]:
        return {"search": "off"}
    hosts, names, us = _tracked(conn)
    out: dict[str, Any] = {"searches": 0, "search_results": 0, "search_new": 0}
    for q in _due(conn, now, searches_per_run()):
        key = f"cdq:{q['fingerprint']}:{now.date().isoformat()}"
        try:
            if not budget.reserve(conn, *LANE, ln["period"], SEARCH_EST, key=key, ref_type="discovery_query", ref_id=q["fingerprint"],
                                  purpose="competitor discovery search"):
                continue                                                # this query already ran today (a retried job)
        except Exception as exc:  # noqa: BLE001  (BudgetExceeded: the lane's month is used up)
            conn.commit()
            out["search_stopped"] = type(exc).__name__
            break
        conn.commit()
        body = {"query": q["query"], **(q["params"] or {})}
        try:
            pages = search(f"competitor_discovery:{q['fingerprint']}", body)
        except Exception as exc:  # noqa: BLE001
            budget.release(conn, *LANE, ln["period"], SEARCH_EST, key=key)
            if stops_search(exc):                                   # shared Exa cap, billing, key or rate limit: stop for today
                conn.commit()
                out["search_stopped"] = type(exc).__name__
                break
            conn.execute("UPDATE competitor_discovery_queries SET last_error=%s, next_due_at=%s WHERE fingerprint=%s",
                         (type(exc).__name__[:120], now + timedelta(days=RETRY_DAYS), q["fingerprint"]))
            conn.commit()
            continue
        cost = _last_cost(conn, q["fingerprint"])
        budget.settle(conn, *LANE, ln["period"], SEARCH_EST, cost if cost is not None else SEARCH_EST, key=key)
        new = kept = 0
        seen: set[str] = set()
        for p in pages:
            h = host_of(p.get("url"))
            if not h or h in seen or any(h == d or h.endswith("." + d) for d in NOT_FIRMS):
                continue
            seen.add(h)
            kept += 1
            name = _firm_name(p.get("title"), h)
            tracked_already = _known(hosts, names, name, h) is not None
            got = _upsert(conn, {"source": "search", "ref": q["fingerprint"], "name": name, "domain": h, "country": None,
                                 "url": p["url"], "excerpt": _clip(f"search “{q['query']}”: {p.get('title') or h}")}, now, hosts, names, us)
            new += got == "new" and not tracked_already        # a firm we already track is not a new find
        ttl = TTL_DAYS if new else min(TTL_MAX, int(q["ttl_days"]) * 2 if q["runs"] else TTL_DAYS * 2)
        conn.execute("UPDATE competitor_discovery_queries SET runs = runs + 1, last_run_at=%s, ttl_days=%s, next_due_at=%s, last_results=%s, last_new=%s, "
                     "last_cost_usd=%s, last_error=NULL WHERE fingerprint=%s",
                     (now, ttl, now + timedelta(days=ttl), kept, new, cost, q["fingerprint"]))
        conn.commit()
        out["searches"] += 1
        out["search_results"] += kept
        out["search_new"] += new
    return out


def _last_cost(conn: Conn, fp: str) -> float | None:
    """What the search provider (Exa, or Claude web search) reported for this query's latest search (provider_usage, written by the searcher); None when it reported nothing."""
    r = q1(conn, "SELECT cost_usd FROM provider_usage WHERE provider IN ('exa','claude_search') AND operation='competitor_discovery' AND detail->>'purpose' = %s "
                 "AND status='ok' ORDER BY id DESC LIMIT 1", (f"competitor_discovery:{fp}",))
    return float(r["cost_usd"]) if r and r["cost_usd"] is not None else None


def query_yield(conn: Conn) -> list[dict[str, Any]]:
    """Per query family: queries, runs, results, firms it found first, and what became of them; with the spend."""
    rows = qa(conn, "SELECT q.family, count(*) FILTER (WHERE q.retired_at IS NULL) AS queries, sum(q.runs) AS runs, count(*) FILTER (WHERE q.runs > 0) AS asked, "
                    "max(q.last_run_at) AS last_run_at, sum(coalesce(q.last_cost_usd, 0)) AS last_cost, "
                    "(SELECT count(DISTINCT s.candidate_id) FROM competitor_candidate_sightings s JOIN competitor_discovery_queries x ON x.fingerprint = s.source_ref "
                    " WHERE s.source='search' AND x.family = q.family) AS firms, "
                    "(SELECT count(DISTINCT c.id) FROM competitor_candidate_sightings s JOIN competitor_discovery_queries x ON x.fingerprint = s.source_ref "
                    " JOIN competitor_candidates c ON c.id = s.candidate_id WHERE s.source='search' AND x.family = q.family AND c.status IN ('qualified','promoted')) AS useful, "
                    "(SELECT count(DISTINCT c.id) FROM competitor_candidate_sightings s JOIN competitor_discovery_queries x ON x.fingerprint = s.source_ref "
                    " JOIN competitor_candidates c ON c.id = s.candidate_id WHERE s.source='search' AND x.family = q.family AND c.status = 'known') AS known "
                    "FROM competitor_discovery_queries q GROUP BY q.family ORDER BY q.family")
    return [{"family": r["family"], "queries": int(r["queries"]), "asked": int(r["asked"]), "runs": int(r["runs"] or 0), "firms": int(r["firms"]),
             "useful": int(r["useful"]), "known": int(r["known"]), "lastRunAt": r["last_run_at"].isoformat() if r["last_run_at"] else None} for r in rows]


def search_summary(conn: Conn, now: datetime) -> dict[str, Any]:
    ln = lane(conn, now)
    spent = q1(conn, "SELECT count(*) AS n FROM budget_ledger WHERE provider=%s AND kind=%s AND period=%s AND entry='settle'", (*LANE, ln["period"])) or {}
    return {**ln, "searchesThisMonth": int(spent.get("n") or 0), "perRun": searches_per_run(), "families": query_yield(conn)}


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


# ------------------------------------------------------------------ recall
RECALL_LANES = ("awards", "supplier_edges", "vendor_intel", "search")    # automatic lanes; a person's own additions do not count as found
RECALL_MISSED = 25


def recall(conn: Conn) -> dict[str, Any]:
    """How much of a known market discovery finds by itself. The reference sample is the tracker as people built it: every firm we track,
    except the ones discovery itself added (counting those would flatter it). A tracked firm counts as found by a lane when that lane saw
    it. A lane that has never produced a sighting is "not measured", never 0%. The sample leans to well-known firms, so the share is an upper
    bound for small ones."""
    ref = qa(conn, "SELECT c.key, c.name, c.origin, rm.tier FROM competitors c LEFT JOIN competitor_read_model rm ON rm.competitor_key = c.key "
                   "WHERE c.retired_at IS NULL AND NOT c.is_us AND NOT EXISTS (SELECT 1 FROM competitor_candidates p "
                   "WHERE p.competitor_key = c.key AND p.status = 'promoted') ORDER BY rm.tier NULLS LAST, lower(c.name) COLLATE \"C\", c.key")
    seen: dict[str, set[str]] = {}
    for r in qa(conn, "SELECT DISTINCT c.competitor_key AS key, s.source FROM competitor_candidates c "
                      "JOIN competitor_candidate_sightings s ON s.candidate_id = c.id WHERE c.competitor_key IS NOT NULL AND s.source = ANY(%s)",
                (list(RECALL_LANES),)):
        seen.setdefault(r["key"], set()).add(r["source"])
    active = {r["source"] for r in qa(conn, "SELECT DISTINCT source FROM competitor_candidate_sightings WHERE source = ANY(%s)", (list(RECALL_LANES),))}
    if q1(conn, "SELECT 1 AS x FROM competitor_discovery_queries WHERE runs > 0 LIMIT 1"):
        active.add("search")                                  # asked at least once, even if every answer was already known
    keys = {r["key"] for r in ref}
    found = {k for k in keys if seen.get(k)}

    def split(col: str) -> list[dict[str, Any]]:
        out: dict[Any, dict[str, Any]] = {}
        for r in ref:
            g = out.setdefault(r[col], {col: r[col], "reference": 0, "found": 0})
            g["reference"] += 1
            g["found"] += r["key"] in found
        return sorted(out.values(), key=lambda g: (g[col] is None, str(g[col])))

    missed = [{"key": r["key"], "name": r["name"], "tier": r["tier"], "origin": r["origin"]} for r in ref if r["key"] not in found]
    return {"reference": len(ref), "found": len(found),
            "lanes": [{"source": s, "measured": s in active, "found": sum(1 for k in keys if s in seen.get(k, ())) if s in active else None}
                      for s in RECALL_LANES],
            "byTier": split("tier"), "byOrigin": split("origin"), "missed": missed[:RECALL_MISSED], "missedTotal": len(missed)}
