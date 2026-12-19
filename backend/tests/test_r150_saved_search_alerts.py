"""Saved searches, followed rivals and alerts: each person's own, found from the pages' own code, told once per item, never twice, and only to
people who saved a search with alerts on. Senders are fakes; nothing leaves the machine. Firms and people are invented."""
from datetime import datetime, timedelta, timezone

import pytest

from ri import saved_searches as ss
from ri.config import Settings
from test_r3_opportunity import env  # noqa: F401  (fixture)
from test_r4_api import world  # noqa: F401  (fixture)

NOW = datetime(2026, 12, 19, 8, 0, tzinfo=timezone.utc)
SETTINGS = Settings(env="development", auth_mode="dev", dev_auth_secret="b" * 40, public_url="https://app.example.invalid")


class FakeSink:
    def __init__(self, fail=None):
        self.sent, self.fail = [], fail

    def send_message(self, recipient, subject, text, html=None):
        if self.fail:
            raise self.fail
        self.sent.append((recipient, subject, text))


def _firm(conn):
    from ri import competitors as ct
    ct.load_seed(conn)
    return conn.execute("SELECT key, name FROM competitors WHERE NOT is_us AND retired_at IS NULL ORDER BY key LIMIT 1").fetchone()


def _move(conn, key, headline, *, reviewed_by="a@x"):
    conn.execute("INSERT INTO competitor_moves(competitor_key, happened_on, move_type, headline, source_url, grade, impact, status, added_by, reviewed_by, reviewed_at) "
                 "VALUES (%s,'2026-12-18','offer',%s,'https://example.invalid/m','official',1,'confirmed','test',%s,now())", (key, headline, reviewed_by))


def _follow(c, h, who, key, **kw):
    r = c.post("/api/saved-searches", json={"kind": "competitor", "name": f"Follow {key}", "query": {"firm": key}, "channel": "email", "cadence": "instant", **kw}, headers=h(who))
    assert r.status_code == 200, r.text
    return r.json()["id"]


def test_saved_searches_are_each_persons_own_and_checked_like_the_pages_check_them(world):
    c, h = world["c"], world["h"]
    with world["app"].state.db.tx() as conn:
        key = _firm(conn)["key"]
    sid = _follow(c, h, "bdm", key)
    assert [i["id"] for i in c.get("/api/saved-searches", headers=h("bdm")).json()["items"]] == [sid]
    assert c.get("/api/saved-searches", headers=h("bdm2")).json()["items"] == []                                   # nobody else's
    assert c.patch(f"/api/saved-searches/{sid}", json={"name": "x"}, headers=h("bdm2")).status_code == 404
    assert c.delete(f"/api/saved-searches/{sid}", headers=h("bdm2")).status_code == 404
    assert c.patch(f"/api/saved-searches/{sid}", json={"channel": "slack", "cadence": "weekly"}, headers=h("bdm")).json()["channel"] == "slack"
    bad = lambda **kw: c.post("/api/saved-searches", json={"kind": "tenders", "name": "t", **kw}, headers=h("bdm")).status_code   # noqa: E731
    assert bad(query={"group": "not_a_chip"}) == 422 and bad(query={"min_days": "999"}) == 422                      # a value the page does not use
    assert c.post("/api/saved-searches", json={"kind": "competitor", "name": "n", "query": {"firm": "no-such-firm"}}, headers=h("bdm")).status_code == 422
    assert c.post("/api/saved-searches", json={"kind": "tenders", "name": "t", "query": {"group": "icp"}}, headers=h("mkt")).status_code == 403   # marketing reads no tenders
    assert c.delete(f"/api/saved-searches/{sid}", headers=h("bdm")).json() == {"ok": True}
    assert c.get("/api/saved-searches", headers=h("bdm")).json()["items"] == []


