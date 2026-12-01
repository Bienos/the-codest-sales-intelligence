"""New companies: findings about companies we do not know become candidate accounts, and candidates are qualified by themselves.

Companies discovered outside the master lists get a SEPARATE qualification workflow (master §2, spec 07 §10). Until 1 Dec 2026 only proven
findings in a main market (UK, DACH, Nordics, Poland) about a bank or fintech became candidates, and nothing qualified them: every run said
``candidates_created: 0, skipped: 22`` while 8,461 findings in 30 days were about companies we do not know. Now:

1. **Our accounts first** (``identity.account_match``): a finding about one of our listed accounts written another way is linked to it, never
   made into a new company. The scheduler's ``account_match`` lane runs before this one, and every name is matched again here before a
   candidate is created.
2. **The gate** (``gate``): a private-sector company in any segment of the ICP map (``ri.icp``: banks, insurers, payments and fintech,
   lenders, market infrastructure; enterprise software; digital commerce; specialist technology: ``tender_sector.classify`` on the name and
   what the finding says, plus the ``market.candidate_ok`` quality gate, which also turns away sellers such as software houses), in our
   markets (main markets, the rest of Europe, the US) or a market still unknown (company facts resolves it), from a kind of finding that an
   active signal rule needs, within 120 days. Each finding is judged once per ``GATE_VERSION`` (cheap: no re-reading every run).
3. **The candidate** (``promote_candidates``): created through the identity resolver (never a duplicate of a known account; an alias for the
   spelling), with the finding that found it, its sector and the date; then its findings are linked and judged, so its signals form.
   Company facts (Exa, ``research.company_facts``) looks up its website, country, size, ownership and sector, after our own accounts.
4. **Qualification** (``qualify_candidates``): qualified by itself when company facts confirm an ICP company in a main market of the ICP map
   (DACH, the Nordics, the UK; Poland for banks), of the ICP size (more than 500 staff, or unknown), not state-owned and not a seller, with
   at least one verified signal of an active rule. The US (a backup pool) and the rest of Europe are never qualified by themselves: they wait
   for a person. A qualified candidate is a target account (``target_market.target_sql``): it shows on Buying signals
   and the other target views and joins the rotating check of every target's own pages (``sources.scan_rotation``). A rejection keeps its
   reason (``reason``, ``icp_note``); a person can still qualify, reject or remove one (``/api/leads/{id}/candidate``).

Priority: discovery gets what our own accounts leave. While the check of our own accounts is behind (``scan_rotation.account_work_behind``)
no candidate is created; company facts takes candidates only after every account waiting for facts, at most ``facts_per_day`` a day.

Settings (environment, clamped): ``RI_DISCOVERY_CANDIDATES_PER_RUN`` (25), ``RI_DISCOVERY_CANDIDATES_PER_DAY`` (80),
``RI_DISCOVERY_MIN_STAFF`` (50), ``RI_DISCOVERY_FACTS_PER_DAY`` (25). Nothing here sends email, pushes to Lemlist or writes to Pipedrive.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from typing import Any

from ..db import Conn, jb, q1, qa
from ..identity.resolver import resolve
from ..sheets.parsers import normalize_name

GATE_VERSION = 2                 # raise when the gate changes: findings judged under an older gate are judged again (2: every ICP segment)
WINDOW_DAYS = 120
DISCOVERY_TIERS = ("core", "secondary", "unknown")      # main markets, the rest of Europe and the US, or not known yet
WAIT_DAYS = 45                   # a candidate whose country or sector is still unknown this long after it was found is rejected
SIGNAL_WAIT_DAYS = WINDOW_DAYS   # a candidate without a verified signal this long is rejected
ACTOR = "system:auto-qualify"
FINANCE_GROUPS = ("banks", "insurers", "payments", "lending", "markets")
ICP_GROUPS = (*FINANCE_GROUPS, "software", "commerce", "specialist")
# a finding's view of the company (events attrs.role_of_subject, ri.icp.ROLE_SEGMENT) as a sector group
_ROLE_GROUP = {"bank": "banks", "fintech": "payments", "payments": "payments", "insurer": "insurers", "lender": "lending"}
_SEGMENT_GROUP = {"commerce": "commerce", "software": "software", "specialist": "specialist"}
# what the finding says about the company's business, as a sector hint for tender_sector.classify
_DOMAIN_HINT = {"core_banking": "Banking", "payments_rail": "Payments", "lending": "Lending", "fraud_aml": "Banking"}
_LICENCE_HINT = {"bank": "Banking", "emi": "Payments", "pi": "Payments", "casp": "Fintech", "insurance": "Insurance"}
REASONS = {
    "public_body": "a public body",
    "state_owned": "state-owned",
    "not_finance": "not a financial-services company",
    "not_icp": "outside the ICP map",
    "seller": "a software house, IT services firm or agency (a seller, not a buyer)",
    "outside_markets": "outside our markets",
    "backup_market": "in the US, a backup pool only: a person decides",
    "outside_main_markets": "outside the main markets (DACH, the Nordics, the UK; Poland for banks): a person decides",
    "too_small": "too small (500 staff or fewer)",
    "country_unknown": "its country could not be found",
    "sector_unknown": "its sector could not be found",
    "no_signal": "no verified signal",
}


def _int_env(name: str, default: int, low: int, high: int) -> int:
    try:
        return min(max(int(os.environ.get(name, default)), low), high)
    except (TypeError, ValueError):
        return default


@dataclass(frozen=True)
class Limits:
    per_run: int = 25            # candidates created per run (the lane runs every tick)
    per_day: int = 80            # candidates created in any 24 hours
    min_staff: int = 50          # a plausible size; unknown is fine
    facts_per_day: int = 5       # company facts for candidates in any 24 hours, after our own accounts

    @classmethod
    def from_env(cls) -> Limits:
        return cls(per_run=_int_env("RI_DISCOVERY_CANDIDATES_PER_RUN", 25, 0, 200), per_day=_int_env("RI_DISCOVERY_CANDIDATES_PER_DAY", 80, 0, 1000),
                   min_staff=_int_env("RI_DISCOVERY_MIN_STAFF", 50, 1, 100_000), facts_per_day=_int_env("RI_DISCOVERY_FACTS_PER_DAY", 25, 0, 100))


@lru_cache(maxsize=1)
def signal_event_types() -> tuple[str, ...]:
    """Kinds of finding that some ACTIVE signal rule needs (``required_event_types`` in rules/signal_rules.yaml): only these can become signals."""
    from ..signals.engine import load_rules
    out: set[str] = set()
    for r in load_rules():
        if r.get("status") == "active" and r.get("kind") != "negative":
            out.update(r.get("required_event_types") or [])
    return tuple(sorted(out))


# ------------------------------------------------------------------------------------------------ the gate (pure)
def sector_hint(attrs: dict[str, Any] | None) -> str | None:
    a = attrs or {}
    return _DOMAIN_HINT.get(str(a.get("programme_domain") or "")) or _LICENCE_HINT.get(str(a.get("licence_type") or ""))


def icp_group(name: str | None, *, segment: str | None = None, role: str | None = None, sure_only: bool = False) -> str | None:
    """The company's sector group when it is a private company of our ICP map (``ri.icp``): banks, insurers, payments, lending or markets
    (financial services), software, commerce or specialist; None otherwise. Central banks, supervisors, development banks, social insurance
    and public finance are never ICP, and neither are sellers (software houses, IT consultancies, agencies). ``role`` (the finding's view of
    the company: bank, fintech, software, ecommerce, adtech...) decides only when the name says nothing either way."""
    from ..icp import ROLE_SEGMENT, is_seller
    from ..tender_sector import PUBLIC_KINDS, classify, group_of
    if is_seller(segment, name):
        return None
    s = classify(name, segment=segment)
    if s.sector in ("banking", "financial_services"):
        if s.public or s.kind in PUBLIC_KINDS or not s.sure:
            return None
        g = group_of(s.sector, s.kind)
        return g if g in ICP_GROUPS else None
    if s.sector == "other_icp" and s.sure and not s.public:
        g = group_of(s.sector, s.kind)
        return g if g in ICP_GROUPS else None
    if sure_only or s.public or s.kind in ("social_insurance", "public_finance"):     # the rules are sure it is a public body
        return None
    r = (role or "").strip().lower()
    if r in _ROLE_GROUP:
        return _ROLE_GROUP[r]
    seg = ROLE_SEGMENT.get(r, ("", ""))[0]
    return _SEGMENT_GROUP.get(seg)


def gate(name: str | None, *, event_type: str, role: str | None, tier: str | None, attrs: dict[str, Any] | None = None) -> tuple[bool, str, str | None]:
    """(ok, why, sector group): may this finding's company become a candidate? Pure."""
    from ..market import candidate_ok
    n = (name or "").strip()
    if len(n) < 3 or len(n) > 90:
        return False, "name too short or too long", None
    if event_type not in signal_event_types():
        return False, f"{event_type} is not a kind of finding any active rule needs", None
    if (tier or "unknown") not in DISCOVERY_TIERS:
        return False, "outside our markets", None
    ok, why = candidate_ok(n, role=role, via_tender=event_type.startswith("procurement"), strict=False)
    if not ok:
        return False, why, None
    if role == "si":
        return False, "a systems integrator, not a buyer", None
    group = icp_group(n, segment=sector_hint(attrs), role=None if role == "vendor" else role)
    if not group:
        return False, "not in the ICP map (financial services, enterprise software, digital commerce or specialist technology)", None
    return True, "", group


