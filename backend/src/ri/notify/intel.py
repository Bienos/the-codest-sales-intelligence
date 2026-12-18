"""The intelligence part of the morning email: what is new and worth The Codest's time, scored by rules and explained in plain words.

Sections (each capped, best first): act today, tenders, account signals, competitor moves, market pulse, pipeline, and a footer with
source health and spend. Everything is read from what collection already stored: no model call and no web call at send time, so the
email costs nothing to compose. Tender explanations come from the stored summary (one cheap model call per notice, made earlier by
``tender_summary``); the score that ranks them is pure rules, so every number can be explained.

New every day: an item shown on an earlier day is not shown again (``digest_items``), except a tender that is closing soon, which moves
to "Act today". Recording happens only after a sender accepted the email (``record_shown``)."""
from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import Any

from ..db import Conn, q1, qa

ICP_SECTORS = ("banking", "financial_services", "other_icp")
SECTOR_LABEL = {"banking": "Bank", "financial_services": "Financial services", "other_icp": "ICP enterprise"}
TARGET_COUNTRIES = {"DEU", "AUT", "CHE", "LIE", "SWE", "NOR", "DNK", "FIN", "ISL", "GBR", "GB", "UK", "POL", "PL", "DE", "AT", "CH", "SE", "NO", "DK", "FI"}
WORK_POINTS = {"software_development": 3, "data_ai": 3, "maintenance_support": 3, "testing_qa": 2, "consulting": 2, "licences_products": 1,
               "infrastructure_hardware": 0}
WORK_LABEL = {"software_development": "software development", "data_ai": "data and AI", "maintenance_support": "maintenance and development",
              "testing_qa": "testing and QA", "consulting": "IT consulting", "licences_products": "licences", "infrastructure_hardware": "hardware"}
HARD_REQ = re.compile(r"iso\s*27001|soc\s*2|security clearance|sicherheitsüberprüfung|nato|classified", re.I)
EVENT_LABEL = {"engineering_job_opened": "Engineering jobs opened", "contractor_job_opened": "Contractor jobs opened", "job_hard_to_fill": "Jobs hard to fill",
               "job_mentions_external_vendor": "Jobs naming an outside vendor", "programme_announced": "Programmes announced",
               "vendor_selected": "Vendors selected", "implementation_launched": "Implementations launched", "funding_announced": "Funding rounds",
               "acquisition_announced": "Acquisitions", "technology_leader_appointed": "New technology leaders", "product_launch": "Product launches"}
TREND_MIN = 5            # fewer events than this in both weeks is noise, not a trend
TREND_MOVE = 0.3         # a change of 30% or more is called a movement
CAPS = {"act": 3, "tenders": 5, "signals": 5, "moves": 4, "pipeline": 3}
QUIET_DEAL_DAYS = 14


# ------------------------------------------------------------------ scoring (rules only: every point has a reason)
def _days_left(deadline: datetime | None, now: datetime) -> int | None:
    return None if deadline is None else (deadline - now).days


LICENCE_WORDS = re.compile(r"licen[cs]|lizenz|licencj|licenc|subscription|abonnement|software assurance|kasutusõigus", re.I)
LANGUAGE = {"de": "German", "fr": "French", "sv": "Swedish", "da": "Danish", "no": "Norwegian", "nb": "Norwegian", "fi": "Finnish", "nl": "Dutch",
            "it": "Italian", "es": "Spanish", "cs": "Czech", "lt": "Lithuanian", "et": "Estonian", "hr": "Croatian", "bg": "Bulgarian", "sl": "Slovenian",
            "deu": "German", "fra": "French", "swe": "Swedish"}
WEAK_CAP = 5             # a notice the summary rates a weak fit never scores above "weak fit"
FIT_WORDS = {"strong": "strong", "possible": "possible", "weak": "weak", "none": "none"}


