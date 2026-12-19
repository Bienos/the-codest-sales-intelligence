"""Market pulse: the live half of Market trends. It joins what the app already collects into one view of the market, so no new paid source
is needed for most of it (docs/research/market-intel-sources-2026-12-06.md explains every source and how they fit together).

What it reads, and from where:

* Rival groups     the competitor tracker (competitors, competitor_moves): ~85 firms with registry revenue and its direction, headcount, open
                   roles, Clutch reviews, AI and financial-services scores, markets, and dated moves. Grouped as Polish software houses (under
                   500 people), Polish scale firms, foreign firms that deliver from Poland, Ukrainian nearshore, other European, and US firms.
* What rivals do   confirmed moves of the last 12 months by kind (AI offers, verticals, market entries, acquisitions, pricing, cuts ...).
* Listed results   quarterly revenue of US-listed IT services firms, read from SEC filings (XBRL company concepts, free, no key) by the
                   weekly ``market_sec`` job, so the growth bars refresh themselves the week a 10-Q is filed.
* Demand           companies in the reader's accounts with a buying signal, by market (UK, DACH, Nordics, Poland, US, rest of Europe), in the
                   last 90 days against the 90 days before.
* History          ``market_metrics``: one row per number per ISO week (open roles, Clutch reviews and headcount of each rival), written by the
                   weekly ``market_pulse`` lane. It turns figures the collectors overwrite into trends ("open roles down 18% in 13 weeks").

Nothing here is estimated: a group with too few known values says so instead of showing a share of nothing.
"""
from __future__ import annotations

import json
import os
import statistics
from datetime import date, datetime, timedelta, timezone
from typing import Any, Callable

from .access import Principal, org_scope_sql
from .db import Conn, qa

SIGNAL_DAYS = 90
MOVE_DAYS = 365
MIN_KNOWN = 3                 # a group's share or median needs at least this many firms with a known value
FRESH_YEARS = 1               # a revenue direction counts only when its figure is from this year or the one before (2022 data says nothing now)
SCALE = 500                   # Polish firms with this many people or more are "scale firms"
FOUND = ("active", "expired")

SEGMENTS = [
    ("pl_house", "Polish software houses", "Polish, under 500 people: the firms we meet most."),
    ("pl_scale", "Polish scale firms", "Polish, 500 people or more."),
    ("in_pl", "Foreign firms delivering from Poland", "Headquartered abroad with delivery centres in Poland."),
    ("eu", "Other European firms", "Western, Central and Eastern European firms, Ukrainian ones included, without delivery from Poland."),
    ("us", "US firms", "US-headquartered firms."),
]
SEGMENT_KEYS = [s[0] for s in SEGMENTS]

# Move kinds grouped into the questions leadership asks. Keys are competitor_moves.move_type.
FOCUS = [
    ("growth", "Buying and selling firms", ("ma_buy", "ma_sold", "capital")),
    ("offer", "New offers and positioning", ("offer", "positioning")),
    ("market", "New markets and verticals", ("market", "vertical")),
    ("partner", "Partners and certificates", ("partner", "award")),
    ("people", "Leaders, hiring and cuts", ("leadership", "hiring")),
    ("pricing", "Pricing and delivery model", ("pricing",)),
    ("wins", "Client wins and results", ("client", "results", "content")),
]

# Markets for the demand view. Country codes as organizations.country_code.
REGIONS = [
    ("UK", "United Kingdom", {"GB"}),
    ("DACH", "DACH", {"DE", "AT", "CH", "LI"}),
    ("Nordics", "Nordics", {"SE", "NO", "DK", "FI", "IS"}),
    ("PL", "Poland", {"PL"}),
    ("US", "United States", {"US"}),
]
EUROPE_REST = {"AL", "AD", "BE", "BA", "BG", "CY", "CZ", "EE", "ES", "FR", "GR", "HR", "HU", "IE", "IT", "LT", "LU", "LV", "MC", "MT", "NL", "PT", "RO", "RS",
               "SI", "SK", "UA", "ME", "MK"}

