"""Prompt registry, panels, brands and cohorts (spec 2.2, 3, 7.1; GEO-003, GEO-013).

* Brands come from the competitor tracker (``competitors``): one GEO brand per tracked firm, the target is the ``is_us`` row. Names,
  aliases and site domains are taken from it and refined by ``rules/geo_sources.yaml`` (case-sensitive short names, ignored aliases).
* Prompts are a stable logical record (``geo_prompts``) with immutable versions (``geo_prompt_versions``; a database trigger refuses
  updates). Editing a prompt creates a new version; panels keep pointing at the version they were built with.
* Panels are versioned sets of prompt versions. A draft panel can change; approving it freezes it (trigger) and approves its proposed
  prompts. A benchmark panel only takes unbranded commercial or discovery prompts, so branded and comparison prompts can never enter the
  unbranded score (spec 16).
* The seed (``rules/geo_prompts.yaml``, the spec's 120 prompts) loads prompts as *proposed* and panels as *drafts*: nothing is measured
  until a person approves.

Business priority (spec 3.3) is ``0.30 icp_fit + 0.25 buying_intent + 0.20 service_fit + 0.15 market_priority + 0.10 demand_proxy``,
renormalized over the inputs that are known. Demand is unknown for every seed (no volume data), so it is left out and labelled missing,
never invented. The other inputs are a heuristic first proposal (``basis: heuristic-v1``) for an analyst to review.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import yaml

from ..audit import audit
from ..db import Conn, jb, q1, qa
from .urls import registrable_domain, rules

PROMPTS = Path(__file__).resolve().parents[3] / "rules" / "geo_prompts.yaml"
PRIORITY_WEIGHTS = {"icp_fit": 0.30, "buying_intent": 0.25, "service_fit": 0.20, "market_priority": 0.15, "demand_proxy": 0.10}
# heuristic-v1 inputs (proposal for analyst review; see module docstring)
ICP_FIT = {"banking": 1.0, "fintech": 1.0, "payments": 1.0, "financial_services": 0.9, "saas": 0.7, "marketplaces": 0.7, "general": 0.5}
INTENT = {"vendor_shortlist": 1.0, "comparison": 0.9, "procurement": 0.9, "solution_selection": 0.6, "due_diligence": 0.8,
          "problem_investigation": 0.4, "discovery": 0.3}
SERVICE_FIT = {"staff_augmentation": 1.0, "dedicated_teams": 1.0, "product_engineering": 1.0, "ai_engineering": 1.0, "custom_development": 0.9,
               "legacy_modernization": 0.8, "data_engineering": 0.8, "cloud": 0.7}
MARKET_PRIORITY = {"uk": 1.0, "dach": 1.0, "nordics": 1.0, "poland": 1.0, "europe": 0.8}
PANEL_KIND_FOR = {"commercial": "benchmark", "discovery": "benchmark", "branded": "branded", "comparison": "comparison", "employer": "employer"}
PILOT_SIZE = 30
DIMENSIONS = ("text", "language", "market", "cluster", "persona", "sector", "service", "stage", "branded", "comparison_targets", "ranking_intent")


class RegistryError(ValueError):
    pass


# ---------------------------------------------------------------------------------------------------------------------------- brands
def sync_brands(conn: Conn) -> dict[str, int]:
    """One GEO brand per tracked firm (idempotent). Aliases of tracker brands are rebuilt from the tracker each time; brands a person added
    (origin manual/discovered) are left alone. A firm retired in the tracker is retired here (its history stays)."""
    br = rules().get("brands") or {}
    ignore = {a.casefold() for a in br.get("ignore_aliases") or []}
    exact = set(br.get("case_sensitive_aliases") or [])
    extra = br.get("extra_aliases") or {}
    out = {"brands": 0, "aliases": 0}
    for c in qa(conn, "SELECT key, name, is_us, profile, retired_at FROM competitors ORDER BY key"):
        p = c["profile"] or {}
        host = (urlparse(p.get("url") or "").hostname or "").lower().removeprefix("www.")
        domains = [registrable_domain(host)] if host else []
        row = conn.execute(
            "INSERT INTO geo_brands(key, name, is_target, official_domains, competitor_key, origin, status) VALUES (%s,%s,%s,%s,%s,'tracker',%s) "
            "ON CONFLICT (key) DO UPDATE SET name=EXCLUDED.name, is_target=EXCLUDED.is_target, official_domains=EXCLUDED.official_domains, "
            "competitor_key=EXCLUDED.competitor_key, status=EXCLUDED.status, updated_at=now() WHERE geo_brands.origin='tracker' RETURNING id",
            (c["key"], c["name"], c["is_us"], domains, c["key"], "retired" if c["retired_at"] else "active")).fetchone()
        if not row:
            continue
        out["brands"] += 1
        names = [c["name"], *(p.get("aliases") or []), *(extra.get(c["key"]) or []), *domains]
        if domains and c["is_us"]:
            names.append(domains[0].split(".")[0])
        conn.execute("DELETE FROM geo_brand_aliases WHERE brand_id=%s", (row["id"],))
        for n in dict.fromkeys(x.strip() for x in names if x and x.strip()):
            if n.casefold() in ignore or len(n) < 2:
                continue
            short_caps = n.isupper() and len(n) <= 4
            conn.execute("INSERT INTO geo_brand_aliases(brand_id, alias, case_sensitive) VALUES (%s,%s,%s) ON CONFLICT DO NOTHING",
                         (row["id"], n, n in exact or short_caps))
            out["aliases"] += 1
    return out


def sync_cohorts(conn: Conn) -> int:
    """Frozen cohorts from the rules file; an existing (key, version) is never changed. Unknown brand keys are refused."""
    n = 0
    known = {r["key"] for r in qa(conn, "SELECT key FROM geo_brands")}
    for c in rules().get("cohorts") or []:
        missing = [k for k in c["brand_keys"] if k not in known]
        if missing:
            raise RegistryError(f"cohort {c['key']} v{c['version']}: unknown brands {missing}")
        r = conn.execute("INSERT INTO geo_peer_cohorts(key, version, brand_keys, note) VALUES (%s,%s,%s,%s) ON CONFLICT (key, version) DO NOTHING RETURNING id",
                         (c["key"], int(c["version"]), c["brand_keys"], c.get("note"))).fetchone()
        n += bool(r)
    return n


def brands(conn: Conn, *, active_only: bool = True) -> list[dict[str, Any]]:
    """Brands with their aliases, target first."""
    rows = qa(conn, "SELECT b.*, coalesce(array_agg(a.alias ORDER BY a.alias) FILTER (WHERE a.alias IS NOT NULL), '{}') aliases, "
                    "coalesce(array_agg(a.alias ORDER BY a.alias) FILTER (WHERE a.case_sensitive), '{}') exact_aliases "
                    "FROM geo_brands b LEFT JOIN geo_brand_aliases a ON a.brand_id=b.id "
                    + ("WHERE b.status='active' " if active_only else "") + "GROUP BY b.id ORDER BY b.is_target DESC, b.name")
    return rows


def latest_cohort(conn: Conn, key: str | None = None) -> dict[str, Any] | None:
    return q1(conn, "SELECT * FROM geo_peer_cohorts " + ("WHERE key=%s " if key else "") + "ORDER BY frozen_at DESC, version DESC LIMIT 1",
              (key,) if key else None)


# ---------------------------------------------------------------------------------------------------------------------------- prompts
def priority(dims: dict[str, Any], demand_proxy: float | None = None) -> tuple[float, dict[str, Any]]:
    """Business priority in [0,1] and its inputs. Unknown inputs are dropped and the weights renormalized (spec 3.3)."""
    inputs: dict[str, float | None] = {
        "icp_fit": ICP_FIT.get(dims.get("sector") or ""),
        "buying_intent": INTENT.get(dims.get("stage") or ""),
        "service_fit": SERVICE_FIT.get(dims.get("service") or ""),
        "market_priority": MARKET_PRIORITY.get(dims.get("market") or ""),
        "demand_proxy": demand_proxy,
    }
    known = {k: v for k, v in inputs.items() if v is not None}
    if not known:
        return 0.0, {"inputs": inputs, "missing": list(inputs), "basis": "heuristic-v1"}
    wsum = sum(PRIORITY_WEIGHTS[k] for k in known)
    value = round(sum(PRIORITY_WEIGHTS[k] * v for k, v in known.items()) / wsum, 3)
    return value, {"inputs": inputs, "weights": PRIORITY_WEIGHTS, "missing": [k for k, v in inputs.items() if v is None],
                   "renormalized_over": round(wsum, 2), "basis": "heuristic-v1 (analyst review needed)"}


def _insert_version(conn: Conn, prompt_id: str, version: int, d: dict[str, Any], actor: str) -> str:
    pr, inputs = priority(d)
    return str(conn.execute(
        "INSERT INTO geo_prompt_versions(prompt_id, version, text, language, market, cluster, persona, sector, service, stage, branded, "
        "comparison_targets, ranking_intent, priority, priority_inputs, created_by) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id",
        (prompt_id, version, d["text"].strip(), d.get("language") or "en", d.get("market") or "europe", d.get("cluster") or "unclustered",
         d.get("persona"), d.get("sector"), d.get("service"), d.get("stage"), bool(d.get("branded")), list(d.get("comparison_targets") or []),
         bool(d.get("ranking_intent")), pr, jb(inputs), actor)).fetchone()["id"])


def _names_target(conn: Conn, text: str) -> bool:
    from .extract import find_mentions
    target = [b for b in brands(conn) if b["is_target"]]
    return bool(target and find_mentions(text, target))


def create_prompt(conn: Conn, actor: str, *, kind: str, text: str, provenance: str, code: str | None = None, **dims: Any) -> dict[str, Any]:
    """A new proposed prompt with version 1. Unbranded kinds must not name the target (spec 16)."""
    if kind not in PANEL_KIND_FOR:
        raise RegistryError(f"unknown kind {kind}")
    branded = kind in ("branded", "comparison", "employer")
    if not branded and _names_target(conn, text):
        raise RegistryError("an unbranded prompt must not name the target brand")
    if code is None:
        n = q1(conn, "SELECT count(*) n FROM geo_prompts WHERE code LIKE 'D%%'")["n"]
        code = f"D{n + 1:03d}"
        while q1(conn, "SELECT 1 FROM geo_prompts WHERE code=%s", (code,)):
            n += 1
            code = f"D{n + 1:03d}"
    pid = str(conn.execute("INSERT INTO geo_prompts(code, kind, provenance, created_by) VALUES (%s,%s,%s,%s) RETURNING id",
                           (code, kind, provenance, actor)).fetchone()["id"])
    vid = _insert_version(conn, pid, 1, {**dims, "text": text, "branded": branded}, actor)
    audit(conn, actor=actor, operation="geo_prompt_created", record_type="geo_prompt", record_id=pid, detail={"code": code, "kind": kind})
    return {"id": pid, "code": code, "version_id": vid}


def new_version(conn: Conn, prompt_id: str, actor: str, changes: dict[str, Any]) -> str:
    """A new immutable version: the latest one with ``changes`` applied. Panels already built keep the version they hold."""
    p = q1(conn, "SELECT * FROM geo_prompts WHERE id=%s", (prompt_id,))
    if not p:
        raise RegistryError("prompt not found")
    cur = q1(conn, "SELECT * FROM geo_prompt_versions WHERE prompt_id=%s ORDER BY version DESC LIMIT 1", (prompt_id,))
    d = {k: cur[k] for k in DIMENSIONS} | {k: v for k, v in changes.items() if k in DIMENSIONS and k != "branded"}
    if not cur["branded"] and _names_target(conn, d["text"]):
        raise RegistryError("an unbranded prompt must not name the target brand")
    if all(d[k] == cur[k] for k in DIMENSIONS):
        raise RegistryError("nothing changed")
    vid = _insert_version(conn, prompt_id, cur["version"] + 1, d, actor)
    audit(conn, actor=actor, operation="geo_prompt_versioned", record_type="geo_prompt", record_id=prompt_id, detail={"version": cur["version"] + 1})
    return vid


def set_prompt_status(conn: Conn, prompt_id: str, status: str, actor: str) -> None:
    if status not in ("approved", "rejected", "retired", "proposed"):
        raise RegistryError("unknown status")
    r = conn.execute("UPDATE geo_prompts SET status=%s, decided_by=%s, decided_at=now() WHERE id=%s RETURNING code", (status, actor, prompt_id)).fetchone()
    if not r:
        raise RegistryError("prompt not found")
    audit(conn, actor=actor, operation=f"geo_prompt_{status}", record_type="geo_prompt", record_id=prompt_id, detail={"code": r["code"]})


# ---------------------------------------------------------------------------------------------------------------------------- panels
def create_panel(conn: Conn, actor: str, *, key: str, kind: str, prompt_version_ids: list[str], description: str | None = None,
                 cadence: str = "manual", weights: dict[str, float] | None = None) -> str:
    """A new draft panel version (version = last + 1). Members must suit the panel kind; stratum = the prompt's cluster."""
    if not prompt_version_ids:
        raise RegistryError("a panel needs prompts")
    rows = qa(conn, "SELECT v.id, v.cluster, v.branded, p.kind, p.status, p.code FROM geo_prompt_versions v JOIN geo_prompts p ON p.id=v.prompt_id "
                    "WHERE v.id = ANY(%s::uuid[])", (prompt_version_ids,))
    if len(rows) != len(set(prompt_version_ids)):
        raise RegistryError("unknown prompt version")
    wrong = [r["code"] for r in rows if PANEL_KIND_FOR[r["kind"]] != kind]
    if wrong:
        raise RegistryError(f"prompts {wrong[:5]} do not belong in a {kind} panel")
    dead = [r["code"] for r in rows if r["status"] in ("rejected", "retired")]
    if dead:
        raise RegistryError(f"prompts {dead[:5]} are rejected or retired")
    if len({r["code"] for r in rows}) != len(rows):
        raise RegistryError("a panel holds one version of each prompt")
    ver = (q1(conn, "SELECT max(version) v FROM geo_panels WHERE key=%s", (key,))["v"] or 0) + 1
    pid = str(conn.execute("INSERT INTO geo_panels(key, version, kind, description, cadence, created_by) VALUES (%s,%s,%s,%s,%s,%s) RETURNING id",
                           (key, ver, kind, description, cadence, actor)).fetchone()["id"])
    for r in rows:
        conn.execute("INSERT INTO geo_panel_members(panel_id, prompt_version_id, weight, stratum) VALUES (%s,%s,%s,%s)",
                     (pid, r["id"], float((weights or {}).get(str(r["id"]), 1.0)), r["cluster"]))
    audit(conn, actor=actor, operation="geo_panel_created", record_type="geo_panel", record_id=pid, detail={"key": key, "version": ver, "prompts": len(rows)})
    return pid


