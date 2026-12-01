"""Who is lighting up (heat and news per week on /api/buying-signals) and the signal story on the company page. Names are synthetic."""
from datetime import datetime, timedelta, timezone

from ri.api import account_page as page
from ri.api.buying_signals import HEAT_WEIGHTS, PULSE_WEEKS, _heat, _week_buckets, _weeks
from test_r29_buying_signals import event, world  # noqa: F401  (the fixture is used by name)

NOW = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)


# ------------------------------------------------------------------ heat, pure
def _sig(rule, *, strength=1, verdict="test", tier="D4", tender=None):
    return {"rule_id": rule, "strength": strength, "verdict": verdict, "demand_tier": tier, "tender": tender}


def test_heat_weighs_kinds_most_then_core_then_strength_freshness_and_count():
    assert sum(HEAT_WEIGHTS.values()) == 100
    assert list(HEAT_WEIGHTS) == ["kinds", "core", "strength", "fresh", "signals"]
    assert HEAT_WEIGHTS["kinds"] > HEAT_WEIGHTS["core"] > HEAT_WEIGHTS["strength"] > HEAT_WEIGHTS["fresh"] > HEAT_WEIGHTS["signals"]

    three_kinds = _heat([_sig("CAP-01"), _sig("COM-01"), _sig("MAN-01")], news=3, age_days=20)
    one_strong = _heat([_sig("PRG-06", strength=3)], news=1, age_days=20)
    assert three_kinds["score"] > one_strong["score"]              # several kinds at once beat one strong signal
    assert three_kinds["families"] == 3 and abs(three_kinds["parts"]["kinds"] - 26.25) < 0.1

    core = _heat([_sig("CAP-01", verdict="core")], news=1, age_days=5)
    test = _heat([_sig("CAP-01")], news=1, age_days=5)
    assert core["score"] - test["score"] == 10 and core["core"] == 1

    fresh, stale = _heat([_sig("CAP-01")], news=1, age_days=0), _heat([_sig("CAP-01")], news=1, age_days=30)
    assert fresh["parts"]["fresh"] == 15 and stale["parts"]["fresh"] == 7.5     # freshness halves every 30 days
    assert _heat([_sig("CAP-01")], news=1, age_days=None)["parts"]["fresh"] == 0

    tender = _heat([_sig("SRC-01", strength=1, tender={"deadline": None})], news=1, age_days=0)
    assert tender["parts"]["strength"] == 18                          # an open tender counts as the strongest
    top = _heat([_sig(r, verdict="core", strength=3) for r in ("SRC-02", "CAP-01", "PRG-06", "MAN-01", "COM-01")], news=9, age_days=0)
    assert top["score"] == 100 and sum(top["parts"].values()) == 100


def test_news_per_week_uses_the_pulse_buckets():
    buckets = _week_buckets(NOW)
    assert len(buckets) == PULSE_WEEKS and buckets[-1][1] == NOW and buckets[0][0] == NOW - timedelta(days=91)
    rows = [{"event_id": "a", "happened": NOW - timedelta(days=1)}, {"event_id": "a", "happened": NOW - timedelta(days=1)},     # one event, two kinds
            {"event_id": "b", "happened": NOW - timedelta(days=2)}, {"event_id": "c", "happened": NOW - timedelta(days=10)},
            {"event_id": "d", "happened": NOW - timedelta(days=200)}, {"event_id": "e", "happened": None}]
    weeks = _weeks(rows, buckets)
    assert weeks[-1] == 2 and weeks[-2] == 1 and sum(weeks) == 3


# ------------------------------------------------------------------ heat on the endpoint
def test_buying_signals_carry_heat_and_weeks_and_sort_by_heat(world, conn):  # noqa: F811
    c, h, o = world["c"], world["h"], world["o"]
    get = lambda q="": c.get(f"/api/buying-signals?{q}", headers=h("bdm")).json()      # noqa: E731
    body = get()
    by = {x["organization"]["name"]: x for x in body["companies"]}
    kestrel = by["Kestrel Pay"]
    assert len(kestrel["weeks"]) == 13
    assert kestrel["weeks"][11] == 1 and kestrel["weeks"][7] == 1 and sum(kestrel["weeks"]) == 2      # 10 and 40 days ago
    assert by["Fjord Bank"]["weeks"][-1] == 1                         # 3 days ago: this week
    heat = kestrel["heat"]
    assert set(heat["parts"]) == set(HEAT_WEIGHTS) and 0 <= heat["score"] <= 100
    assert heat["news"] == 2 and heat["families"] == 1

    event(conn, o["fjord"], "Fjord Bank", "funding", days=5)           # a second kind of signal at Fjord
    conn.commit()
    ranked = get("sort=heat")
    assert ranked["sort"] == "heat"
    assert [x["organization"]["name"] for x in ranked["companies"]][0] == "Fjord Bank"
    scores = [x["heat"]["score"] for x in ranked["companies"]]
    assert scores == sorted(scores, reverse=True)
    assert [x["organization"]["name"] for x in get("sort=heat&rule=COM-01")["companies"]] == ["Fjord Bank", "Kestrel Pay"]      # filters still apply


