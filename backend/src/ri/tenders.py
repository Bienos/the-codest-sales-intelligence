"""Open tenders for software work from every official procurement source, sorted by who is buying: our ICP first.

Almost every open software notice on TED, Find a Tender, Contracts Finder and e-Zamówienia comes from a public body (ministries, cities,
hospitals, universities, utilities): banks and insurers rarely have to publish public tenders. So each notice carries its buyer's sector
(ri.tender_sector: banks, other financial services, other ICP sectors, not ICP), the list shows the ICP sectors by default, banks first,
and keeps every other notice one click away. A notice is never presented as checked unless an official source returned it; the last check
time is always shown. ICP notices carry a plain English and Polish summary and the facts that decide a bid (ri.tender_summary): advisory only.

Values are shown in euros (roughly, at the fixed rates below) next to the notice's own amount and currency."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from .access import Principal, org_scope_sql
from .db import Conn, qa
from .market import CORE, alpha2, region_for
from .tender_sector import ICP, SECTOR_RANK, classify_open

# Main service code (CPV) for development and IT services: 72000000 IT services, 722xxxxx software programming, consultancy, development.
RELEVANT_CPV = r"^72(0|2)"
WORTH_DAYS = 3        # a software notice from any buyer is summarised while more than this many days are left (ri.tender_summary)
# These two collectors already keep only software notices when they read the feed.
SOFTWARE_ONLY_SOURCES = ("procurement-uk-fts", "procurement-uk-contracts-finder")
# "Our markets": where The Codest sells. The tender list starts here; every other region stays one click away.
CORE_REGIONS = ("uk", "dach", "nordics", "poland")
TENDER_SOURCES = ("procurement-ted", "procurement-uk-fts", "procurement-uk-contracts-finder", "procurement-ezamowienia", "procurement-de-bekanntmachung")
SOURCE_LABEL = {"procurement-ted": "EU tenders (TED)", "procurement-uk-fts": "UK Find a Tender", "procurement-uk-contracts-finder": "UK Contracts Finder",
                "procurement-ezamowienia": "Poland e-Zamówienia", "procurement-de-bekanntmachung": "Germany national tenders"}
FIT_RANK = {"strong": 0, "possible": 1, "weak": 2, "none": 3}
SORTS = ("deadline", "fit", "value", "newest")
# Which sectors each `sector` choice shows. "" is every sector (ICP first), as the list did before sectors existed.
SECTOR_VIEWS: dict[str, tuple[str, ...]] = {"": ("banking", "financial_services", "other_icp", "not_icp"), "icp": ICP, "finance": ("banking", "financial_services"),
                                            "banking": ("banking",), "financial_services": ("financial_services",), "other_icp": ("other_icp",),
                                            "not_icp": ("not_icp",)}

# Euro rates, fixed on purpose (no rate service is called): units of each currency for one euro, the ECB euro reference rates of
# 25 November 2026 (BGN at its fixed conversion rate: Bulgaria adopted the euro on 1 January 2026). They are only used to show an approximate
# euro amount beside the notice's own amount and to sort and filter by value. Update the table and the date together, a few times a year.
EUR_RATES_DATE = "2026-11-25"
EUR_RATES_SOURCE = "ECB euro reference rates"
EUR_PER = {"EUR": 1.0, "SEK": 11.2385, "NOK": 10.7778, "DKK": 7.4743, "PLN": 4.48, "GBP": 0.8373, "CHF": 0.9085, "CZK": 24.435, "HUF": 373.44,
           "RON": 5.343, "BGN": 1.95583, "ISK": 137.2, "USD": 1.0935}
# What a search looks through: the notice as published, and the English and Polish summary.
SEARCH_TEXT = ("concat_ws(' ', n.title, n.buyer_name, n.scope, n.summary->>'title_en', n.summary->>'summary_en', n.summary->>'title_pl', n.summary->>'summary_pl', "
               "n.summary->>'wants', n.summary->>'wants_pl', n.summary->>'technologies', n.summary->>'buyer_note', n.source_detail->>'title_original', "
               "n.source_detail->>'description')")
SUMMARY_KEYS = ("title_en", "summary_en", "wants", "work_type", "technologies", "fit", "requirements", "title_pl", "summary_pl", "wants_pl", "requirements_pl",
                "buyer_sector", "buyer_note", "buyer_note_pl", "languages", "on_site", "renewal", "incumbent", "contract_months", "price_weight",
                "framework", "lots", "v")


def split_title(title: str | None) -> tuple[str, str | None]:
    """TED titles read "Country – Category – Own title": keep the buyer's own title, and the category separately."""
    parts = [p.strip() for p in (title or "").split(" – ")]
    if len(parts) >= 3:
        return " – ".join(parts[2:]), parts[1]
    return (title or "").strip(), None