# ------------------------------------------------------------------------------------------------ creating candidates
def register_discovered_company(conn: Conn, *, name: str, country: str | None, domain: str | None, event_id: str | None,
                                employees: int | None = None) -> tuple[str | None, str]:
    """Never creates a duplicate of a known account; ambiguous matches stay unresolved for review. New orgs are NOT in the master list."""
    d = resolve(conn, name=name, country=country, domain=domain, allow_create=True)
    if d.action == "auto_link":
        return d.org_id, "existing_account"
    if d.action != "create_new":
        return None, f"needs_identity_review:{d.reason}"
    row = conn.execute("INSERT INTO organizations(display_name, canonical_domain, country_code, employees_estimate, employees_basis, in_master_list) "
                       "VALUES (%s,%s,%s,%s,%s,false) RETURNING id", (name, domain, country, employees, "provider_estimate" if employees else None)).fetchone()
    oid = str(row["id"])  # type: ignore[index]
    conn.execute("INSERT INTO organization_aliases(organization_id, alias, alias_norm, source_ref) VALUES (%s,%s,%s,'discovery') ON CONFLICT DO NOTHING", (oid, name, normalize_name(name)))
    conn.execute("INSERT INTO new_company_candidates(organization_id, discovered_via_event_id) VALUES (%s,%s)", (oid, event_id))
    return oid, "new_candidate_pending_qualification"


