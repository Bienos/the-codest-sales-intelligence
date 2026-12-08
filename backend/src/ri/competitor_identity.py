"""Competitor identity (CI v3 Phase 2, migration 0124): each tracked firm links to its canonical company in ``organizations``.

The shared resolver (ri/identity/resolver.py) is asked with the firm's registry numbers from its profile (``track.krs`` -> KRS/PL,
``track.ukCompany`` -> COMPANIES_HOUSE/GB), its name, home country and website domain. It never creates a company (allow_create=False):
this module only links, it does not add rivals to the account graph. The rule is stricter than the account policy, because a wrong link
would mix a rival with an account:

- linked: a registry number matched, or the exact name matched a company whose website is the firm's own.
- review: anything weaker (name only, fuzzy, shared domain, contradictory numbers, a company already linked to another firm). The
  candidates are kept for a person to choose from.
- unlinked: nothing matched.
- rejected: a person said the candidates are not this firm. Those companies are never proposed or linked again.

A person's decision (link, reject) is final for the automation, and ``reset`` hands the firm back to it (undo). Only firms not yet linked are
re-checked, so a pass costs a few indexed lookups per unlinked firm. The text key stays the stable key everywhere else.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlparse

import psycopg

from .aisearch.urls import registrable_domain
from .audit import audit
from .db import Conn, q1, qa
from .identity.resolver import resolve

STATUSES = ("unlinked", "linked", "review", "rejected")
ACTIONS = ("link", "reject", "reset")
BATCH = 50                     # firms per commit: row locks on competitors are held for one batch of DB-only lookups, never across a network call


class IdentityError(ValueError):
    pass


def identifiers(profile: dict[str, Any]) -> list[tuple[str, str, str]]:
    """Registry numbers in the form organization_identifiers stores them (KRS zero-padded to 10 digits; Companies House 8 characters)."""
    t = (profile or {}).get("track") or {}
    out: list[tuple[str, str, str]] = []
    for n in t.get("krs") or []:
        s = str(n).strip()
        if s.isdigit():
            out.append(("KRS", "PL", s.zfill(10)))
    ch = str(t.get("ukCompany") or "").strip().upper()
    if ch:
        out.append(("COMPANIES_HOUSE", "GB", ch.zfill(8) if ch.isdigit() else ch))
    return out


def domain_of(url: str | None) -> str | None:
    host = urlparse(url if "//" in (url or "") else f"https://{url or ''}").hostname or ""
    if not host:
        return None
    return registrable_domain(host) or None


def _country(origin: str | None) -> str | None:
    return origin if origin in ("PL", "UA") else None          # EU/US are regions, not a country: left open rather than guessed


def propose(conn: Conn, row: dict[str, Any], taken: set[str]) -> dict[str, Any]:
    """What the automation would decide for one firm (no write). ``taken``: companies already linked to another firm."""
    profile = row.get("profile") or {}
    dom = domain_of(profile.get("url"))
    d = resolve(conn, name=row["name"], country=_country(row.get("origin")), domain=dom, identifiers=identifiers(profile), allow_create=False)
    rejected = {str(x) for x in row.get("link_rejected") or []}
    cands = [c for c in d.candidates if c not in rejected]
    if d.action == "auto_link" and d.org_id and d.org_id not in rejected:
        if d.org_id in taken:
            return {"status": "review", "organization_id": None, "reason": "company_linked_to_another_firm", "candidates": [d.org_id]}
        if d.reason == "legal_identifier":
            return {"status": "linked", "organization_id": d.org_id, "reason": "registry_number", "candidates": []}
        org = q1(conn, "SELECT canonical_domain FROM organizations WHERE id=%s", (d.org_id,)) or {}
        if dom and org.get("canonical_domain") and registrable_domain(str(org["canonical_domain"]).lower()) == dom:
            return {"status": "linked", "organization_id": d.org_id, "reason": "exact_name_and_website", "candidates": []}
        return {"status": "review", "organization_id": None, "reason": "name_only", "candidates": [d.org_id]}
    if cands:
        return {"status": "review", "organization_id": None, "reason": d.reason or "candidate", "candidates": cands}
    return {"status": "rejected" if rejected else "unlinked", "organization_id": None, "reason": d.reason or "no_candidate", "candidates": []}


def link_all(conn: Conn, *, now: datetime | None = None, keys: list[str] | None = None) -> dict[str, int]:
    """The automatic pass over tracked firms that are not linked. Idempotent; commits every BATCH firms."""
    now = now or datetime.now(timezone.utc)
    rows = qa(conn, "SELECT key, name, origin, jsonb_build_object('url', profile->'url', 'track', profile->'track') AS profile, link_status, link_rejected, "
                    "linked_by "
                    "FROM competitors WHERE NOT is_us AND retired_at IS NULL "
                    "AND link_status <> 'linked'" + (" AND key = ANY(%s)" if keys else "") + " ORDER BY key", ((keys,) if keys else ()))
    out = {s: 0 for s in STATUSES}
    taken = {str(r["organization_id"]) for r in qa(conn, "SELECT organization_id FROM competitors WHERE organization_id IS NOT NULL")}
    for i, row in enumerate(rows):
        p = propose(conn, row, taken)
        try:
            with conn.transaction():
                wrote = _write(conn, row, p, now)
        except psycopg.errors.UniqueViolation:          # another pass or a person linked the same company a moment ago
            p = {"status": "review", "organization_id": None, "reason": "company_linked_to_another_firm", "candidates": [p["organization_id"]]}
            wrote = _write(conn, row, p, now)
        if not wrote:                                    # a person decided while this pass ran: their decision stands
            continue
        if p["status"] == "linked":
            taken.add(p["organization_id"])
            audit(conn, actor="system", operation="competitor_identity_linked", record_type="competitor", record_id=row["key"],
                  after={"organization_id": p["organization_id"], "reason": p["reason"]})
        out[p["status"]] += 1
        if (i + 1) % BATCH == 0:
            conn.commit()
    conn.commit()
    return out


def _write(conn: Conn, row: dict[str, Any], p: dict[str, Any], now: datetime) -> bool:
    """Compare-and-set against the state the pass read: a person who linked, rejected or reset the firm since then wins (nothing is written).
    A firm a person rejected keeps the reason 'manual' when the pass finds nothing new."""
    return conn.execute(
        "UPDATE competitors SET organization_id=%s, link_status=%s, link_candidates=%s::uuid[], link_checked_at=%s, "
        "link_reason=CASE WHEN %s='rejected' AND link_reason='manual' THEN link_reason ELSE %s END, "
        "linked_by=CASE WHEN %s='linked' THEN 'auto' ELSE linked_by END "
        "WHERE key=%s AND link_status <> 'linked' AND link_status=%s AND link_rejected=%s::uuid[] AND linked_by IS NOT DISTINCT FROM %s RETURNING key",
        (p["organization_id"], p["status"], p["candidates"], now, p["status"], p["reason"], p["status"], row["key"], row["link_status"],
         [str(x) for x in row["link_rejected"] or []], row["linked_by"])).fetchone() is not None


def _state(row: dict[str, Any]) -> dict[str, Any]:
    return {"status": row["link_status"], "organization_id": str(row["organization_id"]) if row["organization_id"] else None,
            "reason": row["link_reason"], "rejected": sorted(str(x) for x in row["link_rejected"] or [])}


def decide(conn: Conn, key: str, *, action: str, actor: str, organization_id: str | None = None, scope: str = "TRUE",
           args: list[Any] | None = None) -> dict[str, Any]:
    """A person's decision. link: this company is the firm (it must be one the person may see). reject: the current link or candidates
    are not this firm. reset: forget earlier decisions and let the automation look again. Returns before/after for the audit."""
    if action not in ACTIONS:
        raise IdentityError("unknown action")
    row = q1(conn, "SELECT key, link_status, organization_id, link_reason, link_candidates, link_rejected FROM competitors "
                   "WHERE key=%s AND NOT is_us AND retired_at IS NULL FOR UPDATE", (key,))
    if not row:
        raise KeyError(key)
    before = _state(row)
    if action == "link":
        if not organization_id:
            raise IdentityError("a company is needed to link")
        if not q1(conn, f"SELECT 1 FROM organizations o WHERE o.id=%s AND ({scope})", (organization_id, *(args or []))):   # noqa: S608 - scope is built by access.org_scope_sql
            raise KeyError(organization_id)
        other = q1(conn, "SELECT key FROM competitors WHERE organization_id=%s AND key<>%s", (organization_id, key))
        if other:
            raise IdentityError(f"this company is already linked to {other['key']}")
        try:
            with conn.transaction():                   # two people linking the same company at once: the second is told, not shown an error page
                conn.execute("UPDATE competitors SET organization_id=%s, link_status='linked', link_reason='manual', link_candidates='{}', "
                             "link_rejected=array_remove(link_rejected, %s::uuid), linked_by=%s WHERE key=%s", (organization_id, organization_id, actor, key))
        except psycopg.errors.UniqueViolation:
            raise IdentityError("this company is already linked to another firm") from None
    elif action == "reject":
        gone = [str(x) for x in ([row["organization_id"]] if row["organization_id"] else []) + list(row["link_candidates"] or [])]
        if not gone:
            raise IdentityError("there is no link or candidate to reject")
        conn.execute("UPDATE competitors SET organization_id=NULL, link_status='rejected', link_reason='manual', link_candidates='{}', "
                     "link_rejected=ARRAY(SELECT DISTINCT unnest(link_rejected || %s::uuid[])), linked_by=%s WHERE key=%s", (gone, actor, key))
    else:
        conn.execute("UPDATE competitors SET organization_id=NULL, link_status='unlinked', link_reason=NULL, link_candidates='{}', link_rejected='{}', "
                     "link_checked_at=NULL, linked_by=NULL WHERE key=%s", (key,))
    after = _state(q1(conn, "SELECT link_status, organization_id, link_reason, link_rejected FROM competitors WHERE key=%s", (key,)) or {})
    return {"before": before, "after": after}


def queue(conn: Conn, scope: str, args: list[Any], *, status: str | None = None) -> dict[str, Any]:
    """Every tracked firm's link for the identity view. Companies are named only when the person may see them; others are counted."""
    rows = qa(conn, "SELECT key, name, origin, profile->>'url' AS url, link_status, organization_id, link_reason, link_candidates, link_checked_at, "
                    "linked_by FROM competitors WHERE NOT is_us AND retired_at IS NULL" + (" AND link_status=%s" if status else "") + " ORDER BY key",
              ((status,) if status else ()))
    ids = sorted({str(i) for r in rows for i in [r["organization_id"], *(r["link_candidates"] or [])] if i})
    seen = {str(o["id"]): {"id": str(o["id"]), "name": o["display_name"], "domain": o["canonical_domain"], "country": o["country_code"]}
            for o in qa(conn, f"SELECT o.id, o.display_name, o.canonical_domain, o.country_code FROM organizations o WHERE o.id = ANY(%s::uuid[]) "   # noqa: S608
                              f"AND ({scope})", (ids, *args))} if ids else {}
    counts = {s: 0 for s in STATUSES}
    for r in qa(conn, "SELECT link_status, count(*) AS n FROM competitors WHERE NOT is_us AND retired_at IS NULL GROUP BY 1"):
        counts[r["link_status"]] = int(r["n"])
    firms = []
    for r in rows:
        cands = [str(c) for c in r["link_candidates"] or []]
        org = str(r["organization_id"]) if r["organization_id"] else None
        firms.append({"key": r["key"], "name": r["name"], "origin": r["origin"], "url": r["url"], "status": r["link_status"], "reason": r["link_reason"],
                      "organization": seen.get(org) if org else None, "organizationHidden": bool(org and org not in seen),
                      "candidates": [seen[c] for c in cands if c in seen], "hiddenCandidates": sum(1 for c in cands if c not in seen),
                      "checkedAt": r["link_checked_at"].isoformat() if r["link_checked_at"] else None, "linkedBy": r["linked_by"]})
    return {"counts": counts, "firms": firms}
