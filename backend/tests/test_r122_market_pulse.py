"""Market pulse (ri/market_pulse.py): rival groups, what rivals did, who grows and shrinks, demand by market, a weekly history of rival
numbers, and quarterly revenue of US-listed firms read from SEC filings. Firm names and figures are invented."""
import json
from datetime import datetime, timedelta, timezone

from test_r36_today import NOW, world  # noqa: F401  (pytest fixture)


def _concept(rows):
    return json.dumps({"units": {"USD": rows}})


def _q(start, end, val, filed, accn="0000000000-26-000001"):
    return {"start": start, "end": end, "val": val, "filed": filed, "form": "10-Q", "accn": accn}


def _firm(conn, key, origin, *, n=None, trend=None, jobs=None, reviews=None, pl=False, ai=1, fs=1, reference=False):
    prof = {"pos": {"x": 5, "y": 5}, "fs": {"score": fs}, "ai": {"score": ai}, "markets": ["UK", "DACH"], "headcount": {"n": n} if n else {},
            "revenue": {"value": f"{key} revenue", "trend": trend, "source": "https://example.org/r", "asOf": str(NOW.year - 1)} if trend else {"value": "Not found"},
            "clutch": {"reviews": reviews} if reviews is not None else {}, "jobs": {"n": jobs, "source": "https://example.org/j"} if jobs is not None else {}}
    if pl:
        prof["plDelivery"] = True
    conn.execute("insert into competitors(key, name, origin, reference, profile, updated_by) values (%s,%s,%s,%s,%s,'test')",
                 (key, key.replace("-", " ").title(), origin, reference, json.dumps(prof)))


def test_each_firm_belongs_to_exactly_one_group():
    from ri.market_pulse import segment_of
    assert segment_of({"origin": "PL", "headcount": {"n": 150}}) == "pl_house"
    assert segment_of({"origin": "PL", "headcount": {}}) == "pl_house"                  # unknown size counts as a software house
    assert segment_of({"origin": "PL", "headcount": {"n": 800}, "plDelivery": True}) == "pl_scale"
    assert segment_of({"origin": "US", "plDelivery": True}) == "in_pl"                 # delivery from Poland wins over origin
    assert segment_of({"origin": "UA"}) == "eu" and segment_of({"origin": "EU"}) == "eu" and segment_of({"origin": "US"}) == "us"


def test_a_revenue_direction_from_an_old_figure_says_nothing():
    from ri.market_pulse import trend_of
    assert trend_of({"revenue": {"trend": "up", "asOf": "2025"}}, NOW) == "up"
    assert trend_of({"revenue": {"trend": "up", "asOf": "2022"}}, NOW) is None          # a 2022 figure is not the market now
    assert trend_of({"revenue": {"trend": "unknown", "asOf": "2026-09"}}, NOW) is None
    assert trend_of({"revenue": {"value": "Not found"}}, NOW) is None


def test_quarters_ignore_year_to_date_figures_and_keep_the_latest_restatement():
    from ri.market_pulse import parse_concepts, yoy
    a = _concept([_q("2025-07-01", "2025-09-30", 100, "2025-11-01"), _q("2025-01-01", "2025-09-30", 290, "2025-11-01"),     # 9 months: ignored
                  _q("2026-07-01", "2026-09-30", 110, "2026-11-01")])
    b = _concept([_q("2026-07-01", "2026-09-30", 112, "2026-12-01"), _q("2026-04-01", "2026-06-30", 105, "2026-08-01")])      # restated later
    qs = parse_concepts([a, b, "not json"])
    assert [q["end"] for q in qs] == ["2025-09-30", "2026-06-30", "2026-09-30"] and qs[-1]["val"] == 112
    assert yoy(qs)["pct"] == 12.0
    assert yoy(qs[1:]) is None                                       # no quarter a year earlier: no growth figure