def test_the_first_check_is_the_baseline_a_new_item_is_alerted_once_and_a_retry_never_repeats_it(world):
    c, h = world["c"], world["h"]
    with world["app"].state.db.tx() as conn:
        firm = _firm(conn)
    _follow(c, h, "bdm", firm["key"])
    sink = FakeSink()
    with world["app"].state.db.tx() as conn:
        out = ss.step(conn, SETTINGS, email=sink, now=NOW)
        assert out["saved_search_alerts_checked"] == 1 and "saved_search_alerts_new" not in out and sink.sent == []      # what is there is the starting point
        _move(conn, firm["key"], "Opens a new delivery centre in Gdansk")
    with world["app"].state.db.tx() as conn:
        out = ss.step(conn, SETTINGS, email=sink, now=NOW + timedelta(minutes=5))
        assert out["saved_search_alerts_new"] == 1 and out["saved_search_alerts_sent"] == 1
    assert len(sink.sent) == 1 and sink.sent[0][0] == "bdm@x"
    assert "Opens a new delivery centre in Gdansk" in sink.sent[0][2] and firm["name"] in sink.sent[0][2] and "reviewed" not in sink.sent[0][2]
    with world["app"].state.db.tx() as conn:
        ss.step(conn, SETTINGS, email=sink, now=NOW + timedelta(minutes=10))
        ss.step(conn, SETTINGS, email=sink, now=NOW + timedelta(minutes=15))
        assert conn.execute("SELECT count(*) n FROM saved_search_alerts WHERE status='sent'").fetchone()["n"] == 1
        assert conn.execute("SELECT item FROM saved_search_alerts WHERE status='sent'").fetchone()["item"] is None       # the words are cleared once sent
    assert len(sink.sent) == 1                                                                                          # the same item is never sent twice


def test_a_move_published_by_a_rule_says_it_was_not_reviewed(world):
    c, h = world["c"], world["h"]
    with world["app"].state.db.tx() as conn:
        key = _firm(conn)["key"]
    _follow(c, h, "bdm", key)
    sink = FakeSink()
    with world["app"].state.db.tx() as conn:
        ss.step(conn, SETTINGS, email=sink, now=NOW)
        _move(conn, key, "New service page on their site: example", reviewed_by="auto:own-site")
    with world["app"].state.db.tx() as conn:
        ss.step(conn, SETTINGS, email=sink, now=NOW + timedelta(minutes=5))
    assert "no person has reviewed it" in sink.sent[0][2]                                                               # evidence, not a claim of checking


def test_a_send_that_never_left_is_tried_again_but_any_other_failure_is_never_repeated(world):
    import httpx
    c, h = world["c"], world["h"]
    with world["app"].state.db.tx() as conn:
        key = _firm(conn)["key"]
    _follow(c, h, "bdm", key)
    with world["app"].state.db.tx() as conn:
        ss.step(conn, SETTINGS, email=FakeSink(), now=NOW)
        _move(conn, key, "Wins a framework place")
    # the connection was refused: provably nothing left, so the item waits for a later tick (at most MAX_ATTEMPTS)
    with world["app"].state.db.tx() as conn:
        out = ss.step(conn, SETTINGS, email=FakeSink(fail=httpx.ConnectError("refused")), now=NOW + timedelta(minutes=5))
        assert out["saved_search_alerts_send_failed"] == 1
        row = conn.execute("SELECT status, attempts, item FROM saved_search_alerts WHERE status <> 'baseline'").fetchone()
        assert row["status"] == "pending" and row["attempts"] == 1 and row["item"] is not None
    ok = FakeSink()
    with world["app"].state.db.tx() as conn:
        ss.step(conn, SETTINGS, email=ok, now=NOW + timedelta(minutes=10))
    assert len(ok.sent) == 1 and "Wins a framework place" in ok.sent[0][2]                                              # the retry delivers it once
    # any other failure may have gone out: it is recorded and never repeated
    with world["app"].state.db.tx() as conn:
        _move(conn, key, "Opens an office in Lisbon")
    with world["app"].state.db.tx() as conn:
        ss.step(conn, SETTINGS, email=FakeSink(), now=NOW + timedelta(minutes=15))     # found (and sent) ... so make a second one fail instead
        _move(conn, key, "Hires a new CTO")
    with world["app"].state.db.tx() as conn:
        out = ss.step(conn, SETTINGS, email=FakeSink(fail=RuntimeError("provider said 500 after accepting")), now=NOW + timedelta(minutes=20))
        assert out["saved_search_alerts_send_failed"] == 1
        row = conn.execute("SELECT status, error FROM saved_search_alerts WHERE error LIKE 'RuntimeError%'").fetchone()
        assert row["status"] == "failed" and "provider said 500" in row["error"]
        assert conn.execute("SELECT last_error FROM saved_searches").fetchone()["last_error"].startswith("Alert not sent by email")
    again = FakeSink()
    with world["app"].state.db.tx() as conn:
        ss.step(conn, SETTINGS, email=again, now=NOW + timedelta(minutes=25))
    assert again.sent == []                                                                                              # not repeated


