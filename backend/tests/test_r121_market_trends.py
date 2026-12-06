"""Market trends (GET /api/market-trends): published figures, each with its source and link, and live counts of companies in the reader's
accounts with each kind of buying signal in the last 90 days. Company and firm names are invented."""
import json
import re
from datetime import timedelta

from test_r36_today import NOW, world  # noqa: F401  (pytest fixture)

ISO = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def test_every_published_figure_names_its_source_and_links_to_it():
    from ri import market_trends as m
    assert ISO.match(m.CHECKED)
    linked = [*m.SHORT, *m.TILES, *m.GROWTH["bars"], m.SPLIT, m.SEGMENTS, *m.SHIFTS, *m.FIRMS["bars"], m.JOURNEY, *m.BUYERS, *m.FINTECH, *m.REPORTS]
    for x in linked:
        assert str(x["url"]).startswith("https://"), x
    for x in [*m.TILES, *m.SHIFTS, *m.BUYERS, *m.FINTECH]:
        assert x["src"] and re.search(r"20\d\d", x["src"]), x                       # who said it, and when
    for r in m.REPORTS:
        assert ISO.match(r["date"]) and r["access"] in ("free", "abstract", "gated", "paywalled") and r["topic"] in ("money", "spend", "rivals", "buyers", "fintech")
    for d in m.DEADLINES["items"]:
        assert d["date"] is None or ISO.match(d["date"])
    assert [d["date"] for d in m.DEADLINES["items"] if d["date"]] == sorted(d["date"] for d in m.DEADLINES["items"] if d["date"])
    assert sum(p["v"] for p in m.SPLIT["parts"]) == 100
    assert all(a["to"] is None or a["to"].startswith("/") for a in m.ACTIONS)


def test_every_research_finding_has_a_source_a_date_and_both_languages():
    from ri import market_trends as m
    d = m.research()
    assert ISO.match(d["checked"]) and len(d["items"]) >= 40
    ids = {i["id"] for i in d["items"]}
    assert len(ids) == len(d["items"])
    for i in d["items"]:
        assert i["region"] in m.RESEARCH_REGIONS and i["topic"] in m.RESEARCH_TOPICS, i
        assert i["url"].startswith("https://") and ISO.match(i["date"]) and i["date"] <= d["checked"], i
        assert i["statement"] and i["so_what"] and i["pl"]["statement"] and i["pl"]["so_what"] and i["publisher"] and i["value"], i
    assert {r["key"] for r in d["regions"]} == set(m.RESEARCH_REGIONS)
    for r in d["regions"]:
        assert sum(1 for i in d["items"] if i["region"] == r["key"]) >= 5, r["key"]
    for dec in d["decisions"]:
        assert len(dec["evidence"]) >= 2 and set(dec["evidence"]) <= ids and dec["pl"]["head"] and dec["pl"]["us"], dec["key"]
    assert m.sources_read() > m.SOURCES_READ


def test_live_signal_counts_follow_the_reader_and_the_window(world, conn):  # noqa: F811
    c, h = world["c"], world["h"]
    r = c.get("/api/market-trends", headers=h("bdm"))
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["tiles"] and out["reports"] and out["checked"]
    sig = out["signals"]
    assert sig["days"] == 90 and sig["companies"] >= 1 and sig["rules"]
    ns = [x["n"] for x in sig["rules"]]
    assert ns == sorted(ns, reverse=True) and all(not x["rule"].startswith("NEG-") for x in sig["rules"])
    before = {x["rule"]: x["n"] for x in sig["rules"]}
    one = conn.execute("select id, rule_id, organization_id from signals where status = 'active' and organization_id is not null "
                       "and rule_id not like 'NEG-%%' order by created_at desc limit 1").fetchone()
    # a signal that has since expired still counts: it was found in the window
    conn.execute("update signals set status = 'expired' where id = %s", (one["id"],))
    conn.commit()
    assert {x["rule"]: x["n"] for x in c.get("/api/market-trends", headers=h("bdm")).json()["signals"]["rules"]} == before
    # one found more than 90 days ago does not, when it is that company's only signal of the kind
    conn.execute("update signals set created_at = %s where rule_id = %s and organization_id = %s", (NOW - timedelta(days=120), one["rule_id"], one["organization_id"]))
    conn.commit()
    after = {x["rule"]: x["n"] for x in c.get("/api/market-trends", headers=h("bdm")).json()["signals"]["rules"]}
    assert after.get(one["rule_id"], 0) == before[one["rule_id"]] - 1
    assert c.get("/api/market-trends", headers=h("nobody")).status_code in (401, 403)


def test_our_reviews_are_compared_with_the_most_reviewed_closest_rival(world, conn):  # noqa: F811
    from ri.market_trends import reviews
    assert reviews(conn) is None                                                     # no competitor seed yet: no comparison
    us = {"clutch": {"reviews": 27}, "pos": {"y": 5}, "headcount": {"n": 150}}
    conn.execute("insert into competitors(key, name, is_us, origin, profile, updated_by) values ('us','Us',true,'PL',%s,'test')", (json.dumps(us),))
    for key, n in (("rivalsoft", 103), ("smallsoft", 12)):
        prof = {"clutch": {"reviews": n}, "pos": {"y": 5}, "fs": {"score": 3}, "markets": ["UK", "DACH"], "headcount": {"n": 200}}
        conn.execute("insert into competitors(key, name, origin, profile, updated_by) values (%s,%s,'PL',%s,'test')", (key, key.title(), json.dumps(prof)))
    conn.commit()
    assert reviews(conn) == {"ours": 27, "rival": "Rivalsoft", "rival_key": "rivalsoft", "theirs": 103}
    out = world["c"].get("/api/market-trends", headers=world["h"]("bdm")).json()
    assert out["reviews"]["theirs"] == 103
