"""People and accounts that belong to a seller in Pipedrive: no cold sequence from anyone else (owner's decision of 4 Dec 2026).

Two rules sit on top of `enrol.ownership_check` (which reads the companies linked to Pipedrive):

* Person level, from the Global lead database (the master list). Its LEADS rows say when a person belongs to Pipedrive: Clay marks them
  "Excluded: in Pipedrive" (Email confidence) or "Excluded: Open deal or active client" (Clay status), and "Pipedrive owner" names the
  seller who owns them. Such a person can be put in a sequence only by that owner: the seller named in the sheet (a Pipedrive user id, a
  full name, or a first name only one active user has), else, when the sheet names nobody, the owner of the company in Pipedrive. A name
  that matches no single Pipedrive user, an owner Pipedrive has deactivated, or no owner at all holds the person for everyone until RevOps
  corrects the sheet. The flags are
  read from the lead database imports (person_sources: system 'sheets', external id 'C:<Contact ID>').
* Account level: a company with an open deal (Passive included) is blocked for everyone; its Pipedrive owner may release it
  (crm_cold_email_releases), and the release lapses when Pipedrive gives the company to someone else.
"""
from __future__ import annotations

import re
from typing import Any

from ..audit import audit
from ..db import Conn, q1, qa

_EXCLUDED = re.compile(r"^\s*excluded\b", re.I)
_USER_ID = re.compile(r"\d{1,3}(?:,\d{3})+|\d+(?:\.0+)?")      # a Pipedrive user id as a sheet may show it: 12345678, 12,345,678, 12345678.0


class ReleaseError(Exception):
    """A release the requester may not give or take back."""


def owner_crm_id(owner: str | None, users: list[dict[str, Any]]) -> int | None:
    """The Pipedrive user a "Pipedrive owner" cell names: a user id (as a sheet may show it: 12345678, 12,345,678, 12345678.0), a full
    name, or a first name only one of `users` has."""
    o = re.sub(r"\s+", " ", (owner or "")).strip()
    if not o:
        return None
    if _USER_ID.fullmatch(o):
        return int(o.replace(",", "").split(".")[0])
    key = o.casefold()
    exact = [int(u["crm_id"]) for u in users if re.sub(r"\s+", " ", u["name"] or "").strip().casefold() == key]
    if len(exact) == 1:
        return exact[0]
    if " " not in key:
        first = [int(u["crm_id"]) for u in users if (re.sub(r"\s+", " ", u["name"] or "").strip().casefold().split(" ") or [""])[0] == key]
        if len(first) == 1:
            return first[0]
    return None


def holds(conn: Conn, org_id: str, person_ids: list[str]) -> dict[str, dict[str, Any]]:
    """person id -> {"flag", "owner", "owner_crm_id", "owner_name", "owner_unmatched", "owner_inactive"} for the people at this company
    the lead database hands to Pipedrive.

    A person on several LEADS rows is held when any of them says so: for a no-cold-email rule, the cautious reading wins."""
    if not person_ids:
        return {}
    rows = qa(conn, "SELECT person_id::text AS pid, detail FROM person_sources WHERE system='sheets' AND external_id LIKE 'C:%%' "
                    "AND person_id = ANY(%s::uuid[]) ORDER BY last_seen_at DESC NULLS LAST", (person_ids,))
    found: dict[str, dict[str, Any]] = {}
    for r in rows:
        d = r["detail"] or {}
        h = found.setdefault(r["pid"], {"flag": None, "owner": None})
        flag = next((str(d[k]).strip() for k in ("email_confidence", "clay_status") if _EXCLUDED.match(str(d.get(k) or ""))), None)
        h["flag"] = h["flag"] or flag
        h["owner"] = h["owner"] or (str(d.get("pipedrive_owner") or "").strip() or None)
    found = {pid: h for pid, h in found.items() if h["flag"] or h["owner"]}
    if not found:
        return {}
    users = qa(conn, "SELECT crm_id, name, active FROM crm_users")
    name_of = {int(u["crm_id"]): u["name"] for u in users}
    active = [u for u in users if u["active"]]
    active_ids = {int(u["crm_id"]) for u in active}
    company = q1(conn, "SELECT owner_id FROM crm_organizations WHERE organization_id=%s AND link_status='linked' AND owner_id IS NOT NULL "
                       "ORDER BY synced_at DESC NULLS LAST LIMIT 1", (org_id,))
    for h in found.values():
        if h["owner"]:      # a seller Pipedrive has deactivated is still found, by name or id, so the reason can say so
            named = owner_crm_id(h["owner"], active) or owner_crm_id(h["owner"], [u for u in users if not u["active"]])
            h["owner_crm_id"] = named
            # the sheet names someone Pipedrive does not know as one user (an id is checked once the Pipedrive users are synced)
            h["owner_unmatched"] = named is None or (bool(name_of) and named not in name_of)
        else:
            h["owner_crm_id"], h["owner_unmatched"] = (int(company["owner_id"]) if company else None), False
        h["owner_inactive"] = h["owner_crm_id"] in name_of and h["owner_crm_id"] not in active_ids
        h["owner_name"] = ((h["owner"] if h["owner"] and not _USER_ID.fullmatch(h["owner"]) else None) or name_of.get(h["owner_crm_id"] or -1)
                           or (f"Pipedrive user {h['owner_crm_id']}" if h["owner_crm_id"] else None))
        h["flag"] = h["flag"] or "Pipedrive owner named in the lead database"
    return found


