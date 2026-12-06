"""Pilot board with the graduation gate (build 4 of docs/plans/playbooks-into-the-platform-2026-12-05.md; gate from v2 section 8).

A pilot is registered before it starts: hypothesis, play, channel, linked lemlist campaigns, the pool (accounts and named people), the gate
and the stop rule. Its figures count people, not events, the way campaign_results does, and opens never count:

  * contacted: a person sent an email in a linked lemlist campaign since the start, or a pool person we emailed from a connected mailbox;
  * positive: lemlist's interested flag, or a reply a person (later the reply sorter) labelled "interested" (reply_labels);
  * opt-outs, bounces: lemlist's unsubscribed and bounced events in the linked campaigns;
  * spam complaints: any lemlist event that names spam, plus the count recorded by hand (lemlist does not report complaints);
  * meetings held: a meeting from a connected calendar or Bluedot (contact_interactions) or a Pipedrive meeting marked done, with a
    contacted person after their first email; one per person per day, so the same meeting from both sources counts once;
  * days to the first reply: the median, over people who replied, from their first email.

The gate (v2 8): after at least 100 people or 6 weeks, whichever comes later, positive replies at 2% or more of people contacted, positive
replies at or above opt-outs, at least one meeting held, bounces under 2% and no spam complaint. A pilot "judged on meetings" (card 8,
champion moved, about 30 people) has no people minimum and passes on meetings held. Until the minimum is reached an item reads "not yet";
a spam complaint fails at once. Each Monday a frozen row keeps the figures and the gate as they stood at 00:00 UTC.
"""
from __future__ import annotations

import json
import statistics
from datetime import date, datetime, time, timedelta, timezone
from typing import Any

from .campaign_results import INTERESTED, REPLIED, UNSUB
from .db import Conn, q1, qa

DEFAULT_GATE: dict[str, dict[str, Any]] = {
    "rates": {"min_people": 100, "min_weeks": 6, "positive_rate": 0.02, "positive_at_least_optouts": True, "min_meetings": 1,
              "max_bounce_rate": 0.02, "max_spam": 0},
    "meetings": {"min_people": 0, "min_weeks": 6, "min_meetings": 2, "max_bounce_rate": 0.02, "max_spam": 0},
}
GATE_KEYS = {"min_people": int, "min_weeks": int, "positive_rate": float, "positive_at_least_optouts": bool, "min_meetings": int,
             "max_bounce_rate": float, "max_spam": int}
VERDICTS = {"graduate": "Graduate", "rewrite": "Rewrite once", "drop": "Drop"}
CHANNELS = ("email", "linkedin", "phone", "mixed")
MAX_WEEKS = 26          # weekly rows stop after half a year


def gate_of(gate_type: str, given: dict[str, Any] | None) -> dict[str, Any]:
    """The pilot's gate: the defaults for its type, with any thresholds the registration set (only known keys, of the right type)."""
    out = dict(DEFAULT_GATE[gate_type])
    for k, v in (given or {}).items():
        if k in GATE_KEYS and k in out and v is not None:
            out[k] = GATE_KEYS[k](v)
    return out


def _start(p: dict[str, Any]) -> datetime:
    return datetime.combine(p["starts_on"], time(0), tzinfo=timezone.utc)


def pool_people(conn: Conn, p: dict[str, Any]) -> list[str]:
    rows = qa(conn, """
        SELECT person_id::text AS pid FROM pilot_people WHERE pilot_id = %s
        UNION
        SELECT e.person_id::text FROM employment e JOIN people pe ON pe.id = e.person_id AND pe.erased_at IS NULL
        WHERE e.organization_id = ANY(%s::uuid[]) AND e.valid_to IS NULL""", (p["id"], list(p.get("pool_org_ids") or [])))
    return [r["pid"] for r in rows]


