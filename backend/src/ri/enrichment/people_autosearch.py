"""Free automatic people search for companies with a core buying signal (lane ``people_autosearch``).

Why: a verified core signal is only worth something when a seller knows whom to write to, and until now people were found only when someone
pressed a button. Once a day's allowance, for target accounts with an active, verified core signal (``rules/signal_verdicts.yaml``) and fewer
than ``ENOUGH_PEOPLE`` people we know (or already found and waiting) in a role that signal's buyers hold, this runs Apollo's FREE people search
for those roles and saves what it finds as candidates (``people_candidates``, provider ``apollo_search``, status ``found``): the same
"found, not yet added" list the Exa people search fills, so nothing becomes a person until someone presses "Add to people".

What it never does: no reveal, no email address, no credits (only Apollo's search address can be called: ``only_search`` refuses any other
request before it leaves), no Lemlist, no Pipedrive, no email. It imports nothing that could.

Which roles: the company's first persona in the ICP map (``ri.icp``: the sector's first persona, e.g. a payments company's Payments
Engineering Director or an e-commerce company's Head of E-commerce, then the segment's champions), then the rule's ``buyer_roles``
(``rules/signal_rules.yaml``) through ``ROLE_TITLES``, then the job titles in the original tracker's "Who to contact" column, at most
``MAX_TITLES``.

Cadence: the lane runs hourly and queues up to ``PER_RUN`` searches, at most ``per_day`` a day (``RI_PEOPLE_AUTOSEARCH_PER_DAY``, default 40;
0 switches it off). A company searched in the last ``SKIP_DAYS`` days (by this lane or a person's Exa search) is skipped. Nothing runs
without ``APOLLO_API_KEY``.
"""
from __future__ import annotations

import asyncio
import re
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx

from ..db import Conn, q1, qa
from ..icp import persona_titles
from ..jobs.queue import enqueue
from ..sources.base import PolicyBlocked
from ..target_market import target_sql
from .providers import SEARCH_URL, ApolloProvider

REQUESTED_BY = "system:people-autosearch"
PROVIDER = "apollo_search"
KIND = "people_autosearch"
PER_RUN = 5
MAX_IN_FLIGHT = 10
STALE_HOURS = 24          # a queued or running search older than this has lost its job: it is closed as failed
SKIP_DAYS = 30
ENOUGH_PEOPLE = 3
MAX_TITLES = 10
PER_SEARCH = 10

# buyer roles in signal_rules.yaml, as the job titles people hold
ROLE_TITLES: dict[str, list[str]] = {
    "technology_leader": ["CTO", "Chief Technology Officer", "CIO", "Chief Information Officer", "Chief Digital Officer"],
    "technical_sponsor": ["CTO", "CIO", "Head of Engineering", "VP Engineering"],
    "engineering_director": ["Engineering Director", "Head of Engineering", "VP Engineering"],
    "engineering_manager": ["Engineering Manager"],
    "delivery_director": ["Delivery Director", "Head of Delivery"],
    "partner_delivery": ["Delivery Director"],
    "programme_owner": ["Programme Director", "Head of Transformation"],
    "transformation_director": ["Transformation Director"],
    "procurement_owner": ["Head of Procurement", "IT Procurement Manager", "Vendor Manager"],
    "sourcing_lead": ["Head of Sourcing", "Strategic Sourcing Manager"],
    "platform_director": ["Head of Platform", "Platform Director"],
    "platform_lead": ["Platform Lead"],
    "product_owner": ["Head of Product", "Chief Product Officer"],
    "data_director": ["Chief Data Officer", "Head of Data"],
    "ai_lead": ["Head of AI", "Head of Machine Learning"],
    "ai_owner": ["Head of AI"],
    "digital_director": ["Chief Digital Officer", "Head of Digital"],
    "payments_engineering_head": ["Head of Payments Engineering", "Head of Payments"],
    "lending_director": ["Head of Lending Technology"],
    "risk_technology_lead": ["Head of Risk Technology"],
    "quality_lead": ["Head of Quality Engineering", "Head of QA"],
    "alliance_lead": ["Head of Alliances"],
    "partner_manager": ["Partner Manager"],
}
FALLBACK_TITLES = ["CTO", "Chief Technology Officer", "CIO", "Head of Engineering", "VP Engineering"]

