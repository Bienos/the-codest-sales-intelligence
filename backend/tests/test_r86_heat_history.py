"""Heat history for "Who is lighting up": the daily snapshot lane, the change in heat over 14 days on /api/buying-signals, and the side cards
(rising fastest, going cold, recipes seen most). Names are synthetic; history rows are written by hand."""
import json
from datetime import datetime, timedelta, timezone

from ri import heat_history as hh
from ri.api.buying_signals import FAMILIES
from ri.scheduler import LANE, run_maintenance
from test_r29_buying_signals import event, world  # noqa: F401  (the fixture is used by name)

NOW = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)
TODAY = datetime.now(timezone.utc).date()


# ------------------------------------------------------------------ pure
def _co(name, score, *, d14=None, new=False, since=None, rules=("CAP-01",), until=None, left=None, closes=False, sig_until=None):
    sigs = [{"rule_id": r, "warm": {"until": sig_until if i == 0 else None}} for i, r in enumerate(rules)]
    return {"organization": {"id": f"id-{name}", "name": name}, "heat": {"score": score}, "signals": sigs, "weeks": [0] * 12 + [1],
            "heat_change": {"d14": d14, "new": new, "since": since}, "warm": {"until": until, "left": left, "closes": closes}}


def test_heat_change_compares_with_the_snapshot_or_says_nothing():
    since = TODAY - timedelta(days=14)
    hist = {"since": since, "before": {"a": 40}}
    assert hh.heat_change(52, "a", hist) == {"d14": 12, "since": since, "before": 40, "new": False}
    assert hh.heat_change(30, "b", hist) == {"d14": 30, "since": since, "before": None, "new": True}       # cold then: lit up since
    assert hh.heat_change(30, "a", {"since": None, "before": {}})["d14"] is None                           # no snapshot that old
    assert hh.heat_change(None, "a", hist)["d14"] is None                                                   # nothing comparable now


def test_rising_takes_the_largest_gains_only():
    cs = [_co("A", 50, d14=3), _co("B", 70, d14=20), _co("C", 60, d14=-5), _co("D", 40, d14=None), _co("E", 30, d14=20, new=True)]
    got = hh.rising(cs)
    assert [r["name"] for r in got] == ["B", "E", "A"]                 # equal gains: the hotter first
    assert got[0]["d14"] == 20 and got[0]["weeks"][-1] == 1 and got[1]["new"] is True and got[0]["rule_id"] == "CAP-01"


def test_going_cold_lists_windows_ending_soon_first_then_the_largest_falls():
    soon, later = NOW + timedelta(days=4), NOW + timedelta(days=12)
    cs = [_co("Tender", 60, until=soon, left=0.1, closes=True, rules=("SRC-01", "CAP-01"), sig_until=soon),
          _co("Window", 80, until=later, left=0.3, rules=("MAN-01",), sig_until=later),
          _co("Far", 90, until=NOW + timedelta(days=60), d14=-2),        # a window ending in 60 days does not count, a fall does
          _co("Drop", 50, d14=-15), _co("Up", 50, d14=8), _co("Gone", 10, until=NOW - timedelta(days=1)),
          _co("Fresh", 40, d14=-40, new=True)]                            # "new" is not a fall
    got = hh.cooling(cs, NOW)
    assert [(c["name"], c["reason"]) for c in got] == [("Tender", "tender_closes"), ("Window", "window_ends"), ("Drop", "heat_down"), ("Far", "heat_down")]
    assert got[0]["until"] == soon and got[0]["days_left"] == 4 and got[0]["rule_id"] == "SRC-01" and got[0]["left"] == 0.1
    assert got[2]["d14"] == -15


