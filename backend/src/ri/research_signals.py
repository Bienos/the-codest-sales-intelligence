"""Buying signals from the owner's own lead workbooks ("your research"), in the shape the Buying signals API uses for a signal.

The workbook imports (``ri.sheets``) keep every signal row of the Leads Master List (A), the Global lead database (C) and the Tier 1
research workbook (D) as ``legacy_account_research`` rows of kind ``buying_signal_log``. This module reads them for a set of companies (one
query) and turns each row into a signal the Buying signals tab, the company page and the people pages can show next to the platform's own
checked signals, marked ``origin: "your_research"`` with the workbook it came from:

* ``rule_id``: the row's "Signal type" / "Signal Category" mapped to a rule where the mapping is clear (``classify``; tenders and RFPs ->
  SRC, hiring -> CAP, funding and M&A -> COM, programmes, migrations and vendor selection -> PRG, leadership change -> MAN, relationship
  -> REL), else ``RES-01``, the "Other research" family. A row with no type at all (Tier 1 rows) is read from its event text the same way.
  ``label`` keeps the workbook's own words for the kind of signal, so a generic programme never passes for the rule's narrower name.
* ``happened``: the event date, else the publication date (a written period such as "Q3 2026" counts from its first day). A date in
  the future (a planned go-live) is read as the publication or last-verified date; a row with no usable date is left out.
* ``summary``: the verified event. ``evidence``: the source URL and its host; ``official`` when the page is on the company's own domain
  or an official portal (a government suffix, or an S1 source of the registry), else ``reported``.
* ``strength``: the row's Signal Strength / Confidence (High 3, Medium 2, Low 1; 1 when not given). ``verdict``: the mapped rule's
  (``rules/signal_verdicts.yaml``), so a row mapped to a core rule counts as core; ``RES-01`` is a test signal.
* ``why``: the Commercial Implication, ``next_step``: the Recommended Action, ``persona``: the Relevant Buyer Persona, and
  ``decision_maker``: the person a Tier 1 row names (Deep buying signals "Decision maker", Priority Accounts "Target decision maker").
* ``warm``: 90 days after the event, unless the row gives a deadline (a tender's closing date read from its text, ``today.deadline_in``).

Rows whose Status reads closed, past or rejected are left out, and so are rows older than the period asked for. ``dedupe`` drops a row
that repeats a platform signal at the same company (the same source page, or the same date and very similar words) and marks that
platform signal ``also_in_research``; rows that repeat each other (the same story logged in two workbooks) are kept once.
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone
from typing import Any, Iterable

from .db import Conn, qa

ORIGIN = "your_research"
RESEARCH_FAMILY = "RES"
RESEARCH_RULE = "RES-01"
RESEARCH_NAME = "Other research"
WARM_DAYS = 90
SAME_DAY_SLACK = 1                    # "the same date": within a day either side (time zones, a late write-up)
WORKBOOK_LABEL = {"A": "Leads Master List", "B": "Codest Outreach Base", "C": "Global lead database", "D": "Tier 1 research"}
_A_TABS = {"MASTER BUYING SIGNALS", "BUYING SIGNAL LOG"}
_CLOSED = re.compile(r"\b(closed|past|rejected)\b", re.I)
_STRENGTH = {"high": 3, "strong": 3, "very high": 3, "medium": 2, "moderate": 2, "med": 2, "low": 1, "weak": 1}
_OFFICIAL_SUFFIX = (".gov", ".gov.uk", ".gouv.fr", ".europa.eu", ".admin.ch", ".bund.de", ".gov.pl", ".gv.at", ".overheid.nl", ".regeringen.se")
_OFFICIAL_HOSTS: tuple[str, ...] = ("doffin.no", "mercell.com", "e-tendering.com", "ezamowienia.gov.pl", "platformazakupowa.pl", "evergabe-online.de", "simap.ch",
                   "hilma.fi", "udbud.dk", "tendersireland.ie", "etenders.gov.ie", "companieshouse.gov.uk", "sec.gov")

_OFFICIAL_SET = frozenset(_OFFICIAL_HOSTS)

# The workbook's kind of signal -> the rule it reads as, first match wins. Only clear meanings are mapped; anything else is "Other research".
_TYPE_RULES: list[tuple[str, re.Pattern[str]]] = [(rule, re.compile(pat, re.I)) for rule, pat in (
    ("SRC-07", r"\b(pre-?tender|prior information|planned (procurement|tender)|market (consultation|engagement|sounding)|upcoming tender|tender announced)\b"),
    ("SRC-02", r"\b(framework|supplier panel|dynamic purchasing|dps|supplier pool|vendor pool|supplier registration)\b"),
    ("SRC-01", r"\b(tenders?|rfps?|rfqs?|rfis?|rfx|itt|procurements?|public contract|contract notice|bids?|przetargi?|ausschreibung)\b"),
    ("PRG-15", r"\b(vendor|supplier|platform|partner) (selection|selected|chosen|appointed)\b|\bselects? (a |an )?(vendor|supplier|platform)\b"),
    ("PRG-01", r"\b(technology|it|digital|tech) (investment|spend|budget)\b"),
    ("COM-02", r"\b(m ?& ?a|acquisitions?|acquired|acquires|mergers?|merged|takeover|buy-?out|carve-?out)\b"),
    ("COM-01", r"\b(funding|funded|fundrais\w*|raised?|raises|series [a-f]|seed round|growth equity|capital raise|investments?|financing|ipo)\b"),
    ("MAN-01", r"\b(leadership|new (cto|cio|cdo|ciso|chief|head|vp|director)|appoint(ed|ment|s)?|executive (hire|change|move)|management change|c-suite|joins as|named (cto|cio|ceo))\b"),
    ("CAP-02", r"\b(contract(or)? (roles?|engineers?|developers?|staff)|contractors?|interim (engineers?|developers?))\b"),
    ("CAP-01", r"\b(hiring|hires|recruit\w*|job (ads?|posts?|postings?|openings?)|vacanc(y|ies)|headcount|talent|open roles?|team growth)\b"),
    ("PRG-02", r"\b(cloud|data (platform|migration|warehouse|lake)|migrations?|migrat(e|es|ing))\b"),
    ("PRG-01", r"\b(programmes?|programs?|transformation|moderni[sz]\w*|re-?platform\w*|core banking|digital\w*|implementation|rollout|roll-out|"
               r"system replacement|new platform|rebuild|re-?architect\w*|technology change)\b"),
    ("REL-04", r"\b(relationship|warm (intro\w*|path)|existing (client|customer)|former (client|customer)|referral|alumn\w*|champion|known contact|introduction)\b"),
)]

# The columns read from each row (only these leave the database).
_KEYS = ("Signal ID", "Signal type", "Signal Category", "Signal Type", "Verified event", "Verified Event", "Event date", "Event Date",
         "Publication Date", "Publication date", "Source publication date", "Source URL", "Signal Strength", "Evidence confidence",
         "Evidence Confidence", "Confidence", "Commercial Implication", "Potential engineering relevance", "Relevant Buyer Persona", "Relevant persona",
         "Recommended Action", "Next action", "Status", "Last Verified", "Research date", "Source Notes", "Lead database", "Workbook", "Decision maker")
_FIELDS = "jsonb_strip_nulls(jsonb_build_object(" + ", ".join(f"'{k}', r.original->'{k}'" for k in _KEYS) + "))"
_EVENT_DATE = "coalesce(nullif(r.original->>'Event date', ''), r.original->>'Event Date', '')"


# ------------------------------------------------------------------------------------------------ small readers

def _clean(v: Any) -> str:
    return re.sub(r"\s+", " ", str(v or "")).strip()


def _first(x: dict[str, Any], *keys: str) -> str:
    for k in keys:
        v = _clean(x.get(k))
        if v:
            return v
    return ""


def _day(raw: Any) -> date | None:
    from .sheets.parsers import parse_period
    try:
        return parse_period(_clean(raw)) if _clean(raw) else None
    except Exception:  # noqa: BLE001  (a cell we cannot read is no date, never a failure)
        return None


def _at(d: date | None) -> datetime | None:
    return datetime(d.year, d.month, d.day, tzinfo=timezone.utc) if d else None


def _host(url: str | None) -> str:
    from urllib.parse import urlparse
    try:
        return (urlparse(url or "").hostname or "").lower().removeprefix("www.")
    except ValueError:
        return ""


def _under(host: str, domain: str | None) -> bool:
    d = (domain or "").lower().removeprefix("www.")
    return bool(d) and bool(host) and (host == d or host.endswith("." + d))


def _url(v: Any) -> str | None:
    from .sheets.parsers import first_url
    return first_url(_clean(v)) or None


def url_key(url: str | None) -> str:
    u = (url or "").strip().casefold()
    u = re.sub(r"^https?://(www\.)?", "", u).split("#")[0]
    return u.rstrip("/")


_STOP = {"the", "and", "for", "with", "from", "that", "this", "their", "they", "its", "has", "have", "was", "were", "will", "are", "into",
         "new", "over", "per", "about", "after", "under", "within", "across", "also", "more", "than", "which", "what", "who", "our", "your"}


def words(text: Any) -> set[str]:
    """The content words of a text, for comparing two descriptions of the same news."""
    return {w for w in re.findall(r"[^\W_]+", _clean(text).casefold()) if len(w) >= 3 and w not in _STOP}


def similar(a: Any, b: Any) -> bool:
    """Very similar wording: most of the shorter text's words are in the other, or half of all their words are shared."""
    x, y = words(a), words(b)
    if len(x) < 3 or len(y) < 3:
        return bool(x and y and x == y)
    shared = len(x & y)
    return shared / min(len(x), len(y)) >= 0.7 or shared / len(x | y) >= 0.5


