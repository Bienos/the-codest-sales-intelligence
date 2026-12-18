"""The market right now (ri.market_now): patterns from live data by fixed rules, only with enough evidence, in plain words, refreshed
when the data changes."""
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from ri import market_now as mn
from ri.access import Principal
from test_r36_today import world  # noqa: F401  (fixture)

NOW = datetime(2026, 12, 18, 7, 0, tzinfo=timezone.utc)
ALL = Principal("u", "a@x", "admin", "", None, frozenset({"today.read", "accounts.read", "competitors.read"}))


def _org(conn, cc):
    return conn.execute("INSERT INTO organizations(display_name, country_code) VALUES (%s,%s) RETURNING id", (f"Co {uuid4().hex[:6]}", cc)).fetchone()["id"]


def _signal(conn, org, rule, days, event_type="engineering_job_opened"):
    when = NOW - timedelta(days=days)
    ev = conn.execute("INSERT INTO events(event_key, event_type, summary, extraction_model_version, proven, first_observed_at) VALUES (%s,%s,'x','t',true,%s) RETURNING id",
                      (uuid4().hex, event_type, when)).fetchone()["id"]
    conn.execute("INSERT INTO signals(event_id, rule_id, rule_version, organization_id, strength, demand_tier, status, verification_status, effective_from, reason_code, created_at) "
                 "VALUES (%s,%s,'1',%s,2,'D3','active','verified',%s,'test',%s)", (ev, rule, org, when, when))


def test_rules_need_evidence_and_a_real_move_and_speak_plainly(conn, monkeypatch):
    monkeypatch.setattr(mn, "history", lambda conn: NOW - timedelta(days=200))      # a long history: comparisons have a baseline
    # hiring capacity: 9 in the last 14 days against 3 before -> a pattern; programme: 2 against 1 -> too little to say
    for i in range(9):
        _signal(conn, _org(conn, "GB"), "CAP-01", 2 + i % 10)
    for i in range(3):
        _signal(conn, _org(conn, "GB"), "CAP-01", 16 + i)
    for d in (3, 4, 20):
        _signal(conn, _org(conn, "DE"), "PRG-01", d, "programme_announced")
    conn.commit()
    r = mn.build(conn, ALL, NOW)
    keys = {p["key"]: p for p in r["patterns"]}
    cap = keys["basket:Hiring capacity"]
    assert cap["direction"] == "up" and (cap["now"], cap["before"], cap["pct"]) == (9, 3, 200)
    assert cap["title"] == {"t": "More {} signals", "a": ["hiring capacity"]}
    assert "team extension" in cap["meaning"]["t"] and "{} new checked buying signals" in cap["basis"]["t"]
    assert "basket:Programme" not in keys                                               # 2 against 1: not enough to call it
    assert any(s["label"] == "Programme" for s in r["steady"]) or all(p["key"] != "basket:Programme" for p in r["patterns"])
    assert "news:engineering_job_opened" not in keys                                  # the hiring basket already says it
    assert r["patterns"] == sorted(r["patterns"], key=lambda p: -p["score"])
    seller = Principal("u", "a@x", "bdm", "", None, frozenset({"today.read"}))
    assert all(p["area"] not in ("demand", "signals", "rivals") for p in mn.build(conn, seller, NOW)["patterns"])     # what they may not read


def test_the_fingerprint_moves_with_new_data(conn):
    before = mn.fingerprint(conn)
    _signal(conn, _org(conn, "PL"), "COM-01", 1)
    conn.commit()
    assert mn.fingerprint(conn) != before


def test_endpoint_answers_from_memory_until_data_changes(world, conn, monkeypatch):  # noqa: F811
    from ri import page_cache
    monkeypatch.setattr(page_cache, "cache", page_cache.PageCache(ttl=600, stale=600))
    calls = []
    real = mn.build
    monkeypatch.setattr(mn, "build", lambda c, p, now=None: calls.append(1) or real(c, p, now))
    c, h = world["c"], world["h"]
    first = c.get("/api/market-now", headers=h("bdm"))
    assert first.status_code == 200, first.text
    assert set(first.json()) >= {"as_of", "patterns", "steady", "thin", "rules"} and first.json()["cache"] == "miss"
    assert c.get("/api/market-now", headers=h("bdm")).json()["cache"] == "hit" and calls == [1]      # nothing new: not worked out again
    _signal(conn, _org(conn, "GB"), "CAP-02", (NOW - datetime.now(timezone.utc)).total_seconds() / 86400)     # stored now, as the pipeline stores them
    conn.commit()
    assert c.get("/api/market-now", headers=h("bdm")).json()["cache"] == "miss" and calls == [1, 1]  # a new signal: worked out again
    assert world["c"].get("/api/market-now").status_code == 401


def test_without_a_baseline_it_shows_the_current_picture_not_a_trend(conn, monkeypatch):
    monkeypatch.setattr(mn, "history", lambda conn: NOW - timedelta(days=25))       # collection began 25 days ago: the first weeks are the load
    for i in range(9):
        _signal(conn, _org(conn, "GB"), "CAP-01", 2 + i % 10)
    for i in range(3):
        _signal(conn, _org(conn, "GB"), "COM-01", 16 + i)
    conn.commit()
    r = mn.build(conn, ALL, NOW)
    assert not [p for p in r["patterns"] if p["area"] in ("signals", "news", "demand", "tenders")]
    pic = {x["area"]: x for x in r["picture"]}
    assert pic["signals"]["title"] == {"t": "{} is the most common buying signal", "a": ["Hiring capacity"]}
    assert pic["signals"]["items"][0] == {"label": "Hiring capacity", "n": 9, "share": 100}
    assert "demand" in pic and pic["demand"]["items"][0]["label"] == "United Kingdom"
    assert r["history"]["comparable"] is False and r["history"]["trends_from"] == (NOW - timedelta(days=25) + timedelta(days=42)).date().isoformat()


def test_a_fall_while_we_read_less_is_not_called_market_news(conn, monkeypatch):
    monkeypatch.setattr(mn, "history", lambda conn: NOW - timedelta(days=200))
    monkeypatch.setattr(mn, "collection", lambda conn, days, now: {"days": days, "now": 50, "before": 100, "dropped": True})
    for i in range(3):
        _signal(conn, _org(conn, "GB"), "CAP-01", 2 + i)
    for i in range(10):
        _signal(conn, _org(conn, "GB"), "CAP-01", 16 + i % 10)
    conn.commit()
    r = mn.build(conn, ALL, NOW)
    assert "basket:Hiring capacity" not in {p["key"] for p in r["patterns"]}
    assert r["collection"]["dropped"] and r["collection"]["hidden_falls"] >= 1


def test_a_news_kind_is_not_repeated_when_its_basket_already_says_it(conn, monkeypatch):
    monkeypatch.setattr(mn, "history", lambda conn: NOW - timedelta(days=200))
    for i in range(9):
        _signal(conn, _org(conn, "GB"), "CAP-01", 2 + i % 10)
    for i in range(3):
        _signal(conn, _org(conn, "GB"), "CAP-01", 16 + i)
    conn.commit()
    keys = {p["key"] for p in mn.build(conn, ALL, NOW)["patterns"]}
    assert "basket:Hiring capacity" in keys and "news:engineering_job_opened" not in keys
