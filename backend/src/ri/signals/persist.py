"""Rule version sync + signal/negative persistence (spec 03 §6.7-§6.9, §9, §13)."""
from __future__ import annotations

import copy
from datetime import datetime, timezone
from typing import Any

from ..db import Conn, jb, q1, qa
from ..events.origin import independent_group_count
from .engine import UNDATED_OK, UNDATED_OK_PREFIXES, EvalEvent, evaluate, gate, load_rules

LEGACY_FIELDS = ("grp", "signal", "strength", "fresh_for_days", "window_note", "how_to_spot", "who_to_contact",
                 "check_it_is_real", "pairs_best_with", "stop_effect")


def sync_rule_versions(conn: Conn, rules: list[dict[str, Any]] | None = None) -> dict[str, int]:
    """Every legacy ID gets a version row; only rules with validated detectors are active. Never activates silently:
    activation requires fixture coverage (checked by tests/CI and by `assert_fixture_coverage`). The extension rules
    (rules/signal_extensions.csv, ri.signals.baseline.import_extensions) are stored first, so they get their version rows too."""
    from .baseline import import_extensions
    import_extensions(conn)
    rules = rules if rules is not None else load_rules()
    by_id = {r["id"]: r for r in rules}
    n_active = n_inactive = 0
    for leg in qa(conn, "SELECT * FROM legacy_signals ORDER BY ordinal"):
        r = by_id.get(leg["id"])
        if r:
            conn.execute("INSERT INTO signal_rule_versions(rule_id, version, status, definition, changelog) VALUES (%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING",
                         (leg["id"], r["version"], r["status"], jb(r), "validated detector"))
            if r["status"] == "active":          # a new version replaces the one before it: an event is judged by one version of a rule, not two
                conn.execute("UPDATE signal_rule_versions SET status='retired' WHERE rule_id=%s AND version<>%s AND status='active'", (leg["id"], r["version"]))
            n_active += r["status"] == "active"
        else:
            conn.execute("INSERT INTO signal_rule_versions(rule_id, version, status, definition, changelog) VALUES (%s,'0.0.0','defined_not_activated',%s,%s) ON CONFLICT DO NOTHING",
                         (leg["id"], jb({"legacy": {k: leg[k] for k in LEGACY_FIELDS}}), "imported from original tracker; no detector"))
            n_inactive += 1
    return {"active": n_active, "defined_not_activated": n_inactive}


_RULES: dict[str, list[dict[str, Any]]] = {}       # the active rule set by its fingerprint (one entry: the rules change only on a release)


def active_rules(conn: Conn) -> list[dict[str, Any]]:
    """The active rule definitions, in rule order. Every event is judged by all of them, so instead of reading every definition (about 13 KB)
    for each event, the database answers a 32-character fingerprint of the active set and the definitions are read again only when it changes."""
    h = q1(conn, "SELECT md5(coalesce(string_agg(rule_id || '@' || version || ':' || md5(definition::text), ',' ORDER BY rule_id, version), '')) AS h "
                 "FROM signal_rule_versions WHERE status='active'")["h"]  # type: ignore[index]
    rules = _RULES.get(h)
    if rules is None:
        rules = [r["definition"] for r in qa(conn, "SELECT definition FROM signal_rule_versions WHERE status='active' ORDER BY rule_id")]
        _RULES.clear()
        _RULES[h] = rules
    return copy.deepcopy(rules)


def to_eval(conn: Conn, ev: dict[str, Any]) -> EvalEvent:
    others = [str(o.get("role", "")).lower() for o in (ev["other_entity_roles"] or [])]
    attrs = dict(ev["attrs"] or {})
    return EvalEvent(event_type=ev["event_type"], attrs=attrs, summary=ev["summary"], pub_at=ev["pub_at"], event_at=ev["event_at"],
                     verification_status=ev["verification_status"], subject_org_id=str(ev["subject_org_id"]) if ev["subject_org_id"] else None,
                     source_tier=attrs.get("source_tier"), other_roles=others, independent_groups=max(independent_group_count(conn, str(ev["id"])), 1),
                     id=str(ev["id"]))


