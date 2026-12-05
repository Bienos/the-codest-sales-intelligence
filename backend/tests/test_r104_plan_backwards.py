"""Plan backwards (build 6 of the playbook plan): the forecast's funnel run in reverse, with ranges, start-by dates and the decks'
benchmarks shown beside our rates but never mixed into them."""
from datetime import date, datetime, timedelta, timezone

import pytest

from ri.config import Settings
from ri.forecast import backwards as bw_mod
from ri.forecast import service
from test_r64_forecast import NOW, history  # noqa: F401 - the fixture is used by name

NAMES = ["Webform MQL", "DISCOVERY", "SQL", "Proposal/Shortlist", "Commercials/NDA"]


def mk_inp(conv=(55, 50, 45, 40, 60), decided=(40, 40, 40, 40, 40), days=(10, 18, 25, 30, 21), k=20.0, inbound=2.0, out_idx=1, in_idx=0,
           reply=(2.5, 3000), positive=(25.0, 80), dfp=(60.0, 20), target=0.0, deal_value=120000.0):
    stages = []
    for i, (c, n, d) in enumerate(zip(conv, decided, days, strict=True)):
        moved = round(n * c / 100)
        stages.append({"id": 100 + i, "name": NAMES[i], "prior": {"conv": c, "days": d},
                       "measured": {"conv": c if n else None, "decided": n, "moved_on": moved, "lost": n - moved, "still_open": 0, "days": d, "days_n": n},
                       "used": {"conv": c, "days": d}})

    def rate(pair):
        return {"prior": pair[0], "measured": pair[0], "n": pair[1], "used": pair[0]}
    return {"year": 2027, "currency": "EUR", "target": target, "prior_strength": k, "stages": stages,
            "reply_rate": rate(reply), "positive_share": rate(positive), "deal_from_positive": rate(dfp),
            "inbound_per_month": {"setting": None, "measured": inbound, "used": inbound},
            "deal_value": {"prior": deal_value, "measured": None, "n": 0, "used": deal_value},
            "outbound_entry": {"stage_id": 100 + out_idx, "index": out_idx}, "inbound_entry": {"stage_id": 100 + in_idx, "index": in_idx}}


def test_the_reverse_plan_run_forwards_gives_back_the_target():
    inp = mk_inp(inbound=0.5)
    bw = bw_mod.build(inp, NOW)
    p = bw_mod.plan(bw, 6)
    for i, s in enumerate(p["stages"]):                                   # deals needed at any stage win exactly the clients asked for
        assert bw_mod.forward(bw, {i: s["deals"]}) == pytest.approx(6)
    in_idx, out_idx = bw["inbound"]["entry_index"], bw["outbound"]["entry_index"]
    assert 0 < p["from_inbound"] < 6
    assert bw_mod.forward(bw, {in_idx: 0.5 * 3, out_idx: p["outbound_deals"]}) == pytest.approx(6)    # inbound at its pace + outbound's share
    reply, positive, dfp = (r["used"] for r in bw["outbound"]["rates"])
    assert p["people"] * reply * positive * dfp == pytest.approx(p["outbound_deals"])                  # people contacted become those deals
    assert bw["stages"][0]["per_client"]["point"] == pytest.approx(1 / (0.55 * 0.50 * 0.45 * 0.40 * 0.60))
    many = bw_mod.plan(bw_mod.build(mk_inp(inbound=50), NOW), 3)         # inbound alone covers it: outbound needs nobody
    assert many["from_outbound"] == 0 and many["people"] == 0


def test_ranges_hold_the_point_and_widen_as_the_deals_behind_a_rate_shrink():
    def width(n):
        b = bw_mod.build(mk_inp(decided=(n,) * 5), NOW)
        s = b["stages"][0]
        assert s["per_client"]["low"] < s["per_client"]["point"] < s["per_client"]["high"]
        assert s["conv_range"]["low"] < s["conv"] < s["conv_range"]["high"]
        return s["per_client"]["high"] - s["per_client"]["low"], s["conv_range"]["high"] - s["conv_range"]["low"], s["thin"]
    w0, w10, w200 = width(0), width(10), width(200)
    assert w0[0] > w10[0] > w200[0] and w0[1] > w10[1] > w200[1]
    assert w10[2] is True and w200[2] is False                           # under 20 deals the rate is mostly the prior
    o = bw_mod.build(mk_inp(reply=(2.5, 50)), NOW)["outbound"]
    o_big = bw_mod.build(mk_inp(reply=(2.5, 20000)), NOW)["outbound"]
    assert o["people_per_deal"]["high"] - o["people_per_deal"]["low"] > o_big["people_per_deal"]["high"] - o_big["people_per_deal"]["low"]
    assert bw_mod.build(mk_inp(), NOW)["stages"] == bw_mod.build(mk_inp(), NOW)["stages"]        # fixed seed: same answer each time