def in_region(reg: str, region: str) -> bool:
    if not region:
        return True
    if region == "core":
        return reg in CORE_REGIONS
    if region == "international":
        return reg not in (*CORE_REGIONS, "europe")
    return reg == region


def software_sql(a: str = "n") -> tuple[str, list[Any]]:
    """Notices with an official link whose main service is software or IT work."""
    return (f"""{a}.official_url ~* '^https?://'
          AND ({a}.source_id = ANY(%s) OR coalesce({a}.service_codes[1], '') ~ %s
               OR EXISTS (SELECT 1 FROM event_documents ed JOIN events e ON e.id = ed.event_id
                          WHERE ed.document_id = {a}.document_id AND e.attrs->>'relevant_services' = 'true'))""",
            [list(SOFTWARE_ONLY_SOURCES), RELEVANT_CPV])


def open_relevant_sql(a: str = "n") -> tuple[str, list[Any]]:
    """Open notices with a future deadline and an official link, whose main service is software or IT work: the rule the list and the summary job share."""
    sw, args = software_sql(a)
    return f"{a}.status IN ('open', 'amended') AND {a}.deadline_at > now() AND {sw}", args


def planned(conn: Conn, p: Principal, *, limit: int = 40) -> dict[str, Any]:
    """Tenders being prepared: prior information notices and market consultations for software work published in the last PLANNED_DAYS
    days (status 'planning'), our ICP first (banks, then other financial services, then the other ICP sectors), our markets next, newest
    first. A buyer of our ICP preparing a tender is the earliest point to talk to them: before the notice, the specification is still open."""
    from .tender_sector import GROUP_RANK, PLANNED_DAYS, group_of
    classify_open(conn)
    sw, args = software_sql("n")
    where, wargs = org_scope_sql(p, "o.id")
    rows = qa(conn, f"""
        SELECT n.id, n.source_id, n.notice_id, n.title, n.buyer_name, n.country, n.official_url, n.buyer_sector, n.buyer_kind,
               coalesce(n.published_at, n.first_seen_at) AS published, o.id AS org_id, o.display_name AS org_name
        FROM procurement_notices n LEFT JOIN organizations o ON o.id = n.buyer_org_id
        WHERE n.status = 'planning' AND coalesce(n.published_at, n.first_seen_at) > now() - make_interval(days => %s) AND {sw}
          AND (n.buyer_org_id IS NULL OR ({where}))""", [PLANNED_DAYS, *args, *wargs])      # noqa: S608
    items = []
    for r in rows:
        country = alpha2(r["country"])
        sec = r["buyer_sector"] or "not_icp"
        own, category = split_title(r["title"])
        items.append({"id": str(r["id"]), "notice_id": r["notice_id"], "title": own, "category": category, "buyer": r["buyer_name"],
                      "sector": sec, "sector_kind": r["buyer_kind"], "group": group_of(sec, r["buyer_kind"]), "country": country,
                      "region": region_for(country), "published": r["published"], "url": r["official_url"],
                      "source": SOURCE_LABEL.get(r["source_id"], r["source_id"]),
                      "account": {"id": str(r["org_id"]), "name": r["org_name"]} if r["org_id"] else None})
    items.sort(key=lambda i: (SECTOR_RANK.get(i["sector"], 3), i["country"] not in CORE, -i["published"].timestamp(), i["id"]))
    icp = [i for i in items if i["sector"] in ICP]
    return {"items": items[:limit], "counts": {"total": len(items), "icp": len(icp), "core": sum(1 for i in items if i["country"] in CORE),
                                               "icp_core": sum(1 for i in icp if i["country"] in CORE),
                                               "groups": {g: sum(1 for i in items if i["group"] == g) for g in sorted(GROUP_RANK, key=GROUP_RANK.get)}},
            "days": PLANNED_DAYS}