def _mark(conn: Conn, event_id: Any, why: str) -> None:
    conn.execute("UPDATE events SET attrs = attrs || %s::jsonb WHERE id=%s", (jb({"candidate_gate_v": GATE_VERSION, "candidate_gate": why[:120]}), event_id))


def created_recently(conn: Conn, now: datetime) -> int:
    return int((q1(conn, "SELECT count(*) AS n FROM new_company_candidates WHERE origin='discovery' AND created_at > %s",
                   (now - timedelta(hours=24),)) or {"n": 0})["n"])


def promote_candidates(conn: Conn, limit: int | None = None, tiers: tuple[str, ...] = DISCOVERY_TIERS, *, now: datetime | None = None,
                       limits: Limits | None = None, ignore_priority: bool = False) -> dict[str, Any]:
    """Findings about companies we do not know become candidate accounts (see the module note). Our listed accounts are matched first."""
    from ..sources.scan_rotation import account_work_behind
    from . import account_match
    now = now or datetime.now(timezone.utc)
    limits = limits or Limits.from_env()
    out: dict[str, Any] = {"created": 0, "linked_to_accounts": 0, "events_linked": 0, "rejected": 0, "review": 0}
    if not ignore_priority and account_work_behind(conn, now):
        out["held_by"] = "account_work_behind"
        return out
    room = min(limit if limit is not None else limits.per_run, limits.per_day - created_recently(conn, now))
    if room <= 0:
        out["held_by"] = "daily_limit"
        return out
    rows = qa(conn, "SELECT e.id, e.subject_name_raw AS name, e.market_country AS country, e.market_tier AS tier, e.event_type, e.attrs, "
                    "e.attrs->>'role_of_subject' AS role FROM events e "
                    "WHERE e.proven AND e.subject_org_id IS NULL AND e.lane='private' AND coalesce(e.market_tier,'unknown') = ANY(%s) AND e.event_type = ANY(%s) "
                    "AND e.subject_name_raw IS NOT NULL AND coalesce(e.event_at, e.pub_at, e.first_observed_at) > %s "
                    "AND coalesce((e.attrs->>'candidate_gate_v')::int, 0) < %s "
                    "ORDER BY e.first_observed_at DESC LIMIT %s",
              (list(tiers), list(signal_event_types()), now - timedelta(days=WINDOW_DAYS), GATE_VERSION, min(400, room * 8)))
    idx = None
    since = now - timedelta(days=WINDOW_DAYS)
    seen: set[str] = set()
    for r in rows:
        name = (r["name"] or "").strip()
        k = normalize_name(name)
        if k in seen:
            continue                                 # one decision per name and run; the next run sees the rest if any is still unmatched
        seen.add(k)
        idx = idx or account_match.build_index(conn)
        m, n = account_match.match_one(conn, idx, name, country=r["country"], domain=(r["attrs"] or {}).get("subject_domain"), now=now, since=since)
        if m.action == "link":                       # one of our accounts written another way: never a new company
            out["linked_to_accounts"] += 1
            out["events_linked"] += n
            continue
        if m.action == "review":
            _mark(conn, r["id"], "several of our accounts fit: company-match review")
            out["review"] += 1
            continue
        ok, why, group = gate(name, event_type=r["event_type"], role=r["role"], tier=r["tier"], attrs=r["attrs"])
        if not ok:
            _mark(conn, r["id"], why)
            out["rejected"] += 1
            continue
        oid, how = register_discovered_company(conn, name=name, country=r["country"], domain=None, event_id=str(r["id"]))
        if how == "existing_account" and oid:
            out["events_linked"] += account_match.link_events(conn, oid, [name], now=now, since=since, via="discovery")
            continue
        if how != "new_candidate_pending_qualification" or not oid:
            _mark(conn, r["id"], how)
            out["review"] += 1
            continue
        conn.execute("UPDATE new_company_candidates SET origin='discovery', sector_group=%s, icp_note=%s, checks=%s WHERE organization_id=%s",
                     (group, f"Found on {now:%Y-%m-%d} through a proven {r['event_type'].replace('_', ' ')} finding. Not yet qualified.",
                      jb({"found_by_event": str(r["id"]), "found_at": now.isoformat(), "event_type": r["event_type"], "market_tier": r["tier"]}), oid))
        out["events_linked"] += account_match.link_events(conn, oid, [name], now=now, since=since, via="discovery")
        out["created"] += 1
        if out["created"] >= room:
            break
    return out