def score_tender(n: dict[str, Any], now: datetime) -> dict[str, Any]:
    """Service fit 0-3, buyer fit 0-3, access 0-2, timing 0-2 (total 0-10), with the reason for each part.

    A notice the summary has read is judged on what it says (the kind of work and its own fit level). One it has not read yet is judged on
    its MAIN code only (the first CPV code: secondary codes list every service that might be touched, so "any 72 code" made a network
    equipment or licence purchase look like software work) and its title, and is never rated a full 3 for the work: it is unread."""
    s = n.get("summary") or {}
    codes = [str(c) for c in (n.get("service_codes") or [])]
    main = codes[0] if codes else ""
    work = s.get("work_type")
    title = " ".join(str(x or "") for x in (n.get("title"), s.get("title_en")))
    fit_level = (s.get("fit") or {}).get("level")
    if work in WORK_POINTS:
        service, why_s = WORK_POINTS[work], f"the work is {WORK_LABEL.get(work, work)}"
        if fit_level == "weak" and service > 1:
            service, why_s = 1, why_s + ", but the summary rates the fit for us as weak"
    elif main.startswith("72"):
        service, why_s = 2, "main code is IT services (72); not read in full yet"
    elif main.startswith("48") and not main.startswith("4882"):
        service, why_s = 1, "main code is a software package or licence (48)"
    else:
        service, why_s = 0, "main code is not software work" + (f" ({main[:2]})" if main else "")
    if LICENCE_WORDS.search(title) and service > 1:
        service, why_s = 1, why_s + "; the title is about licences"
    sector = n.get("buyer_sector")
    country = (n.get("country") or "").upper()
    buyer = (2 if sector in ("banking", "financial_services") else 1 if sector == "other_icp" else 0) + (1 if country in TARGET_COUNTRIES else 0)
    why_b = f"{SECTOR_LABEL.get(sector, 'other buyer')}" + (", in a market we sell to" if country in TARGET_COUNTRIES else f", outside our markets ({country or 'unknown'})")
    access, why_a = 2, []
    langs = [str(x).lower() for x in (s.get("languages") or [])]
    if langs and not ({"en", "pl", "eng", "pol"} & set(langs)):
        access -= 1
        why_a.append("bids only in " + " or ".join(LANGUAGE.get(x, x) for x in langs))
    reqs = " ".join(str(x) for x in (s.get("requirements") or []))
    if HARD_REQ.search(reqs):
        access -= 1
        why_a.append("asks for a certificate or clearance we may not hold")
    if fit_level == "none":
        access, why_a = 0, why_a + ["the summary found no work for us"]
    access = max(access, 0)
    days = _days_left(n.get("deadline_at"), now)
    timing = 2 if days is not None and days >= 15 else 1 if days is not None and days >= 7 else 0
    why_t = "no deadline stated" if days is None else ("closes today" if days <= 0 else f"{days} day{'s' if days != 1 else ''} to the deadline")
    total = service + buyer + access + timing
    if fit_level == "weak":       # the summary read the whole notice and found little for us: that outweighs a good buyer and time left
        total = min(total, WEAK_CAP)
    return {"total": total, "service": service, "buyer": buyer, "access": access, "timing": timing,
            "why": {"service": why_s, "buyer": why_b, "access": "; ".join(why_a) or "no language or certificate barrier found", "timing": why_t},
            "days_left": days, "fit_level": FIT_WORDS.get(fit_level or "")}


def fit_word(total: int) -> str:
    """The score in one word, for people who do not want to read the parts."""
    return "Strong fit" if total >= 8 else "Possible fit" if total >= 6 else "Weak fit"


# ------------------------------------------------------------------ what was already shown
def shown_before(conn: Conn, recipient: str, kind: str, day: Any) -> set[str]:
    rows = qa(conn, "SELECT item_id FROM digest_items WHERE recipient=%s AND kind=%s AND day < %s", (recipient.lower(), kind, day))
    return {str(r["item_id"]) for r in rows}


