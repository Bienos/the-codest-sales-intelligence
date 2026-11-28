"""Win and loss: what happened to the deals closed in a period, and why (Forecast, Win and loss tab).

How far a deal got is read from its stage history, not its stage now: deals are usually moved to a parking stage (Passive) before they are
marked lost, so the stage on a lost deal says nothing. A deal won from an early stage counts as having got past every later one.
The sales win rate counts only deals that reached SQL or later: earlier losses are mostly qualification ("not our kind of client").
Lost reasons are free text in Pipedrive, so they are folded to lower case and sorted into three groups by their words: not a fit
(qualification), sales loss (we competed and did not win), and no reason given. With few decided deals every rate here is a rough guide;
the payload says so (``small_sample``)."""
from __future__ import annotations

import os
import re
import statistics
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from ..db import Conn, qa
from .history import Funnel, _deal_events
from .service import NOT_SET, ORIGIN_SOURCE

FIT_WORDS = ("no potential", "icp", "not fit", "no fit", "not a fit", "spam", "too small", "duplicate", "junk", "not relevant", "wrong contact",
             "wrong company")      # words that say the lead was never ours; "chose another partner" or "no budget" stay sales losses
NO_REPLY_WORDS = ("no response", "no reply", "no answer", "ghost", "unresponsive", "no contact")
SMALL_SAMPLE = 30


def reason_group(reason: str | None) -> tuple[str, str | None]:
    """(group, cleaned reason). Groups: fit, no_reply, sales, none."""
    r = re.sub(r"\s+", " ", (reason or "").strip().lower())
    if not r:
        return "none", None
    if any(w in r for w in FIT_WORDS):
        return "fit", r
    if any(w in r for w in NO_REPLY_WORDS):
        return "no_reply", r
    return "sales", r