# US-listed IT services firms with quarterly XBRL revenue. key: the competitor tracker's key when the firm is tracked there.
SEC_FILERS: list[dict[str, Any]] = [
    {"ticker": "ACN", "name": "Accenture", "cik": 1467373, "key": None},
    {"ticker": "CTSH", "name": "Cognizant", "cik": 1058290, "key": None},
    {"ticker": "EPAM", "name": "EPAM", "cik": 1352010, "key": "epam"},
    {"ticker": "G", "name": "Genpact", "cik": 1398659, "key": None},
    {"ticker": "EXLS", "name": "EXL", "cik": 1297989, "key": None},
    {"ticker": "DXC", "name": "DXC Technology", "cik": 1688568, "key": None},
    {"ticker": "GDYN", "name": "Grid Dynamics", "cik": 1743725, "key": None},
]
SEC_CONCEPTS = ("RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues")
SEC_UA = "TheCodestSalesOS market-research"          # the SEC asks automated readers to say who they are; RI_SEC_USER_AGENT overrides it
SEC_DUE_DAYS = 100            # after a stored quarter ends, look again only once the next 10-Q can be out

Fetch = Callable[[str], str | None]


# ------------------------------------------------------------------ small helpers
def week_of(d: date | datetime) -> str:
    y, w, _ = (d.date() if isinstance(d, datetime) else d).isocalendar()
    return f"{y}-W{w:02d}"


def segment_of(c: dict[str, Any]) -> str:
    """Exactly one group per firm. A foreign firm with Polish delivery goes to `in_pl` whatever its origin."""
    origin = c.get("origin")
    if origin == "PL":
        n = (c.get("headcount") or {}).get("n")
        return "pl_scale" if isinstance(n, (int, float)) and n >= SCALE else "pl_house"
    if c.get("plDelivery"):
        return "in_pl"
    return "us" if origin == "US" else "eu"


def _when(happened_on: str) -> str:
    """A move dated by year or month only is placed mid-period, so 'last 12 months' neither drops nor double-counts it."""
    s = str(happened_on)
    return s if len(s) == 10 else f"{s}-15" if len(s) == 7 else f"{s}-06-30"


def trend_of(c: dict[str, Any], now: datetime) -> str | None:
    """The direction of a firm's last revenue figure, or None when it is unknown or too old to say anything about the market now."""
    r = c.get("revenue") or {}
    t, as_of = r.get("trend"), str(r.get("asOf") or "")
    if t not in ("up", "flat", "down") or not as_of[:4].isdigit() or int(as_of[:4]) < now.year - FRESH_YEARS:
        return None
    return str(t)


def _share(n: int, of: int) -> int | None:
    return round(100 * n / of) if of >= MIN_KNOWN else None


def _num(v: Any) -> float | None:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


# ------------------------------------------------------------------ weekly history (lane market_pulse)
def snapshot(conn: Conn, now: datetime | None = None) -> dict[str, int]:
    """Store this ISO week's open roles, Clutch reviews and headcount of every tracked firm, once. Append-only: a later run in the same week
    adds nothing, so the history is the first reading of each week."""
    now = now or datetime.now(timezone.utc)
    wk = week_of(now)
    rows: list[tuple[str, str, str, float, str | None]] = []
    for r in qa(conn, "SELECT key, profile FROM competitors WHERE retired_at IS NULL"):
        p = r["profile"] or {}
        for metric, fact in (("rival.jobs", p.get("jobs")), ("rival.headcount", p.get("headcount"))):
            v = _num((fact or {}).get("n"))
            if v is not None:
                rows.append((metric, r["key"], wk, v, (fact or {}).get("source")))
        v = _num((p.get("clutch") or {}).get("reviews"))
        if v is not None:
            rows.append(("rival.reviews", r["key"], wk, v, (p.get("clutch") or {}).get("source")))
    n = 0
    for row in rows:
        n += conn.execute("INSERT INTO market_metrics(metric, subject, period, value, source_url) VALUES (%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING", row).rowcount
    return {"stored": n, **skill_snapshot(conn, now)}