def approve_panel(conn: Conn, panel_id: str, actor: str) -> dict[str, Any]:
    """Freeze a draft panel and approve its proposed prompts. Refused for an empty panel or one holding rejected/retired prompts."""
    p = q1(conn, "SELECT * FROM geo_panels WHERE id=%s FOR UPDATE", (panel_id,))
    if not p:
        raise RegistryError("panel not found")
    if p["status"] != "draft":
        raise RegistryError(f"panel is {p['status']}")
    members = qa(conn, "SELECT p.id, p.status, p.code FROM geo_panel_members m JOIN geo_prompt_versions v ON v.id=m.prompt_version_id "
                       "JOIN geo_prompts p ON p.id=v.prompt_id WHERE m.panel_id=%s", (panel_id,))
    if not members:
        raise RegistryError("an empty panel cannot be approved")
    bad = [m["code"] for m in members if m["status"] in ("rejected", "retired")]
    if bad:
        raise RegistryError(f"prompts {bad[:5]} are rejected or retired")
    approved = 0
    for m in members:
        if m["status"] == "proposed":
            conn.execute("UPDATE geo_prompts SET status='approved', decided_by=%s, decided_at=now() WHERE id=%s", (actor, m["id"]))
            approved += 1
    conn.execute("UPDATE geo_panels SET status='approved', approved_by=%s, approved_at=now() WHERE id=%s", (actor, panel_id))
    audit(conn, actor=actor, operation="geo_panel_approved", record_type="geo_panel", record_id=panel_id,
          detail={"key": p["key"], "version": p["version"], "prompts": len(members), "prompts_approved": approved})
    return {"prompts": len(members), "prompts_approved": approved}