def win_loss(conn: Conn, f: Funnel, convert: Callable[[Any, Any], float | None], *, months: int = 24, now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(timezone.utc)
    since = now - timedelta(days=round(months * 30.44))
    deals = qa(conn, """
        SELECT d.crm_id, d.title, d.status, d.value, d.currency, d.owner_id, d.add_time, d.won_time, d.lost_time, d.lost_reason, d.lead_source_raw, d.origin,
               o.name AS org, u.name AS owner_name
        FROM crm_deals d LEFT JOIN crm_organizations o ON o.crm_id = d.crm_org_id LEFT JOIN crm_users u ON u.crm_id = d.owner_id
        WHERE d.status IN ('won', 'lost') AND coalesce(d.won_time, d.lost_time) >= %s AND (%s::bigint IS NULL OR d.pipeline_id = %s)""",
                 (since, f.pipeline_id, f.pipeline_id))
    ids = [d["crm_id"] for d in deals]
    events: dict[int, list[dict[str, Any]]] = {}
    for r in qa(conn, "SELECT id, crm_deal_id, to_stage_id, to_status, at, source FROM deal_stage_transitions WHERE crm_deal_id = ANY(%s)", (ids,)):
        events.setdefault(r["crm_deal_id"], []).append(r)
    key = os.environ.get("RI_PIPEDRIVE_SOURCE_FIELD")
    labels = {r["option_id"]: r["label"] for r in qa(conn, "SELECT option_id, label FROM crm_field_options WHERE field_key=%s", (key,))} if key else {}
    S = len(f.stages)
    sql = next((i for i, s in enumerate(f.stages) if "sql" in s.name.lower()), min(2, max(0, S - 1)))

    def source(d: dict[str, Any]) -> str:
        if d["lead_source_raw"]:
            return labels.get(str(d["lead_source_raw"]), f"Option {d['lead_source_raw']}")
        return ORIGIN_SOURCE.get(d["origin"] or "", NOT_SET)

    rows = []
    for d in deals:
        reached = [i for e in _deal_events(events.get(d["crm_id"], [])) if (i := f.index(e["to_stage_id"])) is not None]
        top = max(reached) if reached else None
        won = d["status"] == "won"
        if won:
            top = S - 1 if S else None                    # a win got past every stage, whichever it was won from
        closed = d["won_time"] if won else d["lost_time"]
        group, reason = ("won", None) if won else reason_group(d["lost_reason"])
        v = float(d["value"] or 0)
        val = (convert(v, d["currency"]) or v) if v else 0.0
        rows.append({"crm_id": d["crm_id"], "title": d["title"], "org": d["org"], "status": d["status"], "owner": d["owner_name"] or (f"User {d['owner_id']}" if d["owner_id"] else None),
                     "source": source(d), "reached": top, "reached_name": f.stages[top].name if top is not None and S else None,
                     "reason": d["lost_reason"], "reason_clean": reason, "group": group, "value": round(val, 2),
                     "days": (closed - d["add_time"]).days if closed and d["add_time"] else None, "closed": closed.date().isoformat() if closed else None})

    won = [r for r in rows if r["status"] == "won"]
    lost = [r for r in rows if r["status"] == "lost"]
    late_lost = [r for r in lost if r["reached"] is not None and r["reached"] >= sql]

    def rate(w: int, n: int) -> float | None:
        return (w / n) if n else None

    def split(key: str) -> list[dict[str, Any]]:
        out: dict[str, dict[str, Any]] = {}
        for r in rows:
            g = out.setdefault(r[key] or NOT_SET, {"name": r[key] or NOT_SET, "won": 0, "lost": 0, "lost_late": 0, "won_value": 0.0})
            if r["status"] == "won":
                g["won"] += 1
                g["won_value"] += r["value"]
            else:
                g["lost"] += 1
                g["lost_late"] += int(r["reached"] is not None and r["reached"] >= sql)
        for g in out.values():
            g["win_rate"] = rate(g["won"], g["won"] + g["lost"])
            g["sales_win_rate"] = rate(g["won"], g["won"] + g["lost_late"])
            g["won_value"] = round(g["won_value"], 2)
        return sorted(out.values(), key=lambda g: (-(g["won"] + g["lost"]), g["name"]))

    stages = [{"name": s.name, "lost_here": sum(1 for r in lost if r["reached"] == i)} for i, s in enumerate(f.stages)]
    unknown_stage = sum(1 for r in lost if r["reached"] is None)
    groups = {g: sum(1 for r in lost if r["group"] == g) for g in ("fit", "no_reply", "sales", "none")}
    reasons: dict[str, dict[str, Any]] = {}
    for r in lost:
        if r["reason_clean"]:
            x = reasons.setdefault(r["reason_clean"], {"reason": r["reason_clean"], "group": r["group"], "n": 0, "late": 0})
            x["n"] += 1
            x["late"] += int(r["reached"] is not None and r["reached"] >= sql)
    wd = [r["days"] for r in won if r["days"] is not None]
    ld = [r["days"] for r in lost if r["days"] is not None]
    comp = qa(conn, "SELECT count(*) AS n FROM deal_competitors WHERE crm_deal_id = ANY(%s)", (ids,))[0]["n"] if ids else 0
    return {
        "as_of": now.isoformat(), "months": months, "since": since.date().isoformat(), "sql_stage": f.stages[sql].name if S else None,
        "won": len(won), "lost": len(lost), "lost_late": len(late_lost),
        "win_rate": rate(len(won), len(rows)), "sales_win_rate": rate(len(won), len(won) + len(late_lost)),
        "small_sample": len(won) + len(late_lost) < SMALL_SAMPLE,
        "won_value": round(sum(r["value"] for r in won), 2), "won_without_value": sum(1 for r in won if not r["value"]),
        "avg_won_value": round(statistics.mean([r["value"] for r in won if r["value"]]), 2) if any(r["value"] for r in won) else None,
        "median_days_to_win": statistics.median(wd) if wd else None, "median_days_to_lose": statistics.median(ld) if ld else None,
        "lost_by_stage": stages, "lost_stage_unknown": unknown_stage,
        "reason_groups": groups, "reasons": sorted(reasons.values(), key=lambda x: -x["n"])[:15],
        "by_source": split("source"), "by_owner": split("owner"), "competitors_recorded": int(comp),
        "recent": sorted(rows, key=lambda r: r["closed"] or "", reverse=True)[:30],
    }
