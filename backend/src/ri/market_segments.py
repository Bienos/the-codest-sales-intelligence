"""Demand and supply by sector and market, and white-space hypotheses (Phase 6.4). Read-only, database only, no network.

  * Demand in a cell: the reader's accounts in that sector and market with a buying signal of their own in the last DEMAND_DAYS, next to
    how many of the reader's accounts sit in the cell at all. Accounts outside the reader's scope are never counted.
  * Supply in a cell: tracked rivals with a case study we read whose client is in that sector and country, from the last CASE_YEARS. A
    rival's case study is evidence it delivers there; no case study is not evidence that it does not.
  * Ours: active proof assets whose segments fall in the sector.
  * White space: a cell with demand and at most one rival showing evidence there. Always a hypothesis, listed with what would weaken it
    (how many rivals' case studies we have read, how many cases have no country, whether we have proof of our own).

Sectors and services are coarse groups matched by keywords on free text (account segment, case client industry, case services). Text
that matches nothing is "other"; empty text is unknown and counted as unknown, never as a sector.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Any

from .db import Conn, qa
from .market_pulse import EUROPE_REST, FOUND, REGIONS

VERSION = "segments-1"
DEMAND_DAYS = 90
CASE_YEARS = 3
MIN_DEMAND = 3                  # a white-space hypothesis needs at least this many accounts with a signal of their own
MAX_RIVALS = 1                  # ...and at most this many rivals with case-study evidence in the cell

# Order matters: the first match wins ("insurance broker software" is insurance, "banking software" is banking).
SECTORS: list[tuple[str, str, str]] = [
    ("insurance", "Insurance", r"insur|reinsur|pension|claims"),
    ("payments", "Payments", r"payment|card|wallet|acquir|merchant|remittan|\bfx\b|cross-border"),
    ("banking", "Banking and lending", r"bank|lend|loan|leasing|factoring|credit|mortgage|deposit|savings"),
    ("wealth", "Wealth, markets and finance data", r"wealth|asset manag|invest|brokerage|trading|securit|custody|capital market|financial data|market infra"),
    ("fintech", "Other financial services", r"fintech|financ|regtech|accounting|cfo|spend|treasury"),
    ("health", "Healthcare", r"health|pharma|clinic|medic|patient|biotech|life science|diagnos|nutrition"),
    ("retail", "Retail and e-commerce", r"retail|e-?commerce|commerce|marketplace|grocery|fashion|consumer|food|wine|beauty|luxury"),
    ("travel", "Travel and mobility", r"travel|holiday|booking|hospitality|mobility|automotive|vehicle|\bcar\b|\bauto\b|transport|logistic|supply.?chain|maritime|marine"),
    ("industry", "Industry, energy and construction", r"industr|manufactur|energy|utilit|meter|construction|real estate|propert|equipment|joinery|road"),
    ("media", "Media, telecom and entertainment", r"media|telecom|music|podcast|audio|video|game|entertain|ebook|social|creator|adtech|martech"),
    ("public", "Public sector", r"public|government|central bank|national|municipal"),
    ("software", "Software and SaaS", r"saas|software|platform|\bit\b|cloud|data|ai\b|enterprise|erp|\bhr|iot|cyber|identity|developer"),
]
SERVICES: list[tuple[str, str, str]] = [
    ("mobile", "Mobile apps", r"mobile|android|ios|cross-platform|app\b|aso"),
    ("design", "Design and UX", r"\bux|\bui\b|ui/|design|user research|user test|wcag|customer experience|prototyp"),
    ("data_ai", "Data and AI", r"\bai\b|machine learning|\bml\b|llm|generative|data|analytics|\betl\b|search|recommend|scoring|bi\b|intelligence"),
    ("cloud", "Cloud and DevOps", r"cloud|devops|ci/cd|continuous integration|deploy|container|landing zone|migration|infrastructure|hosting"),
    ("qa", "Testing and QA", r"\bqa\b|test|quality assurance|performance engineering|penetration"),
    ("team", "Team extension", r"team extension|team augmentation|dedicated|nearshore|staff"),
    ("consulting", "Discovery and consulting", r"discovery|strategy|workshop|consult|analysis|audit|benchmark|research|coaching|agile|scrum|kanban|product manag|product owner"),
    ("build", "Web and backend build", r"backend|back-end|frontend|front-end|full-?stack|web|api|integration|middleware|microservice|software|development|engineering|platform|implementation|modernization|refactor"),
]
REGION_KEYS = [r[0] for r in REGIONS] + ["EU", "other"]
REGION_LABEL = {**{k: lbl for k, lbl, _ in REGIONS}, "EU": "Rest of Europe", "other": "Elsewhere"}


def _match(table: list[tuple[str, str, str]], text: str | None, default: str = "other") -> str | None:
    t = (text or "").strip().lower()
    if not t:
        return None
    for key, _, pat in table:
        if re.search(pat, t):
            return key
    return default


def sector_of(text: str | None) -> str | None:
    return _match(SECTORS, text)


def services_of(items: list[str] | None) -> set[str]:
    return {k for s in items or [] if (k := _match(SERVICES, s, "build"))}


def region_of(cc: str | None) -> str | None:
    c = (cc or "").strip().upper()
    if not c:
        return None
    for key, _, ccs in REGIONS:
        if c in ccs:
            return key
    return "EU" if c in EUROPE_REST else "other"


def _demand(conn: Conn, scope_sql: str, scope_args: list[Any], now: datetime) -> dict[tuple[str, str], dict[str, int]]:
    """Per (sector, region): accounts in scope, and those with a buying signal of their own in the last DEMAND_DAYS."""
    rows = qa(conn, f"""
        SELECT o.segment, o.country_code,
               EXISTS (SELECT 1 FROM signals s WHERE s.organization_id = o.id AND s.status = ANY(%s) AND s.rule_id NOT LIKE 'NEG-%%'
                       AND s.created_at > %s) AS hot
        FROM organizations o WHERE ({scope_sql})""", [list(FOUND), now - timedelta(days=DEMAND_DAYS), *scope_args])      # noqa: S608
    out: dict[tuple[str, str], dict[str, int]] = {}
    for r in rows:
        sec, reg = sector_of(r["segment"]), region_of(r["country_code"])
        if not sec or not reg:
            continue
        cell = out.setdefault((sec, reg), {"accounts": 0, "withSignal": 0})
        cell["accounts"] += 1
        cell["withSignal"] += int(bool(r["hot"]))
    return out


def _supply(conn: Conn, now: datetime) -> tuple[dict[tuple[str, str], dict[str, Any]], dict[str, dict[str, int]], dict[str, Any]]:
    """Rivals with recent case-study evidence per (sector, region); services per sector; and how complete the case data is."""
    since = now.year - CASE_YEARS
    firms = {r["key"]: r["name"] for r in qa(conn, "SELECT key, name FROM competitors WHERE NOT is_us AND retired_at IS NULL")}
    cells: dict[tuple[str, str], dict[str, Any]] = {}
    services: dict[str, dict[str, int]] = {}
    read_by: set[str] = set()
    n = no_country = no_sector = undated = old = 0
    for c in qa(conn, "SELECT competitor_key, client_industry, client_country, services, year, published_on FROM competitor_cases WHERE status='read'"):
        if c["competitor_key"] not in firms:
            continue
        read_by.add(c["competitor_key"])
        n += 1
        yr = c["year"] or (c["published_on"].year if c["published_on"] else None)
        if yr is None:
            undated += 1                  # undated work still counts as evidence of delivery; reported apart
        elif yr < since:
            old += 1
            continue
        sec, reg = sector_of(c["client_industry"]), region_of(c["client_country"])
        if not sec:
            no_sector += 1
            continue
        for s in services_of(c["services"]):
            services.setdefault(sec, {}).setdefault(s, 0)
            services[sec][s] += 1
        if not reg:
            no_country += 1
            continue
        cell = cells.setdefault((sec, reg), {"firms": set(), "cases": 0})
        cell["firms"].add(c["competitor_key"])
        cell["cases"] += 1
    out = {k: {"rivals": len(v["firms"]), "cases": v["cases"], "names": sorted(firms[f] for f in v["firms"])[:6]} for k, v in cells.items()}
    coverage = {"firmsTracked": len(firms), "firmsWithCases": len(read_by), "cases": n, "noCountry": no_country, "noSector": no_sector,
                "undated": undated, "older": old, "sinceYear": since}
    return out, services, coverage


# Proof assets are tagged with ICP segment keys (ri/icp.py), not free text. "fs" (Financial Services) is broad: an asset tagged with it counts
# toward every financial sector. "specialist" (Specialist Technology) names no sector, so it is not counted in any.
PROOF_SECTORS: dict[str, tuple[str, ...]] = {
    "fs": ("insurance", "payments", "banking", "wealth", "fintech"),
    "banks": ("banking",),
    "software": ("software",),
    "commerce": ("retail",),
    "specialist": (),
}


def _ours(conn: Conn) -> dict[str, int]:
    """Active proof assets per sector, one count per asset and sector, from the assets' ICP segment keys."""
    out: dict[str, int] = {}
    for r in qa(conn, "SELECT segments FROM proof_assets WHERE status='active'"):
        secs = {sec for k in r["segments"] or [] for sec in PROOF_SECTORS.get(k, ())}
        for sec in secs:
            out[sec] = out.get(sec, 0) + 1
    return out