def test_recipes_count_combinations_of_families_and_drop_ones_a_larger_combination_explains():
    cs = [_co("A", 80, rules=("MAN-01", "CAP-01", "COM-01")), _co("B", 70, rules=("MAN-01", "CAP-04", "COM-01")),
          _co("C", 60, rules=("MAN-03", "CAP-01")), _co("D", 50, rules=("SRC-01", "PRG-06")), _co("E", 40, rules=("CAP-01",))]
    got = hh.recipes(cs, FAMILIES)
    fams = [tuple(r["families"]) for r in got]
    assert fams[0] == ("CAP", "MAN") and got[0]["companies"] == 3      # MAN + CAP at A, B and C
    assert ("CAP", "MAN", "COM") in fams                               # A and B
    assert ("CAP", "COM") not in fams and ("MAN", "COM") not in fams   # the same two companies as CAP + MAN + COM: left out
    assert ("SRC", "PRG") in fams and len(got) <= hh.RECIPES
    top = got[0]
    assert top["rules"] == ["CAP-01", "MAN-01"]                        # the commonest kind of signal per family
    assert [e["name"] for e in top["examples"]] == ["A", "B", "C"]
    assert hh.recipes([_co("Solo", 10)], FAMILIES) == []


# ------------------------------------------------------------------ the snapshot lane
def _rows(conn, day=None):
    return {r["name"]: r for r in conn.execute(
        "select o.display_name as name, h.* from account_heat_history h join organizations o on o.id=h.organization_id"
        + (" where h.day=%s" if day else ""), (day,) if day else None)}


def test_snapshot_stores_each_target_companys_heat_once_a_day_and_prunes_old_rows(world, conn):  # noqa: F811
    o = world["o"]
    old = TODAY - timedelta(days=hh.KEEP_DAYS + 1)
    conn.execute("insert into account_heat_history(organization_id, day, score) values (%s,%s,10)", (o["kestrel"], old))
    first = hh.snapshot(conn)
    rows = _rows(conn, TODAY)
    # every target company with a live high-intent signal, whoever owns it; not the held-back one, the out-of-scope one or the old news
    assert set(rows) == {"Kestrel Pay", "Fjord Bank", "Owned Elsewhere"}
    page = world["c"].get("/api/buying-signals", headers=world["h"]("admin")).json()
    by = {c["organization"]["name"]: c["heat"] for c in page["companies"]}
    assert {n: r["score"] for n, r in rows.items()} == {n: by[n]["score"] for n in rows}        # exactly the page's heat
    assert rows["Kestrel Pay"]["parts"] == by["Kestrel Pay"]["parts"] and rows["Kestrel Pay"]["news"] == 2
    assert first == {"day": TODAY.isoformat(), "companies": 3, "pruned": 1}
    assert hh.snapshot(conn)["skipped"] == "done today"                # idempotent per day
    conn.execute("update account_heat_history set score=1 where day=%s", (TODAY,))
    assert hh.snapshot(conn, force=True)["companies"] == 3 and _rows(conn, TODAY)["Fjord Bank"]["score"] == by["Fjord Bank"]["score"]


def test_the_lane_runs_once_a_day_and_can_be_paused(world, conn):  # noqa: F811
    lane = LANE["heat_snapshot"]
    assert lane.can_pause and lane.every_s == 3600
    now = datetime.now(timezone.utc)
    out = run_maintenance(conn, now)
    assert out.get("heat_snapshot_companies") == 3 and "heat_snapshot_error" not in out
    conn.execute("update scheduler_lanes set last_run_at=%s, enabled=false where lane='heat_snapshot'", (now - timedelta(hours=2),))
    conn.execute("delete from account_heat_history")
    out = run_maintenance(conn, now + timedelta(minutes=5))
    assert "heat_snapshot_companies" not in out and not _rows(conn)    # paused: nothing written