def test_sec_reader_stores_quarters_and_names_the_firms_it_could_not_read(world, conn):  # noqa: F811
    from ri import market_pulse as mp
    seen = []

    def fetch(url):
        seen.append(url)
        if "CIK0001352010" not in url:          # only EPAM answers; every other filer is "not found"
            return None
        if url.endswith("/Revenues.json"):
            raise RuntimeError("timeout")
        return _concept([_q("2025-07-01", "2025-09-30", 1_000_000_000, "2025-11-05"), _q("2026-07-01", "2026-09-30", 1_050_000_000, "2026-11-05",
                                                                                        "0001352010-26-000052")])
    out = mp.collect_sec(conn, fetch, NOW)
    conn.commit()
    assert out["stored"] == 2 and "EPAM" not in out["failed"] and "ACN" in out["failed"]
    assert all(u.startswith("https://data.sec.gov/api/xbrl/companyconcept/") for u in seen)
    rows = mp.listed(conn)
    assert rows == [{"ticker": "EPAM", "name": "EPAM", "key": "epam", "quarter_end": "2026-09-30", "pct": 5.0, "revenue_m": 1050.0,
                     "url": "https://www.sec.gov/Archives/edgar/data/1352010/000135201026000052/", "trend": [5.0]}]
    assert mp.collect_sec(conn, fetch, NOW)["stored"] == 0          # nothing new: nothing written
    assert not mp.sec_due(conn, datetime(2026, 12, 20, tzinfo=timezone.utc))     # Q3 stored; Q4 cannot be filed before ~100 days
    assert mp.sec_due(conn, datetime(2027, 2, 1, tzinfo=timezone.utc))


def test_weekly_history_is_written_once_per_week_and_turns_into_a_trend(world, conn):  # noqa: F811
    from ri import market_pulse as mp
    for i, jobs in enumerate((10, 20, 30)):
        _firm(conn, f"house-{i}", "PL", n=100, trend="down", jobs=jobs, reviews=10 + i)
    conn.commit()
    then = NOW - timedelta(weeks=13)
    assert mp.snapshot(conn, then)["stored"] == 9                     # 3 firms x (jobs, reviews, headcount)
    assert mp.snapshot(conn, then)["stored"] == 0                     # same week again: nothing
    conn.execute("update competitors set profile = jsonb_set(profile, '{jobs,n}', to_jsonb((profile->'jobs'->>'n')::int / 2)) where key like 'house-%%'")
    mp.snapshot(conn, NOW)
    conn.commit()
    pulse = world["c"].get("/api/market-trends", headers=world["h"]("bdm")).json()["pulse"]
    seg = next(s for s in pulse["segments"] if s["key"] == "pl_house")
    assert seg["roles_change"] == {"now": 30, "then": 60, "firms": 3, "weeks": 13, "pct": -50.0}
    assert seg["revenue"] == {"up": 0, "flat": 0, "down": 3, "known": 3} and seg["headcount_median"] == 100


def test_the_page_carries_the_pulse_for_people_who_may_read_it(world, conn):  # noqa: F811
    c, h = world["c"], world["h"]
    _firm(conn, "growsoft", "PL", n=120, trend="up", ai=3, fs=3)
    _firm(conn, "bigsoft", "PL", n=2000, trend="down")
    _firm(conn, "usco", "US", n=5000, trend="up", pl=True)
    _firm(conn, "eurosoft", "EU", n=900, trend="flat")
    day = (NOW - timedelta(days=30)).date().isoformat()
    for key, kind, impact in (("growsoft", "offer", 2), ("bigsoft", "ma_buy", 3), ("usco", "market", 1)):
        conn.execute("insert into competitor_moves(competitor_key, happened_on, move_type, headline, so_what, source_url, grade, impact, status, added_by) "
                     "values (%s,%s,%s,%s,'Matters to us','https://example.org/m','reported',%s,'confirmed','test')", (key, day, kind, f"{key} does a {kind}", impact))
    conn.execute("insert into competitor_moves(competitor_key, happened_on, move_type, headline, source_url, grade, impact, status, added_by) "
                 "values ('growsoft','2019','offer','An old move from long ago','https://example.org/o','reported',1,'confirmed','test')")
    conn.execute("insert into competitor_moves(competitor_key, happened_on, move_type, headline, source_url, grade, impact, status, added_by) "
                 "values ('growsoft',%s,'pricing','Unreviewed pricing guess','https://example.org/p','estimate',1,'candidate','test')", (day,))
    conn.commit()
    r = c.get("/api/market-trends", headers=h("bdm"))
    assert r.status_code == 200, r.text
    pu = r.json()["pulse"]
    assert {s["key"] for s in pu["segments"]} == {"pl_house", "pl_scale", "in_pl", "eu"}
    assert pu["moves_total"] == 3                                     # the 2019 move and the unreviewed candidate are not counted
    f = {x["key"]: x for x in pu["focus"]}
    assert f["growth"]["n"] == 1 and f["offer"]["n"] == 1 and f["market"]["n"] == 1 and f["pricing"]["n"] == 0
    assert [m["firm"] for m in pu["latest_moves"]] == ["Bigsoft", "Growsoft"]          # medium and high impact only, biggest first on the same day
    assert {m["firm"] for m in pu["movers"]["up"]} == {"Growsoft", "Usco"} and [m["firm"] for m in pu["movers"]["down"]] == ["Bigsoft"]
    regions = pu["demand"]["regions"]
    assert [x["key"] for x in regions] == ["UK", "DACH", "Nordics", "PL", "US", "EU"]
    assert sum(x["now"] for x in regions) <= r.json()["signals"]["companies"]
    assert isinstance(pu["listed"], list)


