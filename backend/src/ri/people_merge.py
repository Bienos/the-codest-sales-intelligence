"""One human, one record: folding the empty duplicate a reply from another address leaves behind, and naming people made from an address.

A prospect may answer our sequence from a different address than the one we wrote to (a formal-name alias, a personal address). Lemlist tags the
reply with the same contact id as the emails we sent, but an older version of the activity sync looked the person up by address only and made a
second, empty person ("hardeep.hans") for it. Its inbound reply then had no later outbound on that record, so Today kept the company under "waiting
for your reply", and person research searched the address instead of the real person.

`fold_lemlist_ghosts` finds every Lemlist contact (or lead) id linked to more than one person, keeps the record with most information (LinkedIn,
a title, more sources, else the oldest) and folds the others into it when they are ghosts (see `people.ghost_sql`): everything pointing at the ghost
moves to the person, the ghost's address is kept as an alias on them (`person_emails`), and the ghost record is removed. Never two people with real
information (the group is left for a person to look at), never people whose Lemlist ids do not match, never a ghost at another company unless its
address is on the same company domain. Idempotent: a second run finds nothing. Local only: no Lemlist, Gmail or CRM call.

`rename_email_named_people` gives people whose recorded name is the local part of their address a proper name ("hardeep.hans" -> "Hardeep Hans"),
taking one a candidate row or a Lemlist lead already carries when there is one, and only when no other source could have supplied a name.
"""
from __future__ import annotations

import logging
from typing import Any

from .audit import audit
from .db import Conn, q1, qa
from .people import PRIMARY_ORDER, email_domain, ghost_sql, linkedin_key, looks_like_local_part, name_from_email, person_by_linkedin, record_alias

log = logging.getLogger(__name__)
ACTOR = "system:person-merge"

# Tables that point at a person and simply follow them (no unique key on the person).
_FOLLOW = ("lemlist_activities", "lemlist_replies", "lemlist_campaign_leads", "contact_interactions", "outbound_enrolments", "people_candidates",
           "crm_persons", "access_routes", "outreach_drafts", "contact_candidates", "reply_labels", "research_conversations",
           "champion_checks")
# Handled one by one below (a unique key on the person, or a cascade): employment, person_sources, person_emails, buyer_roles,
# signal_campaign_members, pilot_people, meeting_kit_people, person_profiles (the ghost's profile searched the wrong name: dropped with the ghost).
HANDLED = frozenset(_FOLLOW) | {"employment", "person_sources", "person_emails", "buyer_roles", "signal_campaign_members", "pilot_people", "person_profiles",
                                "meeting_kit_people"}