SKILL_MIN_ADS = 200           # a week's technology snapshot is stored only when at least this many open ads were read (never from a thin sample)
SKILL_MIN_TECH = 5            # a technology is stored when at least this many of those ads name it
SKILL_FRESH_DAYS = 14         # an ad counts while a scan has seen it this recently
SKILL_SHOWN = 15
SKILL_MOVE_PTS = 1.0          # "rising" or "falling": the share moved by at least this many points ...
SKILL_MOVE_REL = 0.2          # ... and by at least this share of where it was


def skill_snapshot(conn: Conn, now: datetime) -> dict[str, int]:
    """This ISO week's demand for technologies, from the open engineering ads our scans read: for each technology named in at least
    SKILL_MIN_TECH ads, how many ads name it (``skill.ads``), and how many open ads with any technology were read in all (``skill.sample``,
    the denominator). Ads of tracked rivals are left out (that is rival hiring, not what buyers ask for). Once per week, first reading kept;
    nothing is stored from fewer than SKILL_MIN_ADS ads."""
    wk = week_of(now)
    since = now - timedelta(days=SKILL_FRESH_DAYS)
    total = int(conn.execute("SELECT count(*) AS n FROM job_postings WHERE open_status='open' AND competitor_key IS NULL AND cardinality(tech_keywords) > 0 "
                             "AND last_seen_at > %s", (since,)).fetchone()["n"])
    if total < SKILL_MIN_ADS:
        return {"skills_skipped_ads": total}
    rows = qa(conn, "SELECT k AS tech, count(*) AS n FROM job_postings, unnest(tech_keywords) AS k WHERE open_status='open' AND competitor_key IS NULL "
                    "AND last_seen_at > %s GROUP BY k HAVING count(*) >= %s", (since, SKILL_MIN_TECH))
    stored = conn.execute("INSERT INTO market_metrics(metric, subject, period, value) VALUES ('skill.sample','all',%s,%s) ON CONFLICT DO NOTHING", (wk, total)).rowcount
    for r in rows:
        stored += conn.execute("INSERT INTO market_metrics(metric, subject, period, value) VALUES ('skill.ads',%s,%s,%s) ON CONFLICT DO NOTHING",
                               (str(r["tech"])[:80], wk, r["n"])).rowcount
    return {"skills_stored": stored}


def skills(conn: Conn, now: datetime) -> dict[str, Any] | None:
    """The technology demand read from the weekly snapshots: the most named technologies as a share of the ads read, and, once a snapshot from
    about four weeks back exists, how each share moved. No baseline, no trend: ``change_pts`` stays None and ``weeks`` says how much history there is."""
    sample = _history(conn, "skill.sample").get("all") or []
    if not sample:
        return None
    period, total = sample[-1]
    then_total = _then(sample, 4, now)
    rows: list[dict[str, Any]] = []
    for tech, series in _history(conn, "skill.ads").items():
        here = dict(series).get(period)
        if here is None:
            continue
        old = _then(series, 4, now)
        share = 100 * here / total
        before = 100 * old / then_total if old is not None and then_total else None
        rows.append({"tech": tech, "ads": int(here), "share": round(share, 1), "share_then": round(before, 1) if before is not None else None,
                     "change_pts": round(share - before, 1) if before is not None else None})
    rows.sort(key=lambda r: (-r["ads"], r["tech"]))
    moved = [r for r in rows if r["change_pts"] is not None and abs(r["change_pts"]) >= SKILL_MOVE_PTS and r["share_then"]
             and abs(r["change_pts"]) >= SKILL_MOVE_REL * r["share_then"]]
    return {"as_of": period, "sample": int(total), "weeks": len(sample), "top": rows[:SKILL_SHOWN],
            "rising": sorted((r for r in moved if r["change_pts"] > 0), key=lambda r: -r["change_pts"])[:5],
            "falling": sorted((r for r in moved if r["change_pts"] < 0), key=lambda r: r["change_pts"])[:5]}


