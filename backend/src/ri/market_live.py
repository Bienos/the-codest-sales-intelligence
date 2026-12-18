"""This week in the market, from what we collected: no search, no model call, so it costs nothing to show or to email.

* trends: 12 weeks of counts per kind of finding (hiring, programmes, vendor choices, funding, deals, new technology leaders) and ICP tenders;
* tenders: where this month's ICP tenders come from;
* competitors: their moves in the last 30 days, who is busiest and what kind of moves;
* pipeline: the forecast pipeline (forecast settings, else RI_PIPEDRIVE_PIPELINE_ID) by stage, what moved this week, deals gone quiet;

The words (what changed and what it means) are market_now.py's; this module gives the charts under them.
Used by GET /api/market/live (the charts on the Market page, under "The market right now")."""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from .db import Conn, q1, qa

WEEKS = 12
ICP_SECTORS = ["banking", "financial_services", "other_icp"]
SERIES: dict[str, tuple[str, str]] = {          # event type: (label, what a rise means for us)
    "engineering_job_opened": ("Engineering jobs opened", "buyers are adding engineering capacity: a gap our teams can fill"),
    "job_hard_to_fill": ("Jobs hard to fill", "roles stay open for long: a case for team extension"),
    "contractor_job_opened": ("Contractor roles opened", "buyers already pay for outside engineers"),
    "programme_announced": ("Programmes announced", "new change programmes need delivery partners"),
    "vendor_selected": ("Vendors selected", "suppliers are being chosen: watch who wins and where we were missing"),
    "implementation_launched": ("Implementations launched", "platform roll-outs create integration and build work"),
    "funding_announced": ("Funding rounds", "fresh money usually turns into hiring and build plans"),
    "acquisition_announced": ("Acquisitions", "mergers bring system integration work"),
    "technology_leader_appointed": ("New technology leaders", "a new CTO or CIO reviews suppliers in the first 100 days"),
}
MOVE_LABEL = {"ma_buy": "acquisition", "ma_sold": "sold", "funding": "funding", "leadership": "leadership", "offer": "new offer",
              "positioning": "positioning", "pricing": "pricing", "market": "new market", "client": "new client", "partnership": "partnership",
              "hiring": "hiring", "layoffs": "layoffs", "award": "award", "content": "content", "other": "other"}
TREND_MIN = 5
QUIET_DAYS = 14


def _monday(d: datetime) -> datetime:
    d = d.replace(hour=0, minute=0, second=0, microsecond=0)
    return d - timedelta(days=d.weekday())


def week_starts(now: datetime, weeks: int = WEEKS) -> list[datetime]:
    last = _monday(now)
    return [last - timedelta(weeks=weeks - 1 - i) for i in range(weeks)]


def trends(conn: Conn, now: datetime) -> list[dict[str, Any]]:
    weeks = week_starts(now)
    rows = qa(conn, """
        SELECT event_type, date_trunc('week', first_observed_at) AS wk, count(*) AS n
        FROM events WHERE proven AND NOT is_historical_replay AND first_observed_at >= %s AND event_type = ANY(%s)
        GROUP BY 1, 2""", (weeks[0], list(SERIES)))
    t = qa(conn, """SELECT date_trunc('week', first_seen_at) AS wk, count(*) AS n FROM procurement_notices
                    WHERE first_seen_at >= %s AND buyer_sector = ANY(%s) GROUP BY 1""", (weeks[0], ICP_SECTORS))
    by: dict[str, dict[str, int]] = {}
    for r in rows:
        by.setdefault(r["event_type"], {})[r["wk"].date().isoformat()] = int(r["n"])
    by["icp_tenders"] = {r["wk"].date().isoformat(): int(r["n"]) for r in t}
    labels = {**{k: v[0] for k, v in SERIES.items()}, "icp_tenders": "ICP tenders published"}
    means = {**{k: v[1] for k, v in SERIES.items()}, "icp_tenders": "public buyers in our sectors are going to market"}
    out = []
    for key, label in labels.items():
        points = [by.get(key, {}).get(w.date().isoformat(), 0) for w in weeks]
        # the current week is partial: compare the last full week with the one before it, and show the running week separately
        last, prev = points[-2], points[-3]
        change = None if prev == 0 else (last - prev) / prev
        avg = sum(points[-6:-2]) / 4
        out.append({"key": key, "label": label, "means": means[key], "weeks": [w.date().isoformat() for w in weeks], "points": points,
                    "last_week": last, "week_before": prev, "change": change, "avg4": round(avg, 1), "this_week_so_far": points[-1],
                    "moving": max(last, prev) >= TREND_MIN and (prev == 0 or abs(change or 0) >= 0.3)})
    out.sort(key=lambda x: (not x["moving"], -(x["last_week"] + x["week_before"])))
    return out


def tender_map(conn: Conn, now: datetime) -> list[dict[str, Any]]:
    rows = qa(conn, """SELECT coalesce(upper(country), '?') AS country, count(*) AS n,
                              count(*) FILTER (WHERE buyer_sector = 'banking') AS banks
                       FROM procurement_notices WHERE first_seen_at >= %s AND buyer_sector = ANY(%s)
                       GROUP BY 1 ORDER BY 2 DESC LIMIT 10""", (now - timedelta(days=30), ICP_SECTORS))
    return [{"country": r["country"], "n": int(r["n"]), "banks": int(r["banks"])} for r in rows]