def classify(sig_type: Any, text: Any = None) -> str:
    """The rule a workbook's kind of signal reads as (see the module notes). With no kind written, the event text is read instead."""
    t = _clean(sig_type) or _clean(text)
    if not t:
        return RESEARCH_RULE
    for rule, pat in _TYPE_RULES:
        if pat.search(t):
            return rule
    return RESEARCH_RULE


def strength(raw: Any) -> int:
    s = _clean(raw).casefold()
    if not s:
        return 1
    if s in _STRENGTH:
        return _STRENGTH[s]
    for word, n in (("high", 3), ("strong", 3), ("medium", 2), ("moderate", 2), ("low", 1), ("weak", 1)):
        if word in s:
            return n
    m = re.match(r"\s*([1-5])\b", s)        # "4/5", "3 - good"
    return {5: 3, 4: 3, 3: 2}.get(int(m.group(1)), 1) if m else 1


def workbook_of(x: dict[str, Any], sheet_title: str | None) -> str:
    named = _first(x, "Lead database", "Workbook")
    if named:
        return named
    if (sheet_title or "") in _A_TABS:
        return WORKBOOK_LABEL["A"]
    return WORKBOOK_LABEL["A"] if not sheet_title else str(sheet_title)


def _parents(host: str) -> set[str]:
    """The host and every domain above it ("a.b.gov.uk" -> a.b.gov.uk, b.gov.uk, gov.uk, uk)."""
    parts = host.split(".")
    return {".".join(parts[i:]) for i in range(len(parts))}