# "Who to contact" in the original tracker is free text ("Head/VP Eng of that team", "Sourcing lead + CIO"): the parts that name no title go
_CONTACT_NOISE = re.compile(r"\b(of that (team|discipline)|for that regulation|named in the notice|often via si|not the bank|of the new unit|"
                            r"or the business process owner|then owner)\b", re.I)
_VAGUE = re.compile(r"^(the|that|a|an)\b|\b(requester|introducer|bid contact|the poster|the speaker|the person)\b", re.I)
_TITLE_WORD = re.compile(r"\b(C[A-Z]{1,2}O|VP|Head|Director|Lead|Manager|Owner|Officer|Architect)\b", re.I)

# seniority words are set aside when titles are compared: "Head of Engineering" and "Engineering Director" hold the same role
_SENIOR = {"head", "director", "vp", "vice", "president", "chief", "officer", "lead", "leader", "manager", "senior", "group", "global", "svp",
           "evp", "owner", "of", "the", "and", "for", "a", "an", "at"}
_EXPAND = {"cto": "chief technology officer", "cio": "chief information officer", "cdo": "chief digital officer", "cpo": "chief product officer",
           "coo": "chief operating officer", "ciso": "chief information security officer", "eng": "engineering", "it": "information technology",
           "qa": "quality", "ai": "artificial intelligence", "ml": "machine learning"}
_APOLLO_SENIORITY = {"c_suite": "C-level", "founder": "C-level", "owner": "C-level", "vp": "VP", "head": "Head / Director", "director": "Head / Director",
                     "partner": "Head / Director", "manager": "Manager / Lead"}


# ------------------------------------------------------------------ roles and titles
def titles_from_contact_text(text: str | None) -> list[str]:
    """Job titles in a "Who to contact" line: "Sourcing lead + CIO" -> ["Sourcing lead", "CIO"]; "The person" -> []."""
    out = []
    for part in re.split(r"\s*(?:/|\+|,|;|\bor\b|\band\b)\s*", _CONTACT_NOISE.sub(" ", text or "")):
        t = re.sub(r"\bEng\b", "Engineering", re.sub(r"\s+", " ", part).strip(" ."))
        if not t or _VAGUE.search(t) or not _TITLE_WORD.search(t):
            continue
        if len(t.split()) == 1 and not re.fullmatch(r"C[A-Z]{1,2}O", t):       # "Head" alone names no role
            continue
        out.append(t)
    return out


def titles_by_rule(conn: Conn) -> dict[str, list[str]]:
    """Per signal rule, the titles to search for: its buyer roles first, then the tracker's "Who to contact", without repeats."""
    from ..signals.engine import load_rules
    legacy = {r["id"]: r["who_to_contact"] for r in qa(conn, "SELECT id, who_to_contact FROM legacy_signals")}
    out: dict[str, list[str]] = {}
    for rule in load_rules():
        found = [t for role in rule.get("buyer_roles") or [] for t in ROLE_TITLES.get(role, [])] + titles_from_contact_text(legacy.get(rule["id"]))
        out[rule["id"]] = list(dict.fromkeys(found))
    for rid, text in legacy.items():
        out.setdefault(rid, titles_from_contact_text(text))
    return out


