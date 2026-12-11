"""Growth journeys (Phase 6.5): how rivals of a similar size at the start of a window moved afterwards, from filed accounts only.

  * A firm's path is its full-year revenue from accepted (valid) standalone filings of its main company: each filing's own year, and the
    year before as printed in the same statement. Nothing comes from estimates, profiles or job adverts; a firm with no filing has no path.
  * A trajectory needs at least MIN_YEARS between the first and last full year (periods ending on the same day of the year). Growth is the
    compound annual rate over that span; grew / flat / shrank use the heuristic thresholds below, which are stated with every answer.
  * Cohorts group firms by the revenue band of their first year, per currency (no conversion). Every cohort lists the firms that did not
    grow as well as those that did, and firms whose last filing we read is old are marked: the record stops, it does not say why.
  * The timeline beside a path is the firm's confirmed moves dated inside the window. Order in time is not cause: the page says so, and
    a lesson for The Codest is never generated here.
Read-only, database only, no network.
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any

from .financials_pl import is_full_year
from .db import Conn, qa

VERSION = "journeys-1"
MIN_YEARS = 2
GREW_PCT = 15.0                  # compound annual revenue growth at or above this: grew
SHRANK_PCT = -5.0                # at or below this: shrank; between the two: flat
STALE_YEARS = 2                  # last full year read ending more than this many years ago: the record stops there
# Revenue bands of the first year, in currency units. No conversion between currencies: a cohort is one currency.
BANDS: dict[str, list[tuple[Decimal, str]]] = {
    "PLN": [(Decimal(10_000_000), "under 10m"), (Decimal(50_000_000), "10m to 50m"), (Decimal(200_000_000), "50m to 200m")],
    "GBP": [(Decimal(2_000_000), "under 2m"), (Decimal(10_000_000), "2m to 10m"), (Decimal(40_000_000), "10m to 40m")],
}
TOP_BAND = {"PLN": "200m and over", "GBP": "40m and over"}


def band(currency: str, amount: Decimal) -> str:
    for upper, label in BANDS.get(currency, []):
        if amount < upper:
            return label
    return TOP_BAND.get(currency, "any size")


def _points(conn: Conn, keys: list[str] | None = None) -> dict[str, dict[str, Any]]:
    """Per firm: full-year revenue by year end from its main company's valid standalone filings, longest currency series."""
    rows = qa(conn, """
        SELECT e.competitor_key, f.id AS filing_id, f.currency, f.period_end AS filing_end, x.col, x.period_start, x.period_end, x.amount
        FROM competitor_filings f
        JOIN competitor_legal_entities e ON e.id = f.entity_id AND e.role = 'main' AND e.retired_at IS NULL
        JOIN competitor_financials x ON x.filing_id = f.id AND x.metric = 'revenue' AND x.col IN ('current', 'prior', 'prior_restated')
        WHERE f.status = 'valid' AND f.scope = 'standalone' AND (%s::text[] IS NULL OR e.competitor_key = ANY(%s::text[]))
        ORDER BY e.competitor_key, f.period_end, x.col""", (keys, keys))
    by: dict[tuple[str, str], dict[date, dict[str, Any]]] = {}
    for r in rows:
        if not is_full_year(r["period_start"], r["period_end"]):
            continue
        pts = by.setdefault((r["competitor_key"], r["currency"]), {})
        own = r["col"] == "current"
        have = pts.get(r["period_end"])
        p = {"periodEnd": r["period_end"], "amount": r["amount"], "filingId": r["filing_id"],
             "basis": "its own statement" if own else "the year before, printed in the next statement"}
        if have is None or (own and have["basis"] != "its own statement"):
            if have is not None and have["amount"] != r["amount"]:
                p["restatedTo"] = have["amount"]          # a later statement printed a different figure for this year
            pts[r["period_end"]] = p
        elif not own and have["amount"] != r["amount"]:
            have["restatedTo"] = r["amount"]
    out: dict[str, dict[str, Any]] = {}
    for (key, cur), pts in by.items():
        if key in out and len(out[key]["points"]) >= len(pts):
            continue
        out[key] = {"currency": cur, "points": [pts[d] for d in sorted(pts)]}
    return out


def trajectory(points: list[dict[str, Any]], currency: str, now: date) -> dict[str, Any]:
    """Compound growth over the longest span of years ending on the same day of the year as the last one, and its class."""
    if not points:
        return {"class": None, "why": "no full year of filed accounts read"}
    last = points[-1]
    same = [p for p in points if (p["periodEnd"].month, p["periodEnd"].day) == (last["periodEnd"].month, last["periodEnd"].day)]
    first = same[0]
    years = last["periodEnd"].year - first["periodEnd"].year
    base = {"from": first["periodEnd"], "to": last["periodEnd"], "years": years, "startAmount": first["amount"], "endAmount": last["amount"],
            "startBand": band(currency, first["amount"]), "stale": (now.year - last["periodEnd"].year) > STALE_YEARS}
    if years < MIN_YEARS:
        return {**base, "class": None, "cagr": None, "why": f"fewer than {MIN_YEARS} years between the first and last full year read"}
    if first["amount"] <= 0 or last["amount"] <= 0:
        return {**base, "class": None, "cagr": None, "why": "a start or end figure is zero or negative"}
    cagr = round((float(last["amount"] / first["amount"]) ** (1 / years) - 1) * 100, 1)
    cls = "grew" if cagr >= GREW_PCT else "shrank" if cagr <= SHRANK_PCT else "flat"
    return {**base, "class": cls, "cagr": cagr}


