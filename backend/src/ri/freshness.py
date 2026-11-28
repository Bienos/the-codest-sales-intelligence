"""Freshness promises: how old each feed may get, who fixes it, and an alert when one breaks.

Each check reads a time the app already records (a heartbeat, a sync's last success, a finished source run, the newest finding) and
compares its age with a promise. Late is past the promise; failing is past three times the promise. An error the sync reported is shown
with the check but does not change its state by itself: one failed hour is retried the next, and only lasting silence alerts.
The scheduler evaluates them every tick (lane ``freshness``) and stores the state in freshness_state; Slack hears once when a feed
goes late or failing and once when it recovers. Sellers see the same states as dots with "as of" on Today and Forecast
(GET /api/data-trust); an outside uptime monitor can watch GET /healthz/freshness, which answers 503 when the scheduler or worker has
stopped, the one failure the app cannot report about itself.

Also here: failed jobs whose error was passing (network, rate limit, server error) are replayed by themselves, at most three times for
the same work in seven days (lane ``dead_letters_replayed``)."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from .db import Conn, jb, q1, qa

MIN = 60
HOUR = 3600
DAY = 86400


@dataclass(frozen=True)
class Check:
    key: str
    label: str                # what sellers recognise
    max_age_s: int            # the promise
    fix: str                  # what to do when it breaks
    owner: str                # who does it
    sellers: bool             # shown on the data trust strip
    critical: bool = False    # breaks /healthz/freshness


CHECKS: tuple[Check, ...] = (
    Check("scheduler", "Automatic tasks", 15 * MIN, "Render, ri-scheduler: open the latest runs and their logs; redeploy if it stopped.", "Administrator", False, True),
    Check("worker", "Background work", 20 * MIN, "Render, ri-worker: check it is running; restart or redeploy it.", "Administrator", False, True),
    Check("pipedrive", "Pipedrive deals", 2 * HOUR, "Forecast, Sync Pipedrive. If it fails, check PIPEDRIVE_API_TOKEN and PIPEDRIVE_DOMAIN on Render.", "Administrator", True),
    Check("pipedrive_activities", "Pipedrive calls and meetings", 2 * HOUR, "The hourly Pipedrive sync reports why the activities read failed (Administration, System health).", "Administrator", True),
    Check("lemlist", "Lemlist replies", 2 * HOUR, "Administration, Connected services: test Lemlist; check LEMLIST_API_KEY.", "Administrator", True),
    Check("tenders", "Public tenders", 36 * HOUR, "Administration, Sources & data, Data health: look at the tender sources that fail.", "Research analyst", True),
    Check("findings", "News and company findings", DAY, "Administration, Sources & data, Data health: sources failing or late; AI budget left.", "Research analyst", True),
    Check("failed_jobs", "Failed background work", DAY, "Administration, System health, Jobs: replay or dismiss what failed for good.", "Administrator", False),
    Check("queue", "Waiting background work", 30 * MIN, "Work is waiting longer than usual: check the worker is running and not out of AI budget.", "Administrator", False),
    Check("snapshots", "Daily pipeline snapshot", 26 * HOUR, "Comes with the scheduler's daily forecast step; check the scheduler's forecast_daily_error.", "Administrator", False),
    Check("workbooks", "Lead-list workbooks", 30 * DAY, "Administration, Sources & data, Workbooks: upload the current lead list.", "Sales manager", True),
)
BY_KEY = {c.key: c for c in CHECKS}
TRANSIENT = ("transient_network", "rate_limited", "server_error")


def _age(t: datetime | None, now: datetime) -> float | None:
    return (now - t).total_seconds() if t else None


def measure(conn: Conn, now: datetime | None = None) -> dict[str, dict[str, Any]]:
    """{key: {last_good_at, error, extra}} for every check, read from what is already recorded."""
    now = now or datetime.now(timezone.utc)
    hb = {r["component"]: r for r in qa(conn, "SELECT component, at, detail FROM system_heartbeats")}
    out: dict[str, dict[str, Any]] = {}

    def put(key: str, t: datetime | None, error: str | None = None, **extra: Any) -> None:
        out[key] = {"last_good_at": t, "error": error, **extra}

    put("scheduler", (hb.get("scheduler") or {}).get("at"))
    put("worker", (hb.get("worker") or {}).get("at"))
    pd = hb.get("pipedrive_sync") or {}
    det = pd.get("detail") or {}
    put("pipedrive", pd.get("at"))
    put("pipedrive_activities", (hb.get("pipedrive_activities") or {}).get("at"), det.get("activities_error"))
    lm = q1(conn, "SELECT max(updated_at) AS t FROM jobs WHERE kind='lemlist_sync' AND status='completed'")
    put("lemlist", (lm or {}).get("t"))
    td = q1(conn, "SELECT max(m.finished_at) AS t FROM monitoring_runs m JOIN sources s USING (source_id) WHERE s.source_family='procurement' AND m.status='success'")
    put("tenders", (td or {}).get("t"))
    ev = q1(conn, "SELECT max(first_observed_at) AS t FROM events")
    put("findings", (ev or {}).get("t"))
    dl = q1(conn, "SELECT count(*) AS n, min(created_at) AS oldest FROM dead_letters WHERE replayed_at IS NULL AND dismissed_at IS NULL")
    n = int((dl or {}).get("n") or 0)
    put("failed_jobs", now if not n else dl["oldest"], None, waiting=n)          # "age" is how long the oldest failure has waited
    qj = q1(conn, "SELECT count(*) AS n, min(run_after) AS oldest FROM jobs WHERE status IN ('scheduled','retryable_failed') AND run_after <= now()")
    m = int((qj or {}).get("n") or 0)
    put("queue", now if not m else qj["oldest"], None, waiting=m)
    sn = q1(conn, "SELECT max(day) AS d FROM deal_snapshots_daily")
    d = (sn or {}).get("d")
    put("snapshots", datetime(d.year, d.month, d.day, tzinfo=timezone.utc) if d else None)
    wb = q1(conn, "SELECT max(observed_at) AS t FROM staging_sheet_rows")
    put("workbooks", (wb or {}).get("t"))
    return out


def evaluate(conn: Conn, now: datetime | None = None, configured: Callable[[str], bool] | None = None) -> list[dict[str, Any]]:
    """Every check with its state: ok, late (past the promise), failing (past three times, or an error), unknown (never happened, or the
    feed is not set up: then it is left out of alerts)."""
    now = now or datetime.now(timezone.utc)
    got = measure(conn, now)
    rows = []
    for c in CHECKS:
        g = got.get(c.key, {})
        age = _age(g.get("last_good_at"), now)
        if configured is not None and not configured(c.key):
            state = "unknown"
        elif age is None:
            state = "unknown"
        elif age > 3 * c.max_age_s:
            state = "failing"
        elif age > c.max_age_s:
            state = "late"
        else:
            state = "ok"
        rows.append({"key": c.key, "label": c.label, "state": state, "last_good_at": g["last_good_at"].isoformat() if g.get("last_good_at") else None,
                     "age_s": round(age) if age is not None else None, "max_age_s": c.max_age_s, "error": g.get("error"), "fix": c.fix, "owner": c.owner,
                     "sellers": c.sellers, "critical": c.critical, **({"waiting": g["waiting"]} if "waiting" in g else {})})
    return rows


def _say(age_s: int | None) -> str:
    if age_s is None:
        return "never"
    if age_s < 2 * HOUR:
        return f"{max(1, age_s // MIN)} min"
    if age_s < 2 * DAY:
        return f"{age_s // HOUR} h"
    return f"{age_s // DAY} days"


def step(conn: Conn, now: datetime | None = None, sink: Any = None, configured: Callable[[str], bool] | None = None) -> dict[str, Any]:
    """The scheduler lane: store each check's state; tell Slack once per change into or out of trouble."""
    now = now or datetime.now(timezone.utc)
    rows = evaluate(conn, now, configured)
    prev = {r["key"]: r["state"] for r in qa(conn, "SELECT key, state FROM freshness_state")}
    worse, better = [], []
    for r in rows:
        old = prev.get(r["key"])
        conn.execute("INSERT INTO freshness_state(key, state, since, checked_at, last_good_at, detail) VALUES (%s,%s,now(),now(),%s,%s) "
                     "ON CONFLICT (key) DO UPDATE SET since = CASE WHEN freshness_state.state = EXCLUDED.state THEN freshness_state.since ELSE now() END, "
                     "state=EXCLUDED.state, checked_at=now(), last_good_at=EXCLUDED.last_good_at, detail=EXCLUDED.detail",
                     (r["key"], r["state"], r["last_good_at"], jb({k: r.get(k) for k in ("age_s", "error", "waiting")})))
        if r["state"] in ("late", "failing") and old != r["state"] and not (old == "failing" and r["state"] == "late"):
            worse.append(r)
        elif r["state"] == "ok" and old in ("late", "failing"):
            better.append(r)
    out: dict[str, Any] = {"late": sum(r["state"] == "late" for r in rows), "failing": sum(r["state"] == "failing" for r in rows)}
    if sink is not None and (worse or better):
        lines = [f"{'Failing' if r['state'] == 'failing' else 'Late'}: {r['label']}, last good {_say(r['age_s'])} ago (promise {_say(r['max_age_s'])})."
                 + (f" {r['error']}." if r.get("error") else "") + f" Fix: {r['fix']}" for r in worse]
        lines += [f"Back to normal: {r['label']}." for r in better]
        try:
            sink.send(None, "Revenue Intelligence data freshness\n" + "\n".join(lines))
            out["alerted"] = len(worse) + len(better)
        except Exception as exc:  # noqa: BLE001  (an alert that cannot be sent must not stop the scheduler)
            out["alert_error"] = type(exc).__name__
    return out


