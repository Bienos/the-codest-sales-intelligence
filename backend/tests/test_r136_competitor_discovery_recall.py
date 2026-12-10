"""Discovery recall (ri/competitor_discovery.recall): how many of the firms people put in the tracker discovery finds by itself, per lane,
tier and origin. A lane that never ran is not measured, never 0%; firms discovery added itself are left out of the sample. Names are made up."""
from datetime import datetime, timezone

from ri import competitor_discovery as cd
from ri import competitor_readmodel as rm
from ri import competitors as ct

NOW = datetime(2026, 12, 10, 9, 0, tzinfo=timezone.utc)


def _cand(conn, name, key, status, *sources):
    cid = conn.execute("INSERT INTO competitor_candidates(name, name_key, status, competitor_key) VALUES (%s,%s,%s,%s) RETURNING id",
                       (name, name.lower(), status, key)).fetchone()["id"]
    for i, s in enumerate(sources):
        conn.execute("INSERT INTO competitor_candidate_sightings(candidate_id, source, source_ref) VALUES (%s,%s,%s)", (cid, s, f"{key}-{i}"))


def test_recall_counts_tracked_firms_each_lane_saw_and_leaves_unrun_lanes_unmeasured(conn):
    ct.load_seed(conn)
    rm.rebuild(conn)
    firms = conn.execute("SELECT c.key, c.name, rm.tier FROM competitors c JOIN competitor_read_model rm ON rm.competitor_key = c.key "
                         "WHERE NOT c.is_us AND c.retired_at IS NULL ORDER BY rm.tier, c.key").fetchall()
    a, b, promoted = firms[0], firms[1], firms[-1]
    _cand(conn, a["name"], a["key"], "known", "awards", "supplier_edges")
    _cand(conn, a["name"] + " SA", a["key"], "known", "awards")                     # a second spelling of the same firm counts once
    _cand(conn, b["name"], b["key"], "known", "supplier_edges")
    _cand(conn, promoted["name"], promoted["key"], "promoted", "awards")              # discovery's own find: not in the sample
    _cand(conn, "Brand New Firm", None, "new", "vendor_intel")                         # not tracked: no effect on recall, but the lane ran
    r = cd.recall(conn)
    assert r["reference"] == len(firms) - 1 and r["found"] == 2
    lanes = {x["source"]: x for x in r["lanes"]}
    assert lanes["awards"] == {"source": "awards", "measured": True, "found": 1}
    assert lanes["supplier_edges"] == {"source": "supplier_edges", "measured": True, "found": 2}
    assert lanes["vendor_intel"] == {"source": "vendor_intel", "measured": True, "found": 0}           # ran and found none: a real 0
    assert lanes["search"] == {"source": "search", "measured": False, "found": None}                  # never asked: unknown, not 0
    assert sum(g["reference"] for g in r["byTier"]) == r["reference"] and sum(g["found"] for g in r["byTier"]) == 2
    assert sum(g["reference"] for g in r["byOrigin"]) == r["reference"]
    missed = {m["key"] for m in r["missed"]}
    assert a["key"] not in missed and b["key"] not in missed and promoted["key"] not in missed
    assert r["missedTotal"] == r["reference"] - 2 and len(r["missed"]) == min(cd.RECALL_MISSED, r["missedTotal"])
    assert [m["tier"] for m in r["missed"]] == sorted(m["tier"] for m in r["missed"])               # strongest rivals missed come first


def test_search_counts_as_measured_once_a_query_ran(conn):
    ct.load_seed(conn)
    cd.sync_queries(conn)
    assert {x["source"]: x["measured"] for x in cd.recall(conn)["lanes"]}["search"] is False
    conn.execute("UPDATE competitor_discovery_queries SET runs = 1, last_run_at = %s WHERE fingerprint = "
                 "(SELECT fingerprint FROM competitor_discovery_queries LIMIT 1)", (NOW,))
    s = {x["source"]: x for x in cd.recall(conn)["lanes"]}["search"]
    assert s == {"source": "search", "measured": True, "found": 0}


def test_recall_on_an_empty_tracker_is_empty_not_an_error(conn):
    r = cd.recall(conn)
    assert r["reference"] == 0 and r["found"] == 0 and r["missed"] == [] and all(not x["measured"] for x in r["lanes"])