def record_shown(conn: Conn, recipient: str, day: Any, intel: dict[str, Any]) -> int:
    """After a sender accepted the email: remember what it showed, with the score, so tomorrow brings new items (and, later, so ratings
    and outcomes can be tied to what was shown)."""
    n = 0
    for kind, items in (("tender", intel.get("act", []) + intel.get("tenders", [])), ("signal", intel.get("signals", [])), ("move", intel.get("moves", []))):
        for it in items:
            if it.get("kind", kind) != kind:
                continue
            conn.execute("INSERT INTO digest_items(day, recipient, kind, item_id, score) VALUES (%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING",
                         (day, recipient.lower(), kind, str(it["id"]), it.get("score")))
            n += 1
    return n


# ------------------------------------------------------------------ sections
def tenders(conn: Conn, now: datetime, recipient: str, day: Any) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """(closing soon, new worth a look): open ICP notices, scored. Closing within 10 days with a score of 6 or more is "closing soon" even
    if it was shown before (soonest first); otherwise a score of 6 or more ("possible fit" and better), new ones only."""
    rows = qa(conn, """
        SELECT n.id, n.buyer_name, n.country, n.title, n.service_codes, n.value_if_reported, n.deadline_at, n.official_url, n.first_seen_at,
               n.buyer_sector, n.sector_why, n.summary, n.procedure, n.source_id
        FROM procurement_notices n
        WHERE n.status IN ('open', 'amended') AND n.deadline_at > %s AND n.buyer_sector = ANY(%s)
        ORDER BY n.deadline_at LIMIT 300""", (now, list(ICP_SECTORS)))
    seen = shown_before(conn, recipient, "tender", day)
    act, fresh = [], []
    for r in rows:
        sc = score_tender(r, now)
        s = r.get("summary") or {}
        item = {"kind": "tender", "id": str(r["id"]), "score": sc["total"], "fit": fit_word(sc["total"]), "parts": sc, "days_left": sc["days_left"],
                "buyer": r["buyer_name"] or "Unknown buyer", "buyer_note": s.get("buyer_note") or r.get("sector_why"), "country": r["country"],
                "title": s.get("title_en") or r["title"], "summary": s.get("summary_en"), "wants": list(s.get("wants") or [])[:3],
                "requirements": list(s.get("requirements") or [])[:3], "fit_reason": (s.get("fit") or {}).get("reason"),
                "value": r["value_if_reported"], "deadline": r["deadline_at"], "url": r["official_url"],
                "framework": s.get("framework"), "months": s.get("contract_months"),
                "new": bool(r["first_seen_at"] and r["first_seen_at"] > now - timedelta(hours=36)), "explained": bool(s)}
        if sc["total"] >= 6 and sc["days_left"] is not None and sc["days_left"] <= 10:
            act.append(item)
        elif sc["total"] >= 6 and item["id"] not in seen:
            fresh.append(item)
    act.sort(key=lambda x: (x["days_left"], -x["score"]))               # soonest deadline first: that is the order to decide in
    fresh.sort(key=lambda x: (-x["score"], not x["new"], x["days_left"] if x["days_left"] is not None else 999))
    return act[:CAPS["act"]], fresh[:CAPS["tenders"]]


ENGINEERING_JOB = re.compile(r"engineer|developer|software|programm|architect|devops|\bsre\b|\bqa\b|test|data|machine learning|\bml\b|\bai\b|"
                             r"cloud|platform|security|\bit\b|tech|entwickler|informatik|utvecklare|ingeniør|inżynier|programista|backend|frontend|"
                             r"full.?stack|mobile|ios|android|java|python|\.net|scrum|product owner|cto|cio", re.I)
JOB_EVENTS = {"engineering_job_opened", "contractor_job_opened", "job_hard_to_fill", "job_mentions_external_vendor"}


