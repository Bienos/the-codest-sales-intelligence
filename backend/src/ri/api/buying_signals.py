"""Buying signals: the companies on the list where something is happening now that suggests they need engineering help, and why.

A signal counts as high intent when it is live and checked (an active, verified signal on a verified event, backed by a supported,
anchored claim with a web source, inside the window) at a target-market company the person may see, and at least one of these holds:

* the rule says outside demand is evidenced or inferred (demand tier D1 or D2), for example an open tender or a call for contractors;
* the rule is one of the strongest (strength 3);
* the rule is a kind of event that usually starts a buying conversation (``HIGH_INTENT_RULES``): a vendor or integrator selected for a
  programme, hiring beyond capacity, a funded programme under way, a new technology leader in the first months, funding raised to build,
  an acquisition with integration work, or a known contact in a new role.

Your research: with ``research`` on (the default; the page's "Include your research" switch, ``research=off`` in its address), the
owner's own lead-workbook signals at target companies are added (``ri.research_signals``, one read for every company in the window), marked
``origin: "your_research"`` with their workbook, counted everywhere a platform signal is, and dropped when they repeat a platform signal at
the same company (which then says ``also_in_research``). Today asks without them: it reads the log itself.

Open tenders for software work at target companies come from the same read model as the findings archive. Accounts with a stop signal
(a hiring freeze, an exclusive supplier) are held back and only counted. Context-only news (a market launch, a new product line, a
partnership) stays in the findings archive.

The answer is organised by company, not by kind of signal: one entry per company with every high-intent signal it has (one per kind,
the strongest and newest first, older news of the same kind folded into ``more``). Each company gets a strength from 1 to 3:

* 3 (strong) when they asked for outside help or it is likely (an open tender, demand tier D1 or D2);
* otherwise the strongest rule's strength (1 to 3), one step higher when two or more different kinds of signal are live at once.

``kinds`` counts companies per kind of signal for the current search, region and window but before the ``rule`` and ``family`` filters,
so the page can show every kind as a filter with its count. ``family`` narrows the list to one family of signal (the letters before the
dash: SRC buying route, CAP hiring, PRG funded project, MAN new leader, COM business event, REL relationship). ``sort`` orders the
companies: strongest first (the default), newest first, or by the lead list's own priority and score.

``pulse`` is the picture at the top of the page and does not follow the filters: across every target company the person may see, how
many companies have a signal of each family in the last 7, 30 and 90 days, how many pieces of news arrived in each of the last 13
weeks (rolling seven-day buckets ending now, so the last one is "this week"), and the strongest signal that is new this week (or, when
the week is quiet, in the last 30 days).

Each signal also carries ``why`` (one plain sentence on why it matters to us, third person, specific to the kind of signal; for a tender the
notice's own fit line when it has one) and ``why_pl`` (the Polish line when the notice has one). A tender carries what the notice says, read from
its stored summary when there is one: ``value``/``currency``, ``days_left``, ``buyer``, ``title_en``/``title_pl``, ``summary_en``/``summary_pl``,
``wants``/``wants_pl``, ``work_type``. Each company carries up to three named people to talk to (``organization.contacts``: id, name, title,
``email`` and ``linkedin`` as yes/no only, never an address) and ``organization.contacts_total``; only for people who may read contacts.

``organization.best_fit`` is the service of ours that fits the company best, from ``ri.solutions.best_fit_many`` when that module is
present; without it the field is ``None`` and the page leaves the column out.

How far each signal can be trusted comes from ``rules/signal_verdicts.yaml`` (``ri.signal_verdicts``): every signal carries ``verdict``
(core, test or cut), ``evidence_grade`` (A measured, B guidance, C logic, D direct), ``evidence_note`` and ``check_first`` (the rule's commercial questions, at most
two); its evidence carries ``grade``
(``official`` for an S1/S2 source, an official URL or a page on the company's own domain; ``reported`` otherwise); and ``warm`` says until when
it stays useful (a tender's deadline, else the signal's expiry) and the share of that time left. Each company carries ``verdict`` (core when
any of its signals is core), ``family_counts`` (signals per family, for the fingerprint) and ``warm`` (its soonest deadline when it has an open
tender, else when its last signal goes cold). ``verdict=core`` keeps only companies with a core signal; ``verdicts`` counts companies by verdict
before that filter, so the page can say how many the switch hides.

Each company carries ``organization.sector``, in the words of the Tenders page (banks, insurers, payments, lending, markets, other), read by
``ri.tender_sector`` from its name and the segment on our lists. ``sectors`` is the sector map: for each sector, how many companies there are
and how many show each family of signal, after the verdict switch but before the kind and sector filters, so every cell can be clicked.
``sector=`` keeps one sector.

Each company also carries ``weeks`` (how many pieces of news it had in each of the last 13 weeks, the same rolling seven-day buckets as the
pulse, the last one "this week") and ``heat`` (0 to 100, for "Who is lighting up"), with ``heat.parts`` saying where the points came from:

* ``kinds``: different families of signal at once, the best sign there is (up to 35 points, full at four families);
* ``core``: signals whose kind is proven to lead to buying (up to 20, full at two);
* ``strength``: the strongest signal, an open tender or outside demand counting as the strongest (up to 18);
* ``fresh``: how new the newest signal is, halving every 30 days (up to 15);
* ``signals``: how many pieces of news (up to 12, full at six).

``sort=heat`` orders the companies by heat. Both are worked out from the rows already read, so they cost no extra query.

Each company also carries ``heat_change`` ({d14, since, before, new}): its heat now minus its heat in the daily snapshot of about 14 days
ago (``ri.heat_history``, scheduler lane ``heat_snapshot``); ``since`` is the snapshot day used, ``new`` when it had no heat then, and d14 is
None while there is no snapshot that old. ``movers`` holds the side cards of "Who is lighting up", from the companies after every filter:
``rising`` (heat up most over 14 days), ``cooling`` (going cold: a warm window ending within 21 days, or heat down most, with the reason and
the date it goes cold), ``recipes`` (the commonest combinations of two or more families at one company) and ``history`` (the span of the
stored snapshots, so the page can say when changes start to show). Two small reads by day and company.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import Depends, FastAPI, Query, Request, Response

from .. import heat_history, research_signals, signal_verdicts
from ..offers import for_rules
from ..access import Principal, org_scope_sql
from ..db import Conn, qa
from ..events.classify import non_engineering_title_sql_pattern
from ..target_market import target_region, target_sql
from .auth import require

log = logging.getLogger(__name__)
TENDERS_SOON_DAYS = 15     # "tenders close in the next 15 days", on the pulse

# Kinds of event that start a buying conversation even before outside demand is proven (on top of every D1/D2 or strength-3 rule).
HIGH_INTENT_RULES = (
    "SRC-01", "SRC-02", "SRC-03", "SRC-04", "SRC-05", "SRC-06",       # a buying route is open: tender, panel, re-tender, integrator or vendor chosen, contractor call
    "SRC-07", "SRC-09", "SRC-10",                                     # a pre-tender notice; a known supplier of theirs in trouble: the tender is coming (SRC-08, a rival's case study, is context, not a trigger);
                                                                      # their own job ad names an outside engineering partner
    "CAP-01", "CAP-02", "CAP-03", "CAP-04", "CAP-05", "CAP-07",       # hiring beyond capacity, contract roles, hard-to-fill roles, two roles in our stacks,
                                                                      # production AI roles, a leader asking for a partner
    "PRG-01", "PRG-02", "PRG-03", "PRG-04", "PRG-05", "PRG-06", "PRG-07", "PRG-08",
    "PRG-09", "PRG-10", "PRG-11", "PRG-12", "PRG-13", "PRG-14", "PRG-15", "PRG-16",   # a funded programme is under way with named systems
    "MAN-01", "MAN-03", "MAN-04",                                     # a new technology leader in the first months, or naming a programme
    "COM-01", "COM-02",                                               # funding raised for a stated build, an acquisition with integration work
    "REL-01", "REL-03", "REL-05", "REL-07",                           # someone who knows us moves or asks
)
ALONGSIDE_ONLY = ("CAP-03",)       # counts only next to a signal of another family at the same company (its verdict note)
# The list keeps every company: at most PER_COMPANY signals each, strongest first, MAX_ROWS in all. Before 18 Dec 2026 one cut at 600 rows
# (strongest first over every company) dropped whole companies and made the per-kind counts too low once about 1,900 signals were live.
PER_COMPANY = 12
MAX_ROWS = 3000
SORTS = ("strength", "newest", "priority", "heat")
FAMILIES = ("SRC", "CAP", "PRG", "MAN", "COM", "REL")                 # the fixed order of the families on the page
# Your research: a workbook signal whose kind maps to no rule family is "Other research" (ri.research_signals). It is listed after the six
# families, and only where there is one (the pulse's fixed rows stay the six).
ALL_FAMILIES = (*FAMILIES, research_signals.RESEARCH_FAMILY)
FRESH_DAYS = 14
PULSE_DAYS = 90
PULSE_WINDOWS = (7, 30, 90)
PULSE_WEEKS = 13
# Heat: the most each part can add (they sum to 100), where each part is full, and how fast freshness halves.
HEAT_WEIGHTS = {"kinds": 35, "core": 20, "strength": 18, "fresh": 15, "signals": 12}
HEAT_FULL = {"kinds": 4, "core": 2, "signals": 6}
HEAT_HALF_LIFE_DAYS = 30
_GROUP_INTENT = {"SRC": "route", "CAP": "capacity", "PRG": "programme", "MAN": "leader", "COM": "business", "REL": "relationship", "REG": "deadline"}
_PRIORITY_RANK = {"P1": 0, "P2": 1, "P3": 2}

# Why each kind of signal matters to The Codest, in one plain sentence about them (not an outreach opener). Used when the event has no reason of its own.
RULE_WHY: dict[str, str] = {
    "SRC-01": "They are buying software work now and a deadline is set, so we can bid or talk to the buyer before it closes.",
    "SRC-02": "A supplier panel is open. Getting on it gives us access to the work that follows.",
    "SRC-04": "An integrator won the programme. The integration and custom work around it may still be open to partners.",
    "SRC-05": "A platform was chosen, and the integration work around it still needs a team.",
    "SRC-06": "They asked for contract engineers, so they are short of people on a named system.",
    "SRC-07": "They have announced that they plan to buy this software work. We can talk to them before the tender is written.",
    "SRC-09": "One of their suppliers, a competitor of ours, is in trouble. A client re-checks its supplier at such a time, so a second supplier gets a hearing. Background only: never name the competitor or its trouble.",
    "SRC-10": "Their own job ad says the team works with an outside engineering partner, so they already buy outsourced engineering. The person they hire will manage that partner: offer a second or better supplier.",
    "SRC-08": "Another engineering firm shows them as a client, so they already buy outsourced engineering. This is background for the conversation: never name the competitor.",
    "CAP-01": "They are hiring several engineers for one platform. A team extension can start sooner than hiring.",
    "CAP-02": "Contract roles on a named system mean the work has a date and the team is short.",
    "CAP-03": "An engineering role has been on their site for a month or more, so they still need people and the work waits. An engineer from us can start while they keep looking.",
    "CAP-04": "They are hiring in stacks where we have done the work before (Ruby on Rails, Python, Java, React, Vue, TypeScript, AWS).",
    "CAP-05": "They are taking AI from a pilot into production, which is work for our AI and data engineers.",
    "CAP-06": "They are hiring for test automation or reliability, which a QA team from us can take on.",
    "PRG-01": "A core banking replacement needs extra engineers for integrations, data migration and testing.",
    "PRG-02": "A cloud or data platform move has workstreams that a delivery team can own.",
    "PRG-06": "A payments scheme change comes with fixed test dates, which suits a dedicated delivery team.",
    "MAN-01": "A new technology leader sets the roadmap and the team model in the first months, a good time to introduce us.",
    "REL-03": "Someone who knows us has started a new role, so there is a warm way in.",
    "REL-07": "They wrote to us themselves. How fast we answer matters most.",
    "REL-02": "They answered our email with interest, so a call is the natural next step.",
    "REL-01": "They took our report or came to our event, so they know the topic matters to them.",
    "COM-01": "New funding usually brings a product plan that needs engineers quickly.",
    "COM-02": "Integration work after an acquisition has a hard date, and teams are often short.",
    "COM-03": "A launch in a new market brings payments, compliance and integration work with a fixed date.",
    "COM-04": "A new licence means a fixed date for the platform behind the launch.",
    "COM-05": "A customer go-live puts the integration work on a fixed date.",
    "COM-06": "A new product line needs new integrations while the current platform keeps running.",
    "COM-07": "A partnership with integration scope means connector and API work on a timeline.",
    "COM-08": "A cost programme with a technology scope often means retiring old systems while the business keeps running.",
}
FAMILY_WHY = {
    "SRC": "They have a way to buy engineering help open right now.",
    "CAP": "They are short of engineers, which is where a team extension helps.",
    "PRG": "A funded programme is under way and usually needs extra engineering.",
    "MAN": "A new technology leader is setting the roadmap and the team model.",
    "COM": "A business event like this usually brings build or integration work with a date.",
    "REL": "Someone who knows us is involved, so there is a warm way in.",
}
DEFAULT_WHY = "News like this usually comes with engineering work on a date."
MAX_CONTACTS = 3
# A company the platform found in the news (ri.identity.discovery) carries ``organization.discovered_at`` for this many days (the "New" mark);
# ``discovered=30`` keeps only those, and ``totals.discovered`` counts them before that filter.
DISCOVERED_DAYS = 30


def _why(rule_id: str, fit: Any, notice: dict[str, Any] | None = None) -> tuple[str, str | None, bool]:
    """(English line, Polish line when we have one, whether the line is about this very event rather than the kind of signal)."""
    if notice and notice.get("fit_reason"):
        return str(notice["fit_reason"]), notice.get("fit_reason_pl"), True
    if isinstance(fit, dict) and fit.get("reason") and fit.get("level") != "none":
        return str(fit["reason"]), None, True
    return RULE_WHY.get(rule_id) or FAMILY_WHY.get(rule_id[:3]) or DEFAULT_WHY, None, False


def _intent(rule_id: str, tier: str, strength: int) -> str:
    """Why this signal made the list, as a code the page turns into words."""
    if tier == "D1":
        return "outside_demand"
    if tier == "D2":
        return "need_likely"
    if strength >= 3:
        return "strong"
    return _GROUP_INTENT.get(rule_id[:3], "other")


def _rank(item: dict[str, Any]) -> int:
    if item["tender"]:
        return 0
    return {"outside_demand": 0, "need_likely": 1, "strong": 2}.get(item["intent"], 3)


def _ts(v: Any) -> float:
    return v.timestamp() if isinstance(v, datetime) else 0.0


def _verdict(rule_id: str) -> dict[str, Any]:
    """How far this kind of signal can be trusted, and what to check before acting on it (the rule's commercial questions)."""
    v = signal_verdicts.of(rule_id)
    return {"verdict": v["verdict"], "evidence_grade": v["evidence"], "evidence_note": v["note"], "check_first": _check_first(rule_id)}


def _check_first(rule_id: str) -> list[str]:
    """The questions to answer before acting on this kind of signal (``commercial_questions`` in rules/signal_rules.yaml), at most two."""
    try:
        from ..feed import _load
        rule = _load()["rules"].get(rule_id) or {}
    except Exception:  # noqa: BLE001  (the questions are a help, never a reason for the page to fail)
        log.exception("signal rules unreadable; buying signals are shown without what to check first")
        return []
    return [str(q) for q in (rule.get("commercial_questions") or [])[:2]]


def _host(url: Any) -> str:
    from urllib.parse import urlparse
    try:
        return (urlparse(str(url or "")).hostname or "").lower().removeprefix("www.")
    except ValueError:
        return ""


def _grade(tier: Any, official_url: Any, url: Any, domain: Any) -> str:
    """official: the company's own site, a filing or a notice (an S1/S2 source, an official URL, or a page on the company's own domain); else reported."""
    if tier in ("S1", "S2") or official_url:
        return "official"
    host, own = _host(url), str(domain or "").lower().removeprefix("www.")
    return "official" if own and host and (host == own or host.endswith("." + own)) else "reported"


def _when(v: Any) -> datetime | None:
    if isinstance(v, datetime):
        return v if v.tzinfo else v.replace(tzinfo=timezone.utc)
    if isinstance(v, str) and v:
        try:
            d = datetime.fromisoformat(v.replace("Z", "+00:00"))
        except ValueError:
            return None
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    return None


def _warm(happened: Any, until: Any, now: datetime) -> dict[str, Any]:
    """Until when a signal stays useful and the share of that time left (1 just after it happened, 0 when it goes cold); None when it never expires."""
    end, start = _when(until), _when(happened)
    if end is None:
        return {"until": None, "left": None}
    total = (end - start).total_seconds() if start else None
    left = (end - now).total_seconds()
    share = max(0.0, min(1.0, left / total)) if total and total > 0 else (1.0 if left > 0 else 0.0)
    return {"until": end, "left": round(share, 3)}


def _strength(signals: list[dict[str, Any]]) -> tuple[int, str]:
    """How strongly one company's signals point to a need right now (1 to 3), and the main reason, as a code the page turns into words."""
    # several kinds lift the level only when they come from different families: three hiring rules read from the same job ads are one
    # story (CAP-01, CAP-03 and CAP-06 at one company), hiring and a new product line are two
    kinds = len({s["rule_id"][:3] for s in signals})
    top = max((s["strength"] for s in signals), default=1)
    if any(s["tender"] or s["intent"] == "outside_demand" for s in signals):
        return 3, "outside_demand"
    if any(s["intent"] == "need_likely" for s in signals):
        return 3, "need_likely"
    level = max(1, min(3, top + (1 if kinds > 1 else 0)))
    if kinds > 1:
        return level, "several"
    return level, "strong_kind" if top >= 3 else "clear" if level == 2 else "early"


def _signals(conn: Conn, p: Principal, *, days: int, q: str, org_ids: list[str] | None = None) -> list[dict[str, Any]]:
    """The live high-intent signals in the window at target companies; with ``org_ids``, at those companies instead (target or not: the
    people pages show a person's company whatever its state)."""
    from .search import all_like, tokens

    where, args = org_scope_sql(p, "o.id")
    companies, cargs = ("o.id = ANY(%s::uuid[])", [list(org_ids)]) if org_ids is not None else (target_sql(), [])
    terms = tokens(q) or ([q.strip()] if q.strip() else [])
    match, search_args = all_like("concat_ws(' ', o.display_name, o.canonical_domain, e.summary, l.signal)", terms) if terms else ("TRUE", [])
    rows = qa(conn, f"""
      SELECT * FROM (
        SELECT s.id::text AS signal_id, s.rule_id, s.strength, s.demand_tier,
               row_number() OVER (PARTITION BY o.id ORDER BY s.demand_tier, s.strength DESC,
                   (CASE WHEN e.event_at > now() THEN s.effective_from ELSE coalesce(e.event_at, e.pub_at, s.effective_from) END) DESC, s.id) AS company_rank,
               l.signal AS rule_name, l.grp AS rule_group, l.ordinal, l.who_to_contact,
               e.id::text AS event_id, e.event_type, e.summary, e.attrs->'fit' AS fit,
               e.attrs->>'summary_en' AS summary_en, e.attrs->>'summary_pl' AS summary_pl,
               (CASE WHEN e.event_at > now() THEN s.effective_from ELSE coalesce(e.event_at, e.pub_at, s.effective_from) END) AS happened, s.expires_at,
               o.id::text AS organization_id, o.country_code, o.canonical_domain AS org_domain, coalesce(st.stopped, false) AS stopped,
               ev.excerpt, ev.translation, ev.url, ev.source_name, ev.published_at, ev.source_tier, ev.official_url
        FROM signals s
        JOIN events e ON e.id=s.event_id AND e.subject_org_id=s.organization_id
        JOIN organizations o ON o.id=s.organization_id
        JOIN legacy_signals l ON l.id=s.rule_id
        LEFT JOIN account_scores st ON st.organization_id=o.id
        JOIN LATERAL (
            SELECT c.evidence_anchor AS excerpt, c.object_json->>'anchor_en' AS translation,
                   coalesce(sd.canonical_url, c.object_json->>'official_url', c.object_json->>'url') AS url,
                   src.display_name AS source_name, coalesce(sd.published_at, e.pub_at) AS published_at,
                   src.source_tier, c.object_json->>'official_url' AS official_url
            FROM event_claims ec JOIN claims c ON c.id=ec.claim_id
            LEFT JOIN source_documents sd ON sd.id=c.source_document_id
            LEFT JOIN sources src ON src.source_id=sd.source_id
            WHERE ec.event_id=e.id AND ec.claim_id=ANY(s.evidence_claim_ids)
              AND c.status='supported' AND (c.claim_kind='structured' OR (c.claim_kind='quote' AND c.anchor_verified))
              AND (c.valid_to IS NULL OR c.valid_to>now())
              AND coalesce(sd.canonical_url, c.object_json->>'official_url', c.object_json->>'url') ~* '^https?://'
            ORDER BY CASE src.source_tier WHEN 'S1' THEN 1 WHEN 'S2' THEN 2 WHEN 'S3' THEN 3 WHEN 'S4' THEN 4 ELSE 5 END, c.id
            LIMIT 1
        ) ev ON TRUE
        WHERE s.status='active' AND s.verification_status='verified' AND (s.expires_at IS NULL OR s.expires_at>now())
          AND e.verification_status='verified' AND e.lifecycle_status='active' AND NOT e.is_historical_replay
          AND e.lane IS DISTINCT FROM 'public' AND s.rule_id NOT LIKE 'NEG-%%'
          AND (s.demand_tier IN ('D1','D2') OR s.strength >= 3 OR s.rule_id = ANY(%s))
          AND (CASE WHEN e.event_at > now() THEN s.effective_from ELSE coalesce(e.event_at, e.pub_at, s.effective_from) END) > now() - make_interval(days => %s)
          AND (CASE WHEN e.event_at > now() THEN s.effective_from ELSE coalesce(e.event_at, e.pub_at, s.effective_from) END) <= now()
          AND (e.event_type NOT IN ('engineering_job_opened','contractor_job_opened','job_hard_to_fill')
               OR (coalesce(e.attrs->>'title','') !~* %s AND (NOT (e.attrs ? 'job_id') OR EXISTS (
                   SELECT 1 FROM job_postings j WHERE j.provider=e.attrs->>'provider' AND j.board=e.attrs->>'board'
                   AND j.job_id=e.attrs->>'job_id' AND j.open_status='open'))))
          AND ({where}) AND {companies} AND ({match})
      ) ranked
      WHERE company_rank <= %s
      ORDER BY demand_tier, strength DESC, happened DESC, signal_id
      LIMIT %s
        """, [list(HIGH_INTENT_RULES), days, non_engineering_title_sql_pattern(), *args, *cargs, *search_args, PER_COMPANY, MAX_ROWS])      # noqa: S608
    return worth_showing(rows)


def worth_showing(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """What the verdicts (rules/signal_verdicts.yaml) say must not stand as a buying signal on its own: a 'cut' rule never does, and CAP-03
    (a role still open after 30 days, a third of all live signals in Dec 2026) counts only alongside a signal of another family at the same
    company."""
    from .. import signal_verdicts
    rows = [r for r in rows if signal_verdicts.of(r["rule_id"])["verdict"] != "cut"]
    families: dict[str, set[str]] = {}
    for r in rows:
        families.setdefault(r["organization_id"], set()).add(r["rule_id"][:3])
    return [r for r in rows if r["rule_id"] not in ALONGSIDE_ONLY or len(families[r["organization_id"]]) > 1]


def _notice_extras(conn: Conn, tenders: list[dict[str, Any]], now: datetime) -> dict[tuple[str, str], dict[str, Any]]:
    """What the stored notice says about each open tender: value, plain-language title and summary, what they want, and the notice's own fit line.
    Never fails the page: without the notice (or the helpers) the tender is shown with what the finding already holds."""
    keys = {(t["organization_id"], t["tender"]["notice_id"]) for t in tenders if t.get("tender") and t["tender"].get("notice_id")}
    if not keys:
        return {}
    try:
        from ..tenders import notice_value, public_summary, value_eur
        with conn.transaction():
            rows = qa(conn, """SELECT n.notice_id, n.buyer_org_id::text AS org_id, n.buyer_name, n.source_id, n.value_if_reported, n.source_detail, n.summary, n.deadline_at
                               FROM procurement_notices n WHERE n.notice_id = ANY(%s) AND n.buyer_org_id = ANY(%s::uuid[])""",
                      [sorted({k[1] for k in keys}), sorted({k[0] for k in keys})])
    except Exception:  # noqa: BLE001  (the extras are optional; the list must still load)
        log.exception("tender details failed; the buying signals list is shown without them")
        return {}
    out: dict[tuple[str, str], dict[str, Any]] = {}
    for r in rows:
        key = (r["org_id"], r["notice_id"])
        if key not in keys:
            continue
        detail = r["source_detail"] if isinstance(r["source_detail"], dict) else {}
        value, currency, _ = notice_value(r["source_id"], r["value_if_reported"], detail)
        summary = public_summary(r["summary"]) or {}
        fit = summary.get("fit") if isinstance(summary.get("fit"), dict) else {}
        deadline = r["deadline_at"]
        extra: dict[str, Any] = {
            "buyer": r["buyer_name"], "value": value, "currency": currency, "value_eur": value_eur(value, currency),
            "days_left": max(0, int((deadline - now).total_seconds() // 86400)) if isinstance(deadline, datetime) else None,
            "title_en": summary.get("title_en"), "title_pl": summary.get("title_pl"), "summary_en": summary.get("summary_en"), "summary_pl": summary.get("summary_pl"),
            "wants": summary.get("wants"), "wants_pl": summary.get("wants_pl"), "work_type": summary.get("work_type"),
            "fit_reason": fit.get("reason") if fit.get("level") in ("strong", "possible") else None, "fit_reason_pl": fit.get("reason_pl") if fit.get("level") in ("strong", "possible") else None,
        }
        out[key] = {k: v for k, v in extra.items() if v not in (None, "", [])}
    return out


def _contacts(conn: Conn, p: Principal, ids: list[str], lead_rule: dict[str, str]) -> dict[str, dict[str, Any]]:
    """Up to three named people to talk to at each company, best title for the lead signal first, then people with an email. Only yes or no for the
    email and LinkedIn: no address or link leaves here. Empty for someone who may not read contacts."""
    if not ids or not p.can("contacts.read"):
        return {}
    try:
        from ..outbound.signal_campaigns import _rank as title_rank
        with conn.transaction():
            rows = qa(conn, """
                SELECT em.organization_id::text AS org_id, pe.id::text AS id, pe.full_name AS name, em.title,
                       (pe.work_email IS NOT NULL) AS email, (pe.linkedin_url IS NOT NULL) AS linkedin
                FROM employment em JOIN people pe ON pe.id=em.person_id AND pe.erased_at IS NULL AND NOT pe.suppressed
                WHERE em.organization_id = ANY(%s::uuid[]) AND (em.valid_to IS NULL OR em.valid_to >= current_date)""", [ids])
    except Exception:  # noqa: BLE001  (the names are optional; the list must still load)
        log.exception("contacts failed; the buying signals list is shown without them")
        return {}
    by_org: dict[str, dict[str, dict[str, Any]]] = {}
    for r in rows:
        by_org.setdefault(r["org_id"], {}).setdefault(r["id"], r)
    out: dict[str, dict[str, Any]] = {}
    for oid, people in by_org.items():
        rule = lead_rule.get(oid, "")
        ranked = sorted(people.values(), key=lambda r: (title_rank(r["title"], rule), not r["email"], not r["title"], r["name"].lower()))
        out[oid] = {"contacts": [{"id": r["id"], "name": r["name"], "title": r["title"], "email": bool(r["email"]), "linkedin": bool(r["linkedin"])} for r in ranked[:MAX_CONTACTS]],
                    "contacts_total": len(ranked)}
    return out


def _companies(conn: Conn, p: Principal, ids: list[str]) -> dict[str, dict[str, Any]]:
    """Company facts and how many people we could write to there (an address on file, not opted out)."""
    if not ids:
        return {}
    where, args = org_scope_sql(p, "o.id")
    rows = qa(conn, f"""
        SELECT o.id::text AS id, o.display_name AS name, o.country_code AS country, o.segment, o.employees_estimate AS employees,
               o.employees_uncertain, o.canonical_domain AS domain, o.logo_url, o.list_priority, o.list_score,
               o.list_icp_segment, o.list_eligibility, o.entity_type,
               (SELECT count(DISTINCT em.person_id) FROM employment em JOIN people pe ON pe.id=em.person_id AND pe.erased_at IS NULL
                WHERE em.organization_id=o.id) AS people,
               (SELECT count(DISTINCT em.person_id) FROM employment em JOIN people pe ON pe.id=em.person_id AND pe.erased_at IS NULL
                AND pe.work_email IS NOT NULL AND NOT pe.suppressed WHERE em.organization_id=o.id) AS people_with_email,
               EXISTS (SELECT 1 FROM watchlist w WHERE w.organization_id=o.id AND w.user_email=%s) AS watched,
               (SELECT nd.created_at FROM new_company_candidates nd WHERE nd.organization_id=o.id AND nd.origin='discovery'
                AND nd.status <> 'rejected' AND nd.created_at > now() - make_interval(days => %s)) AS discovered_at
        FROM organizations o WHERE o.id = ANY(%s::uuid[]) AND ({where})""", [p.email, DISCOVERED_DAYS, ids, *args])      # noqa: S608
    out = {r["id"]: {**r, "region": target_region(r["country"]), "best_fit": None, "sector": _sector(r),
                     "list_score": float(r["list_score"]) if r["list_score"] is not None else None} for r in rows}
    for o in out.values():
        for k in ("list_icp_segment", "list_eligibility", "entity_type"):
            o.pop(k, None)
    for oid, fit in _best_fit(conn, list(out)).items():
        if oid in out:
            out[oid]["best_fit"] = fit
    return out


def _sector(o: dict[str, Any]) -> str:
    """The company's sector in the words of the Tenders page (ri.tender_sector): banks, insurers, payments, lending, markets or other. Read
    from the name and the segment on our lists, by the same rules that sort tender buyers, so a bank is a bank on both pages."""
    from ..tender_sector import classify, group_of
    s = classify(o.get("name"), segment=o.get("segment"), list_segment=o.get("list_icp_segment"), list_eligibility=o.get("list_eligibility"),
                 entity_type=o.get("entity_type"))
    return group_of(s.sector, s.kind)


def _sector_map(companies: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Sector by family of signal: for each sector, how many companies show each family (a company with two kinds counts in both columns).
    Sectors in the Tenders page's order, banks first; sectors with no company are left out."""
    from ..tender_sector import GROUPS
    rows: dict[str, dict[str, Any]] = {}
    for c in companies:
        sector = c["organization"].get("sector") or "other"
        row = rows.setdefault(sector, {"sector": sector, "companies": 0, "families": {}})
        row["companies"] += 1
        for fam in {s["rule_id"][:3] for s in c["signals"]}:
            row["families"][fam] = row["families"].get(fam, 0) + 1
    return [rows[g] for g in GROUPS if g in rows]


def _best_fit(conn: Conn, ids: list[str]) -> dict[str, dict[str, Any]]:
    """The service of ours that fits each company best, when the fit engine (``ri.solutions``) is available. Never fails the page."""
    if not ids:
        return {}
    try:
        from .. import solutions      # type: ignore[attr-defined]
        fn = getattr(solutions, "best_fit_many", None)
    except ImportError:
        return {}
    if fn is None:
        return {}
    try:
        with conn.transaction():          # a savepoint: a failing fit query must not abort the page's transaction
            raw = fn(conn, ids) or {}
    except Exception:  # noqa: BLE001  (the column is optional; the list must still load)
        log.exception("best_fit_many failed; the buying signals list is shown without it")
        return {}
    out: dict[str, dict[str, Any]] = {}
    for oid, fit in dict(raw).items():
        shaped = _shape_fit(fit)
        if shaped:
            out[str(oid)] = shaped
    return out


def _shape_fit(fit: Any) -> dict[str, Any] | None:
    """One company's best fit as {key, name, reason, level, score}: the page needs a short service name and one line why.
    ``best_fit_many`` returns {service, label, score, level, why}; other shapes are read leniently so the page never breaks on a change."""
    if fit is None:
        return None
    if isinstance(fit, list):
        fit = fit[0] if fit else None
        if fit is None:
            return None
    if isinstance(fit, str):
        return {"key": None, "name": fit, "reason": None, "level": None, "score": None}
    if not isinstance(fit, dict):
        return None
    inner = fit.get("solution") if isinstance(fit.get("solution"), dict) else fit
    name = inner.get("label") or inner.get("short_name") or inner.get("name") or inner.get("title") or fit.get("name") or fit.get("service")
    if not name:
        return None
    reason = fit.get("why") or fit.get("reason") or fit.get("summary")
    if isinstance(reason, list):
        reason = "; ".join(str(x) for x in reason[:2]) or None
    level = fit.get("level")
    return {"key": inner.get("service") or inner.get("key") or inner.get("id") or fit.get("key"), "name": str(name),
            "reason": str(reason) if reason else None, "level": level if level in ("strong", "possible", "weak") else None,
            "score": fit.get("score") if isinstance(fit.get("score"), (int, float)) else None}


def _sort_key(sort: str):
    if sort == "heat":
        return lambda c: (-c["heat"]["score"], -c["heat"]["families"], -_ts(c["latest"]), c["organization"]["name"].lower())
    if sort == "newest":
        return lambda c: (-_ts(c["latest"]), -c["strength"], c["organization"]["name"].lower())
    if sort == "priority":
        return lambda c: (_PRIORITY_RANK.get(c["organization"]["list_priority"] or "", 9), -(c["organization"]["list_score"] or -1),
                          -c["strength"], -_ts(c["latest"]), c["organization"]["name"].lower())
    return lambda c: (-c["strength"], -c["kinds"], min(_rank(s) for s in c["signals"]), -_ts(c["latest"]),
                      _PRIORITY_RANK.get(c["organization"]["list_priority"] or "", 9), c["organization"]["name"].lower())


def platform_item(r: dict[str, Any], now: datetime) -> dict[str, Any]:
    """One row of ``_signals`` as a signal on the page."""
    return {"id": r["signal_id"], "rule_id": r["rule_id"], "strength": int(r["strength"]), "demand_tier": r["demand_tier"],
            "intent": _intent(r["rule_id"], r["demand_tier"], int(r["strength"])),
            "event_id": r["event_id"], "event_type": r["event_type"], "summary": r["summary"],
            "summary_en": r["summary_en"], "summary_pl": r["summary_pl"], "happened": r["happened"], "fit": r["fit"], "tender": None,
            "evidence": {"quote": r["excerpt"], "translation": r["translation"], "url": r["url"], "source": r["source_name"], "published_at": r["published_at"],
                         "grade": _grade(r["source_tier"], r["official_url"], r["url"], r["org_domain"])},
            "organization_id": r["organization_id"], "warm": _warm(r["happened"], r["expires_at"], now), **_verdict(r["rule_id"]),
            **dict(zip(("why", "why_pl", "why_specific"), _why(r["rule_id"], r["fit"]), strict=True))}


def _rule_meta(conn: Conn, meta: dict[str, dict[str, Any]], rule_ids: set[str]) -> None:
    """The names of rules seen only through a tender or the workbooks (one small read), and "Other research" for what maps to no rule."""
    missing = sorted(r for r in rule_ids if r not in meta and r != research_signals.RESEARCH_RULE)
    if missing:
        for row in qa(conn, "SELECT id, signal, grp, ordinal, who_to_contact FROM legacy_signals WHERE id = ANY(%s)", (missing,)):
            meta[row["id"]] = {"name": row["signal"], "group": row["grp"], "ordinal": row["ordinal"], "who_to_contact": row["who_to_contact"]}
    if research_signals.RESEARCH_RULE in rule_ids:
        meta.setdefault(research_signals.RESEARCH_RULE, {"name": research_signals.RESEARCH_NAME, "group": "Your research", "ordinal": 998, "who_to_contact": None})


def _collect(conn: Conn, p: Principal, *, days: int, region: str, q: str, research: bool = True) -> tuple[list[dict[str, Any]], set[str], dict[str, dict[str, Any]]]:
    """Every live high-intent signal in the window, one entry per piece of news (strongest and newest first), the companies held back
    by a stop signal, and the names of the rules seen. With ``research`` (the default), the owner's own workbook signals at target companies
    too (``ri.research_signals``: one more read), less those that repeat a platform signal at the same company."""
    from ..findings import findings

    raw: list[dict[str, Any]] = []
    tender_events: set[str] = set()
    # Open tenders for software work at target companies (the same checks as the findings archive and Today).
    for t in findings(conn, p, scope="archive", days=days, limit=50, kind="tender", region=region, search=q, qualification="target"):
        tender_events.update(str(x) for x in t["event_ids"])
        ev = t["evidence"][0] if t["evidence"] else None
        raw.append({"id": str(t["id"]), "rule_id": "SRC-01", "strength": 3, "demand_tier": "D1", "intent": "outside_demand",
                    "event_id": str(t["id"]), "event_type": t["type"], "summary": t["tender"].get("title") or t["summary"],
                    "summary_en": t.get("summary_en"), "summary_pl": t.get("summary_pl"), "happened": t["happened"], "fit": t.get("why"),
                    "tender": {k: t["tender"].get(k) for k in ("deadline", "url", "title", "scope", "notice_id", "checked_at")},
                    "evidence": {"quote": ev["claim"], "translation": ev.get("translation"), "url": ev["url"], "source": ev["source"],
                                 "published_at": ev["published_at"], "grade": "official"} if ev else {"quote": None, "translation": None, "url": t["tender"]["url"],
                                                                                                      "source": None, "published_at": None, "grade": "official"},
                    "organization_id": str(t["organization"]["id"]), **_verdict("SRC-01")})

    now = datetime.now(timezone.utc)
    for item in raw:           # an open tender stays useful until its deadline
        item["warm"] = _warm(item["happened"], (item["tender"] or {}).get("deadline"), now)
    extras = _notice_extras(conn, raw, now)
    for item in raw:           # the tenders so far: what the notice says, and why it matters
        extra = extras.get((item["organization_id"], (item["tender"] or {}).get("notice_id")))
        if extra:
            item["tender"] = {**item["tender"], **extra}
        item["why"], item["why_pl"], item["why_specific"] = _why(item["rule_id"], item["fit"], extra)

    held_back: set[str] = set()
    meta: dict[str, dict[str, Any]] = {}
    for r in _signals(conn, p, days=days, q=q):
        if region and target_region(r["country_code"]) != region:
            continue
        if r["stopped"]:
            held_back.add(r["organization_id"])
            continue
        meta.setdefault(r["rule_id"], {"name": r["rule_name"], "group": r["rule_group"], "ordinal": r["ordinal"], "who_to_contact": r["who_to_contact"]})
        if r["event_id"] in tender_events:
            continue        # already listed as an open tender
        raw.append(platform_item(r, now))

    if research:
        mine = []
        for s in research_signals.for_targets(conn, p, days=days, q=q, now=now):
            if region and target_region(s["_country"]) != region:
                continue
            if s["_stopped"]:
                held_back.add(s["organization_id"])
                continue
            mine.append(research_signals.public(s))
        raw.extend(research_signals.dedupe(raw, mine))
    _rule_meta(conn, meta, {i["rule_id"] for i in raw})
    return raw, held_back, meta


def _age(happened: Any, now: datetime) -> int | None:
    return max(0, (now - happened).days) if isinstance(happened, datetime) else None


def _week_buckets(now: datetime) -> list[tuple[datetime, datetime]]:
    """The last PULSE_WEEKS rolling seven-day buckets, oldest first, the last one ending now ("this week")."""
    out = []
    for i in range(PULSE_WEEKS):
        end = now - timedelta(days=7 * (PULSE_WEEKS - 1 - i))
        out.append((end - timedelta(days=7), end))
    return out


def _weeks(rows: list[dict[str, Any]], buckets: list[tuple[datetime, datetime]]) -> list[int]:
    """Pieces of news (distinct events) in each bucket."""
    return [len({r["event_id"] for r in rows if isinstance(r["happened"], datetime) and start < r["happened"] <= end}) for start, end in buckets]


def _heat(signals: list[dict[str, Any]], news: int, age_days: int | None) -> dict[str, Any]:
    """How hot a company is, 0 to 100, and where the points came from (see the module notes). Kinds weigh most, then core signals, the
    strongest signal, freshness and the number of pieces of news."""
    families = len({s["rule_id"][:3] for s in signals})
    core = sum(1 for s in signals if s.get("verdict") == "core")
    top = max((3 if s.get("tender") or s.get("demand_tier") in ("D1", "D2") else int(s.get("strength") or 1) for s in signals), default=0)
    fresh = 0.5 ** (age_days / HEAT_HALF_LIFE_DAYS) if age_days is not None else 0.0
    parts = {
        "kinds": HEAT_WEIGHTS["kinds"] * min(families, HEAT_FULL["kinds"]) / HEAT_FULL["kinds"],
        "core": HEAT_WEIGHTS["core"] * min(core, HEAT_FULL["core"]) / HEAT_FULL["core"],
        "strength": HEAT_WEIGHTS["strength"] * min(top, 3) / 3,
        "fresh": HEAT_WEIGHTS["fresh"] * fresh,
        "signals": HEAT_WEIGHTS["signals"] * min(news, HEAT_FULL["signals"]) / HEAT_FULL["signals"],
    }
    return {"score": max(0, min(100, round(sum(parts.values())))), "parts": {k: round(v, 1) for k, v in parts.items()},
            "families": families, "core": core, "news": news}


def _group(raw: list[dict[str, Any]], orgs: dict[str, dict[str, Any]], now: datetime) -> list[dict[str, Any]]:
    """One entry per company with one line per kind of signal; older news of the same kind at the same company is folded into ``more``.
    Each company also gets its news per week and its heat, from the same rows."""
    seen: dict[tuple[str, str], dict[str, Any]] = {}
    by_org: dict[str, dict[str, Any]] = {}
    rows_of: dict[str, list[dict[str, Any]]] = {}
    for r in raw:
        org = orgs.get(r["organization_id"])
        if not org:
            continue
        rows_of.setdefault(org["id"], []).append(r)
        key = (r["organization_id"], r["rule_id"])
        if key in seen:
            seen[key]["more"] += 1
            continue
        item = {k: v for k, v in r.items() if k != "organization_id"}
        item["offer"] = for_rules([r["rule_id"]])
        item["more"] = 0
        item["age_days"] = _age(item["happened"], now)
        seen[key] = item
        by_org.setdefault(org["id"], {"organization": org, "signals": []})["signals"].append(item)
    companies: list[dict[str, Any]] = []
    buckets = _week_buckets(now)
    for c in by_org.values():
        c["signals"].sort(key=lambda s: (_rank(s), -s["strength"], -_ts(s["happened"])))
        c["strength"], c["strength_reason"] = _strength(c["signals"])
        c["kinds"] = len({s["rule_id"] for s in c["signals"]})
        c["families"] = sorted({s["rule_id"][:3] for s in c["signals"]}, key=lambda f: ALL_FAMILIES.index(f) if f in ALL_FAMILIES else 99)
        c["latest"] = max((s["happened"] for s in c["signals"] if s["happened"]), default=None)
        c["age_days"] = min((s["age_days"] for s in c["signals"] if s["age_days"] is not None), default=None)
        c["verdict"] = "core" if any(s["verdict"] == "core" for s in c["signals"]) else "test"
        counts: dict[str, int] = {}
        for s in c["signals"]:
            counts[s["rule_id"][:3]] = counts.get(s["rule_id"][:3], 0) + 1 + s["more"]
        c["family_counts"] = counts
        c["warm"] = _company_warm(c["signals"])
        rows = rows_of.get(c["organization"]["id"], [])
        c["weeks"] = _weeks(rows, buckets)
        c["heat"] = _heat(c["signals"], len({r["event_id"] for r in rows}), c["age_days"])
        companies.append(c)
    return companies


def _company_warm(signals: list[dict[str, Any]]) -> dict[str, Any]:
    """The soonest deadline when the company has an open tender (``closes``), else when its last signal goes cold."""
    deadlines = [s["warm"] for s in signals if s.get("tender") and s["warm"]["until"]]
    if deadlines:
        return {**min(deadlines, key=lambda w: w["until"]), "closes": True}
    open_ended = [s["warm"] for s in signals if s["warm"]["until"] is None]
    if open_ended:
        return {"until": None, "left": None, "closes": False}
    timed = [s["warm"] for s in signals if s["warm"]["until"]]
    return {**max(timed, key=lambda w: w["until"]), "closes": False} if timed else {"until": None, "left": None, "closes": False}


def _pulse(raw: list[dict[str, Any]], companies: list[dict[str, Any]], now: datetime) -> dict[str, Any]:
    """The picture at the top: companies per family over 7, 30 and 90 days, news per week, the strongest new signal, and how many open
    tenders close in the next TENDERS_SOON_DAYS days."""
    families = []
    shown = FAMILIES + ((research_signals.RESEARCH_FAMILY,) if any(r["rule_id"][:3] == research_signals.RESEARCH_FAMILY for r in raw) else ())
    for fam in shown:
        row: dict[str, Any] = {"family": fam}
        for w in PULSE_WINDOWS:
            row[f"d{w}"] = len({r["organization_id"] for r in raw if r["rule_id"][:3] == fam and (_age(r["happened"], now) or 0) < w})
        families.append(row)
    weeks = []
    for start, end in _week_buckets(now):
        hits = [r for r in raw if isinstance(r["happened"], datetime) and start < r["happened"] <= end]
        weeks.append({"start": start, "end": end, "news": len({r["event_id"] for r in hits}), "companies": len({r["organization_id"] for r in hits})})
    week = [r for r in raw if isinstance(r["happened"], datetime) and r["happened"] > now - timedelta(days=7)]

    def best(window: int) -> dict[str, Any] | None:
        pool = [(c, s) for c in companies for s in c["signals"] if s["age_days"] is not None and s["age_days"] < window]
        if not pool:
            return None
        c, s = min(pool, key=lambda cs: (-cs[0]["strength"], _rank(cs[1]), -cs[1]["strength"], -_ts(cs[1]["happened"]), cs[0]["organization"]["name"].lower()))
        o = c["organization"]
        return {"window": window, "organization": {"id": o["id"], "name": o["name"], "country": o["country"], "region": o["region"], "logo_url": o.get("logo_url")},
                "company_strength": c["strength"], "strength_reason": c["strength_reason"],
                "signal": {k: s[k] for k in ("rule_id", "event_id", "summary", "summary_en", "summary_pl", "happened", "age_days", "strength", "tender", "why", "why_pl")}}

    soon = now + timedelta(days=TENDERS_SOON_DAYS)
    tenders_soon = {r["event_id"] for r in raw if r.get("tender") and (d := _when(r["tender"].get("deadline"))) and now <= d <= soon}
    mine = [r for r in raw if r.get("origin") == research_signals.ORIGIN]
    return {"days": PULSE_DAYS, "windows": list(PULSE_WINDOWS), "families": families, "weeks": weeks,
            # the workbook signals counted in the picture (they are in every number above while "Include your research" is on)
            "research": {"news": len(mine), "companies": len({r["organization_id"] for r in mine}),
                         "week": len([r for r in mine if isinstance(r["happened"], datetime) and r["happened"] > now - timedelta(days=7)])},
            "week": {"news": len({r["event_id"] for r in week}), "companies": len({r["organization_id"] for r in week})},
            "tenders_soon": len(tenders_soon), "tenders_soon_days": TENDERS_SOON_DAYS,
            "companies": len({r["organization_id"] for r in raw}),
            "top": best(7) or best(30)}


def _attach_heat_change(conn: Conn, companies: list[dict[str, Any]], pulse_companies: list[dict[str, Any]], now: datetime, *,
                        comparable: bool, research: bool = True) -> dict[str, Any]:
    """Give each company ``heat_change`` (the change in heat over 14 days, ``ri.heat_history``). The snapshots hold the heat over the default
    90 days of every signal, your research included, so the score compared is that one: the company's own heat when the page shows 90 days
    with no search, else its heat in the picture at the top (the same 90 days, unfiltered), else nothing to compare. With your research
    switched off no heat on the page is the one stored, so there is nothing to compare."""
    history = heat_history.changes(conn, [c["organization"]["id"] for c in companies], now.date())
    pulse_heat = {c["organization"]["id"]: c["heat"]["score"] for c in pulse_companies}
    for c in companies:
        oid = c["organization"]["id"]
        score = None if not research else c["heat"]["score"] if comparable else pulse_heat.get(oid)
        c["heat_change"] = heat_history.heat_change(score, oid, history)
    return history


def _base(conn: Conn, p: Principal, *, days: int, region: str, q: str, pulse: bool, research: bool) -> dict[str, Any]:
    """The expensive part of the page: every read from the database for one person and one view (window, region, search, your research),
    before the kind, family, sector, verdict, new-company and sort filters. Those only reshape these rows (``_view``), so the page can
    keep this for a short while (``ri.page_cache``) and answer every filter click without reading again."""
    from ..outbound.signal_campaigns import ANGLES, DEFAULT_ANGLE

    now = datetime.now(timezone.utc)
    raw, held_back, meta = _collect(conn, p, days=days, region=region, q=q, research=research)
    # The picture at the top ignores the filters. With no search and no region it is a slice of the same rows; otherwise one more read.
    if pulse:
        if not region and not q.strip() and days >= PULSE_DAYS:
            pulse_raw = [r for r in raw if (_age(r["happened"], now) or 0) < PULSE_DAYS]
        else:
            pulse_raw, _, pulse_meta = _collect(conn, p, days=PULSE_DAYS, region="", q="", research=research)
            for k, v in pulse_meta.items():
                meta.setdefault(k, v)
    else:
        pulse_raw = []

    orgs = _companies(conn, p, sorted({i["organization_id"] for i in raw} | {i["organization_id"] for i in pulse_raw}))
    from ..tiers import tiers_for
    for oid, t in tiers_for(conn, list(orgs)).items():
        if oid in orgs:
            orgs[oid]["tier"] = t                            # the one account tier, the same on every page
    companies = _group(raw, orgs, now)
    by_org = {c["organization"]["id"] for c in companies}
    pulse_companies = _group(pulse_raw, orgs, now) if pulse else []
    history = _attach_heat_change(conn, companies, pulse_companies, now, comparable=days == PULSE_DAYS and not q.strip(), research=research)
    if p.can("contacts.read"):
        lead = {c["organization"]["id"]: c["signals"][0]["rule_id"] for c in companies}
        found = _contacts(conn, p, list(lead), lead)
        for oid in lead:
            orgs[oid].update(found.get(oid, {"contacts": [], "contacts_total": 0}))

    # Every kind of signal in this view, with how many companies have it: the page's filter, before the kind is picked.
    kinds: dict[str, dict[str, Any]] = {}
    for c in companies:
        for s in c["signals"]:
            info = meta.get(s["rule_id"], {})
            k = kinds.setdefault(s["rule_id"], {
                "rule_id": s["rule_id"], "name": info.get("name") or s["rule_id"], "group": info.get("group"), "family": s["rule_id"][:3],
                "strength": s["strength"], "meaning": ANGLES.get(s["rule_id"], DEFAULT_ANGLE), "who_to_contact": info.get("who_to_contact"),
                "ordinal": info.get("ordinal") or 999, "companies": 0, "fresh": 0, "latest": None})
            k["companies"] += 1
            k["fresh"] += 1 if s["age_days"] is not None and s["age_days"] <= FRESH_DAYS else 0
            k["latest"] = max(filter(None, (k["latest"], s["happened"])), default=None)
            k["strength"] = max(k["strength"], s["strength"])
    kind_list = sorted(kinds.values(), key=lambda k: (-k["companies"], -k["strength"], k["ordinal"]))
    for k in kind_list:
        k.pop("ordinal", None)
    everything = {"companies": len(companies), "signals": sum(len(c["signals"]) for c in companies)}
    mine = [s for c in companies for s in c["signals"] if s.get("origin") == research_signals.ORIGIN]
    research_info = {"included": research, "signals": len(mine) + sum(s["more"] for s in mine), "companies": len({c["organization"]["id"] for c in companies
                     if any(s.get("origin") == research_signals.ORIGIN for s in c["signals"])}),
                     "only": sum(1 for c in companies if c["signals"] and all(s.get("origin") == research_signals.ORIGIN for s in c["signals"]))}
    verdicts = {"core": sum(1 for c in companies if c["verdict"] == "core"), "test": sum(1 for c in companies if c["verdict"] != "core")}
    return {"days": days, "now": now, "companies": companies, "kinds": kind_list, "all": everything, "research": research_info, "verdicts": verdicts,
            "history": history, "held_back": len(held_back - by_org), "pulse": _pulse(pulse_raw, pulse_companies, now) if pulse else None}


def _view(base: dict[str, Any], *, sort: str = "strength", rule: str = "", family: str = "", verdict: str = "", sector: str = "",
          discovered: int = 0) -> dict[str, Any]:
    """The page from ``_base``: the filters and the order. Never changes ``base`` (it may be kept and shown again): each company is copied
    with its own list of signals before anything is filtered or reordered."""
    companies = [{**c, "signals": list(c["signals"])} for c in base["companies"]]
    new_companies = sum(1 for c in companies if c["organization"].get("discovered_at"))
    if discovered:
        companies = [c for c in companies if c["organization"].get("discovered_at")]
    if verdict == "core":
        companies = [c for c in companies if c["verdict"] == "core"]
    # the map is drawn before the kind and the sector are picked, so every cell stays there to click
    sector_map = _sector_map(companies)
    if sector:
        companies = [c for c in companies if c["organization"].get("sector") == sector]
    if rule:
        companies = [c for c in companies if any(s["rule_id"] == rule for s in c["signals"])]
        for c in companies:      # the picked kind first, the rest of the company's signals after it
            c["signals"].sort(key=lambda s: s["rule_id"] != rule)
    if family:
        companies = [c for c in companies if any(s["rule_id"][:3] == family for s in c["signals"])]
        for c in companies:
            c["signals"].sort(key=lambda s: s["rule_id"][:3] != family)
    companies.sort(key=_sort_key(sort))
    signals = [s for c in companies for s in c["signals"]]
    out = {"days": base["days"], "sort": sort, "rule": rule, "family": family, "verdict": verdict, "verdicts": base["verdicts"], "sector": sector,
           "sectors": sector_map, "research": base["research"],
           "companies": companies, "kinds": base["kinds"], "all": base["all"],
           "totals": {"companies": len(companies), "signals": len(signals),
                      "reachable": sum(1 for c in companies if c["organization"]["people_with_email"]),
                      "fresh": sum(1 for c in companies if c["age_days"] is not None and c["age_days"] <= FRESH_DAYS),
                      "strong": sum(1 for c in companies if c["strength"] >= 3),
                      "held_back": base["held_back"], "discovered": new_companies},
           "discovered": discovered, "discovered_days": DISCOVERED_DAYS,
           "fresh_days": FRESH_DAYS, "high_intent_rules": list(HIGH_INTENT_RULES), "families": list(FAMILIES),
           "best_fit": any(c["organization"].get("best_fit") for c in companies)}
    out["movers"] = heat_history.movers(companies, base["history"], base["now"], FAMILIES)       # the side cards follow the same filters as the list
    if base["pulse"] is not None:
        out["pulse"] = base["pulse"]
    return out


def buying_signals(conn: Conn, p: Principal, *, days: int = 90, region: str = "", q: str = "", rule: str = "", sort: str = "strength",
                   family: str = "", pulse: bool = False, verdict: str = "", sector: str = "", discovered: int = 0, research: bool = True) -> dict[str, Any]:
    """The page (see the module notes). ``research`` (the page's "Include your research" switch, on by default) adds the owner's own
    workbook signals at target companies: they count everywhere a platform signal does (kinds, fingerprint, warm, heat, the sector map
    and the pulse), carry ``origin: "your_research"`` and their workbook, and ``research`` in the answer says how many there are."""
    base = _base(conn, p, days=days, region=region, q=q, pulse=pulse, research=research)
    return _view(base, sort=sort, rule=rule, family=family, verdict=verdict, sector=sector, discovered=discovered)


def _cache_key(p: Principal, *, days: int, region: str, q: str, pulse: bool, research: bool) -> tuple[Any, ...]:
    """Everything that decides what ``_base`` reads: the person (who may see which account, whose research, whose stars, whether contacts
    are shown) and the view. Two people never share an entry."""
    return ("buying_signals", p.user_id, p.email, p.role, p.team, p.pipedrive_user_id, frozenset(p.perms or ()),
            days, region, q, pulse, research)


def cached_buying_signals(conn_factory: Any, p: Principal, *, fresh: bool = False, days: int = 90, region: str = "", q: str = "",
                          pulse: bool = False, research: bool = True, pooled: bool = False, **filters: Any) -> tuple[dict[str, Any], str]:
    """``buying_signals`` for the page: the database is read only when this person's view is not in ``ri.page_cache`` (or ``fresh`` asks
    for a new read); the filters are applied to the kept rows. Returns (the page, how the cache answered: hit, stale, wait or miss).

    ``pooled``: ``conn_factory`` opens its own connection from the pool, so an older view may be answered at once and read again in a
    background thread. A caller that passes its own request's connection must leave it False (a background read cannot use it)."""
    from ..page_cache import cache

    key = _cache_key(p, days=days, region=region, q=q, pulse=pulse, research=research)

    def load() -> dict[str, Any]:
        with conn_factory() as conn:
            return _base(conn, p, days=days, region=region, q=q, pulse=pulse, research=research)

    if pooled:
        base, how = cache.get_or_load(key, load, fresh=fresh)
        return _view(base, **filters), how
    base = None if fresh else cache.get(key)
    how = "hit" if base is not None else "miss"
    if base is None:
        generation = cache.generation
        base = load()
        cache.put(key, base, generation)
    return _view(base, **filters), how


def register_buying_signals(app: FastAPI) -> None:
    @app.get("/api/buying-signals")
    def list_buying_signals(request: Request, response: Response, days: int = Query(90, ge=7, le=365),
                            region: str = Query("", pattern="^(|uk|dach|nordics|poland|europe|international)$"),
                            q: str = Query("", max_length=120), rule: str = Query("", pattern=r"^(|[A-Z]{3}-\d{2})$"),
                            family: str = Query("", pattern=f"^(|{'|'.join(ALL_FAMILIES)})$"),
                            sort: str = Query("strength", pattern=f"^({'|'.join(SORTS)})$"),
                            pulse: bool = Query(True), verdict: str = Query("", pattern="^(|core)$"),
                            sector: str = Query("", pattern="^(|banks|insurers|payments|lending|markets|software|commerce|specialist|other)$"),
                            discovered: int = Query(0, ge=0, le=DISCOVERED_DAYS), research: bool = Query(True),
                            fresh: bool = Query(False, description="read again instead of reusing this view's rows from the last two minutes"),
                            p: Principal = Depends(require("accounts.read"))):
        out, how = cached_buying_signals(request.app.state.db.tx, p, fresh=fresh, days=days, region=region, q=q, pulse=pulse, research=research,
                                         pooled=True, rule=rule, sort=sort, family=family, verdict=verdict, sector=sector, discovered=discovered)
        response.headers["X-Page-Cache"] = how
        return out