def merge_person(conn: Conn, keep_id: str, drop_id: str, *, reason: str = "same Lemlist contact", keep_other_jobs: bool = False) -> dict[str, int]:
    """Fold person `drop_id` into `keep_id`: every row that pointed at the first points at the second, the first one's address is kept as an alias
    of the second, and the first record is deleted. Does not commit. Returns how many rows moved per table.

    A do-not-contact mark always survives the fold (whichever record carried it), as does email consent, and every field the kept record
    lacks is filled from the other. With `keep_other_jobs` (two real records of one human, e.g. the same LinkedIn profile), the folded
    record's jobs at other companies move to the person instead of being dropped with it (a ghost's other-company job was a guess)."""
    if keep_id == drop_id:
        raise ValueError("cannot merge a person into themselves")
    keep = q1(conn, "SELECT id, work_email FROM people WHERE id=%s AND erased_at IS NULL", (keep_id,))
    drop = q1(conn, "SELECT id, work_email, email_verification_status FROM people WHERE id=%s AND erased_at IS NULL", (drop_id,))
    if not keep or not drop:
        raise ValueError("both people must exist and not be erased")
    moved: dict[str, int] = {}
    # never lose a do-not-contact mark or a recorded consent, and fill what the kept record lacks (a seller's champion mark included)
    # (the folded record lets go of its LinkedIn address first: one profile, one record, also for the moment in between)
    d = q1(conn, "SELECT * FROM people WHERE id=%s", (drop_id,))
    conn.execute("UPDATE people SET linkedin_url=NULL WHERE id=%s", (drop_id,))
    conn.execute("UPDATE people SET suppressed = suppressed OR %s, "
                 "suppression_reason = CASE WHEN suppressed THEN suppression_reason ELSE coalesce(%s, suppression_reason) END, "
                 "linkedin_url = coalesce(linkedin_url, %s), photo_url = coalesce(photo_url, %s), photo_checked_at = coalesce(photo_checked_at, %s), "
                 "email_consent_at = coalesce(email_consent_at, %s), email_consent_by = coalesce(email_consent_by, %s), "
                 "email_consent_note = coalesce(email_consent_note, %s), created_at = least(created_at, %s), "
                 "champion_set_by = CASE WHEN champion_mark IS NULL THEN %s ELSE champion_set_by END, "
                 "champion_set_at = CASE WHEN champion_mark IS NULL THEN %s ELSE champion_set_at END, "
                 "champion_org_id = CASE WHEN champion_mark IS NULL THEN %s ELSE champion_org_id END, "
                 "champion_mark = coalesce(champion_mark, %s), champion_checked_at = greatest(champion_checked_at, %s) WHERE id=%s",
                 (bool(d["suppressed"]), d["suppression_reason"], d["linkedin_url"], d["photo_url"], d["photo_checked_at"], d["email_consent_at"],
                  d["email_consent_by"], d["email_consent_note"], d["created_at"], d["champion_set_by"], d["champion_set_at"], d["champion_org_id"],
                  d["champion_mark"], d["champion_checked_at"], keep_id))
    # two real records of one human: the folded record's research profile is kept when the person has none (a ghost's searched the wrong
    # name and goes with it, as does a second profile of the same human)
    if keep_other_jobs and not q1(conn, "SELECT 1 FROM person_profiles WHERE person_id=%s", (keep_id,)):
        moved["person_profiles"] = conn.execute("UPDATE person_profiles SET person_id=%s WHERE person_id=%s", (keep_id, drop_id)).rowcount
    # the address first, while the ghost still holds it: it moves to the person (as their address when they had none, else as an alias)
    old_email = (drop["work_email"] or "").strip().lower()
    conn.execute("UPDATE people SET work_email=NULL WHERE id=%s", (drop_id,))
    if old_email:
        if not keep["work_email"]:
            conn.execute("UPDATE people SET work_email=%s, email_verification_status=%s WHERE id=%s", (old_email, drop["email_verification_status"], keep_id))
        elif record_alias(conn, keep_id, old_email, "merge"):
            moved["alias"] = 1
    moved["person_emails"] = conn.execute("UPDATE person_emails SET person_id=%s WHERE person_id=%s AND NOT EXISTS ("
                                          "SELECT 1 FROM person_emails o WHERE o.person_id=%s AND lower(o.email)=lower(person_emails.email))",
                                          (keep_id, drop_id, keep_id)).rowcount
    for t in _FOLLOW:
        moved[t] = conn.execute(f"UPDATE {t} SET person_id=%s WHERE person_id=%s", (keep_id, drop_id)).rowcount          # noqa: S608 - fixed table names
    moved["buyer_roles"] = conn.execute(
        "UPDATE buyer_roles b SET person_id=%s WHERE b.person_id=%s AND NOT EXISTS (SELECT 1 FROM buyer_roles o WHERE o.person_id=%s "
        "AND o.role=b.role AND o.hypothesis_id IS NOT DISTINCT FROM b.hypothesis_id)", (keep_id, drop_id, keep_id)).rowcount
    moved["signal_campaign_members"] = conn.execute(
        "UPDATE signal_campaign_members m SET person_id=%s WHERE m.person_id=%s AND NOT EXISTS (SELECT 1 FROM signal_campaign_members o "
        "WHERE o.person_id=%s AND o.campaign_id=m.campaign_id AND o.organization_id=m.organization_id)", (keep_id, drop_id, keep_id)).rowcount
    moved["pilot_people"] = conn.execute(
        "UPDATE pilot_people m SET person_id=%s WHERE m.person_id=%s AND NOT EXISTS (SELECT 1 FROM pilot_people o "
        "WHERE o.person_id=%s AND o.pilot_id=m.pilot_id)", (keep_id, drop_id, keep_id)).rowcount
    conn.execute("DELETE FROM buyer_roles WHERE person_id=%s", (drop_id,))                  # the duplicates the unique keys left behind
    conn.execute("DELETE FROM signal_campaign_members WHERE person_id=%s", (drop_id,))
    moved["meeting_kit_people"] = conn.execute(
        "UPDATE meeting_kit_people m SET person_id=%s WHERE m.person_id=%s AND NOT EXISTS (SELECT 1 FROM meeting_kit_people o "
        "WHERE o.person_id=%s AND o.kit_id=m.kit_id)", (keep_id, drop_id, keep_id)).rowcount
    conn.execute("UPDATE meeting_kit_people k SET is_buyer = k.is_buyer OR d.is_buyer FROM meeting_kit_people d "
                 "WHERE d.person_id=%s AND k.person_id=%s AND d.kit_id=k.kit_id", (drop_id, keep_id))
    conn.execute("DELETE FROM pilot_people WHERE person_id=%s", (drop_id,))
    conn.execute("DELETE FROM meeting_kit_people WHERE person_id=%s", (drop_id,))      # before the ghost is deleted, so its erasure trigger finds no kit
    # where they work: never two rows at the same company; what the ghost knew (a title) fills a gap, else the person's own rows stand
    conn.execute("UPDATE employment k SET title=coalesce(nullif(btrim(k.title), ''), d.title), buyer_lane=coalesce(k.buyer_lane, d.buyer_lane) "
                 "FROM employment d WHERE d.person_id=%s AND k.person_id=%s AND d.organization_id=k.organization_id", (drop_id, keep_id))
    _archive_jobs(conn, "d.person_id=%s AND EXISTS (SELECT 1 FROM employment k WHERE k.person_id=%s AND k.organization_id=d.organization_id)",
                  (drop_id, keep_id), keep_id, reason)
    conn.execute("DELETE FROM employment d WHERE d.person_id=%s AND EXISTS (SELECT 1 FROM employment k WHERE k.person_id=%s AND k.organization_id=d.organization_id)",
                 (drop_id, keep_id))
    if keep_other_jobs:
        moved["employment"] = conn.execute("UPDATE employment SET person_id=%s WHERE person_id=%s", (keep_id, drop_id)).rowcount
    elif q1(conn, "SELECT 1 FROM employment WHERE person_id=%s", (keep_id,)):
        _archive_jobs(conn, "d.person_id=%s", (drop_id,), keep_id, reason)
        conn.execute("DELETE FROM employment WHERE person_id=%s", (drop_id,))
    else:
        moved["employment"] = conn.execute("UPDATE employment SET person_id=%s WHERE person_id=%s", (keep_id, drop_id)).rowcount
    moved["person_sources"] = conn.execute(
        "INSERT INTO person_sources(person_id, system, external_id, first_seen_at, last_seen_at, detail) "
        "SELECT %s, system, external_id, first_seen_at, last_seen_at, detail FROM person_sources WHERE person_id=%s "
        "ON CONFLICT (person_id, system, external_id) DO UPDATE SET first_seen_at=least(person_sources.first_seen_at, EXCLUDED.first_seen_at), "
        "last_seen_at=greatest(person_sources.last_seen_at, EXCLUDED.last_seen_at), detail=person_sources.detail || EXCLUDED.detail",
        (keep_id, drop_id)).rowcount
    conn.execute("DELETE FROM people WHERE id=%s", (drop_id,))              # person_sources, person_emails and person_profiles cascade
    audit(conn, actor=ACTOR, operation="person_merge", record_type="person", record_id=keep_id,
          detail={"merged_person_id": drop_id, "reason": reason, "moved": {k: v for k, v in moved.items() if v}})
    return {k: v for k, v in moved.items() if v}


