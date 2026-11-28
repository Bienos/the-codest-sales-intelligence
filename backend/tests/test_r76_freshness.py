"""Freshness promises (ri/freshness.py): states by age, one alert per change, automatic replay of passing failures, the data trust API
and the outside health check."""
from datetime import datetime, timedelta, timezone

from ri import freshness as fr
from ri.crm import pipedrive as pd
from test_r4_crm_notify import mk_user
from test_r64_forecast import api  # noqa: F401  (fixture)
from test_r72_activities_hygiene import reader

NOW = datetime(2026, 11, 28, 12, 0, tzinfo=timezone.utc)


class Sink:
    def __init__(self):
        self.sent: list[str] = []

    def send(self, recipient, text):
        self.sent.append(text)


def hb(conn, component, ago):
    conn.execute("INSERT INTO system_heartbeats(component, at, detail) VALUES (%s,%s,'{}') ON CONFLICT (component) DO UPDATE SET at=EXCLUDED.at",
                 (component, NOW - ago))


def states(conn, **kw):
    return {r["key"]: r["state"] for r in fr.evaluate(conn, NOW, **kw)}


def test_states_follow_the_age_of_what_is_recorded(conn):
    hb(conn, "scheduler", timedelta(minutes=4))
    hb(conn, "worker", timedelta(minutes=25))                                     # promise 20 min: late
    hb(conn, "pipedrive_sync", timedelta(hours=7))                                # promise 2 h: past 3x, failing
    conn.execute("insert into jobs(kind, payload, payload_hash, idempotency_key, status, updated_at) values ('lemlist_sync','{}','h','k1','completed',%s)",
                 (NOW - timedelta(minutes=50),))
    s = states(conn)
    assert (s["scheduler"], s["worker"], s["pipedrive"], s["lemlist"]) == ("ok", "late", "failing", "ok")
    assert s["pipedrive_activities"] == "unknown" and s["tenders"] == "unknown"   # never happened: no alert, shown as unknown
    assert s["failed_jobs"] == "ok" and s["queue"] == "ok"                       # nothing waiting
    assert states(conn, configured=lambda k: k != "pipedrive")["pipedrive"] == "unknown"     # not set up: left out


def test_one_alert_when_a_feed_falls_behind_and_one_when_it_recovers(conn):
    sink = Sink()
    hb(conn, "scheduler", timedelta(minutes=2))
    hb(conn, "worker", timedelta(minutes=2))
    fr.step(conn, NOW, sink)
    assert sink.sent == []                                                        # first run, all fine (unknowns never alert)
    hb(conn, "worker", timedelta(minutes=30))
    out = fr.step(conn, NOW, sink)
    assert out["alerted"] == 1 and "Late: Background work" in sink.sent[-1] and "Fix: Render, ri-worker" in sink.sent[-1]
    fr.step(conn, NOW + timedelta(minutes=5), sink)
    assert len(sink.sent) == 1                                                    # still late: no repeat
    hb(conn, "worker", timedelta(minutes=70))
    fr.step(conn, NOW, sink)
    assert "Failing: Background work" in sink.sent[-1]                            # worse: one more
    hb(conn, "worker", timedelta(minutes=1))
    fr.step(conn, NOW, sink)
    assert sink.sent[-1].endswith("Back to normal: Background work.") and len(sink.sent) == 3
    row = conn.execute("select state, detail from freshness_state where key='worker'").fetchone()
    assert row["state"] == "ok"


def test_waiting_failures_and_queue_count_from_the_oldest(conn):
    conn.execute("insert into dead_letters(kind, payload, error_class, error, created_at) values ('verify_url','{\"u\":1}','schema_drift','x',%s)",
                 (NOW - timedelta(days=4),))
    r = {x["key"]: x for x in fr.evaluate(conn, NOW)}
    assert r["failed_jobs"]["state"] == "failing" and r["failed_jobs"]["waiting"] == 1


def test_passing_failures_are_replayed_at_most_three_times(conn):
    old = NOW - timedelta(hours=2)
    for i in range(3):
        conn.execute("insert into dead_letters(kind, payload, error_class, error, created_at) values ('assess_fit',%s,'transient_network','reset',%s)",
                     (f'{{"org": {i}}}', old))
    conn.execute("insert into dead_letters(kind, payload, error_class, error, created_at) values ('extract_document','{}','invalid_payload','bad',%s)", (old,))
    conn.execute("insert into dead_letters(kind, payload, error_class, error, created_at) values ('assess_fit','{\"org\": 9}','rate_limited','429',%s)",
                 (NOW - timedelta(minutes=5),))                                   # too fresh: waits 15 minutes
    for _ in range(4):                                                            # the same work failing four times in a week
        conn.execute("insert into dead_letters(kind, payload, error_class, error, created_at) values ('verify_url','{\"u\": 7}','server_error','500',%s)", (old,))
    out = fr.replay_transient(conn, NOW)
    assert out["replayed"] == 3                                                   # the three assess_fit; not invalid_payload, not the fresh one, not u=7
    assert conn.execute("select count(*) n from jobs where idempotency_key like 'replay:%%'").fetchone()["n"] == 3
    assert conn.execute("select count(*) n from audit_events where operation='dlq_replay' and actor='system:auto-replay'").fetchone()["n"] == 3
    assert fr.replay_transient(conn, NOW)["replayed"] == 0                        # replayed ones are not replayed again


def test_pipedrive_sync_records_when_it_last_succeeded(conn):
    r = reader({"stages": [], "organizations": [], "persons": [], "deals": [], "activities": []})
    pd.sync_incremental(conn, r)
    got = {x["component"] for x in conn.execute("select component from system_heartbeats").fetchall()}
    assert {"pipedrive_sync", "pipedrive_activities"} <= got


def test_data_trust_api_and_outside_health_check(api, conn):
    c, h = api
    mk_user(conn, "adm@x", "admin")
    conn.execute("INSERT INTO system_heartbeats(component, at) VALUES ('scheduler', now()), ('worker', now())")
    conn.commit()
    seller = c.get("/api/data-trust", headers=h("bdm")).json()
    assert {i["key"] for i in seller["items"]} == {x.key for x in fr.CHECKS if x.sellers} and "fix" not in seller["items"][0] and not seller["admin"]
    admin = c.get("/api/data-trust", headers=h("adm")).json()
    assert len(admin["items"]) == len(fr.CHECKS) and admin["items"][0]["fix"] and admin["admin"]
    ok = c.get("/healthz/freshness")
    assert ok.status_code == 200 and ok.json()["status"] == "ok" and "items" not in ok.json()
    conn.execute("update system_heartbeats set at = now() - interval '2 hours' where component='scheduler'")
    conn.commit()
    down = c.get("/healthz/freshness")
    assert down.status_code == 503 and down.json()["stopped"] == ["scheduler"]