def _cluster_count(conn: Conn, rule: dict[str, Any], ev: dict[str, Any], now: datetime) -> int:
    """How many events of the rule's types the account has in the cluster window. `group_by` without `team` counts across teams;
    `count_matching: true` counts only the events that pass the rule's own match and exclusions (CAP-04: ads in our stacks, not every ad)."""
    c = rule["cluster"]
    by_team = "team" in (c.get("group_by") or ["subject_org_id", "team"])
    where = ("e.event_type = ANY(%s) AND e.verification_status='verified' AND e.subject_org_id IS NOT DISTINCT FROM %s "
             + ("AND coalesce(e.attrs->>'team','') = coalesce(%s,'') " if by_team else "")
             + "AND coalesce(e.event_at, e.pub_at) >= %s - make_interval(days => %s) AND coalesce(e.event_at, e.pub_at) <= coalesce(%s, now()) AND e.lifecycle_status='active'")
    args = [rule["required_event_types"], ev["subject_org_id"], *([(ev["attrs"] or {}).get("team") or ""] if by_team else []), now, c["window_days"],
            ev["event_at"] or ev["pub_at"]]
    if not c.get("count_matching"):
        return q1(conn, f"SELECT count(*) n FROM events e WHERE {where}", args)["n"]  # type: ignore[index]   # noqa: S608
    from .engine import eval_node
    n = 0
    for r in qa(conn, f"SELECT e.event_type, e.attrs, e.summary FROM events e WHERE {where}", args):        # noqa: S608
        cand = EvalEvent(event_type=r["event_type"], attrs=dict(r["attrs"] or {}), summary=r["summary"] or "")
        if eval_node(cand, rule["match"], now) and not any(eval_node(cand, x, now) for x in rule.get("exclusions", [])):
            n += 1
    return n


