"""Plan backwards: start from the clients needed in a quarter and work out how many deals must reach each stage, how many people outbound
has to contact, and by when the first touch has to happen.

It is the forecast run in reverse, on the same numbers. Each stage's rate in use is the blend the forecast already uses (ri/forecast/service.py
``_blend``): the prior counts as ``prior_strength`` pseudo-deals and our own decided deals count one each. That blend is the mean of a Beta
distribution, Beta(k·prior + moved on, k·(1 − prior) + lost), so the ranges here are drawn from that same Beta: a stage whose rate rests on six
deals gets a wide range, one with sixty a narrow one. The end-to-end range multiplies the draws across the stages, so the uncertainty of each
step carries into the total. Ranges are 80% (10th to 90th percentile), as the outlook's Wilson intervals are.

The point figures are exact reverses of the forward forecast: the clients a requirement produces when run forwards through the rates in use
is the number asked for (``forward``). The decks' benchmark rates are shown next to ours, labelled as external, and never enter our rates.

What it leaves out, on purpose: the chance that a stage's luck runs short in one quarter (a Poisson spread on top of the rate range), and
deals already open in the pipeline (the Forecast's outlook covers those). This is the volume a quarter needs from new work.
"""
from __future__ import annotations

import math
from datetime import date, datetime, timedelta, timezone
from typing import Any

import numpy as np

DRAWS = 4000
SEED = 20261205
THIN = 20                  # fewer decided deals than this behind a rate: it is mostly the prior
LOW, HIGH = 10, 90         # percentiles of the range, as the outlook's 80% intervals

# The four sales decks' benchmark rates (Growth Playbook p.18 and p.22; Lead Generation Playbook, outbound slide). Other firms' figures:
# shown beside ours, never blended into them.
DECK_BENCHMARKS: dict[str, dict[str, Any]] = {
    "lead_to_mql": {"label": "Lead to MQL", "low": 1.0, "high": 10.0, "mid": 5.5},
    "mql_to_sql": {"label": "MQL to SQL", "low": 10.0, "high": 30.0, "mid": 20.0},
    "sql_to_opportunity": {"label": "SQL to opportunity", "low": 30.0, "high": 50.0, "mid": 40.0},
    "opportunity_to_client": {"label": "Opportunity to client", "low": 20.0, "high": 30.0, "mid": 25.0},
    "reply_rate": {"label": "Outbound reply rate", "low": 2.0, "high": 5.0, "mid": 3.5},
    "positive_rate": {"label": "Positive replies per contact", "low": 1.5, "high": 3.0, "mid": 2.25},
    "meeting_rate": {"label": "Meetings per contact", "low": 0.34, "high": 0.87, "mid": 0.6},
    "meeting_to_opportunity": {"label": "Meeting to opportunity", "low": 15.0, "high": 20.0, "mid": 17.5},
}
SOURCE = "Sales decks (Growth Playbook, Lead Generation Playbook): external, not ours"


def _beta(rng: np.random.Generator, prior: float, moved_on: float, lost: float, k: float) -> np.ndarray:
    """Draws of a rate whose mean is the forecast's blend: prior counts k pseudo-deals, each decided deal counts one."""
    p = min(max(prior, 0.0), 1.0)
    a = max(k * p + moved_on, 0.5)
    b = max(k * (1 - p) + lost, 0.5)
    return rng.beta(a, b, DRAWS)


def _range(x: np.ndarray) -> dict[str, float | None]:
    x = x[np.isfinite(x)]
    if not len(x):
        return {"low": None, "high": None}
    lo, hi = np.percentile(x, [LOW, HIGH])
    return {"low": float(lo), "high": float(hi)}


def _inv(p: float) -> float | None:
    return 1 / p if p > 0 else None


def quarters(now: datetime, n: int = 4) -> list[dict[str, Any]]:
    """The current quarter and the next n − 1."""
    y, q = now.year, (now.month - 1) // 3 + 1
    out = []
    for _ in range(n):
        start = date(y, 3 * q - 2, 1)
        end = (date(y + 1, 1, 1) if q == 4 else date(y, 3 * q + 1, 1)) - timedelta(days=1)
        out.append({"label": f"Q{q} {y}", "start": start, "end": end})
        q += 1
        if q == 5:
            y, q = y + 1, 1
    return out


