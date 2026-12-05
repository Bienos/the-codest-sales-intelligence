"""What we sell, on every sales play (build 1): the offer, the entry offer (a first paid step), the interest asset and the style.

rules/offers.yaml is the one list of offers (the Growth Playbook's names and triggers, GP 13), entry offers and interest assets;
rules/sales_plays.yaml names one of each per play. `problems()` refuses a play that names something not in offers.yaml, or a trigger rule
not in signal_rules.yaml, and every name and description must pass the brand check. A play with no offer reads "Offer not set", never a
guess. Prices and scopes stay "to be set" until Delivery and Finance decide."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

RULES = Path(__file__).resolve().parents[2] / "rules"
DERIVED_FIELDS = ("offer", "entry_offer", "asset")
# brand-check findings that are about an email, not a one-line name or description
NOT_FOR_NAMES = {"empty", "cta", "no_verified_fact", "too_long", "paragraph_long"}


@lru_cache(maxsize=1)
def load() -> dict[str, Any]:
    d = yaml.safe_load((RULES / "offers.yaml").read_text(encoding="utf-8"))
    return {"offers": d.get("offers") or {}, "derived": d.get("derived") or {}, "entry_offers": d.get("entry_offers") or {},
            "assets": d.get("assets") or {}, "styles": d.get("styles") or {}, "stages": list(d.get("stages") or [])}


def _plays() -> dict[str, dict[str, Any]]:
    from .buyer.plays import catalogue
    return {p["id"]: p for p in catalogue()}


def problems() -> list[str]:
    """Everything wrong with offers.yaml and the plays' references to it; empty when all is well."""
    from .outbound.brand_check import check_step
    o = load()
    rules = {r["id"] for r in yaml.safe_load((RULES / "signal_rules.yaml").read_text(encoding="utf-8"))["rules"]}
    out: list[str] = []
    for pid, p in _plays().items():
        for field, table in (("offer", o["offers"]), ("entry_offer", o["entry_offers"]), ("asset", o["assets"])):
            v = p.get(field, "missing")
            if v == "missing":
                out.append(f"{pid}: no {field} key (write null when there is none)")
            elif v is not None and v not in table and v not in o["derived"]:
                out.append(f"{pid}: {field} {v!r} is not in offers.yaml")
        if p.get("style") not in o["styles"]:
            out.append(f"{pid}: style {p.get('style')!r} is not one of {sorted(o['styles'])}")
        if p.get("stage") not in o["stages"]:
            out.append(f"{pid}: stage {p.get('stage')!r} is not one of {o['stages']}")
        for r in [*((p.get("triggers") or {}).get("rules") or []), *((p.get("triggers") or {}).get("engagement") or [])]:
            if r not in rules:
                out.append(f"{pid}: trigger rule {r} is not in signal_rules.yaml")
    for e in o["entry_offers"].values():
        if e.get("leads_to") not in o["offers"]:
            out.append(f"entry offer {e.get('name')!r} leads to {e.get('leads_to')!r}, which is not an offer")
    texts = [x["name"] for t in ("offers", "entry_offers", "assets") for x in o[t].values()]
    texts += [x.get("what") or "" for x in o["entry_offers"].values()] + [x.get("problem") or "" for x in o["assets"].values()]
    texts += list(o["derived"].values()) + list(o["styles"].values())
    for text in filter(None, texts):
        for b in check_step({"subject": "x", "body": text}, {}, first=True):
            if b["code"] not in NOT_FOR_NAMES:
                out.append(f"brand check on {text!r}: {b['detail']}")
    return out


def _named(table: dict[str, Any], key: str | None) -> dict[str, Any] | None:
    if not key:
        return None
    o = load()
    if key in o["derived"]:
        return {"id": key, "name": o["derived"][key], "derived": True}
    x = table.get(key)
    if not x:
        return None
    return {"id": key, "name": x["name"], **{k: x[k] for k in ("price", "scope", "what", "problem", "stage", "funnel") if x.get(k)}}


def offer_line(play_id: str | None) -> dict[str, Any] | None:
    """The offer block for one play: offer, first step, asset, style and stage. None when the play is unknown."""
    p = _plays().get(play_id or "")
    if not p:
        return None
    o = load()
    offer = _named(o["offers"], p.get("offer"))
    return {"play_id": p["id"], "play": p["name"], "offer": offer, "entry_offer": _named(o["entry_offers"], p.get("entry_offer")),
            "asset": _named(o["assets"], p.get("asset")), "style": {"id": p["style"], "name": o["styles"][p["style"]]} if p.get("style") in o["styles"] else None,
            "stage": p.get("stage"), "live": p.get("live", True), "set": offer is not None}


def for_rules(rule_ids: list[str] | tuple[str, ...]) -> dict[str, Any] | None:
    """The offer block for the first rule (in the order given) that leads to a play."""
    from .feed import _load
    rules = _load()["rules"]
    for rid in rule_ids:
        r = rules.get(rid) or {}
        if r.get("kind") != "negative" and r.get("related_play"):
            return offer_line(r["related_play"])
    return None