def attach_linkedin(conn: Conn, person_id: str, url: str | None) -> str:
    """Give `person_id` the LinkedIn profile `url` and return the id of the record that stands afterwards.

    A person without a profile just gets it. When another record already holds that profile (a list row names an address on one record and
    the profile of the same human on another), one profile is one human: the two are folded with `merge_person`, the record with most
    information kept (PRIMARY_ORDER), and its id is returned, so the caller carries on with the survivor. Without this the unique index
    people_linkedin_key_uq refused the write and the whole row was lost. Does not commit; run it inside the row's savepoint."""
    if not linkedin_key(url):
        return person_id
    holder = person_by_linkedin(conn, url)
    if holder is None:
        conn.execute("UPDATE people SET linkedin_url=%s WHERE id=%s AND linkedin_url IS NULL", (url, person_id))
        return person_id
    if holder == person_id:
        return person_id
    rows = qa(conn, f"SELECT p.id FROM people p WHERE p.id = ANY(%s::uuid[]) AND p.erased_at IS NULL ORDER BY {PRIMARY_ORDER}",       # noqa: S608
              ([person_id, holder],))
    keep, drop = str(rows[0]["id"]), person_id if str(rows[0]["id"]) == holder else holder
    merge_person(conn, keep, drop, reason="same LinkedIn profile", keep_other_jobs=True)
    return keep