def grade(url: str | None, domain: str | None, official_domains: Iterable[str] = ()) -> str:
    """official: a page on the company's own domain or an official portal; reported otherwise."""
    host = _host(url)
    if not host:
        return "reported"
    if _under(host, domain) or host.endswith(_OFFICIAL_SUFFIX):
        return "official"
    up = _parents(host)
    officials = official_domains if isinstance(official_domains, (set, frozenset)) else set(official_domains)
    return "official" if up & _OFFICIAL_SET or up & officials else "reported"


def official_domains(conn: Conn) -> set[str]:
    """The domains of official (S1) sources in the registry. Never fails the caller: without them only the fixed list counts."""
    try:
        with conn.transaction():
            return {str(r["d"]).lower().removeprefix("www.") for r in qa(conn, "SELECT DISTINCT canonical_domain AS d FROM sources WHERE source_tier='S1' "
                                                                            "AND canonical_domain IS NOT NULL AND collection_method <> 'internal'")}
    except Exception:  # noqa: BLE001
        return set()


# ------------------------------------------------------------------------------------------------ one row -> one signal

def _rule_info(rule_id: str) -> dict[str, Any]:
    try:
        from .feed import _load
        return _load()["rules"].get(rule_id) or {}
    except Exception:  # noqa: BLE001  (the rule file is a help here, never a reason to fail)
        return {}


