"""Proof library matched to the prospect (build 14 of docs/plans/playbooks-into-the-platform-2026-12-05.md; LG 9, GP 20, v2 A3).

A case study (a ``proof_assets`` row) is indexed by the ICP segments it speaks to, the company sizes, the named systems and the signals it
answers. For a company, ``match`` scores every live proof against what we know of it and returns the best two, each with the reasons:
  * the signals it answers, from the company's active signals: 3 points each, at most two;
  * the named systems, from the findings behind those signals (``named_systems``), case ignored: 2 points each, at most two;
  * its ICP segment: 2 points; its size band: 1 point.
Size alone never matches (as with build 12, size is not a reason to talk); a proof needs a segment, a signal or a system in common.

Wording for prospects comes only from the claims register (``rules/brand_claims.yaml``), by claim id: a usable claim shows its words, one
that needs clearance shows that it does, and one never allowed in a draft cannot be attached. The client is named only where the proof is
cleared for clients (``external_approved``); otherwise the seller may describe the work, never name the client. Restricted and withdrawn
proofs are never matched. The library starts from the reviewed case studies in ``rules/proof_seed.yaml`` (none cleared for clients), loaded
by ``ri.cli seed``; marketing keeps it from there, and a row a person edits is never overwritten by the seed.
"""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

import yaml

from .db import Conn, q1, qa
from .icp import ICP_SEGMENTS, SEGMENTS

RULES = Path(__file__).resolve().parents[2] / "rules"
SIZE_BANDS = {"under_1000": "Under 1,000 staff", "1000_4999": "1,000 to 4,999 staff", "5000_plus": "5,000 staff or more"}
AUDIENCES = ("external_approved", "limited_audience", "internal_only", "restricted")
MATCHABLE = ("external_approved", "limited_audience", "internal_only")
POINTS = {"trigger": 3, "system": 2, "segment": 2, "size": 1}
MAX_EACH = 2
SHOW = 2


def size_band(employees: int | None) -> str | None:
    if not employees:
        return None
    return "under_1000" if employees < 1000 else "1000_4999" if employees < 5000 else "5000_plus"


_CLAIMS: dict[str, Any] = {}


def claims() -> dict[str, dict[str, Any]]:
    """The claims register by id: its words (usable claims only) and how it may be used."""
    if "c" not in _CLAIMS:
        d = yaml.safe_load((RULES / "brand_claims.yaml").read_text(encoding="utf-8"))
        out: dict[str, dict[str, Any]] = {k: {"id": k, "text": v, "use": "usable"} for k, v in (d.get("usable_claims") or {}).items()}
        out.update({k: {"id": k, "text": None, "use": "clearance"} for k in d.get("not_usable_without_clearance") or []})
        out.update({k: {"id": k, "text": None, "use": "never"} for k in d.get("never_in_drafts") or []})
        _CLAIMS["c"] = dict(sorted(out.items()))
    return _CLAIMS["c"]


_RULE_NAMES: dict[str, Any] = {}


def signal_rules() -> dict[str, str]:
    """Signal rules a proof may answer: every non-negative rule in the rule file, with its reason code as a short name."""
    if "r" not in _RULE_NAMES:
        from .signals.engine import load_rules
        _RULE_NAMES["r"] = {r["id"]: r.get("reason_code", "") for r in load_rules() if r.get("kind") != "negative"}
    return _RULE_NAMES["r"]


def clean_list(values: Iterable[str] | None, *, limit: int = 20, length: int = 60) -> list[str]:
    out: list[str] = []
    for v in values or []:
        v = " ".join(str(v).split())[:length]
        if v and v.casefold() not in {x.casefold() for x in out}:
            out.append(v)
    return out[:limit]


def problems(*, segments: list[str], size_bands: list[str], trigger_rules: list[str], claim_ids: list[str], audience: str) -> list[str]:
    """Why a proof cannot be saved as it is (empty when it can)."""
    out = [f"unknown segment {s}" for s in segments if s not in ICP_SEGMENTS]
    out += [f"unknown size band {s}" for s in size_bands if s not in SIZE_BANDS]
    rules = signal_rules()
    out += [f"unknown signal rule {r}" for r in trigger_rules if r not in rules]
    reg = claims()
    for c in claim_ids:
        if c not in reg:
            out.append(f"claim {c} is not in the claims register")
        elif reg[c]["use"] == "never":
            out.append(f"claim {c} may never appear in a draft")
    if audience not in AUDIENCES:
        out.append(f"unknown audience {audience}")
    return out


SEED_PATH = RULES / "proof_seed.yaml"
SEED_COLS = ("title", "approved_audience", "client_name", "service_tags", "segments", "size_bands", "named_systems", "trigger_rules", "claim_ids",
             "internal_note", "approval_owner", "approved_by", "source_doc", "effective_date", "restrictions")