def _timeline(conn: Conn, key: str, start: date, end: date) -> list[dict[str, Any]]:
    """Confirmed moves dated inside the window, as precise as the source (a move dated only by year counts in that year)."""
    lo, hi = str(start.year), end.isoformat()
    return [{"date": m["happened_on"], "type": m["move_type"], "headline": m["headline"], "source": m["source_url"], "grade": m["grade"]}
            for m in qa(conn, "SELECT happened_on, move_type, headline, source_url, grade FROM competitor_moves WHERE competitor_key=%s "
                              "AND status='confirmed' AND happened_on >= %s AND left(happened_on, 10) <= %s ORDER BY happened_on, headline",
                        (key, lo, hi))]


def _iso(v: Any) -> Any:
    if isinstance(v, (date, datetime)):
        return v.isoformat()
    if isinstance(v, Decimal):
        return str(v)
    if isinstance(v, dict):
        return {k: _iso(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_iso(x) for x in v]
    return v


def journeys(conn: Conn, *, now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(timezone.utc)
    firms = {r["key"]: r["name"] for r in qa(conn, "SELECT key, name FROM competitors WHERE NOT is_us AND retired_at IS NULL")}
    linked = {r["competitor_key"] for r in qa(conn, "SELECT DISTINCT competitor_key FROM competitor_legal_entities WHERE retired_at IS NULL")}
    filed = {r["competitor_key"] for r in qa(conn, "SELECT DISTINCT e.competitor_key FROM competitor_filings f JOIN competitor_legal_entities e "
                                                   "ON e.id=f.entity_id WHERE f.status='valid'")}
    series = {k: v for k, v in _points(conn).items() if k in firms}
    rows, cohorts = [], {}
    for key, s in series.items():
        t = trajectory(s["points"], s["currency"], now.date())
        rows.append({"key": key, "name": firms[key], "currency": s["currency"], "yearsRead": len(s["points"]), **t})
        if t.get("class"):
            c = cohorts.setdefault((s["currency"], t["startBand"]), {"currency": s["currency"], "band": t["startBand"], "grew": [], "flat": [], "shrank": []})
            c[t["class"]].append({"key": key, "name": firms[key], "cagr": t["cagr"], "from": t["from"], "to": t["to"], "stale": t["stale"]})
    order = {c: i for i, c in enumerate(["PLN", "GBP"])}
    bands = {cur: [lbl for _, lbl in b] + [TOP_BAND[cur]] for cur, b in BANDS.items()}
    out_cohorts = sorted(cohorts.values(), key=lambda c: (order.get(c["currency"], 9), bands.get(c["currency"], []).index(c["band"])
                                                           if c["band"] in bands.get(c["currency"], []) else 99))
    for c in out_cohorts:
        for k in ("grew", "flat", "shrank"):
            c[k].sort(key=lambda f: -f["cagr"])
    rows.sort(key=lambda r: (r["class"] is None, r["name"]))
    return _iso({"version": VERSION, "computedAt": now, "minYears": MIN_YEARS, "thresholds": {"grew": GREW_PCT, "shrank": SHRANK_PCT},
                 "staleYears": STALE_YEARS, "cohorts": out_cohorts, "firms": rows,
                 "coverage": {"firmsTracked": len(firms), "withCompany": len(linked & firms.keys()), "withFiling": len(filed & firms.keys()),
                              "withSeries": len(series), "withTrajectory": sum(1 for r in rows if r.get("class"))},
                 "note": "From filed accounts only. Growth classes use fixed thresholds, not a model. Moves in the same years are listed beside a "
                         "path; order in time does not show what caused the growth."})


def journey(conn: Conn, key: str, *, now: datetime | None = None) -> dict[str, Any] | None:
    now = now or datetime.now(timezone.utc)
    firm = conn.execute("SELECT key, name FROM competitors WHERE key=%s AND NOT is_us", (key,)).fetchone()
    if not firm:
        return None
    s = _points(conn, [key]).get(key)
    if not s:
        return _iso({"key": key, "name": firm["name"], "currency": None, "points": [], "class": None, "why": "no full year of filed accounts read",
                     "timeline": []})
    t = trajectory(s["points"], s["currency"], now.date())
    tl = _timeline(conn, key, t["from"], t["to"]) if t.get("from") and t.get("years") else []
    return _iso({"key": key, "name": firm["name"], "currency": s["currency"], "points": s["points"], **t, "timeline": tl,
                 "thresholds": {"grew": GREW_PCT, "shrank": SHRANK_PCT}})