def retire_panel(conn: Conn, panel_id: str, actor: str) -> None:
    conn.execute("UPDATE geo_panels SET status='retired' WHERE id=%s", (panel_id,))
    audit(conn, actor=actor, operation="geo_panel_retired", record_type="geo_panel", record_id=panel_id)


def panel_members(conn: Conn, panel_id: str) -> list[dict[str, Any]]:
    return qa(conn, "SELECT m.weight, m.stratum, v.*, p.code, p.kind, p.status AS prompt_status FROM geo_panel_members m "
                    "JOIN geo_prompt_versions v ON v.id=m.prompt_version_id JOIN geo_prompts p ON p.id=v.prompt_id WHERE m.panel_id=%s ORDER BY p.code",
              (panel_id,))


# ---------------------------------------------------------------------------------------------------------------------------- seed
@lru_cache(maxsize=1)
def seed_file() -> dict[str, Any]:
    return yaml.safe_load(PROMPTS.read_text(encoding="utf-8")) or {}


def pilot_selection(prompts: list[dict[str, Any]], size: int = PILOT_SIZE) -> list[str]:
    """Stratified pilot: commercial prompts, round-robin across markets, highest priority first within each market (spec 3.3: quotas so
    one market or language does not crowd out the others)."""
    by_market: dict[str, list[dict[str, Any]]] = {}
    for p in prompts:
        if p["kind"] == "commercial":
            by_market.setdefault(p.get("market") or "europe", []).append(p)
    for v in by_market.values():
        v.sort(key=lambda p: (-priority(p)[0], p["code"]))
    order = sorted(by_market, key=lambda m: (-MARKET_PRIORITY.get(m, 0), m))
    out: list[str] = []
    while len(out) < size and any(by_market.values()):
        for m in order:
            if by_market[m] and len(out) < size:
                out.append(by_market[m].pop(0)["code"])
    return out