def from_settings() -> tuple[Any, Callable[[str], bool]]:
    """The Slack sink (None without a webhook) and which feeds are set up, from the environment."""
    from .config import Settings
    from .notify.digest import SlackWebhookSink
    st = Settings.from_env(require_auth=False)
    sink = SlackWebhookSink(st.slack_webhook_url) if getattr(st, "slack_webhook_url", None) else None
    has_pd = bool(getattr(st, "pipedrive_api_token", None) and getattr(st, "pipedrive_domain", None))
    has_lemlist = bool(getattr(st, "lemlist_api_key", None))
    return sink, lambda key: (has_pd if key.startswith("pipedrive") or key == "snapshots" else has_lemlist if key == "lemlist" else True)


def lane(conn: Conn, now: datetime | None = None) -> dict[str, Any]:
    sink, configured = from_settings()
    return step(conn, now, sink, configured)


def health(conn: Conn, now: datetime | None = None) -> tuple[bool, dict[str, Any]]:
    """For an outside uptime monitor: healthy unless a critical check (scheduler, worker) is late or failing. Counts only, no names of data."""
    rows = evaluate(conn, now)
    bad = [r for r in rows if r["critical"] and r["state"] in ("late", "failing")]
    return not bad, {"status": "ok" if not bad else "degraded", "late": sum(r["state"] == "late" for r in rows),
                     "failing": sum(r["state"] == "failing" for r in rows), "stopped": [r["key"] for r in bad]}