def signals(conn: Conn, now: datetime, recipient: str, day: Any, hours: int) -> list[dict[str, Any]]:
    """Companies with a new CHECKED buying signal since the last email, hottest account first: one line per company, saying what
    happened, why it tends to mean work for us, and why the account is rated hot or warm (its score, how many signals and of which kinds).

    Only verified signals (the quote was found on the page), never a negative rule, and a job-ad signal only when the job itself is an
    engineering one (a warehouse team lead whose ad mentions "external partners" is not a reason to call)."""
    from ..outbound.signal_campaigns import ANGLES, DEFAULT_ANGLE, basket_of
    rows = qa(conn, """
        SELECT s.id, s.rule_id, s.strength, s.created_at, e.event_type, e.summary, coalesce(e.event_at, e.pub_at) AS happened,
               o.id AS org_id, o.display_name, o.country_code, l.signal AS rule_name,
               sc.score AS heat, sc.band, sc.signal_count, sc.groups, d.canonical_url AS url, src.source_tier AS tier,
               cardinality(s.independent_origin_groups) AS sources
        FROM signals s
        JOIN events e ON e.id = s.event_id
        JOIN organizations o ON o.id = s.organization_id
        LEFT JOIN legacy_signals l ON l.id = s.rule_id
        LEFT JOIN account_scores sc ON sc.organization_id = o.id
        LEFT JOIN source_documents d ON d.id = e.origin_document_id
        LEFT JOIN sources src ON src.source_id = d.source_id
        WHERE s.status = 'active' AND s.created_at > %s AND s.verification_status = 'verified' AND s.rule_id NOT LIKE 'NEG-%%'
        ORDER BY sc.score DESC NULLS LAST, s.strength DESC NULLS LAST, s.created_at DESC LIMIT 80""", (now - timedelta(hours=hours),))
    seen = shown_before(conn, recipient, "signal", day)
    out, orgs = [], set()
    for r in rows:
        if str(r["id"]) in seen or r["org_id"] in orgs:     # one line per account: its strongest new signal
            continue
        summary = " ".join(str(r["summary"] or "").split())
        if r["event_type"] in JOB_EVENTS and not ENGINEERING_JOB.search(summary.split(".")[0]):
            continue
        orgs.add(r["org_id"])
        kinds = sorted({basket_of(str(g) + "-") for g in (r["groups"] or [])} - {"Other"})
        out.append({"kind": "signal", "id": str(r["id"]), "score": float(r["heat"]) if r["heat"] is not None else None, "org": r["display_name"],
                    "org_id": str(r["org_id"]), "country": r["country_code"], "band": r["band"] or "unscored",
                    "what": EVENT_LABEL.get(r["event_type"], str(r["event_type"] or "").replace("_", " ").capitalize()),
                    "signal": r["rule_name"] or EVENT_LABEL.get(r["event_type"], "Buying signal"), "basket": basket_of(r["rule_id"]),
                    "summary": summary[:280], "rule": r["rule_id"], "url": r["url"], "why": ANGLES.get(r["rule_id"], DEFAULT_ANGLE),
                    "signal_count": int(r["signal_count"] or 0), "kinds": kinds, "date": r["happened"], "tier": r["tier"],
                    "sources": int(r["sources"] or 0)})
        if len(out) >= CAPS["signals"]:
            break
    return out