# ------------------------------------------------------------------ on the endpoint
def test_buying_signals_carry_the_change_in_heat_and_the_side_cards(world, conn):  # noqa: F811
    c, h, o = world["c"], world["h"], world["o"]
    get = lambda q="": c.get(f"/api/buying-signals?{q}", headers=h("bdm")).json()      # noqa: E731

    body = get()                                                       # no history yet
    by = {x["organization"]["name"]: x for x in body["companies"]}
    assert by["Kestrel Pay"]["heat_change"] == {"d14": None, "since": None, "before": None, "new": False}
    m = body["movers"]
    assert m["rising"] == [] and m["history"]["since"] is None and m["history"]["first"] is None and m["history"]["change_days"] == 14
    assert all(x["reason"] in ("window_ends", "tender_closes") for x in m["cooling"])
    k_now, f_now = by["Kestrel Pay"]["heat"]["score"], by["Fjord Bank"]["heat"]["score"]

    # a snapshot 15 days ago (the latest between 14 and 28 days old), an older one, and one too recent to count
    since = TODAY - timedelta(days=15)
    ins = "insert into account_heat_history(organization_id, day, score, parts) values (%s,%s,%s,%s)"
    conn.execute(ins, (o["kestrel"], since, max(0, k_now - 9), json.dumps({"kinds": 1})))
    conn.execute(ins, (o["fjord"], since, min(100, f_now + 12), "{}"))
    conn.execute(ins, (o["kestrel"], TODAY - timedelta(days=40), 3, "{}"))
    conn.execute(ins, (o["kestrel"], TODAY - timedelta(days=5), 99, "{}"))
    conn.commit()

    body = get()
    by = {x["organization"]["name"]: x for x in body["companies"]}
    kc, fc = by["Kestrel Pay"]["heat_change"], by["Fjord Bank"]["heat_change"]
    assert kc["since"] == since.isoformat() and kc["d14"] == k_now - max(0, k_now - 9) and kc["new"] is False
    assert fc["d14"] == f_now - min(100, f_now + 12) < 0
    m = body["movers"]
    assert [r["name"] for r in m["rising"]] == ["Kestrel Pay"] and len(m["rising"][0]["weeks"]) == 13
    cold = {x["name"]: x for x in m["cooling"]}
    assert "Fjord Bank" in cold and cold["Fjord Bank"]["reason"] in ("heat_down", "window_ends", "tender_closes")
    assert m["history"]["first"] == (TODAY - timedelta(days=40)).isoformat() and m["history"]["since"] == since.isoformat()

    # a company that lit up since the snapshot is "new"; recipes need two families at one company
    event(conn, o["fjord"], "Fjord Bank", "funding", days=2)
    conn.commit()
    body = get()
    recipes = body["movers"]["recipes"]
    assert recipes and recipes[0]["families"] == ["PRG", "COM"] and recipes[0]["companies"] == 1
    assert recipes[0]["rules"] == ["PRG-06", "COM-01"] and recipes[0]["examples"][0]["name"] == "Fjord Bank"
    conn.execute("delete from account_heat_history where organization_id=%s", (o["fjord"],))
    conn.commit()
    fj = {x["organization"]["name"]: x for x in get()["companies"]}["Fjord Bank"]
    assert fj["heat_change"]["new"] is True and fj["heat_change"]["d14"] == fj["heat"]["score"]

    # the side cards follow the list's filters
    only = get("rule=PRG-06")
    assert [x["organization"]["name"] for x in only["companies"]] == ["Fjord Bank"]
    assert {r["name"] for r in only["movers"]["rising"]} <= {"Fjord Bank"}
    assert all(x["name"] == "Fjord Bank" for x in only["movers"]["cooling"])
    # another time window: the change is still read against the 90-day heat (the picture at the top)
    longer = {x["organization"]["name"]: x for x in get("days=365")["companies"]}
    assert longer["Kestrel Pay"]["heat_change"]["d14"] == kc["d14"]
    nopulse = {x["organization"]["name"]: x for x in get("days=365&pulse=false")["companies"]}
    assert nopulse["Kestrel Pay"]["heat_change"]["d14"] is None         # nothing comparable without it


def test_without_the_history_table_the_page_still_loads(world, conn, monkeypatch):  # noqa: F811
    def boom(*_a, **_k):
        raise RuntimeError("relation does not exist")
    monkeypatch.setattr(hh, "qa", boom)
    monkeypatch.setattr(hh, "q1", boom)
    got = hh.changes(conn, [world["o"]["kestrel"]], TODAY)
    assert got == {"since": None, "before": {}, "first": None, "latest": None}