def record_job_market(conn: Conn, offers: int, source: str, now: datetime) -> None:
    """Active offers on justjoin.it this week (the competitor check already reads the whole list): a free index of IT hiring in Poland."""
    if offers > 0:
        conn.execute("INSERT INTO market_metrics(metric, subject, period, value, source_url) VALUES ('pl.jobs_total','justjoin.it',%s,%s,%s) "
                     "ON CONFLICT DO NOTHING", [week_of(now), offers, source])


def job_market(conn: Conn, now: datetime) -> dict[str, Any] | None:
    """The latest weekly count of active IT offers in Poland, with its change over 4 and 13 weeks once there is history."""
    s = _history(conn, "pl.jobs_total").get("justjoin.it") or []
    if not s:
        return None
    last = s[-1][1]

    def ch(weeks: int) -> float | None:
        old = _then(s[:-1], weeks, now)
        return round(100 * (last - old) / old, 1) if old else None
    return {"offers": int(last), "week": s[-1][0], "change_4w": ch(4), "change_13w": ch(13), "weeks": len(s), "source": "https://justjoin.it/"}


def _history(conn: Conn, metric: str) -> dict[str, list[tuple[str, float]]]:
    out: dict[str, list[tuple[str, float]]] = {}
    for r in qa(conn, "SELECT subject, period, value FROM market_metrics WHERE metric=%s ORDER BY period", [metric]):
        out.setdefault(r["subject"], []).append((r["period"], float(r["value"])))
    return out


def _then(series: list[tuple[str, float]], weeks_back: int, now: datetime) -> float | None:
    """The reading closest to `weeks_back` weeks ago, within two weeks of it; None when there is no such reading."""
    goal = now - timedelta(weeks=weeks_back)
    best, gap = None, None
    for period, v in series:
        y, w = int(period[:4]), int(period[6:])
        d = datetime.fromisocalendar(y, w, 1).replace(tzinfo=timezone.utc)
        g = abs((d - goal).days)
        if g <= 14 and (gap is None or g < gap):
            best, gap = v, g
    return best


def _change(series_by_key: dict[str, list[tuple[str, float]]], keys: list[str], now: Any, weeks: int) -> dict[str, Any] | None:
    """Sum now and `weeks` ago over the firms that have both readings; None when fewer than MIN_KNOWN firms do."""
    a = b = 0.0
    n = 0
    for k in keys:
        s = series_by_key.get(k) or []
        if not s:
            continue
        old = _then(s, weeks, now)
        if old is None:
            continue
        a += s[-1][1]
        b += old
        n += 1
    if n < MIN_KNOWN:
        return None
    return {"now": int(a), "then": int(b), "firms": n, "weeks": weeks, "pct": round(100 * (a - b) / b, 1) if b else None}


# ------------------------------------------------------------------ rival groups
def _firms(conn: Conn) -> list[dict[str, Any]]:
    from .competitor_watch import tracked
    return tracked(conn)


