"""Weekly market search: one Exa search per kind of core signal and target region, to find companies we do not know yet.

Why: the free sources (feeds, tender portals, each account's own pages and job boards) only reach companies we already watch, or say
nothing about these kinds of news. Five kinds of news that start a buying conversation are reported in the press about companies anywhere:
a new technology leader (MAN-01), funding with a stated build (COM-01), a named programme or a vendor chosen (PRG-01 / SRC-05), a licence
granted (COM-04), and an acquisition with integration work (COM-02). Once a week each kind is searched in each target region (UK, DACH,
Nordics, Poland, the rest of Europe), in English and, where our plans already do, in the market's own language (German, Swedish, Polish):
5 kinds x 5 regions + 5 kinds x 3 languages = 40 searches, over the last ``WINDOW_DAYS`` days.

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

REGIONS = {"UK": "United Kingdom", "DACH": "Germany OR Austria OR Switzerland", "Nordics": "Sweden OR Denmark OR Norway OR Finland",
           "Poland": "Poland", "Rest of Europe": "Netherlands OR France OR Ireland OR Spain OR Italy OR Belgium OR Baltics"}
LOCAL_LANGUAGE = {"DACH": "de", "Nordics": "sv", "Poland": "pl"}
# (kind, the rule it feeds, English query, the query in the market's own language)
KINDS: tuple[tuple[str, str, str, dict[str, str]], ...] = (
    ("technology_leader", "MAN-01",
     "bank OR insurer OR fintech OR payments company appoints new chief technology officer OR CIO OR head of engineering {geo}",
     {"DACH": "Bank Versicherung Fintech ernennt neuen CTO CIO Leiter IT", "Nordics": "bank försäkringsbolag fintech utser ny CTO teknikchef IT-chef",
      "Poland": "bank ubezpieczyciel fintech powołuje nowego CTO dyrektora IT"}),
    ("funding_build", "COM-01",
     "fintech OR insurtech OR payments company raises funding round to build its platform or grow its engineering team {geo}",
     {"DACH": "Fintech Insurtech Finanzierungsrunde Millionen Plattform ausbauen Entwickler", "Nordics": "fintech tar in kapital bygga plattform utveckling",
      "Poland": "fintech pozyskał finansowanie rozwój platformy zespół programistów"}),
    ("programme_vendor", "PRG-01",
     "bank OR insurer OR payments company announces technology programme or selects technology vendor for a new platform {geo}",
     {"DACH": "Bank Versicherung startet IT-Programm wählt Technologieanbieter neue Plattform", "Nordics": "bank försäkring väljer ny teknikleverantör plattform program",
      "Poland": "bank ubezpieczyciel wybiera dostawcę technologii nowa platforma program"}),
    ("licence_granted", "COM-04",
     "fintech OR payments company OR neobank granted banking licence OR e-money licence OR payment institution licence {geo}",
     {"DACH": "Fintech erhält Banklizenz E-Geld-Lizenz Zahlungsinstitut Lizenz", "Nordics": "fintech får banktillstånd betalningsinstitut tillstånd",
      "Poland": "fintech otrzymał licencję bankową licencja instytucji płatniczej"}),
    ("acquisition_integration", "COM-02",
     "bank OR insurer OR fintech completes acquisition and plans integration of systems or platforms {geo}",
     {"DACH": "Bank Versicherung Übernahme abgeschlossen Integration der IT-Systeme", "Nordics": "bank försäkring förvärv slutfört integration av system",
      "Poland": "bank ubezpieczyciel przejęcie zakończone integracja systemów"}),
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


def build_plans() -> list[SearchPlan]:
    out = []
    for kind, rule, query, local in KINDS:
        for region, geo in REGIONS.items():
            out.append(SearchPlan(rule, THEME, region, "en", f"market:{kind}", WINDOW_DAYS, query.format(geo=geo)))
            if region in LOCAL_LANGUAGE and region in local:
                out.append(SearchPlan(rule, THEME, region, LOCAL_LANGUAGE[region], f"market:{kind}", WINDOW_DAYS, local[region]))
    return out


def sync_plans(conn: Conn) -> int:
    """The saved searches, one per kind, region and language (never doubled; one a person switched off stays off)."""
    n = 0
    for p in build_plans():
        row = conn.execute("INSERT INTO discovery_plans(plan_id, signal_rule_id, theme, geography, language, recency_days, query) VALUES (%s,%s,%s,%s,%s,%s,%s) "
                           "ON CONFLICT (plan_id) DO NOTHING RETURNING plan_id", (p.plan_id, p.signal_rule_id, THEME, p.geography, p.language, p.recency_days, p.query)).fetchone()
        n += bool(row)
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