PUBLIC_SOURCE = "https://thecodest.co/"      # a seed entry may be cleared for clients only when the case is already published there


def seed_rows(path: Path = SEED_PATH) -> tuple[list[dict[str, Any]], list[str]]:
    """The seed file as proof_assets rows, and why any entry cannot be loaded. A seed entry is cleared for clients (external_approved)
    only when it names who approved it and the case is already public on our own website; everything else stays 1:1."""
    d = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    dflt = d.get("defaults") or {}
    blocked = [n.casefold() for n in yaml.safe_load((RULES / "brand_claims.yaml").read_text(encoding="utf-8")).get("blocked_names") or []]
    rows, errs, seen = [], [], set()
    for e in d.get("proofs") or []:
        key = str(e.get("key") or "").strip()
        named = bool((e.get("client") or "").strip())
        cleared = e.get("audience") == "external_approved"
        v = {"seed_key": key, "title": " ".join(str(e.get("title") or "").split())[:160], "approved_audience": e.get("audience") or "internal_only",
             "client_name": (e.get("client") or "").strip() or None, "service_tags": clean_list(e.get("tags"), limit=10, length=40),
             "segments": [s for s in ICP_SEGMENTS if s in (e.get("segments") or [])] + [s for s in e.get("segments") or [] if s not in ICP_SEGMENTS],
             "size_bands": list(e.get("sizes") or []), "named_systems": clean_list(e.get("systems")),
             "trigger_rules": [str(r).strip().upper() for r in e.get("rules") or []], "claim_ids": [str(c).strip().upper() for c in e.get("claims") or []],
             "internal_note": " ".join(str(e.get("note") or "").split()) or None, "approval_owner": e.get("approval_owner") or dflt.get("approval_owner"),
             "approved_by": (e.get("approved_by") or dflt.get("approved_by")) if cleared else None, "source_doc": e.get("source"),
             "effective_date": e.get("effective"),
             "restrictions": " ".join(str(e.get("restrictions") or (dflt.get("restrictions_cleared") if cleared else dflt.get("restrictions_named") if named else "")
                                          or "").split()) or None}
        bad = problems(segments=v["segments"], size_bands=v["size_bands"], trigger_rules=v["trigger_rules"], claim_ids=v["claim_ids"],
                       audience=v["approved_audience"])
        if not key or key in seen:
            bad.append("missing or repeated key")
        if not v["title"]:
            bad.append("missing title")
        if cleared and not v["approved_by"]:
            bad.append("cleared for clients without saying who approved it (approved_by)")
        if cleared and not str(v["source_doc"] or "").startswith(PUBLIC_SOURCE):
            bad.append(f"only a case already published on {PUBLIC_SOURCE} may be cleared for clients from the seed")
        if cleared and not v["approval_owner"]:
            bad.append("cleared for clients without an approval owner")
        text = " ".join(str(x) for x in (v["title"], v["client_name"], v["internal_note"], v["restrictions"], v["source_doc"]) if x).casefold()
        bad += [f"names a blocked client ({n})" for n in blocked if n in text]
        if len(v["internal_note"] or "") > 1000 or len(v["restrictions"] or "") > 500:
            bad.append("note over 1000 or restrictions over 500 characters")
        seen.add(key)
        if bad:
            errs.append(f"{key or '?'}: " + "; ".join(bad))
        else:
            rows.append(v)
    return rows, errs


def load_seed(conn: Conn, path: Path = SEED_PATH) -> dict[str, Any]:
    """Idempotent. Inserts new case studies and refreshes rows the seed still owns. A row a person edited or withdrew is left alone,
    and an entry that fails the library's own checks is skipped and reported, never half-loaded."""
    rows, errs = seed_rows(path)
    out: dict[str, Any] = {"inserted": 0, "refreshed": 0, "kept_as_edited": 0, "skipped": errs}
    cols = ("seed_key", *SEED_COLS)
    for v in rows:
        had = q1(conn, "SELECT updated_by, status FROM proof_assets WHERE seed_key=%s", (v["seed_key"],))
        if had is None:
            conn.execute(f"INSERT INTO proof_assets({', '.join(cols)}, created_by, updated_by, updated_at) "          # noqa: S608 - fixed columns
                         f"VALUES ({', '.join(['%s'] * len(cols))}, 'seed', 'seed', now())", [v[c] for c in cols])
            out["inserted"] += 1
        elif had["updated_by"] == "seed" and had["status"] == "active":
            conn.execute(f"UPDATE proof_assets SET {', '.join(f'{c}=%s' for c in SEED_COLS)}, updated_at=now() "     # noqa: S608 - fixed columns
                         "WHERE seed_key=%s AND updated_by='seed' AND status='active'", [*(v[c] for c in SEED_COLS), v["seed_key"]])
            out["refreshed"] += 1
        else:
            out["kept_as_edited"] += 1
    return out