def titles_for(rules: list[str], by_rule: dict[str, list[str]], persona: list[str] | None = None) -> list[str]:
    """The titles to search for: the company's first persona in the ICP map (``ri.icp.persona_titles``: the sector's first persona, then
    the segment's champions) up to half the room, then the signal rules' buyer roles, at most ``MAX_TITLES``."""
    seen: dict[str, str] = {}
    for t in (persona or [])[:MAX_TITLES // 2]:
        seen.setdefault(t.casefold(), t)
    for rid in rules:
        for t in by_rule.get(rid, []):
            seen.setdefault(t.casefold(), t)
    return list(seen.values())[:MAX_TITLES] or FALLBACK_TITLES


def _words(title: str | None) -> list[str]:
    words = re.findall(r"[a-z0-9]+", (title or "").casefold().replace("&", " and "))
    return " ".join(_EXPAND.get(w, w) for w in words).split()


def role_matches(person_title: str | None, titles: list[str]) -> bool:
    """Does a person's title hold one of the roles? The role's own words (seniority words set aside) must all be in the title, and the
    title must be senior: "Engineering Director" holds "Head of Engineering"; "Software Engineer" holds nothing; "CTO" holds "CTO"."""
    from .exa_people import seniority
    have = set(_words(person_title))
    if not have or not seniority(" ".join(_words(person_title))):
        return False
    for t in titles:
        want = set(_words(t)) - _SENIOR
        if want and want <= have:
            return True
        if not want and set(_words(t)) <= have:
            return True
    return False


def known_in_role(conn: Conn, org_id: str, titles: list[str]) -> int:
    """People we know at the company (current roles) plus people already found and waiting, whose title holds one of the roles."""
    rows = qa(conn, """
        SELECT e.title FROM employment e JOIN people p ON p.id=e.person_id
         WHERE e.organization_id=%s AND p.erased_at IS NULL AND (e.valid_to IS NULL OR e.valid_to >= current_date)
        UNION ALL
        SELECT title FROM people_candidates WHERE organization_id=%s AND status='found'""", (org_id, org_id))
    return sum(1 for r in rows if role_matches(r["title"], titles))


# ------------------------------------------------------------------ which companies, and the lane
def core_rule_ids() -> list[str]:
    from ..signal_verdicts import table
    return sorted(rid for rid, v in table().items() if v["verdict"] == "core")


def candidates(conn: Conn, now: datetime, limit: int) -> list[dict[str, Any]]:
    """Target accounts with a website and an active, verified core signal, not searched for people in the last ``SKIP_DAYS`` days and with
    fewer than ``ENOUGH_PEOPLE`` known people in its buyers' roles; the strongest and newest signal first."""
    rows = qa(conn, f"""
        SELECT o.id, o.display_name, o.segment, o.employees_estimate, o.country_code, array_agg(DISTINCT s.rule_id ORDER BY s.rule_id) AS rules
        FROM organizations o JOIN signals s ON s.organization_id=o.id
        WHERE {target_sql('o')} AND nullif(btrim(o.canonical_domain), '') IS NOT NULL
          AND s.status='active' AND s.verification_status='verified' AND s.rule_id = ANY(%s) AND (s.expires_at IS NULL OR s.expires_at > %s)
          AND NOT EXISTS (SELECT 1 FROM people_searches ps WHERE ps.organization_id=o.id AND ps.created_at > %s)
        GROUP BY o.id, o.display_name, o.segment, o.employees_estimate, o.country_code
        ORDER BY max(s.strength) DESC, max(s.effective_from) DESC, o.id LIMIT %s""",   # noqa: S608 - target_sql builds fixed SQL
              (core_rule_ids(), now, now - timedelta(days=SKIP_DAYS), limit * 5))
    by_rule = titles_by_rule(conn) if rows else {}
    out = []
    for r in rows:
        titles = titles_for(list(r["rules"]), by_rule, persona=persona_titles(r["segment"], employees=r["employees_estimate"], country=r["country_code"]))
        if known_in_role(conn, str(r["id"]), titles) < ENOUGH_PEOPLE:
            out.append({"organization_id": str(r["id"]), "name": r["display_name"], "rules": list(r["rules"]), "titles": titles})
        if len(out) >= limit:
            break
    return out


def searched_today(conn: Conn, now: datetime) -> int:
    day = datetime(now.year, now.month, now.day, tzinfo=timezone.utc)
    return int((q1(conn, "SELECT count(*) AS n FROM people_searches WHERE requested_by=%s AND created_at >= %s AND created_at < %s",
                   (REQUESTED_BY, day, day + timedelta(days=1))) or {"n": 0})["n"])


def schedule(conn: Conn, now: datetime | None = None, settings: Any = None) -> dict[str, Any]:
    """The lane step: queue up to ``PER_RUN`` searches within the day's allowance. ``held_by`` says what stopped it: off, not_set_up,
    daily_limit or queue_busy."""
    from ..config import Settings
    now = now or datetime.now(timezone.utc)
    st = settings or Settings.from_env(require_auth=False)
    per_day = int(getattr(st, "people_autosearch_per_day", 40) or 0)
    today = searched_today(conn, now)
    out: dict[str, Any] = {"queued": 0, "queued_today": today}
    if per_day <= 0:
        out["held_by"] = "off"
        return out
    if not getattr(st, "apollo_api_key", None):
        out["held_by"] = "not_set_up"
        return out
    # A search still 'queued' or 'running' after STALE_HOURS lost its job (until 18 Dec 2026 a commit bug rolled them back and left them
    # queued for good, which filled MAX_IN_FLIGHT and held the lane as 'queue_busy'). Close them with a reason so the lane moves again.
    out["stale_closed"] = conn.execute(
        "UPDATE people_searches SET status='failed', error=%s, finished_at=now() WHERE requested_by=%s AND status IN ('queued','running') "
        "AND created_at < %s", ("Closed: its background job ended without recording a result.", REQUESTED_BY, now - timedelta(hours=STALE_HOURS))).rowcount
    busy = int((q1(conn, "SELECT count(*) AS n FROM people_searches WHERE requested_by=%s AND status IN ('queued','running')", (REQUESTED_BY,)) or {"n": 0})["n"])
    room = min(PER_RUN, per_day - today, MAX_IN_FLIGHT - busy)
    if room <= 0:
        out["held_by"] = "daily_limit" if per_day - today <= 0 else "queue_busy"
        return out
    for c in candidates(conn, now, room):
        sid = str(conn.execute("INSERT INTO people_searches(organization_id, requested_by, created_at) VALUES (%s,%s,%s) RETURNING id",
                               (c["organization_id"], REQUESTED_BY, now)).fetchone()["id"])  # type: ignore[index]
        enqueue(conn, KIND, {"search_id": sid, "rules": c["rules"], "titles": c["titles"]}, idempotency_key=f"{KIND}:{sid}", correlation_id=REQUESTED_BY,
                max_attempts=1)
        out["queued"] += 1
    out["queued_today"] += out["queued"]
    return out


# ------------------------------------------------------------------ the search itself (a background job)
async def only_search(request: httpx.Request) -> None:
    """Every request this module makes passes here first: anything but a POST to Apollo's free search address is refused before it is sent,
    so no reveal, enrichment or credit-using call can ever leave from here."""
    if request.method != "POST" or f"{request.url.scheme}://{request.url.host}{request.url.path}" != SEARCH_URL:
        raise PolicyBlocked(f"people autosearch may only call Apollo's free search, not {request.method} {request.url.host}{request.url.path}")


async def _search(api_key: str, domain: str, titles: list[str], transport: httpx.AsyncBaseTransport | None) -> list[Any]:
    async with httpx.AsyncClient(timeout=30, transport=transport, event_hooks={"request": [only_search]}) as client:
        return await ApolloProvider(client, api_key).search_people(company_domain=domain, titles=titles, limit=PER_SEARCH)


def _seniority(provider_value: str | None, title: str | None) -> str | None:
    from .exa_people import seniority
    return _APOLLO_SENIORITY.get((provider_value or "").lower()) or seniority(title)


def save_found(conn: Conn, org_id: str, search_id: str, found: list[Any], rules: list[str]) -> dict[str, int]:
    """Each person once per company: someone we already know is saved as ``already_known`` (linked to them), someone another search already
    offered is left as it is, everyone else waits as ``found`` for a person to add or dismiss."""
    from .exa_people import _key, known_people, normalise_linkedin
    by_url, by_name = known_people(conn, org_id)
    offered = {_key(r["name"]) for r in qa(conn, "SELECT name FROM people_candidates WHERE organization_id=%s", (org_id,))}
    persona = "Buyers for " + ", ".join(rules) if rules else "Buyers"
    out = {"found": len(found), "new": 0, "already_known": 0, "skipped": 0}
    for c in found:
        name = re.sub(r"\s+", " ", c.name or "").strip()
        if not name:
            out["skipped"] += 1
            continue
        url = normalise_linkedin(c.linkedin_url or "")
        known = (by_url.get(url) if url else None) or by_name.get(_key(name))
        if not known and _key(name) in offered:
            out["skipped"] += 1
            continue
        row = conn.execute(
            "INSERT INTO people_candidates(organization_id, search_id, provider, linkedin_url, name, title, persona, seniority, snippet, company_match, status, "
            "person_id, found_by) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,'headline',%s,%s,%s) ON CONFLICT DO NOTHING RETURNING id",
            (org_id, search_id, PROVIDER, url, name[:120], (c.title or None) and c.title[:160], persona, _seniority(getattr(c, "seniority", None), c.title),
             f"Apollo people search: {c.title or 'role not given'} at {c.company or 'the company'}"[:400], "already_known" if known else "found", known,
             REQUESTED_BY)).fetchone()
        offered.add(_key(name))
        if known:
            out["already_known"] += 1
        elif row:
            out["new"] += 1
        else:
            out["skipped"] += 1
    return out


def run(conn: Conn, search_id: str, *, rules: list[str], titles: list[str], api_key: str | None,
        transport: httpx.AsyncBaseTransport | None = None) -> dict[str, Any]:
    """One company's search. The result is written on its ``people_searches`` row; a failure is recorded there, never silent."""
    s = q1(conn, "SELECT ps.id, ps.organization_id, o.canonical_domain FROM people_searches ps JOIN organizations o ON o.id=ps.organization_id WHERE ps.id=%s", (search_id,))
    if not s:
        return {"status": "missing"}

    def finish(status: str, error: str | None = None, res: dict[str, int] | None = None) -> dict[str, Any]:
        r = res or {}
        conn.execute("UPDATE people_searches SET status=%s, error=%s, searches=%s, found=%s, new_candidates=%s, already_known=%s, skipped=%s, finished_at=now() "
                     "WHERE id=%s", (status, error, 1 if res is not None else 0, r.get("found", 0), r.get("new", 0), r.get("already_known", 0),
                                     r.get("skipped", 0), search_id))
        return {"status": status, **r, **({"error": error} if error else {})}

    if not api_key:
        return finish("failed", "APOLLO_API_KEY is not set on the worker.")
    if not s["canonical_domain"]:
        return finish("failed", "The account has no website, so Apollo cannot be searched.")
    conn.execute("UPDATE people_searches SET status='running' WHERE id=%s", (search_id,))
    conn.commit()
    try:
        found = asyncio.run(_search(api_key, s["canonical_domain"], titles or FALLBACK_TITLES, transport))
    except Exception as exc:  # noqa: BLE001 - recorded on the search row; the next try is in SKIP_DAYS days
        conn.rollback()
        return finish("failed", f"{type(exc).__name__}: {exc}"[:300])
    return finish("done", None, save_found(conn, str(s["organization_id"]), search_id, found, rules))


def job(conn: Conn, job: dict[str, Any]) -> dict[str, Any]:
    """The background job ``people_autosearch``: the key is read on the worker, where it lives."""
    from ..config import Settings
    p = job["payload"]
    st = Settings.from_env(require_auth=False)
    return run(conn, p["search_id"], rules=list(p.get("rules") or []), titles=list(p.get("titles") or []), api_key=st.apollo_api_key)
