"""Migration 0099: the tender sector check reads only the notices whose inputs changed, and the look-up for notices without an event is answered
from an index, not by reading every event."""
import json

from test_r3_opportunity import env  # noqa: F401  (fixture)
from test_r31_tender_sector import notice

from ri import tender_sector as sec


def _sector(conn, nid):
    return conn.execute("select buyer_sector, buyer_kind, sector_rules from procurement_notices where id=%s", (nid,)).fetchone()


def test_a_classified_notice_is_not_read_again_until_something_it_depends_on_changes(conn, env):  # noqa: F811
    org = str(conn.execute("insert into organizations(display_name) values ('Liseberg AB') returning id").fetchone()["id"])
    n = notice(conn, "1-2026", "Liseberg AB", org=org)
    goods = notice(conn, "2-2026", "Stadt Kiel", cpv=("30200000",))           # computer goods, not software work: classified all the same
    assert sec.classify_open(conn) == 2
    assert _sector(conn, n)["sector_rules"] == sec.RULES_VERSION and _sector(conn, goods)["buyer_sector"] == "not_icp"
    assert sec.classify_open(conn) == 0                                         # nothing changed: nothing is read
    conn.execute("update procurement_notices set last_status_check_at = now(), title = 'Another title' where id=%s", (n,))
    assert sec.classify_open(conn) == 0                                         # a column the sector is not made from

    # the model's answer
    conn.execute("update procurement_notices set summary=%s where id=%s", (json.dumps({"summary_en": "x", "buyer_sector": "bank"}), n))
    assert _sector(conn, n)["sector_rules"] is None
    assert sec.classify_open(conn) == 1 and _sector(conn, n)["buyer_sector"] == "banking"
    # the buyer's name
    conn.execute("update procurement_notices set buyer_name='Stadt Kiel Kämmerei' where id=%s", (goods,))
    assert sec.classify_open(conn) == 1
    # the linked account's segment (another column of the account changes nothing)
    conn.execute("update organizations set display_name='Liseberg Group AB' where id=%s", (org,))
    assert sec.classify_open(conn) == 0
    conn.execute("update organizations set segment='Digital commerce' where id=%s", (org,))
    assert _sector(conn, n)["sector_rules"] is None and sec.classify_open(conn) == 1
    # the CPV codes and the linked account itself
    conn.execute("update procurement_notices set service_codes=%s, buyer_org_id=NULL where id=%s", (["72200000"], n))
    assert sec.classify_open(conn) == 1


def test_new_rules_reclassify_every_open_notice(conn, env, monkeypatch):  # noqa: F811
    a, b = notice(conn, "1-2026", "Kreissparkasse Köln"), notice(conn, "2-2026", "Stadt Kiel")
    closed = notice(conn, "3-2026", "Stadt Bonn")
    conn.execute("update procurement_notices set status='cancelled' where id=%s", (closed,))
    assert sec.classify_open(conn) == 2
    monkeypatch.setattr(sec, "RULES_VERSION", sec.RULES_VERSION + 1)
    assert sec.classify_open(conn) == 2 and sec.classify_open(conn) == 0
    assert {_sector(conn, x)["sector_rules"] for x in (a, b)} == {sec.RULES_VERSION}
    assert _sector(conn, closed)["sector_rules"] is None                        # only open notices are classified


def test_the_due_check_uses_its_index_and_the_missing_event_check_opens_no_json(conn, env):  # noqa: F811
    # about as many as production (2,600 open notices, 11,700 tender events in Dec 2026)
    conn.execute("insert into procurement_notices(source_id, notice_id, buyer_name, status, deadline_at, official_url, sector_rules) "
                 "select 'procurement-ted', 'n' || i, 'Buyer ' || i, 'open', now() + interval '20 days', 'https://e.invalid/' || i, %s "
                 "from generate_series(1, 3000) i", (sec.RULES_VERSION,))
    conn.execute("insert into events(event_key, event_type, summary, attrs, extraction_model_version) "
                 "select 'k' || i, 'procurement_published', 's', jsonb_build_object('notice_id', 'n' || i, 'pad', repeat('x', 3000)), 'm' "
                 "from generate_series(1, 3000) i")
    conn.execute("analyze procurement_notices; analyze events")
    assert conn.execute("select notice_id from events where event_key='k7'").fetchone()["notice_id"] == "n7"

    def plan(sql, args=()):
        return "\n".join(r["QUERY PLAN"] for r in conn.execute("explain " + sql, args))

    due = plan("select n.id from procurement_notices n where n.status in ('open','amended') and (n.sector_rules is null or n.sector_rules < %s "
               "or n.sector_rules > %s) and n.deadline_at > now()", (sec.RULES_VERSION, sec.RULES_VERSION))
    assert "procurement_notices_sector_rules_idx" in due, due
    missing = plan("select n.id from procurement_notices n where n.status in ('open','amended','awarded') and not exists "
                   "(select 1 from events e where e.notice_id = n.notice_id) order by n.published_at desc nulls last limit 300")
    assert "e.notice_id" in missing and "attrs" not in missing, missing                   # no event's JSON is opened

    from ri.events.structured import backfill_procurement_events
    assert backfill_procurement_events(conn, 300) == 0                          # every notice has its event