def _archive_jobs(conn: Conn, where: str, args: tuple[Any, ...], keep_person: str, reason: str) -> None:
    """Keep the jobs a fold removes in employment_merged (migration 0095), as they were, so nothing a source told us is lost. `kept_id` is the
    person's job at the same company when there is one, else NULL (the job went with the folded record)."""
    conn.execute("INSERT INTO employment_merged (id, kept_id, person_id, organization_id, title, buyer_lane, valid_from, valid_to, verification_status, "
                 "evidence_url, source_link_id, observed_at, reason) "
                 "SELECT d.id, (SELECT k.id FROM employment k WHERE k.person_id=%s AND k.organization_id=d.organization_id ORDER BY k.valid_to IS NULL DESC LIMIT 1), "
                 "d.person_id, d.organization_id, d.title, d.buyer_lane, d.valid_from, d.valid_to, d.verification_status, d.evidence_url, d.source_link_id, "
                 f"d.observed_at, %s FROM employment d WHERE {where} ON CONFLICT (id) DO NOTHING",                                         # noqa: S608
                 (keep_person, "person merge: " + reason, *args))


def _orgs(conn: Conn, person_id: str) -> set[str]:
    return {str(r["organization_id"]) for r in qa(conn, "SELECT organization_id FROM employment WHERE person_id=%s", (person_id,))}


def _same_company(conn: Conn, keep: dict[str, Any], ghost: dict[str, Any]) -> bool:
    """The ghost is plausibly at the person's company: they share an account, one of them has none, or the addresses share a company domain."""
    k, g = _orgs(conn, str(keep["id"])), _orgs(conn, str(ghost["id"]))
    if not k or not g or k & g:
        return True
    dk, dg = email_domain(keep["work_email"]), email_domain(ghost["work_email"])
    return bool(dk and dk == dg)


_GROUPS = """
  WITH links AS (
    SELECT 'contact' AS k, lemlist_contact_id AS v, person_id FROM lemlist_activities WHERE lemlist_contact_id IS NOT NULL AND person_id IS NOT NULL
    UNION SELECT 'contact', lemlist_contact_id, person_id FROM lemlist_campaign_leads WHERE lemlist_contact_id IS NOT NULL AND person_id IS NOT NULL
    UNION SELECT 'lead', lemlist_lead_id, person_id FROM lemlist_activities WHERE lemlist_lead_id IS NOT NULL AND person_id IS NOT NULL
    UNION SELECT 'lead', lemlist_lead_id, person_id FROM lemlist_campaign_leads WHERE lemlist_lead_id IS NOT NULL AND person_id IS NOT NULL)
  SELECT l.k, l.v, array_agg(DISTINCT l.person_id) AS person_ids
  FROM links l JOIN people p ON p.id = l.person_id AND p.erased_at IS NULL
  GROUP BY l.k, l.v HAVING count(DISTINCT l.person_id) > 1 ORDER BY l.k, l.v"""