def moves(conn: Conn, now: datetime, recipient: str, day: Any) -> list[dict[str, Any]]:
    """Competitor moves of the last 7 days, not shown before, that a PERSON CONFIRMED: an unreviewed candidate is not news yet (it may be
    a blog post or a misread page), so the email only counts it (``moves_waiting``) and links to the review queue. Blog posts and articles
    ("content") are not moves either and stay on the Competitors screen."""
    rows = qa(conn, """
        SELECT m.id, c.name, m.move_type, m.headline, m.detail, m.so_what, m.source_url, m.grade, m.impact, m.status, m.happened_on
        FROM competitor_moves m JOIN competitors c ON c.key = m.competitor_key
        WHERE m.status = 'confirmed' AND NOT c.is_us AND coalesce(m.reviewed_by, '') <> 'seed' AND m.move_type <> 'content'
          AND coalesce(m.reviewed_at, m.created_at) > %s
        ORDER BY m.impact DESC NULLS LAST, m.created_at DESC LIMIT 30""", (now - timedelta(days=7),))
    seen = shown_before(conn, recipient, "move", day)
    out = [{"kind": "move", "id": str(r["id"]), "score": r["impact"], "competitor": r["name"], "type": MOVE_LABEL.get(str(r["move_type"] or ""), "Other move"),
            "headline": r["headline"], "detail": " ".join(str(r["detail"] or "").split())[:280], "so_what": r["so_what"], "url": r["source_url"],
            "confirmed": True, "grade": r["grade"], "date": r["happened_on"]} for r in rows if str(r["id"]) not in seen]
    return out[:CAPS["moves"]]


MOVE_LABEL = {"client": "Client win", "results": "Results", "offer": "New offer", "positioning": "Positioning", "market": "New market",
              "vertical": "New vertical", "partner": "Partnership", "award": "Award", "leadership": "Leadership change", "hiring": "Hiring",
              "pricing": "Pricing", "ma_buy": "Acquisition", "ma_sold": "Sold", "capital": "Funding"}


def moves_waiting(conn: Conn, now: datetime) -> int:
    """Competitor move candidates found in the last 7 days that nobody has reviewed yet (blog posts not counted)."""
    r = q1(conn, """SELECT count(*) AS n FROM competitor_moves m JOIN competitors c ON c.key = m.competitor_key
                    WHERE m.status = 'candidate' AND NOT c.is_us AND m.move_type <> 'content' AND m.created_at > %s""", (now - timedelta(days=7),)) or {}
    return int(r.get("n") or 0)


def pulse(conn: Conn, now: datetime) -> list[dict[str, Any]]:
    """Market pulse from our own data at no cost: this week against last week, per kind of event, and ICP tenders published."""
    rows = qa(conn, """
        SELECT event_type,
               count(*) FILTER (WHERE first_observed_at > %s) AS this_week,
               count(*) FILTER (WHERE first_observed_at <= %s) AS last_week
        FROM events WHERE proven AND NOT is_historical_replay AND first_observed_at > %s AND event_type = ANY(%s)
        GROUP BY event_type""", (now - timedelta(days=7), now - timedelta(days=7), now - timedelta(days=14), list(EVENT_LABEL)))
    t = q1(conn, """SELECT count(*) FILTER (WHERE first_seen_at > %s) AS this_week, count(*) FILTER (WHERE first_seen_at <= %s) AS last_week
                    FROM procurement_notices WHERE first_seen_at > %s AND buyer_sector = ANY(%s)""",
           (now - timedelta(days=7), now - timedelta(days=7), now - timedelta(days=14), list(ICP_SECTORS))) or {}
    items = [(EVENT_LABEL[r["event_type"]], int(r["this_week"]), int(r["last_week"])) for r in rows]
    items.append(("ICP tenders published", int(t.get("this_week") or 0), int(t.get("last_week") or 0)))
    out = []
    for label, a, b in items:
        change = None if b == 0 else (a - b) / b
        moving = max(a, b) >= TREND_MIN and (b == 0 or abs(change or 0) >= TREND_MOVE)
        out.append({"label": label, "this_week": a, "last_week": b, "change": change, "moving": moving})
    out.sort(key=lambda x: (not x["moving"], -x["this_week"]))
    return out[:8]