def segments(conn: Conn, firms: list[dict[str, Any]], moves: list[dict[str, Any]], now: datetime) -> list[dict[str, Any]]:
    jobs, reviews = _history(conn, "rival.jobs"), _history(conn, "rival.reviews")
    by_seg: dict[str, list[dict[str, Any]]] = {k: [] for k in SEGMENT_KEYS}
    for c in firms:
        by_seg[segment_of(c)].append(c)
    seg_of = {c["key"]: segment_of(c) for c in firms}
    out = []
    for key, label, note in SEGMENTS:
        cs = by_seg[key]
        if not cs:
            continue
        keys = [c["key"] for c in cs]
        trend = {t: sum(1 for c in cs if trend_of(c, now) == t) for t in ("up", "flat", "down")}
        heads = [n for c in cs if (n := _num((c.get("headcount") or {}).get("n"))) is not None]
        open_roles = [n for c in cs if (n := _num((c.get("jobs") or {}).get("n"))) is not None]
        ai_known = [c for c in cs if isinstance((c.get("ai") or {}).get("score"), (int, float))]
        fs_known = [c for c in cs if isinstance((c.get("fs") or {}).get("score"), (int, float))]
        markets: dict[str, int] = {}
        for c in cs:
            for m in c.get("markets") or []:
                markets[m] = markets.get(m, 0) + 1
        kinds: dict[str, int] = {}
        for m in moves:
            if seg_of.get(m["competitor_key"]) == key:
                kinds[m["move_type"]] = kinds.get(m["move_type"], 0) + 1
        out.append({
            "key": key, "label": label, "note": note, "firms": len(cs), "names": sorted(c["name"] for c in cs)[:12],
            "revenue": {**trend, "known": sum(trend.values())},
            "headcount_median": int(statistics.median(heads)) if len(heads) >= MIN_KNOWN else None,
            "people": int(sum(heads)) if heads else None,
            "open_roles": int(sum(open_roles)) if len(open_roles) >= MIN_KNOWN else None,
            "roles_change": _change(jobs, keys, now, 13) or _change(jobs, keys, now, 4),
            "reviews_change": _change(reviews, keys, now, 13),
            "ai_first": _share(sum(1 for c in ai_known if c["ai"]["score"] >= 2), len(ai_known)),
            "fs_heavy": _share(sum(1 for c in fs_known if c["fs"]["score"] >= 2), len(fs_known)),
            "markets": sorted(markets.items(), key=lambda kv: (-kv[1], kv[0]))[:4],
            "moves": sum(kinds.values()), "top_moves": sorted(kinds.items(), key=lambda kv: (-kv[1], kv[0]))[:3],
        })
    return out


def recent_moves(conn: Conn, now: datetime) -> list[dict[str, Any]]:
    """Confirmed moves of the last 12 months, newest first. Candidates still waiting on review are not counted."""
    since = (now - timedelta(days=MOVE_DAYS)).date().isoformat()
    rows = qa(conn, """
        SELECT m.competitor_key, c.name, c.origin, c.profile->'headcount'->'n' AS n, c.profile->'plDelivery' AS pl, m.happened_on, m.move_type,
               m.headline, m.so_what, m.source_url, m.impact
        FROM competitor_moves m JOIN competitors c ON c.key = m.competitor_key
        WHERE m.status = 'confirmed' AND c.retired_at IS NULL AND NOT c.is_us""")
    out = [dict(r) for r in rows if _when(r["happened_on"]) >= since]
    out.sort(key=lambda r: (_when(r["happened_on"]), r["impact"]), reverse=True)
    return out