def fold_lemlist_ghosts(conn: Conn, *, limit: int = 200, dry_run: bool = False) -> dict[str, Any]:
    """Fold ghost duplicates into the real person, for every Lemlist contact (or lead) id linked to more than one person. Commits after each
    fold; a fold that fails is rolled back and counted, and does not stop the others. With `dry_run` nothing is written."""
    out: dict[str, Any] = {"groups": 0, "folded": 0, "ambiguous": 0, "other_company": 0, "not_ghost": 0, "errors": 0, "pairs": []}
    for g in qa(conn, _GROUPS):
        if out["folded"] >= limit:
            break
        ids = [str(x) for x in g["person_ids"]]
        rows = qa(conn, f"SELECT p.id, p.work_email, ({ghost_sql('p')}) AS ghost FROM people p WHERE p.id = ANY(%s::uuid[]) AND p.erased_at IS NULL "
                        f"ORDER BY {PRIMARY_ORDER}", (ids,))                                                                              # noqa: S608
        if len(rows) < 2:
            continue                                                                  # an earlier fold in this run already settled it
        out["groups"] += 1
        keep, others = rows[0], rows[1:]
        if sum(1 for r in rows if not r["ghost"]) > 1:
            out["ambiguous"] += 1                                                     # two records with real information: a person decides
            continue
        for ghost in others:
            if not ghost["ghost"]:
                out["not_ghost"] += 1
                continue
            if not _same_company(conn, keep, ghost):
                out["other_company"] += 1
                continue
            pair = {"kept": str(keep["id"]), "folded": str(ghost["id"]), "by": g["k"]}
            if dry_run:
                out["pairs"].append(pair)
                continue
            try:
                merge_person(conn, str(keep["id"]), str(ghost["id"]), reason=f"same Lemlist {g['k']} id")
                conn.commit()
                out["folded"] += 1
                out["pairs"].append(pair)
            except Exception as exc:  # noqa: BLE001 - one bad fold must not stop the rest; the next hourly run tries again
                conn.rollback()
                out["errors"] += 1
                log.warning("person fold failed: %s: %s", type(exc).__name__, exc)
    return out


def rename_email_named_people(conn: Conn, *, limit: int = 500, dry_run: bool = False) -> dict[str, int]:
    """Give people whose recorded name is the local part of their own address a readable name. Only when nothing else could have supplied the
    name (no source other than Lemlist, no LinkedIn, no CRM link); a name a candidate row or a Lemlist lead carries is preferred to the
    one made from the address. Idempotent; commits."""
    out = {"candidates": 0, "renamed": 0}
    rows = qa(conn, """
        SELECT p.id, p.full_name, p.work_email,
               coalesce((SELECT c.name FROM contact_candidates c WHERE c.person_id=p.id AND btrim(c.name) LIKE '%% %%' ORDER BY c.id LIMIT 1),
                        (SELECT c.name FROM people_candidates c WHERE c.person_id=p.id AND btrim(c.name) LIKE '%% %%' ORDER BY c.id LIMIT 1),
                        (SELECT btrim(concat_ws(' ', l.first_name, l.last_name)) FROM lemlist_campaign_leads l
                          WHERE l.person_id=p.id AND btrim(concat_ws(' ', l.first_name, l.last_name)) <> '' ORDER BY l.updated_at DESC LIMIT 1)) AS known
        FROM people p
        WHERE p.erased_at IS NULL AND p.work_email IS NOT NULL AND p.full_name ~ '^[a-z0-9._+-]+$' AND p.full_name = lower(split_part(p.work_email, '@', 1))
          AND p.linkedin_url IS NULL
          AND NOT EXISTS (SELECT 1 FROM person_sources ps WHERE ps.person_id=p.id AND ps.system <> 'lemlist')
          AND NOT EXISTS (SELECT 1 FROM crm_persons x WHERE x.person_id=p.id)
        ORDER BY p.created_at LIMIT %s""", (limit,))
    for r in rows:
        if not looks_like_local_part(r["full_name"], r["work_email"]):
            continue
        out["candidates"] += 1
        better = (r["known"] or "").strip() or name_from_email(r["work_email"])
        if not better or better == r["full_name"]:
            continue
        if not dry_run:
            conn.execute("UPDATE people SET full_name=%s WHERE id=%s", (better, r["id"]))
        out["renamed"] += 1
    if not dry_run:
        conn.commit()
    return out