def test_the_polish_it_job_board_size_is_kept_weekly(world, conn):  # noqa: F811
    from ri import market_pulse as mp
    assert mp.job_market(conn, NOW) is None
    mp.record_job_market(conn, 12000, "https://justjoin.it/sitemaps/active-jobs/part0.xml", NOW - timedelta(weeks=13))
    mp.record_job_market(conn, 9000, "https://justjoin.it/sitemaps/active-jobs/part0.xml", NOW)
    mp.record_job_market(conn, 9999, "https://justjoin.it/sitemaps/active-jobs/part0.xml", NOW)      # same week again: the first reading stays
    mp.record_job_market(conn, 0, "https://justjoin.it/sitemaps/active-jobs/part0.xml", NOW + timedelta(weeks=1))  # an empty read is not a market
    conn.commit()
    jm = mp.job_market(conn, NOW)
    assert jm["offers"] == 9000 and jm["change_13w"] == -25.0 and jm["change_4w"] is None


def test_won_deal_billing_mix_counts_unfilled_deals_as_not_known_and_is_for_managers_only(world, conn):  # noqa: F811
    from ri import market_pulse as mp
    assert mp.billing(conn, NOW)["now"] == {"won": 0, "known": 0, "fixed": 0, "share": None}           # no deals: unknown, not 0%
    conn.execute("insert into crm_field_map(role, entity, field_key, name, field_type) values ('billing_model','deal','bm1','Billing model','enum')")
    conn.execute("insert into crm_field_options(field_key, option_id, label) values ('bm1','11','Fixed price'), ('bm1','12','Time & materials')")
    deals = [(1, "11", 10), (2, "11", 40), (3, "12", 60), (4, "12", 100), (5, None, 20),        # last 12 months: 2 of 4 known are fixed price
             (6, "12", 400), (7, "11", 500),                                                    # the 12 before: too few known for a share
             (8, "11", 900)]                                                                    # older still: not counted
    for i, bm, days in deals:
        conn.execute("insert into crm_deals(crm_id, title, status, billing_model_raw, won_time) values (%s,%s,'won',%s,%s)",
                     (i, f"Deal {i}", bm, NOW - timedelta(days=days)))
    conn.execute("insert into crm_deals(crm_id, title, status, billing_model_raw, won_time) values (9,'Lost one','lost','11',%s)", (NOW - timedelta(days=5),))
    conn.commit()
    b = mp.billing(conn, NOW)
    assert b["now"] == {"won": 5, "known": 4, "fixed": 2, "share": 50}
    assert b["before"] == {"won": 2, "known": 2, "fixed": 1, "share": None}
    c, h = world["c"], world["h"]
    assert c.get("/api/market-trends", headers=h("bdm")).json()["pulse"]["billing"] is None          # company-wide deal mix: managers and admins only


def test_every_decision_has_a_page_with_an_action_and_known_live_signals():
    from ri.market_pulse import FOCUS, REGIONS
    from ri.market_trends import DECISION_PAGES, research
    known = {"billing", "jobs", "listed", "ai_first", "fs_heavy"} | {f"moves:{k}" for k, _, _ in FOCUS} | {f"demand:{k}" for k, _, _ in REGIONS}
    assert set(DECISION_PAGES) == {d["key"] for d in research()["decisions"]}
    for key, page in DECISION_PAGES.items():
        assert page["to"].startswith("/") and page["cta"], key
        assert page["watch"] and set(page["watch"]) <= known, key