def shape(row: dict[str, Any], *, domain: str | None = None, now: datetime | None = None, days: int | None = None,
          officials: Iterable[str] = ()) -> dict[str, Any] | None:
    """One workbook signal row as a buying signal (see the module notes), or None when it is closed, undated, outside the window or empty."""
    from . import signal_verdicts
    from .api.buying_signals import DEFAULT_WHY, FAMILY_WHY, RULE_WHY, _check_first, _intent, _warm

    now = now or datetime.now(timezone.utc)
    x = row.get("original") or {}
    status = _clean(x.get("Status"))
    if status and _CLOSED.search(status):
        return None
    text = _first(x, "Verified event", "Verified Event")
    if not text:
        return None
    today = now.date()
    event = _day(_first(x, "Event date", "Event Date"))
    published = _day(_first(x, "Publication Date", "Publication date", "Source publication date"))
    checked = _day(_first(x, "Last Verified", "Research date"))
    when = event or published
    if when and when > today:                     # a planned date: count it from when the research saw it
        when = next((d for d in (published, checked) if d and d <= today), None)
    if when is None:
        return None
    if days is not None and when < today - timedelta(days=days):
        return None
    sig_type = _first(x, "Signal type", "Signal Category", "Signal Type")
    rule = classify(sig_type, text)
    info = _rule_info(rule)
    tier = str(info.get("demand_tier") or "D4") if rule != RESEARCH_RULE else "D4"
    level = strength(_first(x, "Signal Strength", "Evidence confidence", "Evidence Confidence", "Confidence"))
    url = _url(x.get("Source URL"))
    happened = _at(when)
    notes = " ".join(_first(x, k) for k in ("Verified event", "Verified Event", "Source Notes", "Recommended Action", "Next action"))
    from .api.today import deadline_in
    deadline = deadline_in(notes, today) if rule.startswith("SRC") else None
    until = _at(deadline) if deadline else happened + timedelta(days=WARM_DAYS)
    implication = _first(x, "Commercial Implication", "Potential engineering relevance")
    v = signal_verdicts.of(rule) if rule != RESEARCH_RULE else {"verdict": "test", "evidence": "C", "note": None}
    workbook = workbook_of(x, row.get("sheet_title"))
    rid = str(row.get("id") or "")
    return {
        "id": f"research:{rid}", "rule_id": rule, "strength": level, "demand_tier": tier, "intent": _intent(rule, tier, level),
        "event_id": f"research:{rid}", "event_type": "your_research", "summary": text, "summary_en": None, "summary_pl": None,
        "happened": happened, "fit": None,
        "tender": {"deadline": until, "url": url, "title": None, "scope": None, "notice_id": None, "checked_at": None} if deadline else None,
        "evidence": {"quote": None, "translation": None, "url": url, "source": _host(url) or workbook, "published_at": _at(published),
                     "grade": grade(url, domain, officials)},
        "organization_id": str(row.get("organization_id") or ""), "warm": _warm(happened, until, now),
        "verdict": v["verdict"], "evidence_grade": v["evidence"], "evidence_note": v["note"],
        "check_first": _check_first(rule) if rule != RESEARCH_RULE else [],
        "why": implication or RULE_WHY.get(rule) or FAMILY_WHY.get(rule[:3]) or DEFAULT_WHY, "why_pl": None, "why_specific": bool(implication),
        "origin": ORIGIN, "workbook": workbook, "label": sig_type or None, "next_step": _first(x, "Recommended Action", "Next action") or None,
        "persona": _first(x, "Relevant Buyer Persona", "Relevant persona") or None,
        "decision_maker": _clean(row.get("decision_maker")) or _first(x, "Decision maker") or None,
        "status": status or None, "checked_at": checked.isoformat() if checked else None, "signal_ref": _first(x, "Signal ID") or None,
    }


# ------------------------------------------------------------------------------------------------ reading

def _select(where: str) -> str:
    return f"""
        SELECT r.id::text AS id, r.organization_id::text AS organization_id, {_FIELDS} AS original, l.sheet_title,
               o.canonical_domain AS org_domain, o.country_code, coalesce(st.stopped, false) AS stopped,
               (SELECT coalesce(nullif(m.original->>'Target decision maker', ''), m.original->>'Named Decision-Maker') FROM legacy_account_research m
                 WHERE m.source_link_id=r.source_link_id AND m.kind='master_account') AS decision_maker
        FROM legacy_account_research r
        JOIN organizations o ON o.id=r.organization_id
        LEFT JOIN account_source_links l ON l.id=r.source_link_id
        LEFT JOIN account_scores st ON st.organization_id=o.id
        WHERE r.kind='buying_signal_log' AND {where}"""      # noqa: S608


def _window_sql(days: int | None, now: datetime) -> tuple[str, list[Any]]:
    """A cheap first cut in SQL: a row whose event date is a full ISO date before the window is out (partial or written dates are judged
    in Python)."""
    if days is None:
        return "TRUE", []
    cutoff = (now.date() - timedelta(days=days)).isoformat()
    return f"NOT ({_EVENT_DATE} ~ '^\\d{{4}}-\\d{{2}}-\\d{{2}}$' AND {_EVENT_DATE} < %s)", [cutoff]


def _shape_all(conn: Conn, rows: list[dict[str, Any]], *, days: int | None, now: datetime) -> list[dict[str, Any]]:
    officials = official_domains(conn) if rows else set()
    out = []
    for r in rows:
        s = shape(r, domain=r.get("org_domain"), now=now, days=days, officials=officials)
        if s:
            s["_country"], s["_stopped"] = r.get("country_code"), bool(r.get("stopped"))
            out.append(s)
    return collapse(out)


