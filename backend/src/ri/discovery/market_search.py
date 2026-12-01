"""Weekly market search: Exa searches per ICP segment, kind of core signal and main market, to find companies we do not know yet.

Why: the free sources (feeds, tender portals, each account's own pages and job boards) only reach companies we already watch, or say
nothing about these kinds of news. Five kinds of news that start a buying conversation are reported in the press about companies anywhere:
a new technology leader (MAN-01), funding with a stated build (COM-01), a named programme or a vendor chosen (PRG-01 / SRC-05), a licence
granted (COM-04), and an acquisition with integration work (COM-02).

Since 1 Dec 2026 the same 40 searches a week are split across the segments of the ICP map (``ri.icp``), by priority, in the main markets
(UK, DACH, the Nordics; Poland for banks), in English and in the market's own language where it helps (German, Swedish, Polish):
  * Financial Services, 20: every kind in the UK, DACH and the Nordics (15), three in German, two about Polish banks in Polish;
  * Enterprise Software, 10: new technology leader, funding with a build and acquisition integration in the three markets, one in German;
  * Digital Commerce, 5: replatforming or a new platform (three markets) and a new technology leader (UK, and the Nordics in Swedish);
  * Specialist Technology, 5: AdTech/MarTech and HRTech leaders and acquisitions (the Nordics and DACH), HealthTech and RegTech funding (UK).
The strategic banks (5,000+ staff) are worked account by account, not searched for. The searches of the older finance-only set are
switched off when the new set is saved. Each segment's words come from its sectors and buying triggers in the ICP map.

The results go through the existing page check (``verify_url``: the page is read, every fact is quoted from it, never from the search
snippet) and extraction, so a verified finding about a company we do not know flows into the candidate path (``identity.discovery``:
our accounts are matched first, then the gate, company facts and qualification). Pages already seen are never paid for twice
(``discovery.run._search_plan``).

Limits and priority (our own accounts first):
  * at most ``RI_MARKET_SEARCH_PER_WEEK`` (40) searches in any 7 days; 0 switches it off; the scheduler lane ``market_search`` can be paused;
  * automatic searches about our own accounts may use ``RI_DISCOVERY_AUTO_BUDGET_SHARE`` (60%) of the monthly Exa cap; this search stops at
    ``RI_NEW_COMPANY_EXA_SHARE`` (40%), so account work always keeps the rest of the automatic share;
  * nothing is searched while the check of our own accounts is behind (``scan_rotation.account_work_behind``) or while the page check could not
    read what is found (``discovery.run._coverage_hold``).
Money: 40 searches a week at about $0.007 is about $1.20 a month (at most $1.60 at the $0.01 reservation).
"""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from typing import Any

from ..db import Conn, q1, qa
from ..jobs.queue import enqueue
from ..sources.exa import ExaClient, SearchPlan

THEME = "market_search"
WINDOW_DAYS = 10
EVERY_DAYS = 7
DEFAULT_PER_WEEK = 40
DEFAULT_SHARE = 0.40
REQUESTED_BY = "system:market-search"

