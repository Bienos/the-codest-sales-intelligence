"""The Market page's charts (ri/market_live.py): 12 weekly counts per kind of finding, ICP tenders by country, competitor moves and the
forecast pipeline (forecast settings first). Reads only."""
from datetime import datetime, timedelta, timezone

from ri import market_live as ml
from ri.db import jb
from test_r3_opportunity import env  # noqa: F401  (fixture: seeds the sources)

NOW = datetime(2026, 12, 17, 12, 0, tzinfo=timezone.utc)          # a Thursday


def test_week_starts_are_mondays_ending_with_the_running_week():
    w = ml.week_starts(NOW)
    assert len(w) == 12 and all(d.weekday() == 0 for d in w) and w[-1].date().isoformat() == "2026-12-14"


def test_tenders_by_country_and_the_icp_series(conn, env):
    for i, (country, sector) in enumerate([("DEU", "banking"), ("DEU", "financial_services"), ("POL", "banking"), ("FRA", "not_icp")]):
        conn.execute("INSERT INTO procurement_notices(source_id, notice_id, buyer_name, title, status, deadline_at, country, first_seen_at, buyer_sector) "
                     "VALUES ('procurement-ted', %s, 'Buyer', 'T', 'open', %s, %s, %s, %s)",
                     (f"n{i}", NOW + timedelta(days=20), country, NOW - timedelta(days=8), sector))
    out = ml.build(conn, NOW, with_competitors=False)
    assert out["tenders"][0] == {"country": "DEU", "n": 2, "banks": 1} and {t["country"] for t in out["tenders"]} == {"DEU", "POL"}
    icp = next(t for t in out["trends"] if t["key"] == "icp_tenders")
    assert icp["last_week"] == 3 and len(icp["points"]) == 12 and out["competitors"] is None


def test_pipeline_follows_the_forecast_settings(conn, env):
    conn.execute("INSERT INTO forecast_settings(id, settings, updated_by, updated_at) VALUES (1, %s, 't', now()) "
                 "ON CONFLICT (id) DO UPDATE SET settings=EXCLUDED.settings", (jb({"pipeline_id": 77}),))
    assert ml.pipeline_id(conn) == 77
    p = ml.pipeline(conn, NOW, None)
    assert p["pipeline_id"] is None and p["stages"] == []