# ------------------------------------------------------------------------------------------------ qualification
def judge(c: dict[str, Any], *, has_signal: bool, now: datetime, min_staff: int) -> tuple[str, str | None, dict[str, Any]]:
    """('qualified' | 'rejected' | 'waiting', reason code, checks) for one pending candidate. Pure: reads the row only.
    The row: name, entity_type, company_ownership, segment, country_code, employees_estimate, facts_checked_at, created_at."""
    from ..icp import classify_segment, is_seller, market_fit
    from ..market import CORE, EUROPE, is_public_body
    from ..target_market import MIN_STAFF_ELSEWHERE, MIN_STAFF_EUROPE
    checks: dict[str, Any] = {"facts_checked": bool(c.get("facts_checked_at")), "signal": has_signal}
    age = (now - c["created_at"]).days if c.get("created_at") else 0
    if c.get("entity_type") == "public_body" or is_public_body(c.get("name")):
        return "rejected", "public_body", checks
    if c.get("company_ownership") == "state_owned":
        return "rejected", "state_owned", checks
    seg = (c.get("segment") or "").strip()
    seg = "" if seg.casefold() in {"unknown", "unclassified", "n/a"} else seg
    if is_seller(seg, c.get("name")):
        return "rejected", "seller", checks
    group = icp_group(c.get("name"), segment=seg or None, sure_only=True)
    checks["sector"] = group
    checks["sector_basis"] = "facts" if seg else "name"
    if seg and not group:
        return "rejected", "not_icp", checks
    country = (c.get("country_code") or "").upper() or None
    checks["country"] = country
    employees = c.get("employees_estimate")
    checks["employees"] = employees
    if country and country not in (CORE | EUROPE | {"US"}) and not (employees and employees > MIN_STAFF_ELSEWHERE):
        return "rejected", "outside_markets", checks
    # the ICP size rule: more than 500 staff (scale-ups 500+, enterprises 1,000+, banks 5,000+ in the strategic lane); unknown is checked by a person
    if employees is not None and (employees < min_staff or employees <= MIN_STAFF_EUROPE):
        return "rejected", "too_small", checks
    if not c.get("facts_checked_at"):
        return "waiting", "waiting_for_facts", checks
    if not country:
        return ("rejected", "country_unknown", checks) if age >= WAIT_DAYS else ("waiting", "country_unknown", checks)
    if not group:
        return ("rejected", "sector_unknown", checks) if age >= WAIT_DAYS else ("waiting", "sector_unknown", checks)
    hit = classify_segment(seg, employees=employees, country=country) if seg else None
    segment = hit[0] if hit else ("fs" if group in FINANCE_GROUPS else group)
    checks["icp_segment"] = segment
    market = market_fit(country, segment, hit[1] if hit else ("banking" if group == "banks" else None))
    checks["market"] = market
    if market != "core":
        # the US is a backup pool and the rest of Europe is outside the main markets: never qualified by itself, a person decides
        return "waiting", "backup_market" if market == "backup" else "outside_main_markets", checks
    if not has_signal:
        return ("rejected", "no_signal", checks) if age >= SIGNAL_WAIT_DAYS else ("waiting", "no_verified_signal", checks)
    return "qualified", None, checks


