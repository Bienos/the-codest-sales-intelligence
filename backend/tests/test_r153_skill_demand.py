"""The technology demand index: weekly counts of open engineering ads per technology, from the ads our scans read. A thin week stores nothing,
a rival's own ads are not market demand, and no trend is claimed before a baseline exists. Ads are invented."""
from datetime import datetime, timedelta, timezone

from ri import market_pulse as mp

NOW = datetime(2026, 12, 19, 8, tzinfo=timezone.utc)


def _ads(conn, n, tech, *, competitor=None, tag="a", seen_days=1):
    for i in range(n):
        conn.execute("INSERT INTO job_postings(provider, board, job_id, employer_name, title, open_status, tech_keywords, last_seen_at, competitor_key) "
                     "VALUES ('test','b',%s,'Example Co','Engineer','open',%s,%s,%s)",
                     (f"{tag}-{tech[0]}-{i}", tech, NOW - timedelta(days=seen_days), competitor))


def test_a_thin_week_stores_nothing(conn):
    _ads(conn, 50, ["python"])
    out = mp.skill_snapshot(conn, NOW)
    assert out == {"skills_skipped_ads": 50}
    assert conn.execute("SELECT count(*) n FROM market_metrics WHERE metric LIKE 'skill.%'").fetchone()["n"] == 0
    assert mp.skills(conn, NOW) is None                                                    # nothing known: not a zero


def test_the_snapshot_counts_open_non_rival_ads_per_technology_once_a_week(conn):
    from ri.competitors import load_seed
    load_seed(conn)
    rival = conn.execute("SELECT key FROM competitors WHERE NOT is_us LIMIT 1").fetchone()["key"]
    _ads(conn, 150, ["python", "aws"], tag="p")
    _ads(conn, 60, ["java"], tag="j")
    _ads(conn, 3, ["rust"], tag="r")                               # named by too few ads to be reported
    _ads(conn, 40, ["python"], competitor=rival, tag="rv")        # a rival's own hiring is not what buyers ask for
    _ads(conn, 30, ["python"], tag="old", seen_days=40)           # not seen by a scan for weeks: probably gone
    out = mp.skill_snapshot(conn, NOW)
    assert out["skills_stored"] == 1 + 3                           # the sample, python, aws, java (rust is below the floor)
    rows = {r["subject"]: float(r["value"]) for r in conn.execute("SELECT subject, value FROM market_metrics WHERE metric IN ('skill.ads','skill.sample')")}
    assert rows == {"all": 213.0, "python": 150.0, "aws": 150.0, "java": 60.0}
    assert mp.skill_snapshot(conn, NOW + timedelta(days=1))["skills_stored"] == 0                  # Sunday, the same ISO week: the first reading stays
    got = mp.skills(conn, NOW)
    assert got["sample"] == 213 and got["weeks"] == 1 and got["rising"] == [] and got["falling"] == []   # one reading: no trend claimed
    assert [(r["tech"], r["share"], r["change_pts"]) for r in got["top"][:2]] == [("aws", 70.4, None), ("python", 70.4, None)]


def test_a_baseline_four_weeks_back_gives_rising_and_falling_and_only_real_moves(conn):
    def store(week_start, total, counts):
        wk = mp.week_of(week_start)
        conn.execute("INSERT INTO market_metrics(metric, subject, period, value) VALUES ('skill.sample','all',%s,%s)", (wk, total))
        for tech, n in counts.items():
            conn.execute("INSERT INTO market_metrics(metric, subject, period, value) VALUES ('skill.ads',%s,%s,%s)", (tech, wk, n))
    store(NOW - timedelta(weeks=4), 1000, {"python": 300, "rust": 20, "cobol": 100, "java": 200})
    store(NOW, 1000, {"python": 302, "rust": 50, "cobol": 40, "java": 220})
    got = mp.skills(conn, NOW)
    by = {r["tech"]: r for r in got["top"]}
    assert by["rust"]["change_pts"] == 3.0 and by["cobol"]["change_pts"] == -6.0 and by["python"]["change_pts"] == 0.2
    assert [r["tech"] for r in got["rising"]] == ["rust"]                      # java +2 points is only 10% of its share: not a move
    assert [r["tech"] for r in got["falling"]] == ["cobol"]
    assert got["weeks"] == 2


def test_the_weekly_lane_stores_the_snapshot_and_the_pulse_carries_it(conn):
    _ads(conn, 210, ["python"])
    out = mp.schedule(conn, NOW)
    assert out["skills_stored"] == 2
    from ri.access import Principal
    p = Principal("u", "a@x", "admin", "", None, frozenset({"today.read"}))
    assert mp.pulse(conn, p, NOW)["skills"]["top"][0]["tech"] == "python"
    assert mp.pulse(conn, Principal("u", "a@x", "marketing", "", None, frozenset()), NOW)["skills"] is None      # needs today.read