def figures(conn: Conn, p: dict[str, Any], as_of: datetime) -> dict[str, Any]:
    """The pilot's figures from its start up to `as_of` (people, not events)."""
    start = _start(p)
    if as_of <= start:
        return _empty()
    camps = list(p.get("lemlist_campaign_ids") or [])
    pool = pool_people(conn, p)
    ev = qa(conn, """
        SELECT a.id, lower(a.email) AS email, coalesce(a.person_id, pm.id)::text AS pid, a.type, a.happened_at
        FROM lemlist_activities a
        LEFT JOIN LATERAL (SELECT pe.id FROM people pe WHERE a.person_id IS NULL AND lower(pe.work_email) = lower(a.email) LIMIT 1) pm ON true
        WHERE a.campaign_id = ANY(%s) AND a.happened_at >= %s AND a.happened_at < %s""", (camps, start, as_of)) if camps else []
    key_of_email = {e["email"]: e["pid"] for e in ev if e["pid"]}

    def key(pid: str | None, email: str | None) -> str:
        pid = pid or key_of_email.get(email or "")
        return pid or f"email:{email}"

    first: dict[str, datetime] = {}
    reply: dict[str, datetime] = {}
    positive: set[str] = set()
    optout: set[str] = set()
    bounced: set[str] = set()
    spam = 0
    for e in ev:
        k, t, ty = key(e["pid"], e["email"]), e["happened_at"], e["type"]
        if ty == "emailsSent":
            first[k] = min(first.get(k, t), t)
        elif ty in REPLIED or ty in INTERESTED:
            reply[k] = min(reply.get(k, t), t)
            if ty in INTERESTED:
                positive.add(k)
        elif ty in UNSUB:
            optout.add(k)
        elif ty == "emailsBounced":
            bounced.add(k)
        if "spam" in (ty or "").lower():
            spam += 1
    # pool people emailed from a connected mailbox (a pilot run by hand), and what they wrote back
    if pool:
        for r in qa(conn, """
                SELECT ci.person_id::text AS pid, ci.direction, ci.occurred_at AS t FROM contact_interactions ci
                WHERE ci.person_id = ANY(%s::uuid[]) AND ci.channel = 'email' AND ci.occurred_at >= %s AND ci.occurred_at < %s""",
                (pool, start, as_of)):
            if r["direction"] in ("out", "both"):
                first[r["pid"]] = min(first.get(r["pid"], r["t"]), r["t"])
        for r in qa(conn, """
                SELECT ci.person_id::text AS pid, min(ci.occurred_at) AS t FROM contact_interactions ci
                WHERE ci.person_id = ANY(%s::uuid[]) AND ci.channel = 'email' AND ci.direction = 'in' AND ci.occurred_at >= %s AND ci.occurred_at < %s
                GROUP BY 1""", (pool, start, as_of)):
            if r["pid"] in first and r["t"] > first[r["pid"]]:
                reply[r["pid"]] = min(reply.get(r["pid"], r["t"]), r["t"])
    # replies a person (or the sorter) labelled "interested": in the linked campaigns, or from pool people
    ids = [e["id"] for e in ev if e["type"] not in ("emailsSent", "emailsOpened", "emailsClicked")]
    for r in qa(conn, """
            SELECT rl.label, a.person_id::text AS pid, lower(a.email) AS email FROM reply_labels rl JOIN lemlist_activities a ON a.id = rl.activity_id
            WHERE (rl.activity_id = ANY(%s) OR (a.person_id = ANY(%s::uuid[]) AND a.happened_at >= %s)) AND a.happened_at < %s""",
            (ids, pool, start, as_of)):
        k = key(r["pid"], r["email"])
        if r["label"] == "interested" and k in first:
            positive.add(k)
        elif k in positive and r["label"] in ("no", "wrong_person", "out_of_office"):
            positive.discard(k)              # a person's label wins over lemlist's flag
    contacted = set(first)
    pids = [k for k in contacted if not k.startswith("email:")]
    met: set[tuple[str, date]] = set()
    if pids:
        for r in qa(conn, """
                SELECT ci.person_id::text AS pid, ci.occurred_at AS t FROM contact_interactions ci
                WHERE ci.person_id = ANY(%(p)s::uuid[]) AND ci.channel = 'meeting' AND ci.occurred_at >= %(s)s AND ci.occurred_at < %(a)s
                UNION ALL
                SELECT cp.person_id::text, coalesce(a.done_at, a.due_at) FROM crm_activities a JOIN crm_persons cp ON cp.crm_id = a.crm_person_id
                WHERE cp.person_id = ANY(%(p)s::uuid[]) AND a.done AND a.type = 'meeting'
                  AND coalesce(a.done_at, a.due_at) >= %(s)s AND coalesce(a.done_at, a.due_at) < %(a)s""",
                {"p": pids, "s": start, "a": as_of}):
            if r["t"] and r["t"] > first[r["pid"]]:
                met.add((r["pid"], r["t"].date()))
    spam += int(p.get("spam_complaints") or 0)
    days = [(reply[k] - first[k]).total_seconds() / 86400 for k in contacted if k in reply and reply[k] > first[k]]
    n = len(contacted)
    by_day = sorted(first[k] for k in contacted)
    return {"contacted": n, "positive": len(positive & contacted), "replied": len(set(reply) & contacted), "optouts": len(optout & contacted),
            "bounced": len(bounced & contacted), "spam": spam, "meetings": len(met),
            "median_days_to_reply": round(statistics.median(days), 1) if days else None,
            "positive_rate": len(positive & contacted) / n if n else None, "optout_rate": len(optout & contacted) / n if n else None,
            "bounce_rate": len(bounced & contacted) / n if n else None, "reply_rate": len(set(reply) & contacted) / n if n else None,
            "contacted_at": [t.isoformat() for t in by_day]}