REGIONS = {"UK": "United Kingdom", "DACH": "Germany OR Austria OR Switzerland", "Nordics": "Sweden OR Denmark OR Norway OR Finland", "Poland": "Poland"}
MAIN = ("UK", "DACH", "Nordics")
RULE = {"technology_leader": "MAN-01", "funding_build": "COM-01", "programme_vendor": "PRG-01", "licence_granted": "COM-04", "acquisition_integration": "COM-02"}
# the English query per ICP segment and kind of news ({geo} is the market), in the words of the segment's sectors and buying triggers
QUERIES: dict[str, dict[str, str]] = {
    "fs": {
        "technology_leader": "bank OR insurer OR fintech OR payments company appoints new chief technology officer OR CIO OR head of engineering {geo}",
        "funding_build": "fintech OR insurtech OR payments company raises funding round to build its platform or grow its engineering team {geo}",
        "programme_vendor": "bank OR insurer OR payments company announces technology programme or selects technology vendor for a new platform {geo}",
        "licence_granted": "fintech OR payments company OR neobank granted banking licence OR e-money licence OR payment institution licence {geo}",
        "acquisition_integration": "bank OR insurer OR fintech completes acquisition and plans integration of systems or platforms {geo}",
    },
    "software": {
        "technology_leader": "SaaS OR enterprise software OR ERP OR procurement software OR data platform company appoints new chief technology officer OR VP engineering {geo}",
        "funding_build": "SaaS OR enterprise software OR procurement software OR data platform company raises funding to build AI features or grow its engineering team {geo}",
        "acquisition_integration": "SaaS OR enterprise software company completes acquisition and plans product or platform integration {geo}",
    },
    "commerce": {
        "programme_vendor": "e-commerce OR online retailer OR marketplace replatforming OR selects new commerce platform OR launches in new markets {geo}",
        "technology_leader": "e-commerce OR online retailer OR marketplace OR retail technology company appoints new CTO OR VP engineering {geo}",
    },
    "specialist": {
        "technology_leader": "adtech OR martech OR HR tech company appoints new chief technology officer OR head of engineering {geo}",
        "acquisition_integration": "HR tech OR adtech OR martech company completes acquisition and plans product integration {geo}",
        "funding_build": "healthtech OR regtech OR insurtech OR IoT company raises funding to build its platform or engineering team {geo}",
    },
}
# the same, in the market's own language: (segment, kind, region) -> (language, query)
LOCAL: dict[tuple[str, str, str], tuple[str, str]] = {
    ("fs", "technology_leader", "DACH"): ("de", "Bank Versicherung Fintech ernennt neuen CTO CIO Leiter IT"),
    ("fs", "funding_build", "DACH"): ("de", "Fintech Insurtech Finanzierungsrunde Millionen Plattform ausbauen Entwickler"),
    ("fs", "programme_vendor", "DACH"): ("de", "Bank Versicherung startet IT-Programm wählt Technologieanbieter neue Plattform"),
    ("fs", "technology_leader", "Poland"): ("pl", "bank powołuje nowego CTO dyrektora IT dyrektora technologii"),
    ("fs", "programme_vendor", "Poland"): ("pl", "bank wybiera dostawcę technologii nowa platforma program modernizacji"),
    ("software", "acquisition_integration", "DACH"): ("de", "Softwareunternehmen SaaS Übernahme abgeschlossen Integration der Plattform"),
    ("commerce", "technology_leader", "Nordics"): ("sv", "e-handel marknadsplats detaljhandel utser ny CTO teknikchef"),
}
# the 40 searches: (segment, kind, region, language), Financial Services first (priority 1), then Enterprise Software (2), then Digital
# Commerce and Specialist Technology (3); Poland is searched for banks only, the strategic banks are not searched for at all
SEARCHES: tuple[tuple[str, str, str, str], ...] = (
    *((("fs", kind, region, "en") for kind in QUERIES["fs"] for region in MAIN)),                                       # 15
    ("fs", "technology_leader", "DACH", "de"), ("fs", "funding_build", "DACH", "de"), ("fs", "programme_vendor", "DACH", "de"),
    ("fs", "technology_leader", "Poland", "pl"), ("fs", "programme_vendor", "Poland", "pl"),                            # 20
    *((("software", kind, region, "en") for kind in QUERIES["software"] for region in MAIN)),                           # 9
    ("software", "acquisition_integration", "DACH", "de"),                                                               # 10
    *((("commerce", "programme_vendor", region, "en") for region in MAIN)),
    ("commerce", "technology_leader", "UK", "en"), ("commerce", "technology_leader", "Nordics", "sv"),                   # 5
    ("specialist", "technology_leader", "Nordics", "en"), ("specialist", "technology_leader", "DACH", "en"),
    ("specialist", "acquisition_integration", "DACH", "en"), ("specialist", "funding_build", "UK", "en"),
    ("specialist", "funding_build", "Nordics", "en"),                                                                    # 5
)


def _env_int(name: str, default: int, low: int, high: int) -> int:
    try:
        return min(max(int(os.environ.get(name, default)), low), high)
    except (TypeError, ValueError):
        return default


def _env_share(name: str, default: float) -> float:
    try:
        return min(max(float(os.environ.get(name, default)), 0.0), 1.0)
    except (TypeError, ValueError):
        return default


def per_week() -> int:
    return _env_int("RI_MARKET_SEARCH_PER_WEEK", DEFAULT_PER_WEEK, 0, 200)


def budget_share() -> float:
    return _env_share("RI_NEW_COMPANY_EXA_SHARE", DEFAULT_SHARE)


def segment_of(plan: SearchPlan) -> str:
    """The ICP segment a market search is for (the Financial Services searches keep their older identity, so their history carries over)."""
    parts = plan.source_class.split(":")
    return parts[1] if len(parts) == 3 else "fs"


def build_plans() -> list[SearchPlan]:
    out = []
    for segment, kind, region, language in SEARCHES:
        query = QUERIES[segment][kind].format(geo=REGIONS[region]) if language == "en" else LOCAL[(segment, kind, region)][1]
        source = f"market:{kind}" if segment == "fs" else f"market:{segment}:{kind}"
        out.append(SearchPlan(RULE[kind], THEME, region, language, source, WINDOW_DAYS, query))
    return out


