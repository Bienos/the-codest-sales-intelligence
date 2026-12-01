"""Source registry (spec 02 §3). Every candidate provider starts `pending_connector_validation`; activation requires a
certification record (provider doc URL, entitlement, verified endpoints, licence, owner, tested date, limits, rollback)."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml

from ..audit import audit
from ..db import Conn, jb, q1

SEED = Path(__file__).resolve().parents[3] / "rules" / "sources.yaml"
REQUIRED_CERT = {"provider_doc_url", "auth_entitlement_verified", "verified_endpoints", "data_licence", "technical_owner",
                 "last_tested_date", "limits", "rollback_path"}


# A source paused after a review (not by a person clicking Pause): the audit trail says so with this actor, and the plain reason sits in the
# source's own config as `review_note`. The daily automatic test treats it like a person's pause: it never switches it on again by itself.
REVIEW_ACTOR = "system:source-review"
REVIEW_TODO = "Switch it on again by hand when it should run. It is never switched on automatically."


class CertificationError(RuntimeError):
    pass


def review_pause(conn: Conn, source_id: str, note: str) -> None:
    """Pause a source after a review, reversibly: the status, the plain reason (shown in Administration, Sources) and an audit row that the
    automatic test reads as "paused on purpose". Nothing it collected is touched."""
    conn.execute("UPDATE sources SET status='paused', config = coalesce(config, '{}'::jsonb) || %s::jsonb WHERE source_id=%s",
                 (jb({"review_note": note, "auto": {"state": "paused", "eligible": False, "reason": note, "todo": REVIEW_TODO,
                                                    "at": datetime.now(timezone.utc).isoformat()}}), source_id))
    pause(conn, source_id, REVIEW_ACTOR, note)


def with_segments(s: dict[str, Any]) -> dict[str, Any]:
    """The optional `icp_segments` of a registry entry (keys of ``ri.icp.ICP_SEGMENTS``: which ICP segments a feed is for), checked and moved
    into the source's config, where the Buying signals page and Administration read it. An unknown key stops the seed."""
    segs = s.get("icp_segments")
    if segs is None:
        return s
    from ..icp import ICP_SEGMENTS
    if not isinstance(segs, list) or not segs or any(x not in ICP_SEGMENTS for x in segs):
        raise ValueError(f"sources.yaml: {s.get('source_id')} has icp_segments {segs!r}; use a list of {', '.join(ICP_SEGMENTS)}")
    return {**s, "config": {**(s.get("config") or {}), "icp_segments": list(segs)}}


def seed_registry(conn: Conn, path: Path = SEED) -> int:
    n = 0
    for s in yaml.safe_load(path.read_text(encoding="utf-8"))["sources"]:
        s = with_segments(s)
        row = conn.execute(
            "INSERT INTO sources(source_id, display_name, canonical_domain, source_tier, source_type, source_family, provider, countries, languages, "
            "signal_rule_ids, collection_method, endpoint_template, auth_mode, credential_ref, licence_notes, robots_policy, retention_policy, "
            "poll_interval_s, cursor_type, rate_limit_per_min, owner, cost_profile, config) "
            "VALUES (%(source_id)s,%(display_name)s,%(canonical_domain)s,%(source_tier)s,%(source_type)s,%(source_family)s,%(provider)s,%(countries)s,"
            "%(languages)s,%(signal_rule_ids)s,%(collection_method)s,%(endpoint_template)s,%(auth_mode)s,%(credential_ref)s,%(licence_notes)s,"
            "%(robots_policy)s,%(retention_policy)s,%(poll_interval_s)s,%(cursor_type)s,%(rate_limit_per_min)s,%(owner)s,%(cost_profile)s,%(config)s) "
            "ON CONFLICT (source_id) DO NOTHING RETURNING source_id",
            {**{k: None for k in ("canonical_domain", "endpoint_template", "credential_ref", "licence_notes", "robots_policy", "rate_limit_per_min", "owner")},
             "countries": [], "languages": [], "signal_rule_ids": [], "auth_mode": "none", "retention_policy": "metadata_only",
             "poll_interval_s": 86400, "cursor_type": "none", "cost_profile": jb({}), "config": jb({}),
             **{**s, "cost_profile": jb(s.get("cost_profile", {})), "config": jb(s.get("config", {}))}}).fetchone()
        if row:
            conn.execute("INSERT INTO source_health(source_id, state) VALUES (%s,'unconfigured') ON CONFLICT DO NOTHING", (s["source_id"],))
            if s.get("review_note"):          # a fresh database matches the review: the source starts paused, with its reason
                review_pause(conn, s["source_id"], s["review_note"])
            n += 1
        elif s.get("config"):     # existing deployment: add newly shipped config keys but never overwrite an operator's value
            # shipped config refreshes addresses nobody edited by hand; an operator's own address ("set by ...") is never overwritten
            conn.execute(
                """UPDATE sources SET
                   status = CASE WHEN coalesce(config->>'url_basis','') NOT LIKE 'set by %%'
                                      AND %s::jsonb ? 'url' AND config->>'url' IS DISTINCT FROM %s::jsonb->>'url'
                                      AND status IN ('active','degraded') THEN 'paused' ELSE status END,
                   config = CASE WHEN coalesce(config->>'url_basis','') LIKE 'set by %%' THEN %s::jsonb || config
                                 WHEN %s::jsonb ? 'url' AND config->>'url' IS DISTINCT FROM %s::jsonb->>'url'
                                 THEN (config - 'validation') || %s::jsonb ELSE config || %s::jsonb END
                   WHERE source_id=%s""",
                (jb(s["config"]), jb(s["config"]), jb(s["config"]), jb(s["config"]),
                 jb(s["config"]), jb(s["config"]), jb(s["config"]), s["source_id"]),
            )
        if not row and s.get("collection_method"):      # an uncertified source may have its collection method corrected; certified ones never change silently
            conn.execute("UPDATE sources SET collection_method=%s WHERE source_id=%s AND status='pending_connector_validation'", (s["collection_method"], s["source_id"]))
        if not row and s.get("canonical_domain"):
            # the address check only accepts URLs on the registered domain, so a corrected domain must reach existing deployments too:
            # uncertified sources only, and never when an operator set the address by hand (their address stays valid on the old domain)
            conn.execute("UPDATE sources SET canonical_domain=%s WHERE source_id=%s AND status='pending_connector_validation' "
                         "AND canonical_domain IS DISTINCT FROM %s AND coalesce(config->>'url_basis','') NOT LIKE 'set by %%'",
                         (s["canonical_domain"], s["source_id"], s["canonical_domain"]))
    return n