def repair_lemlist_people(conn: Conn, *, dry_run: bool = False) -> dict[str, Any]:
    """The hourly one-time repair: fold ghost duplicates, then rename people made from an address, then put the emails that moved onto the
    person's Conversations timeline. Safe to run every hour; does nothing when there is nothing to repair."""
    out: dict[str, Any] = {"folds": fold_lemlist_ghosts(conn, dry_run=dry_run)}
    out["renames"] = rename_email_named_people(conn, dry_run=dry_run)
    pairs = out["folds"]["pairs"]
    if not dry_run:
        out["folds"].pop("pairs")                   # ids of people stay out of the job result
        if pairs:
            from .outbound.email_timeline import record_timeline
            res = record_timeline(conn, person_ids=sorted({p["kept"] for p in pairs}))
            out["timeline"] = res.get("new", 0) + res.get("updated", 0)
    return out


# ------------------------------------------------------------------ one record per LinkedIn profile
_PROFILE_INDEX = ("CREATE UNIQUE INDEX IF NOT EXISTS people_linkedin_key_uq ON people (ri_linkedin_key(linkedin_url)) "
                  "WHERE erased_at IS NULL AND ri_linkedin_key(linkedin_url) IS NOT NULL")


def one_record_per_profile(conn: Conn, *, dry_run: bool = False) -> dict[str, Any]:
    """Fold person records that share a LinkedIn profile (one profile is one human), then make the database refuse a second one
    (people_linkedin_key_uq, migration 0095). The record kept is the one with most information (see PRIMARY_ORDER); the others' jobs at other
    companies, sources, outreach, CRM links, addresses (as aliases), consent and any do-not-contact mark move to it, and the jobs that
    could not move are kept in employment_merged. Commits after each fold; a fold that fails is rolled back and counted, and the index is
    then left for the next run. Idempotent: run by `python -m ri.cli migrate` on every deploy; does nothing once the index exists."""
    out: dict[str, Any] = {"profiles": 0, "folded": 0, "errors": 0, "index": False}
    if not q1(conn, "SELECT 1 FROM pg_proc WHERE proname='ri_linkedin_key'"):
        return out                                                         # migration 0095 not applied yet
    if q1(conn, "SELECT 1 FROM pg_indexes WHERE indexname='people_linkedin_key_uq'"):
        out["index"] = True
        return out
    groups = qa(conn, "SELECT ri_linkedin_key(linkedin_url) AS key, array_agg(id) AS ids FROM people WHERE erased_at IS NULL AND ri_linkedin_key(linkedin_url) IS NOT NULL "
                      "GROUP BY 1 HAVING count(*) > 1 ORDER BY 1")
    for g in groups:
        out["profiles"] += 1
        rows = qa(conn, f"SELECT p.id FROM people p WHERE p.id = ANY(%s::uuid[]) AND p.erased_at IS NULL ORDER BY {PRIMARY_ORDER}",       # noqa: S608
                  ([str(x) for x in g["ids"]],))
        keep, others = str(rows[0]["id"]), [str(r["id"]) for r in rows[1:]]
        if dry_run:
            out["folded"] += len(others)
            continue
        try:
            for drop in others:
                merge_person(conn, keep, drop, reason="same LinkedIn profile", keep_other_jobs=True)
            conn.commit()
            out["folded"] += len(others)
        except Exception as exc:  # noqa: BLE001 - one bad fold must not stop the rest; the next deploy tries again
            conn.rollback()
            out["errors"] += 1
            log.warning("LinkedIn profile fold failed: %s: %s", type(exc).__name__, exc)
    if not dry_run and not out["errors"]:
        conn.execute(_PROFILE_INDEX)
        conn.commit()
        out["index"] = True
    return out