_VERIFIED_SIGNAL = ("EXISTS (SELECT 1 FROM signals s JOIN events e ON e.id=s.event_id WHERE s.organization_id=c.organization_id AND s.status='active' "
                    "AND s.verification_status='verified' AND s.rule_id NOT LIKE 'NEG-%%' AND e.verification_status='verified' "
                    "AND e.lifecycle_status='active' AND (s.expires_at IS NULL OR s.expires_at > now()))")


def _set_aside(conn: Conn, oid: str) -> None:
    """A rejected company leaves the lists; what was built on it (cards, programmes, open signals) is set aside, not deleted."""
    conn.execute("UPDATE opportunity_hypotheses SET state='superseded' WHERE organization_id=%s AND state<>'superseded'", (oid,))
    conn.execute("UPDATE initiatives SET status='superseded' WHERE owner_org_id=%s AND status='active'", (oid,))
    conn.execute("UPDATE signals SET status='expired' WHERE organization_id=%s AND status='active'", (oid,))


def qualify_candidates(conn: Conn, *, now: datetime | None = None, limit: int = 200, limits: Limits | None = None) -> dict[str, int]:
    """Qualifies or rejects the pending candidates the platform found (never one a person added: that is the person's decision)."""
    from ..audit import audit
    now = now or datetime.now(timezone.utc)
    limits = limits or Limits.from_env()
    rows = qa(conn, f"""SELECT c.organization_id::text AS oid, c.created_at, c.checks, o.display_name AS name, o.entity_type, o.company_ownership,
                               o.segment, o.country_code, o.employees_estimate, o.facts_checked_at, {_VERIFIED_SIGNAL} AS has_signal
                        FROM new_company_candidates c JOIN organizations o ON o.id=c.organization_id
                        WHERE c.status='pending_qualification' AND c.origin='discovery'
                        ORDER BY c.created_at LIMIT %s""", (limit,))      # noqa: S608
    out = {"qualified": 0, "rejected": 0, "waiting": 0}
    for r in rows:
        verdict, reason, checks = judge(r, has_signal=bool(r["has_signal"]), now=now, min_staff=limits.min_staff)
        merged = {**(r["checks"] or {}), **checks, "judged_at": now.isoformat()}
        out[verdict] += 1
        if verdict == "waiting":
            conn.execute("UPDATE new_company_candidates SET reason=%s, checks=%s WHERE organization_id=%s", (reason, jb(merged), r["oid"]))
            continue
        if verdict == "qualified":
            note = (f"Qualified automatically on {now:%Y-%m-%d}: {checks.get('sector')} in {checks.get('country')}, "
                    f"{'size unknown' if checks.get('employees') is None else str(checks['employees']) + ' staff'}, with a verified signal.")
        else:
            note = f"Rejected automatically on {now:%Y-%m-%d}: {REASONS.get(reason or '', reason)}."
        conn.execute("UPDATE new_company_candidates SET status=%s, reason=%s, checks=%s, icp_note=%s, decided_at=%s, decided_by=%s WHERE organization_id=%s",
                     ("qualified" if verdict == "qualified" else "rejected", reason, jb(merged), note, now, ACTOR, r["oid"]))
        if verdict == "rejected":
            _set_aside(conn, r["oid"])
        else:
            from ..sources.scan_rotation import queue_new_company
            queue_new_company(conn, str(r["oid"]))    # now a target account: find and watch its careers page, newsroom, blog and job boards
        audit(conn, actor=ACTOR, operation=f"candidate_{verdict}", record_type="organization", record_id=r["oid"], detail={"reason": reason, "checks": checks})
    return out