def competitors(conn: Conn, now: datetime) -> dict[str, Any]:
    rows = qa(conn, """
        SELECT m.id, c.name, c.key, m.move_type, m.headline, m.so_what, m.source_url, m.status, m.impact, m.created_at,
               coalesce(m.happened_on, to_char(m.created_at, 'YYYY-MM-DD')) AS happened
        FROM competitor_moves m JOIN competitors c ON c.key = m.competitor_key
        WHERE m.status IN ('confirmed', 'candidate') AND NOT c.is_us AND coalesce(m.reviewed_by, '') <> 'seed' AND m.created_at >= %s
        ORDER BY m.created_at DESC LIMIT 200""", (now - timedelta(days=30),))
    busiest: dict[str, dict[str, Any]] = {}
    kinds: dict[str, int] = {}
    for r in rows:
        b = busiest.setdefault(r["key"], {"key": r["key"], "name": r["name"], "n": 0, "kinds": {}})
        b["n"] += 1
        k = MOVE_LABEL.get(r["move_type"], r["move_type"] or "other")
        b["kinds"][k] = b["kinds"].get(k, 0) + 1
        kinds[k] = kinds.get(k, 0) + 1
    top = sorted(busiest.values(), key=lambda x: -x["n"])[:8]
    for b in top:
        b["main"] = max(b["kinds"], key=b["kinds"].get) if b["kinds"] else None
    latest = [{"id": str(r["id"]), "competitor": r["name"], "type": MOVE_LABEL.get(r["move_type"], r["move_type"] or "other"), "headline": r["headline"],
               "so_what": r["so_what"], "url": r["source_url"], "confirmed": r["status"] == "confirmed", "impact": r["impact"], "date": str(r["happened"])[:10]}
              for r in sorted(rows, key=lambda r: (r["status"] != "confirmed", -(r["impact"] or 0), -r["created_at"].timestamp()))[:12]]
    return {"total": len(rows), "busiest": top, "kinds": sorted(({"kind": k, "n": n} for k, n in kinds.items()), key=lambda x: -x["n"]), "latest": latest}


def pipeline_id(conn: Conn, settings: Any = None) -> int | None:
    from .forecast.service import load_settings
    st = load_settings(conn)
    if st.get("pipeline_id") is not None:
        return int(st["pipeline_id"])
    return getattr(settings, "pipedrive_pipeline_id", None) if settings is not None else None


def pipeline(conn: Conn, now: datetime, pid: int | None) -> dict[str, Any]:
    """The forecast pipeline: open deals per stage (in stage order), what happened this week, and deals gone quiet."""
    if pid is None:
        return {"pipeline_id": None, "name": None, "stages": [], "week": {}, "quiet": [], "open": 0}
    name = (q1(conn, "SELECT name FROM crm_pipelines WHERE crm_id=%s", (pid,)) or {}).get("name") if _has(conn, "crm_pipelines") else None
    stages = qa(conn, """
        SELECT s.crm_id, s.name, s.order_nr, count(d.crm_id) AS n, coalesce(sum(d.value), 0) AS value
        FROM crm_stages s LEFT JOIN crm_deals d ON d.stage_id = s.crm_id AND d.status = 'open'
        WHERE s.pipeline_id = %s AND NOT s.is_deleted GROUP BY 1, 2, 3 ORDER BY s.order_nr NULLS LAST, s.crm_id""", (pid,))
    since = now - timedelta(days=7)
    wk = q1(conn, """SELECT count(*) FILTER (WHERE add_time >= %(s)s) AS new, count(*) FILTER (WHERE won_time >= %(s)s) AS won,
                            count(*) FILTER (WHERE lost_time >= %(s)s) AS lost,
                            count(*) FILTER (WHERE status = 'open' AND stage_change_time >= %(s)s AND add_time < %(s)s) AS moved,
                            count(*) FILTER (WHERE status = 'open') AS open,
                            count(*) FILTER (WHERE status = 'open' AND coalesce(value, 0) = 0) AS no_value
                     FROM crm_deals WHERE pipeline_id = %(p)s""", {"s": since, "p": pid}) or {}
    quiet = qa(conn, """SELECT d.crm_id, d.title, s.name AS stage, d.value, d.currency, coalesce(d.stage_change_time, d.update_time, d.add_time) AS last_move
                        FROM crm_deals d LEFT JOIN crm_stages s ON s.crm_id = d.stage_id
                        WHERE d.pipeline_id = %s AND d.status = 'open' AND coalesce(d.stage_change_time, d.update_time, d.add_time) < %s
                        ORDER BY s.order_nr DESC NULLS LAST, d.value DESC NULLS LAST LIMIT 6""", (pid, now - timedelta(days=QUIET_DAYS)))
    return {"pipeline_id": pid, "name": name, "open": int(wk.get("open") or 0), "no_value": int(wk.get("no_value") or 0),
            "stages": [{"id": r["crm_id"], "name": str(r["name"] or "").strip(), "n": int(r["n"]), "value": float(r["value"] or 0)} for r in stages],
            "week": {k: int(wk.get(k) or 0) for k in ("new", "moved", "won", "lost")},
            "quiet": [{"id": r["crm_id"], "title": r["title"], "stage": r["stage"], "value": float(r["value"] or 0), "currency": r["currency"],
                       "days": (now - r["last_move"]).days if r["last_move"] else None} for r in quiet]}


def _has(conn: Conn, table: str) -> bool:
    return q1(conn, "SELECT to_regclass(%s) IS NOT NULL AS ok", (f"public.{table}",))["ok"]  # type: ignore[index]


def build(conn: Conn, now: datetime, *, settings: Any = None, with_competitors: bool = True) -> dict[str, Any]:
    tr = trends(conn, now)
    tm = tender_map(conn, now)
    comp = competitors(conn, now) if with_competitors else None
    pipe = pipeline(conn, now, pipeline_id(conn, settings))
    return {"as_of": now.isoformat(), "trends": tr, "tenders": tm, "competitors": comp, "pipeline": pipe}