def test_cadence_decides_when_a_search_is_checked_and_a_person_without_a_channel_is_never_written_to(world):
    c, h = world["c"], world["h"]
    with world["app"].state.db.tx() as conn:
        key = _firm(conn)["key"]
    instant = _follow(c, h, "bdm", key)
    daily = _follow(c, h, "bdm2", key, cadence="daily")
    silent = _follow(c, h, "mgr", key, channel="none")
    with world["app"].state.db.tx() as conn:
        due = {str(r["id"]) for r in ss.due(conn, NOW)}
        assert due == {instant, daily}                                                                                   # channel none: saved only
        ss.step(conn, SETTINGS, email=FakeSink(), now=NOW)
        due = {str(r["id"]) for r in ss.due(conn, NOW + timedelta(hours=1))}
        assert due == {instant}                                                                                          # the daily one waits its day
        assert silent not in {str(r["id"]) for r in ss.due(conn, NOW + timedelta(days=30))}


def test_every_kind_runs_the_pages_own_code_with_its_stored_filters(world):
    """A smoke test of the plumbing: each kind calls the page function with the arguments the page sends (an invented argument fails here)."""
    c, h = world["c"], world["h"]
    kinds = [("tenders", {"group": "icp", "region": "core", "min_days": 3, "sort": "newest"}), ("tenders", {"sector": "icp", "sort": "deadline"}),
             ("signals", {"rule": "REL-07", "days": 30, "research": "false"}), ("signals", {"family": "CAP", "sort": "newest"}),
             ("renewals", {"months": 12})]
    for i, (kind, query) in enumerate(kinds):
        r = c.post("/api/saved-searches", json={"kind": kind, "name": f"s{i}", "query": query, "channel": "email"}, headers=h("analyst"))
        assert r.status_code == 200, (kind, query, r.text)
    sink = FakeSink()
    with world["app"].state.db.tx() as conn:
        out = ss.step(conn, SETTINGS, email=sink, now=NOW)
    assert out["saved_search_alerts_checked"] == 5 and "saved_search_alerts_check_failed" not in out, out


def test_built_in_alerts_are_off_until_a_person_switches_them_on_and_follow_the_role(world):
    c, h = world["c"], world["h"]
    cat = {b["key"]: b for b in c.get("/api/saved-searches", headers=h("bdm")).json()["builtins"]}
    assert set(cat) == {"wrote_to_us", "icp_tender", "competitor_trouble", "contract_ending"} and not any(b["on"] for b in cat.values())
    assert c.get("/api/saved-searches", headers=h("mkt")).json()["builtins"] == []                                      # marketing reads none of these
    on = c.put("/api/alerts/builtin/wrote_to_us", json={"on": True, "channel": "slack"}, headers=h("bdm")).json()
    assert on["on"] and on["channel"] == "slack" and on["cadence"] == "instant"
    assert [i["builtin"] for i in c.get("/api/saved-searches", headers=h("bdm")).json()["items"]] == ["wrote_to_us"]
    off = c.put("/api/alerts/builtin/wrote_to_us", json={"on": False}, headers=h("bdm")).json()
    assert not off["on"] and off["id"] == on["id"]                                                                       # its history is kept
    assert c.put("/api/alerts/builtin/nonsense", json={"on": True}, headers=h("bdm")).status_code == 422
    assert c.put("/api/alerts/builtin/icp_tender", json={"on": True}, headers=h("mkt")).status_code == 403


def test_a_person_can_switch_their_own_daily_brief_on_and_is_counted_once(world):
    from ri.notify.daily_brief import config, recipients
    c, h = world["c"], world["h"]
    cfg = config({"RI_DAILY_BRIEF_TO": "bdm@x"})
    with world["app"].state.db.tx() as conn:
        assert [u["email"] for u in recipients(conn, cfg)] == ["bdm@x"]                                                 # the listed address, as before
    assert c.put("/api/alerts/brief", json={"on": True}, headers=h("bdm2")).json() == {"subscribed": True}
    assert c.put("/api/alerts/brief", json={"on": True}, headers=h("bdm")).json() == {"subscribed": True}              # also listed: still once
    with world["app"].state.db.tx() as conn:
        assert [u["email"] for u in recipients(conn, cfg)] == ["bdm2@x", "bdm@x"]
        assert [u["email"] for u in recipients(conn, config({}))] == ["bdm2@x", "bdm@x"]                                # no list at all: subscribers only
    assert c.get("/api/saved-searches", headers=h("bdm2")).json()["brief"] == {"subscribed": True}
    c.put("/api/alerts/brief", json={"on": False}, headers=h("bdm2"))
    with world["app"].state.db.tx() as conn:
        assert [u["email"] for u in recipients(conn, cfg)] == ["bdm@x"]


def test_the_alert_lane_is_in_the_scheduler_and_can_be_paused():
    from ri.scheduler import LANE
    assert LANE["saved_search_alerts"].can_pause and ss.LANE_KEY in LANE
    with pytest.raises(ss.InvalidSearch):
        ss.clean_filters({"Bad Key": "x"})