def held_reason(hold: dict[str, Any], requester_crm_user: int | None) -> str | None:
    """Why this requester may not put the person in a sequence, or None when the requester is their Pipedrive owner."""
    if (requester_crm_user is not None and hold.get("owner_crm_id") == requester_crm_user
            and not hold.get("owner_inactive") and not hold.get("owner_unmatched")):
        return None
    if hold.get("owner_inactive"):
        return (f"In Pipedrive ({hold['flag']}): the owner, {hold.get('owner_name') or hold.get('owner')}, is no longer an active Pipedrive user. "
                "Ask RevOps to name the new owner in the lead database.")
    if hold.get("owner_unmatched"):
        return (f"In Pipedrive ({hold['flag']}): the lead database names {hold['owner']} as the owner, which matches no single Pipedrive "
                "user. Put the seller's full Pipedrive name or user ID in the sheet.")
    if hold.get("owner_name"):
        return f"In Pipedrive ({hold['flag']}): only {hold['owner_name']} can add this person to a sequence."
    return f"In Pipedrive ({hold['flag']}) and no owner is named: ask RevOps who owns this person before any sequence."


# ------------------------------------------------------------------------------------------------ account release

def active_release(conn: Conn, org_id: str) -> dict[str, Any] | None:
    return q1(conn, "SELECT * FROM crm_cold_email_releases WHERE organization_id=%s AND revoked_at IS NULL", (org_id,))


def account_crm(conn: Conn, org_id: str) -> dict[str, Any] | None:
    return q1(conn, """
        SELECT c.owner_id, c.open_deals_count,
               EXISTS (SELECT 1 FROM crm_deals d WHERE d.crm_org_id=c.crm_id AND d.status='open') AS has_open_deal
        FROM crm_organizations c WHERE c.organization_id=%s AND c.link_status='linked'
        ORDER BY c.owner_id IS NULL, c.open_deals_count DESC NULLS LAST, c.synced_at DESC NULLS LAST LIMIT 1""", (org_id,))


def released_for(conn: Conn, org_id: str, crm_owner_id: int | None) -> bool:
    """The open-deal block is lifted: the company's current Pipedrive owner released it."""
    rel = active_release(conn, org_id)
    return bool(rel and crm_owner_id is not None and int(rel["crm_owner_id"]) == int(crm_owner_id))


def release(conn: Conn, org_id: str, *, by: str, requester_crm_user: int | None, reason: str | None) -> dict[str, Any]:
    crm = account_crm(conn, org_id)
    if not crm or not (crm["has_open_deal"] or (crm["open_deals_count"] or 0) > 0):
        raise ReleaseError("This account has no open deal in Pipedrive, so there is nothing to release.")
    if not crm["owner_id"] or requester_crm_user is None or int(crm["owner_id"]) != int(requester_crm_user):
        raise ReleaseError("Only the account's owner in Pipedrive can release it for a cold sequence.")
    rel = active_release(conn, org_id)
    if rel and int(rel["crm_owner_id"]) == int(crm["owner_id"]):
        return dict(rel, id=str(rel["id"]), organization_id=str(rel["organization_id"]))
    if rel:      # an earlier owner's release: it lapsed when the company moved, so it is closed before the new one
        conn.execute("UPDATE crm_cold_email_releases SET revoked_at=now(), revoked_by='system:owner-changed' WHERE id=%s", (rel["id"],))
    row = q1(conn, "INSERT INTO crm_cold_email_releases(organization_id, crm_owner_id, released_by, reason) VALUES (%s,%s,%s,%s) RETURNING *",
             (org_id, int(crm["owner_id"]), by, (reason or "").strip()[:500] or None))
    audit(conn, actor=by, operation="cold_email_release", record_type="organization", record_id=org_id,
          detail={"crm_owner_id": int(crm["owner_id"]), "reason": (reason or "").strip()[:500]})
    return dict(row, id=str(row["id"]), organization_id=str(row["organization_id"]))


def revoke(conn: Conn, org_id: str, *, by: str, requester_crm_user: int | None, is_admin: bool) -> bool:
    rel = active_release(conn, org_id)
    if not rel:
        return False
    if not is_admin and (requester_crm_user is None or int(rel["crm_owner_id"]) != int(requester_crm_user)):
        raise ReleaseError("Only the owner who released the account, or an administrator, can take the release back.")
    conn.execute("UPDATE crm_cold_email_releases SET revoked_at=now(), revoked_by=%s WHERE id=%s", (by, rel["id"]))
    audit(conn, actor=by, operation="cold_email_release_revoked", record_type="organization", record_id=org_id, detail={"release_id": str(rel["id"])})
    return True


def account_status(conn: Conn, org_id: str, requester_crm_user: int | None, *, is_admin: bool = False) -> dict[str, Any]:
    """For the account page: the Pipedrive block (if any), whether the viewer owns the account, the release, and what the viewer may do."""
    from .enrol import ownership_check
    crm = account_crm(conn, org_id)
    rel = active_release(conn, org_id)
    owner = int(crm["owner_id"]) if crm and crm["owner_id"] else None
    open_deal = bool(crm and (crm["has_open_deal"] or (crm["open_deals_count"] or 0) > 0))
    owner_is_you = owner is not None and owner == requester_crm_user
    in_force = bool(rel and owner is not None and int(rel["crm_owner_id"]) == owner)
    return {"linked": bool(crm), "open_deal": open_deal, "owner_is_you": owner_is_you,
            "blocker": ownership_check(conn, org_id, requester_crm_user),
            "can_release": open_deal and owner_is_you and not in_force,
            "can_revoke": bool(rel and (is_admin or (requester_crm_user is not None and int(rel["crm_owner_id"]) == requester_crm_user))),
            "release": ({"by": rel["released_by"], "at": rel["created_at"].isoformat(), "reason": rel["reason"], "in_force": in_force}
                        if rel else None)}