def one_notice(conn: Conn, p: Principal, notice: str) -> dict[str, Any] | None:
    """One notice by its id, in the shape of an open_tenders item, whatever its status (search links here: GET /api/tenders/notice/{id}).
    None when there is no such notice, it was superseded, or its buyer is an account the person may not see. Nothing is computed that the
    notice does not say: a missing deadline stays None, never "0 days left"."""
    from .tender_sector import group_of
    where, wargs = org_scope_sql(p, "o.id")
    rows = qa(conn, f"""
        SELECT n.*, o.id AS org_id, o.display_name AS org_name
        FROM procurement_notices n LEFT JOIN organizations o ON o.id = n.buyer_org_id
        WHERE n.id::text = %s AND n.status <> 'superseded' AND (n.buyer_org_id IS NULL OR ({where}))""", [notice, *wargs])      # noqa: S608
    if not rows:
        return None
    r = rows[0]
    now = datetime.now(timezone.utc)
    country = alpha2(r["country"])
    sec = r["buyer_sector"] or "not_icp"
    detail = r["source_detail"] if isinstance(r["source_detail"], dict) else {}
    summary = public_summary(r["summary"])
    value, currency, basis = notice_value(r["source_id"], r["value_if_reported"], detail)
    own, category = split_title(r["title"])
    checked = r["last_status_check_at"]
    deadline = r["deadline_at"]
    return {"id": str(r["id"]), "notice_id": r["notice_id"], "title": own, "category": category, "buyer": r["buyer_name"],
            "buyer_kind": "finance" if sec in ("banking", "financial_services") else "public", "sector": sec, "sector_kind": r["buyer_kind"],
            "sector_public": bool(r["buyer_public"]), "sector_sure": r["sector_sure"] is not False, "sector_source": r["sector_source"],
            "group": group_of(sec, r["buyer_kind"]), "is_new": False,
            "account": {"id": str(r["org_id"]), "name": r["org_name"]} if r["org_id"] else None,
            "country": country, "region": region_for(country), "deadline": deadline, "deadline_tz": r["deadline_tz"],
            "days_left": max(0, int((deadline - now).total_seconds() // 86400)) if deadline else None,
            "is_open": r["status"] in ("open", "amended") and bool(deadline and deadline > now),
            "status": r["status"], "url": r["official_url"], "source": SOURCE_LABEL.get(r["source_id"], r["source_id"]),
            "scope": ((r["scope"] or detail.get("description") or "")[:400]) or None,
            "value": value, "currency": currency, "value_eur": value_eur(value, currency), "value_basis": basis,
            "published": r["published_at"], "checked_at": checked, "check_is_old": bool(checked and (now - checked).total_seconds() > 3 * 86400),
            "summary": summary, "summary_at": r["summary_at"] if summary else None, "summary_state": "written" if summary else "skipped",
            "lots": detail.get("lot_count"), "duration": detail.get("duration"), "worth": worth({"procedure": r["procedure"]}, detail, summary)}


def notice_value(source_id: str, value_if_reported: Any, detail: dict[str, Any] | None) -> tuple[float | None, str | None, str | None]:
    """The value the notice gives, its currency when known, and what it is (estimated, lots_total, framework_estimate, framework_max, reported).
    UK notices are in pounds; TED's values come from the extra fields read for the summary."""
    d = detail if isinstance(detail, dict) else {}
    if value_if_reported is not None and float(value_if_reported) >= 100:
        return float(value_if_reported), ("GBP" if source_id in SOFTWARE_ONLY_SOURCES else d.get("currency")), "reported"
    v = d.get("value")
    if isinstance(v, (int, float)) and not isinstance(v, bool) and v >= 100:
        return float(v), d.get("currency"), d.get("value_basis") or "estimated"
    return None, None, None


def value_eur(value: float | None, currency: str | None) -> float | None:
    """Roughly in euros, at the fixed rates above. None when the currency is not given or not in the table."""
    if value is None or not currency:
        return None
    rate = EUR_PER.get(currency.upper())
    return round(value / rate) if rate else None


def public_summary(s: Any) -> dict[str, Any] | None:
    """The stored summary as the list shows it (unknown keys left out)."""
    if not isinstance(s, dict) or not s.get("title_en"):
        return None
    return {k: s[k] for k in SUMMARY_KEYS if s.get(k) not in (None, "", [])}


def worth(r: dict[str, Any], detail: dict[str, Any], summary: dict[str, Any] | None) -> dict[str, Any]:
    """The facts that decide whether a bid is worth it, from the official fields first and the summary where the notice gives no field."""
    s = summary or {}
    out: dict[str, Any] = {}
    for key, field in (("lots", "lot_count"), ("lot_titles", "lots"), ("duration", "duration"), ("start", "start"), ("end", "end"), ("renewals", "renewals"),
                       ("framework", "framework"), ("languages", "languages"), ("place", "place"), ("award", "award"), ("recurring", "recurring"),
                       ("contact", "contact"), ("legal_type", "legal_type")):
        v = detail.get(field)
        if v not in (None, "", [], {}):
            out[key] = v
    proc = detail.get("procedure") or r.get("procedure")
    if proc:
        out["procedure"] = str(proc)[:80]
    for key in ("lots", "framework", "languages"):
        if key not in out and s.get(key) not in (None, "", []):
            out[key] = s[key]
    if "duration" not in out and isinstance(s.get("contract_months"), int):
        out["months"] = s["contract_months"]
    if "award" not in out and isinstance(s.get("price_weight"), int):
        out["award"] = {"price": s["price_weight"], "quality": 100 - s["price_weight"]}
    for key in ("on_site", "renewal", "incumbent"):
        if s.get(key) not in (None, ""):
            out[key] = s[key]
    return out


# What the list needs from the two big JSON columns to filter, count and sort every open notice. The columns themselves (the English and
# Polish summary, the official extra fields: about 2 MB for all open notices) are read only for the notices on the page (`hydrate`), so
# paging, filtering and the assistant's look-ups no longer move every summary out of the database on each call.
_LIGHT_SQL = """
        SELECT n.id, n.source_id, n.notice_id, n.buyer_name, n.title, n.country, n.deadline_at, n.deadline_tz, n.status, n.official_url,
               n.value_if_reported, n.published_at, n.last_status_check_at, n.procedure, n.summary_at, n.summary_skipped,
               n.buyer_sector, n.buyer_kind, n.buyer_public, n.sector_sure, n.sector_source,
               n.summary->'title_en' AS s_title_en, n.summary->'fit'->'level' AS s_fit_level, n.summary->'work_type' AS s_work_type,
               n.source_detail->'value' AS d_value, n.source_detail->'currency' AS d_currency, n.source_detail->'value_basis' AS d_value_basis,
               {cpv} AS cpv,
               o.id AS org_id, o.display_name AS org_name
        FROM procurement_notices n
        LEFT JOIN organizations o ON o.id = n.buyer_org_id
        WHERE {rel}
          AND (n.buyer_org_id IS NULL OR ({where}))
          AND ({match})
        ORDER BY n.deadline_at, n.id"""
# Internal keys a light item carries until it is hydrated (or handed to ri.tender_sector.arrange, which reads them).
LIGHT_KEYS = ("_fit_level", "_work_type", "_has_summary", "_procedure")


def _kept(v: Any) -> Any:
    """A summary value as public_summary keeps it (None for an empty one)."""
    return None if v in (None, "", []) else v


def fit_level(i: dict[str, Any]) -> Any:
    """The AI summary's fit level of a list item, light or hydrated."""
    if "_fit_level" in i:
        return i["_fit_level"]
    return ((i.get("summary") or {}).get("fit") or {}).get("level")


def work_kind(i: dict[str, Any]) -> Any:
    """The AI summary's kind of work of a list item, light or hydrated."""
    if "_work_type" in i:
        return i["_work_type"]
    return (i.get("summary") or {}).get("work_type")


def has_summary(i: dict[str, Any]) -> bool:
    return bool(i["_has_summary"]) if "_has_summary" in i else bool(i.get("summary"))


def hydrate(conn: Conn, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Fills in the summary, scope and bid facts of light list items (in place) with one read for just these notices; returns them."""
    light = [i for i in items if "_has_summary" in i]
    if not light:
        return items
    rows = {str(r["id"]): r for r in qa(conn, "SELECT id, scope, summary, source_detail FROM procurement_notices WHERE id = ANY(%s::uuid[])",
                                        ([i["id"] for i in light],))}
    for i in light:
        r = rows.get(i["id"]) or {}
        detail = r.get("source_detail") if isinstance(r.get("source_detail"), dict) else {}
        summary = public_summary(r.get("summary"))
        i["scope"] = ((r.get("scope") or detail.get("description") or "")[:400]) or None
        i["summary"] = summary
        i["summary_at"] = i["summary_at"] if summary else None
        i["lots"] = detail.get("lot_count")
        i["duration"] = detail.get("duration")
        i["worth"] = worth({"procedure": i["_procedure"]}, detail, summary)
        for k in LIGHT_KEYS:
            i.pop(k, None)
    return items


def open_tenders(conn: Conn, p: Principal, *, q: str = "", region: str = "", buyer: str = "", min_days: int = 3, limit: int = 50, offset: int = 0,
                 fit: str = "", work_type: str = "", max_days: int = 0, min_value: float = 0, sort: str = "deadline", sector: str = "",
                 hydrated: bool = True, cpv: bool = False) -> dict[str, Any]:
    """`sector`: "" for every buyer, "icp" for our ICP sectors (banks, other financial services, other ICP sectors), or one sector
    (banking, financial_services, other_icp, not_icp; "finance" is banks and other financial services). Whatever the choice, banks come
    first, then other financial services, then the other ICP sectors, then everyone else; `sort` orders the tenders within each sector.
    `region`: "" for every region, "core" for our markets (UK, DACH, Nordics, Poland), or one region key.
    `min_days`: leave out tenders closing sooner than this (too late to prepare a bid); they are still counted.
    `fit`: "strong" keeps strong fits, "possible" keeps possible or strong ones (by the AI summary). `work_type`: one kind of work.
    `max_days`: only tenders closing within this many days (0: no limit). `min_value`: only tenders whose stated value is at least this many
    euros (converted at the fixed rates; a tender without a stated value is left out when this is set). `sort`: deadline (soonest first), fit
    (best first, then deadline), value (largest first) or newest (latest published first). `buyer` ("finance" or "public") is the older
    buyer filter, kept for links that still use it.
    `hydrated=False` returns light items (no summary, scope or bid facts yet: see `hydrate`) for a caller that filters or ranks them further and
    shows only a page; `cpv=True` adds each notice's CPV codes as `cpv`."""
    classify_open(conn)
    shown = SECTOR_VIEWS.get(sector, SECTOR_VIEWS[""])
    where, params = org_scope_sql(p, "o.id")
    rel, rargs = open_relevant_sql("n")
    toks = _tokens(q)
    match, margs = _all_like(SEARCH_TEXT, toks) if toks else ("TRUE", [])
    rows = qa(conn, _LIGHT_SQL.format(cpv="n.service_codes" if cpv else "NULL::text[]", rel=rel, where=where, match=match),
              [*rargs, *params, *margs])      # noqa: S608
    now = datetime.now(timezone.utc)
    allowed_fit = {"strong": {"strong"}, "possible": {"strong", "possible"}}.get(fit)
    items, too_late, elsewhere = [], 0, 0
    by_fit: dict[str, int] = {}
    by_work: dict[str, int] = {}
    by_sector = {k: 0 for k in SECTOR_RANK}
    for r in rows:
        country = alpha2(r["country"])
        reg = region_for(country)
        sec = r["buyer_sector"] or "not_icp"
        kind = "finance" if sec in ("banking", "financial_services") else "public"
        if buyer and kind != buyer:
            continue
        days_left = max(0, int((r["deadline_at"] - now).total_seconds() // 86400))
        summarised = bool(r["s_title_en"])                 # what public_summary needs to show a summary at all
        level = r["s_fit_level"] if summarised else None
        wtype = _kept(r["s_work_type"]) if summarised else None
        detail = {k: v for k, v in (("value", r["d_value"]), ("currency", r["d_currency"]), ("value_basis", r["d_value_basis"])) if v is not None}
        value, currency, basis = notice_value(r["source_id"], r["value_if_reported"], detail)
        veur = value_eur(value, currency)
        kept = ((not allowed_fit or level in allowed_fit) and (not work_type or wtype == work_type)
                and (not min_value or (veur is not None and veur >= min_value)))
        in_time = days_left >= min_days and (not max_days or days_left <= max_days)
        if in_region(reg, region) and in_time and kept:
            by_sector[sec] += 1                       # what each sector choice would show
        if sec not in shown:
            continue
        if not in_region(reg, region):
            if in_time and kept:                      # counted, so the list can say how many more there are
                elsewhere += 1
            continue
        if days_left < min_days:
            too_late += kept
            continue
        if max_days and days_left > max_days:
            continue
        if not min_value or (veur is not None and veur >= min_value):          # what the fit and work type choices would show
            if not work_type or wtype == work_type:
                by_fit[level or "waiting"] = by_fit.get(level or "waiting", 0) + 1
            if not allowed_fit or level in allowed_fit:
                by_work[wtype or "waiting"] = by_work.get(wtype or "waiting", 0) + 1
        if not kept:
            continue
        own, category = split_title(r["title"])
        checked = r["last_status_check_at"]
        icp = sec in ICP or r["sector_sure"] is False
        due = icp or country in CORE or r["deadline_at"] - now > timedelta(days=WORTH_DAYS)     # the summary job's scope (tender_summary._due_sql)
        state = "written" if summarised else ("skipped" if r["summary_skipped"] else "waiting" if due else "not_needed")
        published = r["published_at"] or datetime.min.replace(tzinfo=timezone.utc)
        item = {"id": str(r["id"]), "notice_id": r["notice_id"], "title": own, "category": category, "buyer": r["buyer_name"], "buyer_kind": kind,
                "sector": sec, "sector_kind": r["buyer_kind"], "sector_public": bool(r["buyer_public"]), "sector_sure": r["sector_sure"] is not False,
                "sector_source": r["sector_source"],
                "account": {"id": str(r["org_id"]), "name": r["org_name"]} if r["org_id"] else None,
                "country": country, "region": reg, "deadline": r["deadline_at"], "deadline_tz": r["deadline_tz"],
                "days_left": days_left, "status": r["status"], "url": r["official_url"],
                "source": SOURCE_LABEL.get(r["source_id"], r["source_id"]), "scope": None,
                "value": value, "currency": currency, "value_eur": veur, "value_basis": basis,
                "published": r["published_at"], "checked_at": checked,
                "check_is_old": bool(checked and (now - checked).total_seconds() > 3 * 86400),
                "summary": None, "summary_at": r["summary_at"], "summary_state": state,
                "lots": None, "duration": None, "worth": None,
                "_fit_level": level, "_work_type": wtype, "_has_summary": summarised, "_procedure": r["procedure"],
                "_sort": (SECTOR_RANK.get(sec, 9), FIT_RANK.get(level or "", 4), -(veur if veur is not None else -1), -published.timestamp())}
        if cpv:
            item["cpv"] = list(dict.fromkeys(r["cpv"] or []))
        items.append(item)
    key = {"fit": lambda i: i["_sort"][:2], "value": lambda i: (i["_sort"][0], i["_sort"][2]),
           "newest": lambda i: (i["_sort"][0], i["_sort"][3])}.get(sort, lambda i: i["_sort"][0])
    items.sort(key=key)                              # stable: ties keep the soonest deadline first
    for i in items:
        del i["_sort"]
    counts = {"total": len(items), "finance": sum(1 for i in items if i["buyer_kind"] == "finance"),
              "closing_this_week": sum(1 for i in items if i["days_left"] <= 7), "closing_too_soon": too_late, "other_regions": elsewhere,
              "summarised": sum(1 for i in items if i["_has_summary"]), "waiting_summary": sum(1 for i in items if i["summary_state"] == "waiting"),
              "by_sector": by_sector, "icp": sum(by_sector[k] for k in ICP), "not_icp": by_sector["not_icp"]}
    page = items[offset: offset + limit]
    if hydrated:
        hydrate(conn, page)
    return {"items": page, "counts": counts, "facets": {"fit": by_fit, "work_type": by_work}, "has_more": offset + limit < len(items),
            "eur_rates": {"date": EUR_RATES_DATE, "source": EUR_RATES_SOURCE, "per_eur": EUR_PER}}


def _tokens(q: str) -> list[str]:
    from .api.search import tokens
    return tokens(q)


def _all_like(expr: str, toks: list[str]) -> tuple[str, list[str]]:
    from .api.search import all_like
    return all_like(expr, toks)