def _empty() -> dict[str, Any]:
    return {"contacted": 0, "positive": 0, "replied": 0, "optouts": 0, "bounced": 0, "spam": 0, "meetings": 0, "median_days_to_reply": None,
            "positive_rate": None, "optout_rate": None, "bounce_rate": None, "reply_rate": None, "contacted_at": []}


def check(p: dict[str, Any], f: dict[str, Any], as_of: datetime) -> dict[str, Any]:
    """The gate checklist: each item ok, fail or not_yet; the date the minimum was reached; and the outcome."""
    g = gate_of(p["gate_type"], p.get("gate"))
    weeks_on = p["starts_on"] + timedelta(weeks=g["min_weeks"])
    people_on: date | None = p["starts_on"]
    if g["min_people"]:
        at = f.get("contacted_at") or []
        people_on = datetime.fromisoformat(at[g["min_people"] - 1]).date() if len(at) >= g["min_people"] else None
    today = as_of.date()
    reached_on = max(weeks_on, people_on) if people_on and weeks_on <= today else None
    reached = reached_on is not None

    def say(t: str, *a: Any) -> dict[str, Any]:
        """English text plus its template and values, so the screen can translate it (tr matches the template)."""
        return {"text": t.format(*a), "t": t, "a": [str(x) for x in a]}

    def item(key: str, label: dict, ok: bool | None, value: dict, *, early: bool = False, state: str | None = None) -> dict[str, Any]:
        """ok None means not measurable yet; `early` items count as soon as they pass (a meeting held cannot be undone)."""
        if state is None:
            state = "ok" if ok and (reached or early) else "fail" if (ok is False and reached) else "not_yet"
        return {"key": key, "label": label["text"], "value": value["text"], "state": state, "label_t": label, "value_t": value}

    def pct(x: float, places: int = 0) -> str:
        return f"{x * 100:.{places}f}%"

    n = f["contacted"]
    week = max(0, (today - p["starts_on"]).days // 7)
    items = [item("minimum", say("At least {} people or {} weeks, whichever comes later", g["min_people"], g["min_weeks"]) if g["min_people"]
                  else say("At least {} weeks", g["min_weeks"]), None, say("{} people, week {}", n, week), state="ok" if reached else "not_yet")]
    if p["gate_type"] == "rates":
        pr = f["positive_rate"]
        items.append(item("positive_rate", say("Positive replies at {} or more", pct(g["positive_rate"])), None if pr is None else pr >= g["positive_rate"],
                          say("–") if pr is None else say("{} of {} ({})", f["positive"], n, pct(pr, 1))))
        if g.get("positive_at_least_optouts", True):
            items.append(item("positive_vs_optouts", say("Positive replies at or above opt-outs"), f["positive"] >= f["optouts"] if n else None,
                              say("{} positive, {} opt-outs", f["positive"], f["optouts"])))
    items.append(item("meetings", say("At least {} meetings held", g["min_meetings"]) if g["min_meetings"] != 1 else say("At least 1 meeting held"),
                      f["meetings"] >= g["min_meetings"], say("{} held", f["meetings"]), early=True))
    br = f["bounce_rate"]
    items.append(item("bounces", say("Bounces under {}", pct(g["max_bounce_rate"])), None if br is None else br < g["max_bounce_rate"],
                      say("–") if br is None else say("{} of {} ({})", f["bounced"], n, pct(br, 1))))
    spam_ok = f["spam"] <= g["max_spam"]
    items.append(item("spam", say("No spam complaint") if not g["max_spam"] else say("At most {} spam complaints", g["max_spam"]), None,
                      say("{} recorded", f["spam"]), state="fail" if not spam_ok else "ok" if reached else "not_yet"))
    failed = any(i["state"] == "fail" for i in items)
    outcome = "passes" if reached and all(i["state"] == "ok" for i in items) else "fails" if failed else "not_yet"
    return {"items": items, "minimum_reached_on": reached_on.isoformat() if reached_on else None,
            "minimum_due_on": weeks_on.isoformat(), "outcome": outcome, "gate": g}


def mondays(p: dict[str, Any], now: datetime) -> list[date]:
    """The Mondays after the start (up to now, half a year, and the verdict) on which a weekly row is due."""
    first = p["starts_on"] + timedelta(days=7 - p["starts_on"].weekday())          # the first Monday after the start date
    last = now.date()
    if p.get("verdict_at"):
        last = min(last, p["verdict_at"].date() + timedelta(days=7 - p["verdict_at"].date().weekday()))   # the row of the week it was decided
    out, d = [], first
    while d <= last and len(out) < MAX_WEEKS:
        out.append(d)
        d += timedelta(days=7)
    return out


def snapshot_due(conn: Conn, now: datetime) -> list[dict[str, Any]]:
    """Writes every weekly row that is due and missing (each frozen at that Monday 00:00 UTC). Returns the rows written."""
    written = []
    for p in qa(conn, "SELECT * FROM pilots WHERE starts_on < %s", (now.date(),)):
        have = {r["week_of"] for r in qa(conn, "SELECT week_of FROM pilot_weeks WHERE pilot_id=%s", (p["id"],))}
        for d in mondays(p, now):
            if d in have:
                continue
            at = datetime.combine(d, time(0), tzinfo=timezone.utc)
            f = figures(conn, p, at)
            g = check(p, f, at)
            f.pop("contacted_at", None)
            r = q1(conn, "INSERT INTO pilot_weeks(pilot_id, week_of, figures, gate) VALUES (%s,%s,%s::jsonb,%s::jsonb) ON CONFLICT DO NOTHING RETURNING week_of",
                   (p["id"], d, json.dumps(f), json.dumps(g)))
            if r:
                written.append({"pilot": p["name"], "id": str(p["id"]), "week_of": d.isoformat(), "figures": f, "outcome": g["outcome"]})
    return written


def weekly_step(conn: Conn, now: datetime, *, slack: Any = None, base_url: str | None = None) -> dict[str, Any]:
    """Scheduler: the Monday rows; when a Slack webhook is set, one message with this week's rows."""
    rows = snapshot_due(conn, now)
    this_week = [r for r in rows if r["week_of"] == (now.date() - timedelta(days=now.weekday())).isoformat()]
    sent = 0
    if slack and this_week:
        lines = [f"*Pilots, week of {this_week[0]['week_of']}*"]
        for r in this_week:
            f = r["figures"]
            rate = f"{f['positive_rate']:.1%}" if f.get("positive_rate") is not None else "–"
            link = f" <{base_url.rstrip('/')}/pilots/{r['id']}|open>" if base_url else ""
            lines.append(f"• {r['pilot']}: {f['contacted']} contacted, {f['positive']} positive ({rate}), {f['optouts']} opt-outs, "
                         f"{f['meetings']} meetings held. Gate: {OUTCOME[r['outcome']]}.{link}")
        try:
            slack.send(None, "\n".join(lines))
            sent = 1
        except Exception:  # noqa: BLE001  (a Slack failure never stops the rows)
            sent = 0
    return {"pilot_weeks": len(rows), "pilot_slack": sent}


OUTCOME = {"passes": "passes", "fails": "fails", "not_yet": "not yet"}