def focus(moves: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for key, label, kinds in FOCUS:
        ms = [m for m in moves if m["move_type"] in kinds]
        out.append({"key": key, "label": label, "n": len(ms), "firms": len({m["competitor_key"] for m in ms}),
                    "latest": [_move_out(m) for m in ms[:3]]})
    return sorted(out, key=lambda f: -f["n"])


def _move_out(m: dict[str, Any]) -> dict[str, Any]:
    return {"firm": m["name"], "key": m["competitor_key"], "date": m["happened_on"], "type": m["move_type"], "headline": m["headline"],
            "so_what": m.get("so_what"), "url": m["source_url"], "impact": m["impact"],
            "segment": segment_of({"origin": m["origin"], "headcount": {"n": _num(m.get("n"))}, "plDelivery": bool(m.get("pl"))})}


def movers(firms: list[dict[str, Any]], now: datetime) -> dict[str, list[dict[str, Any]]]:
    """Firms whose last registry or filed revenue (this year's or last year's) went up or down, with the figure as the source gave it.
    Closest rivals (tier) first."""
    def row(c: dict[str, Any]) -> dict[str, Any]:
        r = c.get("revenue") or {}
        return {"firm": c["name"], "key": c["key"], "segment": segment_of(c), "tier": c.get("tier"), "value": r.get("value"), "as_of": r.get("asOf"),
                "url": r.get("source"), "people": _num((c.get("headcount") or {}).get("n"))}
    order = lambda c: (c.get("tier") or 9, -(_num((c.get("headcount") or {}).get("n")) or 0))      # noqa: E731
    up = [row(c) for c in sorted(firms, key=order) if trend_of(c, now) == "up"]
    down = [row(c) for c in sorted(firms, key=order) if trend_of(c, now) == "down"]
    return {"up": up, "down": down}


# ------------------------------------------------------------------ demand in our markets
def demand(conn: Conn, p: Principal, now: datetime) -> dict[str, Any]:
    """Companies in the reader's accounts with at least one buying signal, by market: the last 90 days against the 90 before."""
    where, args = org_scope_sql(p, "s.organization_id")
    a, b, c = now - timedelta(days=SIGNAL_DAYS), now - timedelta(days=2 * SIGNAL_DAYS), now
    rows = qa(conn, f"""
        SELECT upper(o.country_code) AS cc,
               count(DISTINCT s.organization_id) FILTER (WHERE s.created_at > %s AND s.created_at <= %s) AS now_n,
               count(DISTINCT s.organization_id) FILTER (WHERE s.created_at > %s AND s.created_at <= %s) AS before_n
        FROM signals s JOIN organizations o ON o.id = s.organization_id
        WHERE s.status = ANY(%s) AND s.rule_id NOT LIKE 'NEG-%%' AND s.created_at > %s AND ({where})
        GROUP BY 1""", [a, c, b, a, list(FOUND), b, *args])      # noqa: S608
    by_cc = {r["cc"]: (int(r["now_n"]), int(r["before_n"])) for r in rows}
    out = []
    for key, label, ccs in [*REGIONS, ("EU", "Rest of Europe", EUROPE_REST)]:
        n = sum(by_cc.get(cc, (0, 0))[0] for cc in ccs)
        was = sum(by_cc.get(cc, (0, 0))[1] for cc in ccs)
        out.append({"key": key, "label": label, "now": n, "before": was, "pct": round(100 * (n - was) / was) if was >= MIN_KNOWN else None})
    return {"days": SIGNAL_DAYS, "regions": out}


# ------------------------------------------------------------------ how we bill what we win
BILLING_DAYS = 365


def billing(conn: Conn, now: datetime) -> dict[str, Any]:
    """Won deals by billing model (the CRM's "Billing model" field), the last 12 months against the 12 before. A share is given only when
    at least MIN_KNOWN won deals in the period have the field filled; deals without it are counted as not known, never as time and materials."""
    a, b = now - timedelta(days=BILLING_DAYS), now - timedelta(days=2 * BILLING_DAYS)
    rows = qa(conn, """
        SELECT d.won_time >  %s AS recent,
               count(*) AS won,
               count(*) FILTER (WHERE d.billing_model_raw IS NOT NULL) AS known,
               count(*) FILTER (WHERE lower(coalesce(o.label, d.billing_model_raw)) LIKE 'fixed%%') AS fixed
        FROM crm_deals d
        LEFT JOIN crm_field_map m ON m.role = 'billing_model'
        LEFT JOIN crm_field_options o ON o.field_key = m.field_key AND o.option_id = d.billing_model_raw
        WHERE d.status = 'won' AND d.won_time > %s AND d.won_time <= %s
        GROUP BY 1""", [a, b, now])
    by = {bool(r["recent"]): r for r in rows}

    def period(recent: bool) -> dict[str, Any]:
        r = by.get(recent)
        won, known, fixed = (int(r["won"]), int(r["known"]), int(r["fixed"])) if r else (0, 0, 0)
        return {"won": won, "known": known, "fixed": fixed, "share": round(100 * fixed / known) if known >= MIN_KNOWN else None}
    return {"days": BILLING_DAYS, "now": period(True), "before": period(False)}


# ------------------------------------------------------------------ listed firms (SEC filings)
def _quarters(units: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Three-month revenue figures, one per quarter end, the latest filing of each (a restated figure replaces the first)."""
    best: dict[str, dict[str, Any]] = {}
    for u in units:
        try:
            days = (date.fromisoformat(u["end"]) - date.fromisoformat(u["start"])).days
        except (KeyError, ValueError):
            continue
        if not 80 <= days <= 100 or not isinstance(u.get("val"), (int, float)):
            continue
        have = best.get(u["end"])
        if have is None or str(u.get("filed") or "") > str(have.get("filed") or ""):
            best[u["end"]] = u
    return [best[k] for k in sorted(best)]


def parse_concepts(docs: list[str]) -> list[dict[str, Any]]:
    """Quarters from one or more SEC company-concept documents (JSON). Where two concepts cover the same quarter, the later filing wins."""
    units: list[dict[str, Any]] = []
    for d in docs:
        try:
            units += (json.loads(d).get("units") or {}).get("USD") or []
        except (ValueError, AttributeError):
            continue
    return _quarters(units)


def yoy(qs: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The latest quarter against the same quarter a year earlier (its end within 20 days of a year before)."""
    if not qs:
        return None
    last = qs[-1]
    end = date.fromisoformat(last["end"])
    prev = next((q for q in reversed(qs[:-1]) if abs((date.fromisoformat(q["end"]) - (end - timedelta(days=365))).days) <= 20), None)
    if not prev or not prev["val"]:
        return None
    return {"end": last["end"], "revenue": float(last["val"]), "prev": float(prev["val"]), "pct": round(100 * (last["val"] - prev["val"]) / prev["val"], 1),
            "filed": last.get("filed"), "form": last.get("form"), "accn": last.get("accn")}


def sec_due(conn: Conn, now: datetime) -> bool:
    r = conn.execute("SELECT max(period) AS p, max(taken_at) AS t FROM market_metrics WHERE metric='sec.revenue'").fetchone()
    if not r or not r["p"]:
        return True
    last_end = date.fromisoformat(r["p"])
    return (now.date() - last_end).days >= SEC_DUE_DAYS and (r["t"] is None or now - r["t"] >= timedelta(days=6))


def collect_sec(conn: Conn, fetch: Fetch, now: datetime | None = None) -> dict[str, Any]:
    """Read each filer's quarterly revenue and store every quarter not stored yet (period = quarter end, value in USD). A firm whose page
    cannot be read is skipped and named; the rest still count."""
    now = now or datetime.now(timezone.utc)
    stored, failed = 0, []
    for f in SEC_FILERS:
        docs = []
        for concept in SEC_CONCEPTS:
            try:
                d = fetch(f"https://data.sec.gov/api/xbrl/companyconcept/CIK{f['cik']:010d}/us-gaap/{concept}.json")
            except Exception:  # noqa: BLE001  (one firm's failure must not stop the others)
                d = None
            if d:
                docs.append(d)
        qs = parse_concepts(docs)
        if not qs:
            failed.append(f["ticker"])
            continue
        for q in qs[-8:]:
            url = f"https://www.sec.gov/Archives/edgar/data/{f['cik']}/{str(q.get('accn') or '').replace('-', '')}/" if q.get("accn") else \
                f"https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={f['cik']}"
            stored += conn.execute(
                "INSERT INTO market_metrics(metric, subject, period, value, source_url, taken_at) VALUES ('sec.revenue',%s,%s,%s,%s,%s) "
                "ON CONFLICT (metric, subject, period) DO UPDATE SET value=EXCLUDED.value, source_url=EXCLUDED.source_url, taken_at=EXCLUDED.taken_at "
                "WHERE market_metrics.value <> EXCLUDED.value", [f["ticker"], q["end"], q["val"], url, now]).rowcount
        conn.execute("UPDATE market_metrics SET taken_at=%s WHERE metric='sec.revenue' AND subject=%s AND period=%s", [now, f["ticker"], qs[-1]["end"]])
    return {"stored": stored, "failed": failed}


def listed(conn: Conn) -> list[dict[str, Any]]:
    """Latest quarter's revenue growth, year on year, for each US-listed filer we have two comparable quarters for, with the same figure for
    up to four latest quarters (oldest first) so the page can show the direction. Fastest growing first."""
    rows = qa(conn, "SELECT subject, period, value, source_url, taken_at FROM market_metrics WHERE metric='sec.revenue' ORDER BY subject, period")
    by: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        by.setdefault(r["subject"], []).append({"end": r["period"], "start": (date.fromisoformat(r["period"]) - timedelta(days=90)).isoformat(),
                                                "val": float(r["value"]), "url": r["source_url"]})
    out = []
    for f in SEC_FILERS:
        qs = by.get(f["ticker"]) or []
        g = yoy(qs)
        if not g:
            continue
        out.append({"ticker": f["ticker"], "name": f["name"], "key": f["key"], "quarter_end": g["end"], "pct": g["pct"],
                    "revenue_m": round(g["revenue"] / 1e6, 1), "url": qs[-1]["url"],
                    "trend": [g2["pct"] for i in range(max(1, len(qs) - 3), len(qs) + 1) if (g2 := yoy(qs[:i]))]})
    return sorted(out, key=lambda x: -x["pct"])


# ------------------------------------------------------------------ the scheduler lane and the worker job
def schedule(conn: Conn, now: datetime | None = None) -> dict[str, int]:
    """Lane market_pulse (weekly): store this week's readings, and queue the SEC reader when a new quarter can be out."""
    now = now or datetime.now(timezone.utc)
    out = snapshot(conn, now)
    queued = 0
    if sec_due(conn, now):
        from .jobs.queue import enqueue
        _, created = enqueue(conn, "market_sec", {"week": week_of(now)}, idempotency_key=f"market_sec:{week_of(now)}", max_attempts=2)
        queued = int(created)
    return {**out, "sec_queued": queued}


def http_get(url: str) -> str | None:
    """One SEC page through the public-address client. A missing concept (404) is None, not an error."""
    import asyncio

    from .sources.safe import SafeClient

    async def go() -> str | None:
        r = await SafeClient(timeout=30).get(url, headers={"User-Agent": os.environ.get("RI_SEC_USER_AGENT") or SEC_UA, "Accept": "application/json"},
                                             follow_redirects=True)
        if r.status_code == 404:
            return None
        r.raise_for_status()
        return r.text[:5_000_000]
    return asyncio.run(go())


# ------------------------------------------------------------------ the page
def pulse(conn: Conn, p: Principal, now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(timezone.utc)
    out: dict[str, Any] = {"listed": listed(conn), "jobs_market": job_market(conn, now),
                           "demand": demand(conn, p, now) if p.can("accounts.read") else None,
                           "billing": billing(conn, now) if p.can("forecast.read") else None,
                           "skills": skills(conn, now) if p.can("today.read") else None}
    if p.can("competitors.read"):
        firms = _firms(conn)
        moves = recent_moves(conn, now)
        hist_weeks = conn.execute("SELECT count(DISTINCT period) AS n FROM market_metrics WHERE metric='rival.jobs'").fetchone()
        out.update({"segments": segments(conn, firms, moves, now), "focus": focus(moves), "movers": movers(firms, now),
                    "latest_moves": [_move_out(m) for m in moves if m["impact"] >= 2][:8], "moves_total": len(moves), "firms_total": len(firms),
                    "history_weeks": int(hist_weeks["n"]) if hist_weeks else 0})
    return out