def replay_transient(conn: Conn, now: datetime | None = None, limit: int = 25) -> dict[str, int]:
    """Replay failed jobs whose error was passing, oldest first, once they have waited 15 minutes; the same work (kind and payload) is
    replayed at most three times in seven days, so a job that keeps failing ends up waiting for a person."""
    from .jobs.queue import replay_dead_letter
    now = now or datetime.now(timezone.utc)
    rows = qa(conn, """
        SELECT d.id FROM dead_letters d
        WHERE d.replayed_at IS NULL AND d.dismissed_at IS NULL AND d.error_class = ANY(%s) AND d.created_at <= %s
          AND (SELECT count(*) FROM dead_letters x WHERE x.kind = d.kind AND md5(x.payload::text) = md5(d.payload::text) AND x.created_at >= %s) <= 3
        ORDER BY d.created_at LIMIT %s""", (list(TRANSIENT), now - timedelta(minutes=15), now - timedelta(days=7), limit))
    done = 0
    for r in rows:
        try:
            replay_dead_letter(conn, str(r["id"]), "system:auto-replay")
            done += 1
        except ValueError:
            continue
    left = q1(conn, "SELECT count(*) AS n FROM dead_letters WHERE replayed_at IS NULL AND dismissed_at IS NULL AND error_class = ANY(%s)", (list(TRANSIENT),))
    return {"replayed": done, "transient_left": int((left or {}).get("n") or 0)}