def for_targets(conn: Conn, p: Any, *, days: int, q: str = "", now: datetime | None = None) -> list[dict[str, Any]]:
    """The workbook signals at every target company the person may see, inside the window, in one query. Each carries ``_country`` and
    ``_stopped`` for the caller's region filter and stop rule."""
    from .access import org_scope_sql
    from .api.search import all_like, tokens
    from .target_market import target_sql

    now = now or datetime.now(timezone.utc)
    scope, args = org_scope_sql(p, "o.id")
    terms = tokens(q) or ([q.strip()] if q.strip() else [])
    match, margs = all_like("concat_ws(' ', o.display_name, o.canonical_domain, r.original->>'Verified event', r.original->>'Verified Event', "
                            "r.original->>'Signal type', r.original->>'Signal Category')", terms) if terms else ("TRUE", [])
    window, wargs = _window_sql(days, now)
    rows = qa(conn, _select(f"({scope}) AND {target_sql()} AND ({match}) AND {window}"), [*args, *margs, *wargs])
    return _shape_all(conn, rows, days=days, now=now)


def for_orgs(conn: Conn, ids: list[str], *, days: int | None = None, now: datetime | None = None) -> dict[str, list[dict[str, Any]]]:
    """The workbook signals at these companies (the caller has checked the person may see them), newest first, by company."""
    now = now or datetime.now(timezone.utc)
    if not ids:
        return {}
    window, wargs = _window_sql(days, now)
    rows = qa(conn, _select(f"r.organization_id = ANY(%s::uuid[]) AND {window}"), [list(ids), *wargs])
    out: dict[str, list[dict[str, Any]]] = {}
    for s in _shape_all(conn, rows, days=days, now=now):
        out.setdefault(s["organization_id"], []).append(s)
    for v in out.values():
        v.sort(key=lambda s: s["happened"], reverse=True)
    return out


# ------------------------------------------------------------------------------------------------ nothing twice

def _days_apart(a: Any, b: Any) -> int | None:
    if not isinstance(a, datetime) or not isinstance(b, datetime):
        return None
    return abs((a.date() - b.date()).days)


def _texts(s: dict[str, Any]) -> list[str]:
    ev = s.get("evidence") or {}
    return [t for t in (s.get("summary"), s.get("summary_en"), ev.get("quote"), ev.get("translation"), (s.get("tender") or {}).get("title")) if t]


def _urls(s: dict[str, Any]) -> set[str]:
    ev = s.get("evidence") or {}
    return {k for k in (url_key(ev.get("url")), url_key((s.get("tender") or {}).get("url"))) if k}


def same_story(a: dict[str, Any], b: dict[str, Any]) -> bool:
    """The same piece of news: the same source page, or the same date (a day either side) and very similar words."""
    if _urls(a) & _urls(b):
        return True
    apart = _days_apart(a.get("happened"), b.get("happened"))
    return apart is not None and apart <= SAME_DAY_SLACK and any(similar(x, y) for x in _texts(a) for y in _texts(b))


def collapse(research: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Workbook rows that tell the same story (the same news logged in two workbooks, or twice in one) are kept once: the stronger, then
    the one that gives a source."""
    kept: list[dict[str, Any]] = []
    by_org: dict[str, list[dict[str, Any]]] = {}
    order = sorted(research, key=lambda s: (-int(s["strength"]), not (s.get("evidence") or {}).get("url"), s["id"]))
    for s in order:
        mine = by_org.setdefault(s["organization_id"], [])
        twin = next((k for k in mine if same_story(k, s)), None)
        if twin is None:
            kept.append(s)
            mine.append(s)
        elif s["workbook"] not in twin.setdefault("also_in", []) and s["workbook"] != twin["workbook"]:
            twin["also_in"].append(s["workbook"])
    return kept


def dedupe(platform: list[dict[str, Any]], research: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The workbook signals that do not repeat a platform signal at the same company. A platform signal the research also logged is marked
    ``also_in_research`` (the workbook's name), so the page can say so instead of showing the news twice."""
    by_org: dict[str, list[dict[str, Any]]] = {}
    for s in platform:
        by_org.setdefault(str(s.get("organization_id")), []).append(s)
    out = []
    for r in research:
        twin = next((s for s in by_org.get(r["organization_id"], []) if same_story(s, r)), None)
        if twin is None:
            out.append(r)
        else:
            twin.setdefault("also_in_research", r["workbook"])
    return out


def public(s: dict[str, Any]) -> dict[str, Any]:
    """A signal without the reader's private fields."""
    return {k: v for k, v in s.items() if not k.startswith("_")}