def build(inp: dict[str, Any], now: datetime | None = None) -> dict[str, Any]:
    """Everything the Plan backwards view needs for any number of clients: per stage, the deals that must reach it per client won (point
    and range); outbound's people to contact per deal; what inbound brings at its current pace; and the dates."""
    now = now or datetime.now(timezone.utc)
    rng = np.random.default_rng(SEED)
    k = float(inp.get("prior_strength") or 0)
    st = inp["stages"]
    S = len(st)
    conv = [min(1.0, max(0.0, s["used"]["conv"] / 100)) for s in st]
    days = [max(0.0, float(s["used"]["days"] or 0)) for s in st]
    draws = np.ones((S, DRAWS))
    for i, s in enumerate(st):
        m = s["measured"]
        draws[i] = _beta(rng, s["prior"]["conv"] / 100, m.get("moved_on") or 0, m.get("lost") or 0, k)
    stages = []
    for i, s in enumerate(st):
        rate_range = _range(draws[i])
        to_won = float(np.prod(conv[i:]))
        with np.errstate(divide="ignore"):
            per_client = 1 / np.prod(draws[i:], axis=0)
        n = int(s["measured"].get("decided") or 0)
        stages.append({"id": s["id"], "name": s["name"], "index": i, "conv": conv[i], "conv_range": rate_range,
                       "measured": None if s["measured"]["conv"] is None else s["measured"]["conv"] / 100, "prior": s["prior"]["conv"] / 100,
                       "decided": n, "thin": n < THIN, "days": days[i], "to_won": to_won,
                       "per_client": {"point": _inv(to_won), **_range(per_client)}, "days_to_won": sum(days[i:])})

    def outbound_rate(key: str) -> tuple[dict[str, Any], np.ndarray]:
        r = inp[key]
        n = int(r.get("n") or 0)
        hits = (r["measured"] or 0) / 100 * n
        d = _beta(rng, r["prior"] / 100, hits, n - hits, k)
        return {"key": key, "used": r["used"] / 100, "measured": None if r["measured"] is None else r["measured"] / 100, "prior": r["prior"] / 100,
                "n": n, "thin": n < THIN, "range": _range(d)}, d
    rates, rate_draws = zip(*(outbound_rate(x) for x in ("reply_rate", "positive_share", "deal_from_positive")), strict=True)
    per_deal = 1.0
    for r in rates:
        per_deal *= r["used"]
    out_idx, in_idx = inp["outbound_entry"]["index"], inp["inbound_entry"]["index"]
    with np.errstate(divide="ignore"):
        people_per_deal = 1 / np.prod(np.vstack(rate_draws), axis=0)
        people_per_client = people_per_deal / np.prod(draws[out_idx:], axis=0)
    inbound_month = float(inp["inbound_per_month"]["used"] or 0)
    in_to_won = stages[in_idx]["to_won"] if stages else 0.0
    inbound_q = inbound_month * 3 * np.prod(draws[in_idx:], axis=0)
    cycle_out = stages[out_idx]["days_to_won"] if stages else 0.0
    cycle_in = stages[in_idx]["days_to_won"] if stages else 0.0
    today = now.date()
    qs = []
    for q in quarters(now):
        last_out = q["end"] - timedelta(days=math.ceil(cycle_out))
        first_out = q["start"] - timedelta(days=math.ceil(cycle_out))
        qs.append({"label": q["label"], "start": q["start"].isoformat(), "end": q["end"].isoformat(),
                   "outbound_from": first_out.isoformat(), "outbound_by": last_out.isoformat(), "late": last_out < today,
                   "inbound_by": (q["end"] - timedelta(days=math.ceil(cycle_in))).isoformat()})
    target = float(inp.get("target") or 0)
    deal_value = float(inp["deal_value"]["used"] or 0)
    default_clients = max(1, math.ceil(target / deal_value / 4)) if target and deal_value else 2
    return {
        "as_of": now.isoformat(), "draws": DRAWS, "range_percentiles": [LOW, HIGH], "thin_below": THIN, "prior_strength": k,
        "default_clients": default_clients, "deal_value": deal_value, "currency": inp.get("currency"),
        "stages": stages,
        "outbound": {"entry_index": out_idx, "entry_name": st[out_idx]["name"] if st else None, "rates": list(rates), "deal_per_person": per_deal,
                     "people_per_deal": {"point": _inv(per_deal), **_range(people_per_deal)},
                     "people_per_client": {"point": (_inv(per_deal) or 0) * (stages[out_idx]["per_client"]["point"] or 0) if stages else None,
                                           **_range(people_per_client)},
                     "cycle_days": cycle_out},
        "inbound": {"entry_index": in_idx, "entry_name": st[in_idx]["name"] if st else None, "per_month": inbound_month,
                    "clients_per_quarter": {"point": inbound_month * 3 * in_to_won, **_range(inbound_q)}, "cycle_days": cycle_in},
        "quarters": qs,
        "benchmarks": {"source": SOURCE, "rates": DECK_BENCHMARKS, "compare": compare(stages, rates)},
    }