def present(r: dict[str, Any], *, manage: bool) -> dict[str, Any]:
    """One proof for the page. The client is named for a cleared proof, and for the people who manage the library."""
    ext = r["approved_audience"] == "external_approved"
    reg = claims()
    return {"id": str(r["id"]), "title": r["title"], "service_tags": r.get("service_tags") or [], "audience": r["approved_audience"],
            "client_name": r.get("client_name") if (ext or manage) else None, "client_cleared": ext,
            "segments": [{"key": s, "label": SEGMENTS[s].label} for s in r.get("segments") or [] if s in SEGMENTS],
            "size_bands": [{"key": s, "label": SIZE_BANDS[s]} for s in r.get("size_bands") or [] if s in SIZE_BANDS],
            "named_systems": r.get("named_systems") or [], "trigger_rules": r.get("trigger_rules") or [],
            "claims": [reg.get(c, {"id": c, "text": None, "use": "unknown"}) for c in r.get("claim_ids") or []],
            "internal_note": r.get("internal_note"), "effective_date": r["effective_date"].isoformat() if r.get("effective_date") else None,
            "source_doc": r.get("source_doc") if manage else None, "restrictions": r.get("restrictions"),
            "approval_owner": r.get("approval_owner") if manage else None, "approved_by": r.get("approved_by") if manage else None,
            "status": r.get("status") or "active", "updated_at": (r.get("updated_at") or r.get("created_at")).isoformat() if (r.get("updated_at") or r.get("created_at")) else None}


def account_facts(conn: Conn, oid: str, now: datetime | None = None) -> dict[str, Any]:
    """What a proof is matched against: the company's segment and size, its active signals and the systems the findings behind them name."""
    now = now or datetime.now(timezone.utc)
    o = q1(conn, "SELECT icp_segment, employees_estimate FROM organizations WHERE id=%s", (oid,))
    if not o:
        return {"segment": None, "size": None, "rules": set(), "systems": {}}
    rows = qa(conn, """SELECT s.rule_id, e.attrs->'named_systems' AS systems FROM signals s JOIN events e ON e.id = s.event_id
                       WHERE s.organization_id=%s AND s.status='active' AND (s.expires_at IS NULL OR s.expires_at > %s)""", (oid, now))
    systems: dict[str, str] = {}
    for r in rows:
        v = r["systems"]
        for name in (v if isinstance(v, list) else [v] if isinstance(v, str) else []):
            name = " ".join(str(name).split())
            if name:
                systems.setdefault(name.casefold(), name)
    return {"segment": o["icp_segment"] if o["icp_segment"] in ICP_SEGMENTS else None, "size": size_band(o["employees_estimate"]),
            "rules": {r["rule_id"] for r in rows}, "systems": systems}


def score(proof: dict[str, Any], f: dict[str, Any]) -> tuple[int, list[dict[str, Any]]]:
    reasons: list[dict[str, Any]] = []
    rules = signal_rules()
    for r in [x for x in proof.get("trigger_rules") or [] if x in f["rules"]][:MAX_EACH]:
        reasons.append({"kind": "trigger", "rule_id": r, "reason_code": rules.get(r, "")})
    for s in [x for x in proof.get("named_systems") or [] if x.casefold() in f["systems"]][:MAX_EACH]:
        reasons.append({"kind": "system", "name": f["systems"][s.casefold()]})
    if f["segment"] and f["segment"] in (proof.get("segments") or []):
        reasons.append({"kind": "segment", "key": f["segment"], "label": SEGMENTS[f["segment"]].label})
    if not reasons:
        return 0, []                       # size alone never matches
    if f["size"] and f["size"] in (proof.get("size_bands") or []):
        reasons.append({"kind": "size", "key": f["size"], "label": SIZE_BANDS[f["size"]]})
    return sum(POINTS[x["kind"]] for x in reasons), reasons


def match(conn: Conn, oid: str, *, limit: int = SHOW, now: datetime | None = None) -> dict[str, Any]:
    """The best-matched proofs for one company, each with why it fits, and how many proofs the library holds."""
    try:
        rows = qa(conn, "SELECT * FROM proof_assets WHERE status='active' AND approved_audience = ANY(%s)", (list(MATCHABLE),))
    except Exception:  # noqa: BLE001 - an old database without the table: no proof rather than no page
        return {"items": [], "library_size": 0}
    if not rows:
        return {"items": [], "library_size": 0}
    f = account_facts(conn, oid, now)
    scored = []
    for r in rows:
        pts, why = score(r, f)
        if pts > 0:
            scored.append((pts, r["approved_audience"] == "external_approved", r.get("effective_date"), r, why))
    scored.sort(key=lambda x: (-x[0], not x[1], -(x[2].toordinal() if x[2] else 0), x[3]["title"]))
    return {"items": [{**present(r, manage=False), "points": pts, "why": why} for pts, _, _, r, why in scored[:limit]], "library_size": len(rows)}