def pipeline(conn: Conn, now: datetime) -> list[dict[str, Any]]:
    """Open deals with no movement for QUIET_DEAL_DAYS, biggest first."""
    rows = qa(conn, """
        SELECT crm_id, title, stage_name, value, currency, coalesce(stage_change_time, update_time, add_time) AS last_move
        FROM crm_deals WHERE status = 'open' AND coalesce(stage_change_time, update_time, add_time) < %s
        ORDER BY value DESC NULLS LAST LIMIT %s""", (now - timedelta(days=QUIET_DEAL_DAYS), CAPS["pipeline"]))
    return [{"title": r["title"], "stage": r["stage_name"], "value": r["value"], "currency": r["currency"],
             "days_quiet": (now - r["last_move"]).days if r["last_move"] else None, "crm_id": r["crm_id"]} for r in rows]


def health(conn: Conn, now: datetime) -> dict[str, Any]:
    """Is the collection working? Counts only. Red flags go to the top of the email."""
    src = q1(conn, """SELECT count(*) FILTER (WHERE status = 'active') AS active, count(*) FILTER (WHERE status = 'failed') AS failed FROM sources""") or {}
    day = q1(conn, """SELECT (SELECT count(*) FROM source_documents WHERE fetched_at > %s) AS docs,
                             (SELECT count(*) FROM events WHERE first_observed_at > %s) AS events,
                             (SELECT count(*) FROM procurement_notices WHERE first_seen_at > %s) AS notices,
                             (SELECT count(*) FROM procurement_notices WHERE first_seen_at > %s AND buyer_sector = ANY(%s)) AS icp_notices,
                             (SELECT count(*) FROM provider_usage WHERE at > %s AND status LIKE 'error:provider_billing%%') AS billing_errors""",
           (now - timedelta(hours=24),) * 4 + (list(ICP_SECTORS), now - timedelta(hours=24))) or {}
    period = now.strftime("%Y-%m")
    spend = qa(conn, """SELECT provider, round(sum(cost_usd)::numeric, 2) AS usd FROM provider_usage WHERE period = %s AND cost_usd IS NOT NULL
                        GROUP BY provider ORDER BY 2 DESC""", (period,))
    yday = q1(conn, "SELECT round(coalesce(sum(cost_usd), 0)::numeric, 2) AS usd FROM provider_usage WHERE at > %s", (now - timedelta(hours=24),)) or {}
    red = []
    if int(day.get("billing_errors") or 0):
        red.append(f"{day['billing_errors']} paid calls refused for credit in 24 h: a provider account needs a top-up. Until then new tenders "
                   "are not summarised (they show as not read yet) and fewer findings are checked")
    if not int(day.get("docs") or 0):
        red.append("nothing was read from any source in 24 h")
    if int(src.get("failed") or 0):
        red.append(f"{src['failed']} source(s) failing")
    return {"sources_active": int(src.get("active") or 0), "sources_failed": int(src.get("failed") or 0), "docs_24h": int(day.get("docs") or 0),
            "events_24h": int(day.get("events") or 0), "notices_24h": int(day.get("notices") or 0), "icp_notices_24h": int(day.get("icp_notices") or 0),
            "spend_month": [{"provider": r["provider"], "usd": float(r["usd"] or 0)} for r in spend],
            "spend_24h": float(yday.get("usd") or 0), "red": red}


def build(conn: Conn, now: datetime, recipient: str, day: Any, monday: bool = False) -> dict[str, Any]:
    act, tend = tenders(conn, now, recipient, day)
    return {"act": act, "tenders": tend, "signals": signals(conn, now, recipient, day, 72 if monday else 30), "moves": moves(conn, now, recipient, day),
            "moves_waiting": moves_waiting(conn, now), "pulse": pulse(conn, now), "pipeline": pipeline(conn, now), "health": health(conn, now)}


def has_news(intel: dict[str, Any] | None) -> bool:
    return bool(intel and (intel["act"] or intel["tenders"] or intel["signals"] or intel["moves"]))


def count_items(intel: dict[str, Any] | None) -> int:
    return 0 if not intel else len(intel["act"]) + len(intel["tenders"]) + len(intel["signals"]) + len(intel["moves"])