def matrix(conn: Conn, scope_sql: str, scope_args: list[Any], *, with_demand: bool, now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(timezone.utc)
    demand = _demand(conn, scope_sql, scope_args, now) if with_demand else {}
    supply, services, coverage = _supply(conn, now)
    ours = _ours(conn)
    rows = []
    for key, label, _ in SECTORS + [("other", "Other", "")]:
        cells = []
        for reg in REGION_KEYS:
            d, s = demand.get((key, reg)), supply.get((key, reg))
            cells.append({"region": reg, "demand": d if with_demand else None, "supply": s or {"rivals": 0, "cases": 0, "names": []}})
        if not any((c["demand"] or {}).get("accounts") or c["supply"]["rivals"] for c in cells):
            continue
        svc = sorted((services.get(key) or {}).items(), key=lambda kv: -kv[1])
        rows.append({"sector": key, "label": label, "cells": cells, "services": [{"service": k, "cases": v} for k, v in svc], "ourProof": ours.get(key, 0)})
    return {"version": VERSION, "computedAt": now.isoformat(), "demandDays": DEMAND_DAYS, "caseYears": CASE_YEARS,
            "regions": [{"key": r, "label": REGION_LABEL[r]} for r in REGION_KEYS],
            "serviceLabels": {k: lbl for k, lbl, _ in SERVICES}, "rows": rows, "coverage": coverage, "withDemand": with_demand,
            "whiteSpace": white_space(rows, coverage) if with_demand else [],
            "note": "Demand counts only your accounts and their own buying signals. Supply counts only case studies we read; a rival with "
                    "no case study in a cell may still work there. Demand by service is not known yet."}


def white_space(rows: list[dict[str, Any]], coverage: dict[str, Any]) -> list[dict[str, Any]]:
    """Cells with demand and little rival evidence, most demand first. Hypotheses to check, with what would weaken each one."""
    out = []
    thin = coverage["firmsWithCases"] < coverage["firmsTracked"]
    for r in rows:
        for c in r["cells"]:
            d = c["demand"] or {}
            if d.get("withSignal", 0) < MIN_DEMAND or c["supply"]["rivals"] > MAX_RIVALS or c["region"] == "other":
                continue
            against = []
            if thin:
                against.append({"code": "cases_partial", "n": coverage["firmsWithCases"], "of": coverage["firmsTracked"]})
            if coverage["noCountry"]:
                against.append({"code": "cases_no_country", "n": coverage["noCountry"]})
            if not r["ourProof"]:
                against.append({"code": "no_proof_of_ours"})
            against.append({"code": "signal_not_need"})          # a signal is a reason to look, not a confirmed need for outside engineering
            out.append({"sector": r["sector"], "label": r["label"], "region": c["region"], "withSignal": d["withSignal"], "accounts": d["accounts"],
                        "rivals": c["supply"]["rivals"], "rivalNames": c["supply"]["names"], "ourProof": r["ourProof"], "against": against,
                        "status": "hypothesis"})
    out.sort(key=lambda w: (-w["withSignal"], w["rivals"], w["label"]))
    return out[:12]