def evaluate_event(conn: Conn, event_id: str, now: datetime | None = None, *, only: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """Judge one event by every active rule (or by the rules in ``only``). Idempotent: a signal exists once per event, rule and version."""
    now = now or datetime.now(timezone.utc)
    ev = q1(conn, "SELECT * FROM events WHERE id=%s", (event_id,))
    assert ev
    eev = to_eval(conn, ev)
    claim_ids = [r["claim_id"] for r in qa(conn, "SELECT claim_id FROM event_claims WHERE event_id=%s", (event_id,))]
    groups = [g for g in {ev["independent_origin_group"]} if g]
    out: dict[str, Any] = {"signals": [], "negatives": [], "trace": {}}
    for rule in (only if only is not None else active_rules(conn)):
        cc = _cluster_count(conn, rule, ev, now) if rule["kind"] == "cluster" and rule["required_event_types"] and ev["event_type"] in rule["required_event_types"] else None
        m, trace = evaluate(rule, eev, now, cluster_count=cc)
        out["trace"][rule["id"]] = trace
        if m is None:
            if trace == "awaiting_first_party_confirmation" and _queue_confirmation(conn, rule, eev, ev, now):
                out["confirmation_queued"] = True
            continue
        if m.kind == "signal":
            neg_ids = [n["rule_id"] for n in qa(conn, "SELECT rule_id FROM negative_findings WHERE scope_type='account' AND scope_id=%s AND status='active'",
                                                  (str(ev["subject_org_id"]),))] if ev["subject_org_id"] else []
            row = conn.execute(
                "INSERT INTO signals(event_id, rule_id, rule_version, organization_id, strength, demand_tier, verification_status, effective_from, expires_at, "
                "negative_rule_ids, evidence_claim_ids, independent_origin_groups, reason_code, summary_is_inference, commercial_questions) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (event_id, rule_id, rule_version) DO NOTHING RETURNING id",
                (event_id, m.rule_id, m.version, ev["subject_org_id"], m.strength, m.demand_tier, ev["verification_status"], m.effective_from, m.expires_at,
                 neg_ids, claim_ids, groups, m.reason_code, m.summary_is_inference, jb(m.commercial_questions))).fetchone()
            if row:
                out["signals"].append(str(row["id"]))
        else:
            neg = m.negative or {}
            scope_type = neg["scope_type"]
            org = str(ev["subject_org_id"]) if ev["subject_org_id"] else None
            if org is None:
                out["trace"][rule["id"]] = "negative_entity_unresolved"      # never attach a block to an unknown account
                continue
            scope_id = org if scope_type == "account" else f"{org}:{neg.get('scope_suffix', 'direct')}"
            row = conn.execute(
                "INSERT INTO negative_findings(rule_id, rule_version, scope_type, scope_id, kind, effect, event_id, starts_at, expires_at, detail) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (rule_id, scope_type, scope_id, event_id) DO NOTHING RETURNING id",
                (m.rule_id, m.version, scope_type, scope_id, neg["kind"], neg["effect"], event_id, m.effective_from, m.expires_at,
                 jb({"reason_code": m.reason_code}))).fetchone()
            if row:
                out["negatives"].append(str(row["id"]))
                for prefix in neg.get("expire_related", []):     # NEG-06: expire related PRG/CAP signals now; positives are KEPT, only their status changes
                    dom = (ev["attrs"] or {}).get("programme_domain")
                    conn.execute(
                        "UPDATE signals s SET status='expired' WHERE s.organization_id=%s AND s.status='active' AND s.rule_id LIKE %s AND "
                        "(%s::text IS NULL OR EXISTS (SELECT 1 FROM events e2 WHERE e2.id=s.event_id AND coalesce(e2.attrs->>'programme_domain', %s) = %s))",
                        (org, f"{prefix}-%", dom, dom, dom))
    return out


def _queue_confirmation(conn: Conn, rule: dict[str, Any], eev: EvalEvent, ev: dict[str, Any], now: datetime) -> bool:
    """A press event that would fire this rule if its claim were on the company's own site or an official page: queue the check that looks
    for it (events.confirm, job ``confirm_event``). Only for a verified event about one of our accounts, once per event."""
    if not ev["subject_org_id"] or ev["verification_status"] != "verified" or (ev["attrs"] or {}).get("confirm_checked"):
        return False
    probe = copy.copy(eev)
    probe.attrs = {**eev.attrs, "confirmed_url": "pending"}
    if evaluate(rule, probe, now)[0] is None:
        return False
    from ..jobs.queue import enqueue
    enqueue(conn, "confirm_event", {"event_id": str(ev["id"])}, idempotency_key=f"confirm-event:{ev['id']}", max_attempts=2, correlation_id="confirm-event")
    return True


def sweep_expiry(conn: Conn, now: datetime | None = None) -> dict[str, int]:
    now = now or datetime.now(timezone.utc)
    s = conn.execute("UPDATE signals SET status='expired' WHERE status='active' AND expires_at IS NOT NULL AND expires_at <= %s", (now,)).rowcount
    n = conn.execute("UPDATE negative_findings SET status='expired' WHERE status='active' AND expires_at IS NOT NULL AND expires_at <= %s", (now,)).rowcount
    return {"signals_expired": s, "negatives_expired": n}


def expire_on_job_closed(conn: Conn, job_event_id: str) -> int:
    """Job signals end on vacancy closure (spec 03 §8)."""
    ev = q1(conn, "SELECT attrs FROM events WHERE id=%s AND event_type='job_closed'", (job_event_id,))
    if not ev:
        return 0
    a = ev["attrs"]
    return conn.execute(
        "UPDATE signals s SET status='expired' FROM events e WHERE e.id=s.event_id AND s.status='active' AND s.rule_id IN ('CAP-02','CAP-03','CAP-05','CAP-06','SRC-10') "
        "AND e.attrs->>'provider'=%s AND e.attrs->>'board'=%s AND e.attrs->>'job_id'=%s", (a.get("provider"), a.get("board"), a.get("job_id"))).rowcount


def assert_fixture_coverage(fixtures: list[dict[str, Any]], rules: list[dict[str, Any]]) -> dict[str, dict[str, int]]:
    """Release gate (spec 03 §12): an active rule needs >=3 positive, >=3 negative, >=2 ambiguous, >=1 expiry fixtures."""
    from .engine import MIN_FIXTURES
    counts: dict[str, dict[str, int]] = {}
    for f in fixtures:
        counts.setdefault(f["rule"], {}).setdefault(f["kind"], 0)
        counts[f["rule"]][f["kind"]] += 1
    gaps = {}
    for r in rules:
        if r["status"] != "active":
            continue
        have = counts.get(r["id"], {})
        short = {k: need - have.get(k, 0) for k, need in MIN_FIXTURES.items() if have.get(k, 0) < need}
        if short:
            gaps[r["id"]] = short
    if gaps:
        raise AssertionError(f"active rules lack required fixtures: {gaps}")
    return counts


def backfill_new_rules(conn: Conn, now: datetime | None = None, limit: int = 300) -> dict[str, int]:
    """Events stored before a rule became active are judged by that rule once (a rule with ``backfill_days`` in its definition, looking that
    many days back). Only that rule is applied, so the others are not re-run. Each event is marked in attrs.rules_judged with the rule and
    version, so it is judged once per version. The scheduler lane ``new_rules_backfilled`` runs it hourly, again at once while work is left."""
    now = now or datetime.now(timezone.utc)
    judged = made = 0
    more = False
    for v in qa(conn, "SELECT rule_id, version, definition, created_at FROM signal_rule_versions WHERE status='active' AND definition ? 'backfill_days' ORDER BY rule_id"):
        rule = v["definition"]
        mark = f"{v['rule_id']}@{v['version']}"
        rows = qa(conn, "SELECT e.id FROM events e WHERE e.event_type = ANY(%s) AND e.first_observed_at < %s "
                        "AND coalesce(e.event_at, e.pub_at, e.first_observed_at) > %s - make_interval(days => %s) "
                        "AND NOT coalesce(e.attrs->'rules_judged', '[]'::jsonb) ? %s ORDER BY e.first_observed_at DESC LIMIT %s",
                  (rule["required_event_types"], v["created_at"], now, int(rule["backfill_days"]), mark, limit - judged))
        for r in rows:
            made += len(evaluate_event(conn, str(r["id"]), now, only=[rule])["signals"])
            conn.execute("UPDATE events SET attrs = jsonb_set(attrs, '{rules_judged}', coalesce(attrs->'rules_judged', '[]'::jsonb) || to_jsonb(%s::text)) WHERE id=%s",
                         (mark, r["id"]))
            judged += 1
        if judged >= limit:
            more = True
            break
    return {"events_judged": judged, "signals_made": made, "more": int(more)}


# job events given their market in one run of the clean-up step
STAMP_BATCH = 5000
# what a newer version of a rule may say about a signal of an older one, for it to be superseded: the rule no longer matches the event
_REJUDGE_TRACES = {"positive_pattern_not_matched", "excluded", "event_date_unknown", "no_fit"}


def _row_event(r: dict[str, Any]) -> EvalEvent:
    attrs = dict(r["attrs"] or {})
    return EvalEvent(event_type=r["event_type"], attrs=attrs, summary=r["summary"] or "", pub_at=r["pub_at"], event_at=r["event_at"],
                     verification_status=r["verification_status"], subject_org_id=str(r["subject_org_id"]) if r["subject_org_id"] else None,
                     source_tier=attrs.get("source_tier"), other_roles=[str(o.get("role", "")).lower() for o in (r["other_entity_roles"] or [])],
                     id=str(r["event_id"]))


def _supersede(conn: Conn, r: dict[str, Any], trace: str, by: str | None) -> None:
    conn.execute("UPDATE signals SET status='superseded' WHERE id=%s AND status='active'", (r["id"],))
    conn.execute("INSERT INTO audit_events(actor, operation, record_type, record_id, detail) VALUES ('scheduler','signal_superseded','signal',%s,%s)",
                 (str(r["id"]), jb({"rule_id": r["rule_id"], "rule_version": r["rule_version"], "trace": trace, "judged_by": by,
                                    "event_id": str(r["event_id"])})))


def recheck_active(conn: Conn, now: datetime | None = None, limit: int = 500) -> dict[str, int]:
    """Active signals made before today's checks existed are judged by them, and those the checks would not make now are superseded
    (kept, with an ``audit_events`` row ``signal_superseded`` naming the reason; never deleted). Two passes:
      * the gate every buying signal passes (``engine.gate``): news with no date of its own, and events the fit check found no work in.
        The fit check often answers after the signal was made, so this also catches a "none" that arrives later;
      * rules marked ``recheck_older_versions``: a signal of an earlier version is judged by the active version, and superseded when that
        version would not match the event (a signal it still matches is left as it is). The event is then marked in attrs.rules_judged
        with the rule and version (as ``backfill_new_rules`` does), so it is judged once per version. A cluster signal (CAP-01, CAP-04) is
        judged on the ad that completed its cluster, as if the cluster were still complete: it is superseded only when that ad itself no
        longer counts (outside our markets, not engineering we could fill). Its other ads are not counted again, since some have closed since.
    Job events are first given their market by today's place lists (``hiring.stamp_job_market``). When an event's market moves (a place
    list was corrected), every live signal on it of a rule marked ``recheck_older_versions`` is judged by the active version, whatever
    version made it, and superseded the same way.
    Only candidates are read (by SQL), so a run with nothing to do is a few small queries. The scheduler lane ``signals_rechecked`` runs it
    daily, again at once while work is left (``more``)."""
    from .hiring import stamp_job_market
    now = now or datetime.now(timezone.utc)
    stamped, moved = stamp_job_market(conn, limit=STAMP_BATCH)
    cols = ("s.id, s.rule_id, s.rule_version, s.event_id, e.event_type, e.attrs, e.summary, e.pub_at, e.event_at, e.verification_status, "
            "e.subject_org_id, e.other_entity_roles")
    gated = rejudged = 0
    exempt = list(UNDATED_OK)
    prefixes = [f"{p}%" for p in UNDATED_OK_PREFIXES]
    for r in qa(conn, f"SELECT {cols} FROM signals s JOIN events e ON e.id=s.event_id WHERE s.status='active' AND ("     # noqa: S608 - fixed SQL
                      "(e.event_at IS NULL AND e.pub_at IS NULL AND NOT e.event_type = ANY(%s) AND NOT e.event_type LIKE ANY(%s)) "
                      "OR e.attrs #>> '{fit,level}' = 'none') ORDER BY s.created_at LIMIT %s", (exempt, prefixes, limit)):
        trace = gate(_row_event(r))
        if trace:
            _supersede(conn, r, trace, None)
            gated += 1
    more = gated >= limit or stamped >= STAMP_BATCH
    rechecked = qa(conn, "SELECT rule_id, version, definition FROM signal_rule_versions WHERE status='active' AND definition ? 'recheck_older_versions' "
                         "AND (definition->>'recheck_older_versions')::boolean ORDER BY rule_id")
    if moved:
        current = {v["rule_id"]: v for v in rechecked if v["definition"]["kind"] in ("signal", "cluster")}
        for r in qa(conn, f"SELECT {cols} FROM signals s JOIN events e ON e.id=s.event_id WHERE s.status='active' AND s.event_id = ANY(%s::uuid[]) "  # noqa: S608
                          "ORDER BY s.created_at", (moved,)):
            v = current.get(r["rule_id"])
            if v is None:
                continue
            rule = v["definition"]
            m, trace = evaluate(rule, _row_event(r), now, cluster_count=rule["cluster"]["min_count"] if rule["kind"] == "cluster" else None)
            if m is None and trace in _REJUDGE_TRACES:
                _supersede(conn, r, trace, f"{v['rule_id']}@{v['version']}")
                rejudged += 1
    judged = 0
    for v in rechecked:
        rule = v["definition"]
        if rule["kind"] not in ("signal", "cluster"):
            continue
        complete = rule["cluster"]["min_count"] if rule["kind"] == "cluster" else None
        mark = f"{v['rule_id']}@{v['version']}"
        rows = qa(conn, f"SELECT {cols} FROM signals s JOIN events e ON e.id=s.event_id WHERE s.status='active' AND s.rule_id=%s "   # noqa: S608
                        "AND s.rule_version<>%s AND NOT coalesce(e.attrs->'rules_judged', '[]'::jsonb) ? %s ORDER BY s.created_at LIMIT %s",
                  (v["rule_id"], v["version"], mark, limit - judged))
        for r in rows:
            m, trace = evaluate(rule, _row_event(r), now, cluster_count=complete)
            if m is None and trace in _REJUDGE_TRACES:
                _supersede(conn, r, trace, mark)
                rejudged += 1
            conn.execute("UPDATE events SET attrs = jsonb_set(attrs, '{rules_judged}', coalesce(attrs->'rules_judged', '[]'::jsonb) || to_jsonb(%s::text)) "
                         "WHERE id=%s AND NOT coalesce(attrs->'rules_judged', '[]'::jsonb) ? %s", (mark, r["event_id"], mark))
            judged += 1
        if judged >= limit:
            more = True
            break
    return {"signals_superseded_gate": gated, "signals_superseded_rejudged": rejudged, "older_versions_judged": judged,
            "job_markets_stamped": stamped, "job_markets_moved": len(moved), "more": int(more)}


def _date_windows(node: dict[str, Any]) -> list[tuple[str, int, int]]:
    """The (field, first day, last day) of every ``days_since_in`` test in a rule's match."""
    if "all" in node or "any" in node:
        return [w for n in node.get("all", node.get("any", [])) for w in _date_windows(n)]
    if "not" in node:
        return []
    return [(node["attr"], int(node["days_since_in"][0]), int(node["days_since_in"][1]))] if "days_since_in" in node else []


def judge_date_windows(conn: Conn, now: datetime | None = None, limit: int = 300) -> dict[str, int]:
    """Findings whose rule only counts from a later day are judged again on the day they enter the window. MAN-01 counts a new technology
    leader from day 30 in the role, but Companies House (and the news) report the appointment within days, when the rule still says no; an
    event is judged once, so without this the signal would never appear. Only events of the rule's types with no signal for it, whose date
    field is inside the window today, are judged, by that rule alone; each is marked in attrs.rules_judged (``<rule>@<version>:window``) so it
    is judged once. The scheduler lane ``date_windows`` runs it daily."""
    now = now or datetime.now(timezone.utc)
    judged = made = 0
    for v in qa(conn, "SELECT rule_id, version, definition FROM signal_rule_versions WHERE status='active' ORDER BY rule_id"):
        rule = v["definition"]
        if rule.get("kind") != "signal" or not rule.get("required_event_types"):
            continue
        mark = f"{v['rule_id']}@{v['version']}:window"
        for field_name, lo, hi in _date_windows(rule.get("match") or {}):
            if lo <= 0:                # a window open from day 0 was already judged when the event was made (SRC-08, SRC-09)
                continue
            rows = qa(conn, """
                SELECT e.id FROM events e
                WHERE e.event_type = ANY(%s) AND e.lifecycle_status='active'
                  AND CASE WHEN left(e.attrs->>%s, 10) ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$' THEN left(e.attrs->>%s, 10)::date END
                      BETWEEN %s::date - %s AND %s::date - %s
                  AND NOT EXISTS (SELECT 1 FROM signals s WHERE s.event_id=e.id AND s.rule_id=%s AND s.rule_version=%s)
                  AND NOT coalesce(e.attrs->'rules_judged', '[]'::jsonb) ? %s
                ORDER BY e.first_observed_at LIMIT %s""",
                      (rule["required_event_types"], field_name, field_name, now.date(), hi, now.date(), lo, v["rule_id"], v["version"], mark, limit - judged))
            for r in rows:
                made += len(evaluate_event(conn, str(r["id"]), now, only=[rule])["signals"])
                conn.execute("UPDATE events SET attrs = jsonb_set(attrs, '{rules_judged}', coalesce(attrs->'rules_judged', '[]'::jsonb) || to_jsonb(%s::text)) WHERE id=%s",
                             (mark, r["id"]))
                judged += 1
            if judged >= limit:
                return {"events_judged": judged, "signals_made": made, "more": 1}
    return {"events_judged": judged, "signals_made": made, "more": 0}