def activate(conn: Conn, source_id: str, certification: dict[str, Any], actor: str) -> None:
    missing = REQUIRED_CERT - set(certification)
    if missing:
        raise CertificationError(f"certification record incomplete, missing: {sorted(missing)}")
    if not certification["auth_entitlement_verified"]:
        raise CertificationError("auth/entitlement not verified: connector stays pending_connector_validation")
    conn.execute("UPDATE sources SET status='active', certification=%s, reviewed_at=now(), config = coalesce(config, '{}'::jsonb) - 'review_note' WHERE source_id=%s",
                 (jb(certification), source_id))
    conn.execute("UPDATE source_health SET state='healthy', updated_at=now() WHERE source_id=%s AND state='unconfigured'", (source_id,))
    audit(conn, actor=actor, operation="activate_source", record_type="source", record_id=source_id, after=certification)


def pause(conn: Conn, source_id: str, actor: str, reason: str) -> None:
    conn.execute("UPDATE sources SET status='paused' WHERE source_id=%s", (source_id,))
    conn.execute("UPDATE source_health SET state='paused', detail=%s, updated_at=now() WHERE source_id=%s", (reason, source_id))
    audit(conn, actor=actor, operation="pause_source", record_type="source", record_id=source_id, detail={"reason": reason})


def get(conn: Conn, source_id: str) -> dict[str, Any]:
    r = q1(conn, "SELECT * FROM sources WHERE source_id=%s", (source_id,))
    if not r:
        raise KeyError(source_id)
    return r


def validate_and_maybe_activate(conn: Conn, source_id: str, *, activate: bool, by: str) -> dict[str, Any]:
    """Test one source from the server and, if it passes and activation is requested, activate it with a generated certification record."""
    import asyncio
    from datetime import datetime, timezone

    from .factory import NoConnector, build_connector
    src = get(conn, source_id)
    if src["status"] == "active" and activate:
        return {"result": "already_active"}
    if src["auth_mode"] != "none":
        import os
        env = src.get("credential_ref")
        if not (env and os.environ.get(env)):
            return {"result": "skipped", "reason": f"needs credential {env or '(not set)'}"}
    try:
        connector = build_connector(conn, source_id)
    except NoConnector as exc:
        return {"result": "skipped", "reason": str(exc)}
    except KeyError as exc:
        return {"result": "skipped", "reason": f"incomplete configuration: {exc}"}
    try:
        hc = asyncio.run(connector.health_check())
        res = {"ok": hc.ok, "detail": hc.detail, "error_class": hc.error_class}
    except Exception as exc:  # noqa: BLE001
        res = {"ok": False, "detail": f"{type(exc).__name__}: {str(exc)[:200]}", "error_class": getattr(exc, "error_class", "transient_network")}
    res["at"] = datetime.now(timezone.utc).isoformat()
    conn.execute("UPDATE sources SET config = config || %s::jsonb WHERE source_id=%s", (jb({"validation": res}), source_id))
    audit(conn, actor=by, operation="source_validate", record_type="source", record_id=source_id, detail=res)
    if not res["ok"]:
        return {"result": "failed", **res}
    if not activate:
        return {"result": "passed", **res}
    cfg = src["config"] or {}
    url = cfg.get("url") or (f"https://{src['canonical_domain']}" if src["canonical_domain"] else source_id)
    cert = {"provider_doc_url": url, "auth_entitlement_verified": True, "verified_endpoints": [url],
            "data_licence": (src["licence_notes"] or "public pages and feeds; robots.txt honoured") + f" (activated in bulk by {by} after a passing server test)",
            "technical_owner": by, "last_tested_date": res["at"][:10],
            "limits": f"polls every {src['poll_interval_s']}s; robots.txt honoured; no login or paywall bypass",
            "rollback_path": "Pause the source in Administration, Sources; collected documents stay as evidence."}
    activate_source(conn, source_id, cert, by)
    return {"result": "activated", **res}


def activate_source(conn: Conn, source_id: str, cert: dict[str, Any], by: str) -> None:
    activate(conn, source_id, cert, by)