# ------------------------------------------------------------------ the signal story, pure
def _row(event_id, rule, days, *, story=None, status="active", expires=60, verified="verified", url="https://acme.example/news", authority=None,
         tier="D3", strength=2, replay=False):
    at = NOW - timedelta(days=days)
    return {"story_key": story or event_id, "event_id": event_id, "rule_id": rule, "status": status, "event_at": at, "pub_at": at, "effective_from": at,
            "expires_at": at + timedelta(days=expires) if expires is not None else None, "verification_status": verified,
            "event_verification_status": "verified", "is_historical_replay": replay, "summary": f"{rule} at Acme", "demand_tier": tier, "strength": strength,
            "rule_name": rule, "who_to_contact": "CTO",
            "evidence": [{"url": url, "authority": authority, "source": "Acme", "claim": "We are hiring"}] if url else []}


def test_signal_story_keeps_checked_signals_of_the_last_year_oldest_first():
    rows = [_row("e1", "CAP-01", 20), _row("e2", "MAN-01", 100, url="https://press.example/acme", expires=None),
            _row("e3", "COM-01", 400),                                      # older than a year
            _row("e4", "CAP-04", 15, verified="unverified"),                # not checked
            _row("e5", "NEG-01", 10),                                       # a stop signal is not part of the story
            _row("e6", "PRG-06", 12, url=None),                             # no source that links out
            _row("e7", "CAP-02", 8, replay=True),                           # a replay of old news
            _row("e8", "CAP-04", 20, story="e1", tier="D2", strength=3),    # the same news as e1 under a second kind
            _row("e9", "COM-01", 200, status="historical", expires=30)]     # long cold
    s = page.signal_story(rows, domain="acme.example", now=NOW)
    nodes = s["nodes"]
    assert [n["id"] for n in nodes] == ["e9", "e2", "e8"]          # e1 and e8 are one story, led by the stronger e8
    merged = nodes[-1]
    assert merged["rules"] == ["CAP-01", "CAP-04"] and merged["family"] == "CAP" and merged["live"]
    assert {n["id"]: n["source"]["grade"] for n in nodes} == {"e9": "official", "e2": "reported", "e8": "official"}
    assert nodes[0]["live"] is False and nodes[1]["until"] is None
    assert s["window"]["start"] == NOW - timedelta(days=100) and s["window"]["until"] is None    # one live signal never expires
    assert s["kinds"] == 2 and s["live"] == 2
    lead = s["lead"]
    assert lead["id"] in ("e8", "e2") and lead["why"] and isinstance(lead["check_first"], list) and lead["who_to_contact"] == "CTO"
    assert s["axis"]["start"] == NOW - timedelta(days=365) and s["axis"]["today"] == NOW and s["axis"]["end"] > NOW


def test_signal_story_window_ends_when_the_last_live_signal_goes_cold_and_lead_prefers_core():
    from ri import signal_verdicts
    core = next((r for r in ("CAP-01", "MAN-01", "SRC-01", "COM-01", "PRG-06") if signal_verdicts.is_core(r)), None)
    rows = [_row("a", "REL-03", 10, expires=50), _row("b", core or "CAP-01", 30, expires=45, strength=1)]
    s = page.signal_story(rows, domain=None, now=NOW)
    assert s["window"] == {"start": NOW - timedelta(days=30), "until": NOW + timedelta(days=40)}
    assert s["axis"]["end"] == NOW + timedelta(days=40)
    if core and not signal_verdicts.is_core("REL-03"):
        assert s["lead"]["id"] == "b"                                   # a core kind leads even when weaker and older
    empty = page.signal_story([], now=NOW)
    assert (empty["nodes"], empty["window"], empty["lead"], empty["kinds"]) == ([], None, None, 0)


def test_story_contacts_skip_opted_out_people_and_rank_titles():
    buyers = [{"id": "1", "name": "Zed", "title": None, "suppressed": False}, {"id": "2", "name": "Amy", "title": "CTO", "suppressed": False},
              {"id": "3", "name": "Bo", "title": "CTO", "suppressed": True}]
    assert [p["id"] for p in page.story_contacts(buyers, "MAN-01")] == ["2", "1"]


# ------------------------------------------------------------------ the story on the company page
def test_account_page_carries_the_signal_story(world):  # noqa: F811
    c, h, o = world["c"], world["h"], world["o"]
    r = c.get(f"/api/accounts/{o['kestrel']}?target=true", headers=h("bdm"))
    assert r.status_code == 200
    story = r.json()["signal_story"]
    assert [n["rule_id"] for n in story["nodes"]] == ["COM-01", "COM-01"]           # two funding stories, oldest first
    assert all(n["source"]["grade"] == "official" and n["source"]["url"].startswith("https://kestrelpay.example/") for n in story["nodes"])
    assert story["nodes"][0]["date"] < story["nodes"][1]["date"]
    assert story["lead"]["rule_id"] == "COM-01" and story["lead"]["why"]
    assert [p["name"] for p in story["contacts"]] == ["Ada Clarke", "Cat Lind"]       # the opted-out person is left out
    assert "verification_status" in r.json()["signals"][0]