def sync_plans(conn: Conn) -> int:
    """The saved searches, one per segment, kind, region and language (never doubled; one a person switched off stays off). Saved searches of
    an older set (the finance-only searches of the rest of Europe, for instance) are switched off, so the week's 40 stay the current 40."""
    n = 0
    plans = build_plans()
    for p in plans:
        row = conn.execute("INSERT INTO discovery_plans(plan_id, signal_rule_id, theme, geography, language, recency_days, query) VALUES (%s,%s,%s,%s,%s,%s,%s) "
                           "ON CONFLICT (plan_id) DO NOTHING RETURNING plan_id", (p.plan_id, p.signal_rule_id, THEME, p.geography, p.language, p.recency_days, p.query)).fetchone()
        n += bool(row)
    conn.execute("UPDATE discovery_plans SET enabled=false WHERE theme=%s AND enabled AND NOT (plan_id = ANY(%s))", (THEME, [p.plan_id for p in plans]))
    return n


def searched_this_week(conn: Conn, now: datetime) -> int:
    return int((q1(conn, "SELECT count(*) AS n FROM discovery_plans WHERE theme=%s AND last_run_at > %s", (THEME, now - timedelta(days=EVERY_DAYS))) or {"n": 0})["n"])


def due_plans(conn: Conn, now: datetime, limit: int) -> list[dict[str, Any]]:
    return qa(conn, "SELECT * FROM discovery_plans WHERE theme=%s AND enabled AND (last_run_at IS NULL OR last_run_at < %s) "
                    "ORDER BY last_run_at NULLS FIRST, language='en' DESC, plan_id LIMIT %s", (THEME, now - timedelta(days=EVERY_DAYS), max(0, limit)))


def hold_reason(conn: Conn, now: datetime) -> str | None:
    from ..sources.scan_rotation import account_work_behind
    from .run import _coverage_hold
    if per_week() <= 0:
        return "switched off (RI_MARKET_SEARCH_PER_WEEK is 0)"
    if account_work_behind(conn, now):
        return "the check of our own accounts is behind"
    return _coverage_hold(conn)


def run(conn: Conn, exa: ExaClient, *, est: float, now: datetime | None = None, max_new_requests: int = 60,
        auto_budget_share: float | None = None) -> dict[str, Any]:
    """The weekly pass (inside the ``discovery_run`` job with ``market_search``). Returns its figures."""
    from .run import _search_plan
    now = now or datetime.now(timezone.utc)
    out: dict[str, Any] = {"market_searches": 0, "market_results": 0, "market_requests_created": 0, "market_cost_usd": 0.0, "stopped": None}
    sync_plans(conn)
    conn.commit()
    hold = hold_reason(conn, now)
    if hold:
        out["market_search_waiting_because"] = hold
        return out
    share = budget_share() if auto_budget_share is None else min(budget_share(), auto_budget_share)
    room = per_week() - searched_this_week(conn, now)
    created = 0
    for p in due_plans(conn, now, room):
        if created >= max_new_requests:
            out["stopped"] = "per-run request limit reached"
            break
        plan = SearchPlan(p["signal_rule_id"], p["theme"], p["geography"], p["language"], "news_and_press", WINDOW_DAYS, p["query"])
        res = _search_plan(conn, exa, p, plan, est=est, now=now, room=max_new_requests - created, domains={}, share=share, requested_by=REQUESTED_BY)
        out["market_searches"] += int(res["searched"])
        out["market_results"] += res["results"]
        out["market_requests_created"] += res["created"]
        out["market_cost_usd"] = round(out["market_cost_usd"] + res["cost"], 6)
        created += res["created"]
        if res["stop"]:
            out["stopped"] = res["stop"]
            break
    conn.commit()
    return out


def schedule(conn: Conn, now: datetime | None = None) -> dict[str, Any]:
    """The scheduler lane ``market_search``: keeps the saved searches, and queues one ``discovery_run`` job a day while searches are due,
    Exa is set up and nothing holds it. The run itself enforces the weekly cap and the budget share."""
    from ..scheduler import exa_budget_set
    now = now or datetime.now(timezone.utc)
    out: dict[str, Any] = {"plans_added": sync_plans(conn), "searched_this_week": searched_this_week(conn, now), "queued": 0}
    if not exa_budget_set(conn):
        out["held_by"] = "exa_not_set_up"
        return out
    from ..sources.scan_rotation import account_work_behind
    if per_week() <= 0 or account_work_behind(conn, now):
        out["held_by"] = "switched_off" if per_week() <= 0 else "account_work_behind"
        return out
    if out["searched_this_week"] >= per_week() or not due_plans(conn, now, 1):
        return out
    _, created = enqueue(conn, "discovery_run", {"market_search": True, "requested_by": REQUESTED_BY},
                         idempotency_key=f"market-search:{now.date().isoformat()}", max_attempts=1, correlation_id="sched-market-search")
    out["queued"] = int(created)
    return out