def seed(conn: Conn, actor: str = "seed") -> dict[str, int]:
    """Idempotent: brands and cohorts from the tracker and rules; the spec's prompts as proposed; draft panels once (never re-created or
    changed after a person worked on them)."""
    out = sync_brands(conn)
    out["cohorts"] = sync_cohorts(conn)
    data = seed_file()
    prompts = data.get("prompts") or []
    out["prompts"] = 0
    for p in prompts:
        if q1(conn, "SELECT 1 FROM geo_prompts WHERE code=%s", (p["code"],)):
            continue
        pid = str(conn.execute("INSERT INTO geo_prompts(code, kind, provenance, created_by) VALUES (%s,%s,%s,%s) RETURNING id",
                               (p["code"], p["kind"], f"spec 16 seed ({data.get('version')})", actor)).fetchone()["id"])
        _insert_version(conn, pid, 1, {**p, "branded": p["kind"] != "commercial"}, actor)
        out["prompts"] += 1
    vid = {r["code"]: str(r["id"]) for r in qa(conn, "SELECT p.code, v.id FROM geo_prompts p JOIN geo_prompt_versions v ON v.prompt_id=p.id AND v.version=1")}
    panels = [("commercial-benchmark", "benchmark", [p["code"] for p in prompts if p["kind"] == "commercial"], "weekly",
               "The 80 unbranded commercial prompts (spec 16.1). Proposed fixed benchmark."),
              ("pilot-30", "benchmark", pilot_selection(prompts), "weekly",
               "Pilot: 30 commercial prompts, six per market, highest heuristic priority first (spec 2.2 smoke baseline). Review before approving."),
              ("branded", "branded", [p["code"] for p in prompts if p["kind"] == "branded"], "weekly", "Branded due diligence (spec 16.2)."),
              ("comparison", "comparison", [p["code"] for p in prompts if p["kind"] == "comparison"], "weekly", "Comparisons (spec 16.3)."),
              ("employer", "employer", [p["code"] for p in prompts if p["kind"] == "employer"], "weekly",
               "Employer and candidate reputation (spec 16.4). A separate panel; never mixed with commercial metrics.")]
    out["panels"] = 0
    for key, kind, codes, cadence, desc in panels:
        if q1(conn, "SELECT 1 FROM geo_panels WHERE key=%s", (key,)) or not codes:
            continue
        create_panel(conn, actor, key=key, kind=kind, prompt_version_ids=[vid[c] for c in codes if c in vid], description=desc, cadence=cadence)
        out["panels"] += 1
    return out


__all__ = ["seed", "sync_brands", "sync_cohorts", "brands", "priority", "create_prompt", "new_version", "set_prompt_status", "create_panel",
           "approve_panel", "retire_panel", "panel_members", "pilot_selection", "latest_cohort", "RegistryError"]