def reclassify_candidates(conn: Conn, limit: int = 300) -> dict[str, int]:
    """Re-run the quality gate over candidates the platform created (never over companies a person added). Failures are rejected with the reason, public bodies move
    to the public-sector lane, and anything built on them (cards, programmes, open signals) is set aside, not deleted."""
    from ..market import candidate_ok, is_public_body
    rows = qa(conn, "SELECT c.organization_id AS oid, o.display_name AS name, e.attrs->>'role_of_subject' AS role, coalesce(e.event_type,'') AS et FROM new_company_candidates c "
                    "JOIN organizations o ON o.id=c.organization_id LEFT JOIN events e ON e.id=c.discovered_via_event_id "
                    "WHERE c.status='pending_qualification' AND c.origin='discovery' AND coalesce(c.icp_note,'') NOT LIKE 'Added by%%' ORDER BY c.created_at LIMIT %s", (limit,))
    rejected = 0
    for r in rows:
        ok, why = candidate_ok(r["name"], role=r["role"], via_tender=r["et"].startswith("procurement"), strict=False)
        if ok:
            continue
        oid = str(r["oid"])
        conn.execute("UPDATE new_company_candidates SET status='rejected', reason='quality_gate', decided_at=now(), decided_by=%s, icp_note=%s WHERE organization_id=%s",
                     (ACTOR, f"Rejected by the quality gate: {why}.", oid))
        if is_public_body(r["name"]):
            conn.execute("UPDATE organizations SET entity_type='public_body' WHERE id=%s", (oid,))
        _set_aside(conn, oid)
        rejected += 1
    return {"candidates_rejected": rejected}


def discovered_sql(alias: str = "o", days: int = 30) -> str:
    """A company the platform found in the news in the last `days` days and has not rejected (the "New" mark on Buying signals)."""
    return (f"EXISTS (SELECT 1 FROM new_company_candidates nd WHERE nd.organization_id={alias}.id AND nd.origin='discovery' "
            f"AND nd.status <> 'rejected' AND nd.created_at > now() - make_interval(days => {int(days)}))")