def _find(stages: list[dict[str, Any]], word: str, avoid: str | None = None) -> dict[str, Any] | None:
    for s in stages:
        n = s["name"].lower()
        if word in n and not (avoid and avoid in n):
            return s
    return None


def compare(stages: list[dict[str, Any]], rates: Any) -> list[dict[str, Any]]:
    """Our rates beside the decks' implied ones where the steps line up. Ours always come from our own stages, never from the benchmarks."""
    b = {k: v["mid"] / 100 for k, v in DECK_BENCHMARKS.items()}
    out = []
    sql = _find(stages, "sql", avoid="mql")
    mql = _find(stages, "mql")
    if sql:
        out.append({"key": "sql_to_won", "label": f"{sql['name']} to won", "ours": sql["to_won"], "decks": b["sql_to_opportunity"] * b["opportunity_to_client"],
                    "decks_label": "SQL to opportunity × opportunity to client", "decided": sql["decided"]})
    if mql:
        out.append({"key": "mql_to_won", "label": f"{mql['name']} to won", "ours": mql["to_won"],
                    "decks": b["mql_to_sql"] * b["sql_to_opportunity"] * b["opportunity_to_client"],
                    "decks_label": "MQL to SQL × SQL to opportunity × opportunity to client", "decided": mql["decided"]})
    proposal = _find(stages, "proposal")       # the decks' "opportunity" is a deal with a proposal on the table
    if proposal:
        out.append({"key": "proposal_to_won", "label": f"{proposal['name']} to won", "ours": proposal["to_won"], "decks": b["opportunity_to_client"],
                    "decks_label": "opportunity to client", "decided": proposal["decided"]})
    r = {x["key"]: x for x in rates}
    if "reply_rate" in r:
        out.append({"key": "reply_rate", "label": "Outbound reply rate", "ours": r["reply_rate"]["used"], "decks": b["reply_rate"],
                    "decks_label": "reply rate", "decided": r["reply_rate"]["n"]})
    if "reply_rate" in r and "positive_share" in r:
        out.append({"key": "positive_rate", "label": "Positive replies per person contacted", "ours": r["reply_rate"]["used"] * r["positive_share"]["used"],
                    "decks": b["positive_rate"], "decks_label": "positive replies per contact", "decided": r["reply_rate"]["n"]})
    return out


def plan(bw: dict[str, Any], clients: float) -> dict[str, Any]:
    """Point figures for a number of clients (the view does the same sum as you type). Inbound at its current pace covers part of the
    target; outbound carries the rest."""
    from_inbound = min(clients, bw["inbound"]["clients_per_quarter"]["point"] or 0)
    gap = max(0.0, clients - from_inbound)
    out_idx = bw["outbound"]["entry_index"]
    st = bw["stages"]
    deals_out = gap * (st[out_idx]["per_client"]["point"] or 0) if st else 0.0
    return {"clients": clients, "from_inbound": from_inbound, "from_outbound": gap,
            "stages": [{"name": s["name"], "deals": clients * (s["per_client"]["point"] or 0)} for s in st],
            "outbound_deals": deals_out, "people": deals_out * (bw["outbound"]["people_per_deal"]["point"] or 0)}


def forward(bw: dict[str, Any], deals_at: dict[int, float]) -> float:
    """Clients won from deals entering stages, through the rates in use: the check that ``plan`` is an exact reverse."""
    return sum(n * bw["stages"][i]["to_won"] for i, n in deals_at.items())