def test_start_by_is_the_quarter_end_less_the_sum_of_median_stage_days():
    days = (10, 18, 25, 30, 21)
    b = bw_mod.build(mk_inp(days=days, out_idx=1, in_idx=0), NOW)
    assert b["outbound"]["cycle_days"] == sum(days[1:]) and b["inbound"]["cycle_days"] == sum(days)
    q4, q1 = b["quarters"][0], b["quarters"][1]
    assert (q4["label"], q4["start"], q4["end"]) == ("Q4 2026", "2026-10-01", "2026-12-31")
    assert (q1["label"], q1["start"], q1["end"]) == ("Q1 2027", "2027-01-01", "2027-03-31")
    assert date.fromisoformat(q1["outbound_by"]) == date(2027, 3, 31) - timedelta(days=sum(days[1:]))
    assert date.fromisoformat(q1["outbound_from"]) == date(2027, 1, 1) - timedelta(days=sum(days[1:]))
    assert date.fromisoformat(q1["inbound_by"]) == date(2027, 3, 31) - timedelta(days=sum(days))
    assert q4["late"] is True and q1["late"] is False                   # 94 days before 31 March is 27 December: still ahead on 27 November
    assert [q["label"] for q in bw_mod.quarters(datetime(2026, 12, 31, tzinfo=timezone.utc), 2)] == ["Q4 2026", "Q1 2027"]


def test_deck_benchmarks_are_shown_beside_our_rates_and_never_mixed_into_them(monkeypatch):
    inp = mk_inp()
    before = bw_mod.build(inp, NOW)
    monkeypatch.setitem(bw_mod.DECK_BENCHMARKS, "opportunity_to_client", {"label": "x", "low": 90.0, "high": 99.0, "mid": 95.0})
    monkeypatch.setitem(bw_mod.DECK_BENCHMARKS, "reply_rate", {"label": "x", "low": 40.0, "high": 60.0, "mid": 50.0})
    after = bw_mod.build(inp, NOW)
    assert after["stages"] == before["stages"] and after["outbound"] == before["outbound"]
    cmp = {c["key"]: c for c in after["benchmarks"]["compare"]}
    assert cmp["sql_to_won"]["ours"] == pytest.approx(0.45 * 0.40 * 0.60) and cmp["sql_to_won"]["decks"] == pytest.approx(0.40 * 0.95)
    assert cmp["mql_to_won"]["ours"] == pytest.approx(0.55 * 0.50 * 0.45 * 0.40 * 0.60)
    assert cmp["proposal_to_won"]["ours"] == pytest.approx(0.40 * 0.60) and cmp["reply_rate"]["ours"] == pytest.approx(0.025)
    assert "not ours" in after["benchmarks"]["source"]


def test_default_clients_come_from_the_revenue_target():
    assert bw_mod.build(mk_inp(target=1_000_000, deal_value=120000), NOW)["default_clients"] == 3      # a quarter of 8.3 deals, rounded up
    assert bw_mod.build(mk_inp(target=0), NOW)["default_clients"] == 2


def test_forecast_payload_carries_the_plan_on_real_history_and_on_placeholders(conn, history):  # noqa: F811
    p = service.build(conn, Settings(pipedrive_pipeline_id=2, pipedrive_stage_id=7), now=NOW, use_cache=False)
    b = p["backwards"]
    assert "error" not in b, b
    assert [s["name"] for s in b["stages"]] == NAMES and b["outbound"]["entry_name"] == "DISCOVERY"
    assert b["stages"][0]["decided"] == 3 and b["stages"][0]["thin"] is True
    assert b["stages"][0]["to_won"] == pytest.approx(p["inputs"]["stages"][0]["win_chance"])          # the same rates the forecast uses
    conn.execute("delete from crm_stages")
    q = service.build(conn, Settings(), now=NOW + timedelta(seconds=1), use_cache=False)
    assert q["stages_source"] == "placeholder" and "error" not in q["backwards"] and q["backwards"]["stages"]
