"""Competitor tracker, quarterly snapshots: one per firm per quarter, never rewritten, and a firm that moved since an earlier quarter is named."""
import json
from datetime import date, datetime, timezone

from ri import competitors as ct


def test_snapshot_once_per_quarter_and_never_rewritten(conn):
    ct.load_seed(conn)
    now = datetime(2026, 12, 5, tzinfo=timezone.utc)
    first = ct.snapshot(conn, now)
    firms = conn.execute("select count(*) n from competitors where retired_at is null").fetchone()["n"]
    assert first["taken"] == firms                                     # every firm, us included
    assert ct.snapshot(conn, now)["taken"] == 0                        # the same quarter again adds nothing
    conn.execute("update competitor_snapshots set overlap = 1 where competitor_key='deviniti'")
    assert ct.snapshot(conn, now)["taken"] == 0
    assert conn.execute("select overlap from competitor_snapshots where competitor_key='deviniti'").fetchone()["overlap"] == 1
    assert ct.quarter_of(date(2026, 1, 31)) == "2026-Q1" and ct.quarter_of(date(2026, 10, 1)) == "2026-Q4"


def test_a_firm_that_moved_since_an_earlier_quarter_is_named(conn):
    ct.load_seed(conn)
    d = ct.tracker(conn)
    dev = next(c for c in d["competitors"] if c["key"] == "deviniti")
    assert dev["history"] == [] and dev["mover"] is None             # no snapshot yet: nothing to compare with
    earlier = "2000-Q1"
    for c in d["competitors"]:
        moved = c["key"] == "deviniti"
        conn.execute("insert into competitor_snapshots(competitor_key, quarter, tier, overlap, pos_x, pos_y) values (%s,%s,%s,%s,%s,%s)",
                     (c["key"], earlier, 2 if moved else c["tier"], c["overlap"]["total"] - (20 if moved else 0), c["pos"]["x"], c["pos"]["y"]))
    d = ct.tracker(conn)
    by = {c["key"]: c for c in d["competitors"]}
    m = by["deviniti"]["mover"]
    assert m and m["since"] == earlier and m["tierFrom"] == 2 and m["overlap"] == 20 and m["from"] is None
    assert by["deviniti"]["history"][0]["quarter"] == earlier
    assert sum(1 for c in d["competitors"] if c["mover"]) == 1         # nobody else moved


def test_reviews_gained_since_a_snapshot_up_to_a_year_ago(conn):
    ct.load_seed(conn)
    d = ct.tracker(conn)
    c = next(x for x in d["competitors"] if isinstance((x.get("clutch") or {}).get("reviews"), int) and x["clutch"]["reviews"] > 10)
    assert c["reviewsGained"] is None                                   # nothing stored yet
    q = ct.quarter_of(date.today())
    year_ago, too_old = f"{int(q[:4]) - 1}{q[4:]}", f"{int(q[:4]) - 2}{q[4:]}"
    for qq, n in ((too_old, 1), (year_ago, c["clutch"]["reviews"] - 7)):
        conn.execute("insert into competitor_snapshots(competitor_key, quarter, tier, score) values (%s,%s,2,%s)", (c["key"], qq, json.dumps({"reviews": n})))
    c = next(x for x in ct.tracker(conn)["competitors"] if x["key"] == c["key"])
    assert c["reviewsGained"] == {"n": 7, "since": year_ago}           # the two-year-old snapshot is ignored
