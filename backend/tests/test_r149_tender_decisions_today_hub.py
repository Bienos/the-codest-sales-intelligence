"""Tender bid/no-bid decisions with owner, reason, history and deadline reminders; the buyer's usual winner; and Today's competitor and
market sections. Nothing here writes to a CRM. Buyers, firms and notices are invented."""
from datetime import datetime, timedelta, timezone

from ri import tender_decisions as td
from test_r3_opportunity import env  # noqa: F401  (fixture)
from test_r4_api import world  # noqa: F401  (fixture)

NOW = datetime.now(timezone.utc)


def _tender(conn, notice, *, days=20, org=None, buyer="Gmina Przykład", status="open", title="Case management platform"):
    return str(conn.execute(
        "INSERT INTO procurement_notices(source_id, notice_id, buyer_name, buyer_org_id, title, country, published_at, deadline_at, status, official_url) "
        "VALUES ('procurement-ted',%s,%s,%s,%s,'POL',%s,%s,%s,'https://example.invalid/n') RETURNING id",
        (notice, buyer, org, title, NOW - timedelta(days=2), NOW + timedelta(days=days), status)).fetchone()["id"])


def _user(conn, email):
    return str(conn.execute("SELECT id FROM users WHERE email=%s", (email,)).fetchone()["id"])


def _award(conn, notice, buyer, winners, *, org=None, days_ago=100):
    conn.execute("INSERT INTO awarded_contracts(notice_id, buyer_name, buyer_country, buyer_org_id, title, cpv, winners, awarded_on, end_basis, relevant) "
                 "VALUES (%s,%s,'PL',%s,'IT services',ARRAY['72000000'],%s,%s,'assumed',true)", (notice, buyer, org, winners, (NOW - timedelta(days=days_ago)).date()))


def test_a_decision_needs_a_reason_for_no_bid_is_audited_and_scoped(world):
    c, h, e = world["c"], world["h"], world["env"]
    with world["app"].state.db.tx() as conn:
        nid = _tender(conn, "D-1")
        hidden = _tender(conn, "D-2", org=e["bank"])
        conn.execute("UPDATE crm_organizations SET owner_id=666 WHERE organization_id=%s", (e["bank"],))          # another seller's account
        old = _tender(conn, "D-3", status="superseded")
    assert c.put(f"/api/tenders/{nid}/decision", json={"stage": "no_bid"}, headers=h("bdm")).status_code == 422             # a no bid needs a reason
    r = c.put(f"/api/tenders/{nid}/decision", json={"stage": "bidding", "notes": "Partner with the local integrator"}, headers=h("bdm"))
    assert r.status_code == 200, r.text
    assert r.json()["changed"] and r.json()["decision"]["stage"] == "bidding" and r.json()["decision"]["owner"]["name"]
    r = c.put(f"/api/tenders/{nid}/decision", json={"stage": "no_bid", "reason": "no_capacity"}, headers=h("bdm")).json()
    assert r["decision"]["reason"] == "no_capacity" and r["decision"]["notes"] is None and [x["what"] for x in r["history"]][:2] == ["tender_decision_set"] * 2
    assert c.put(f"/api/tenders/{nid}/decision", json={"stage": "no_bid", "reason": "no_capacity"}, headers=h("bdm")).json()["changed"] is False   # same again
    assert c.put(f"/api/tenders/{hidden}/decision", json={"stage": "bidding"}, headers=h("bdm")).status_code == 404         # not theirs to see
    assert c.put(f"/api/tenders/{old}/decision", json={"stage": "bidding"}, headers=h("bdm")).status_code == 404            # a superseded notice
    assert c.put(f"/api/tenders/{nid}/decision", json={"stage": "bidding", "owner_id": "00000000-0000-0000-0000-000000000000"}, headers=h("bdm")).status_code == 422
    assert c.get(f"/api/tenders/{nid}/decision", headers=h("bdm")).json()["decision"]["stage"] == "no_bid"


def test_the_tenders_list_carries_decision_and_usual_winner_and_my_tenders_lists_owned_ones(world):
    c, h = world["c"], world["h"]
    with world["app"].state.db.tx() as conn:
        nid = _tender(conn, "D-4", buyer="Ministry of Examples")
        _award(conn, "AW-1", "Ministry  of Examples", ["Vendor Alpha", "Vendor Beta"])
        _award(conn, "AW-2", "ministry of examples", ["Vendor Alpha"], days_ago=400)
        other = _tender(conn, "D-5", buyer="Unknown Buyer")
    c.put(f"/api/tenders/{nid}/decision", json={"stage": "considering"}, headers=h("bdm"))
    items = {i["id"]: i for i in c.get(f"/api/tenders/notice/{nid}", headers=h("bdm")).json()["usual_winner"]["winners"] and [c.get(f"/api/tenders/notice/{nid}", headers=h("bdm")).json()]}
    one = items[nid]
    assert one["decision"]["stage"] == "considering" and one["usual_winner"]["basis"] == "name"
    assert [(w["name"], w["awards"]) for w in one["usual_winner"]["winners"]] == [("Vendor Alpha", 2), ("Vendor Beta", 1)]       # most awards first
    none = c.get(f"/api/tenders/notice/{other}", headers=h("bdm")).json()
    assert none["usual_winner"]["winners"] == [] and none["decision"] is None                                        # no history is said, never guessed
    mine = c.get("/api/tenders/mine", headers=h("bdm")).json()
    assert [i["id"] for i in mine["items"]] == [nid] and mine["counts"]["by_stage"]["considering"] == 1
    assert c.get("/api/tenders/mine", headers=h("bdm2")).json()["items"] == []


def test_a_bid_or_no_bid_answered_on_today_lands_in_the_decision_with_its_reason_and_undo_puts_it_back(world):
    c, h = world["c"], world["h"]
    with world["app"].state.db.tx() as conn:
        nid = _tender(conn, "D-6")
    key = f"tender:{nid}"
    assert c.post("/api/today/brief/items", json={"key": key, "outcome": "bid"}, headers=h("bdm")).status_code == 200
    d = c.get(f"/api/tenders/{nid}/decision", headers=h("bdm")).json()["decision"]
    assert d["stage"] == "bidding" and d["via"] == "today"
    c.post("/api/today/brief/items", json={"key": key, "outcome": "no_bid"}, headers=h("bdm"))
    assert c.get(f"/api/tenders/{nid}/decision", headers=h("bdm")).json()["decision"]["reason"] == "not_stated"             # no reason asked for yet
    assert c.post("/api/feedback", json={"key": key, "useful": False, "reason": "ghost_job", "shown_on": "today"}, headers=h("bdm")).status_code == 200
    d = c.get(f"/api/tenders/{nid}/decision", headers=h("bdm")).json()["decision"]
    assert (d["stage"], d["reason"]) == ("no_bid", "other")                                                          # the reason given there is kept
    c.post("/api/today/brief/items", json={"key": key, "outcome": "undo"}, headers=h("bdm"))
    assert c.get(f"/api/tenders/{nid}/decision", headers=h("bdm")).json()["decision"]["stage"] == "bidding"          # back to what it was before
    c.put(f"/api/tenders/{nid}/decision", json={"stage": "submitted"}, headers=h("bdm"))
    c.post("/api/today/brief/items", json={"key": key, "outcome": "undo"}, headers=h("bdm"))
    assert c.get(f"/api/tenders/{nid}/decision", headers=h("bdm")).json()["decision"]["stage"] == "submitted"        # a later change stands


def test_reminders_come_once_per_step_and_deadline_and_only_for_open_decisions(world):
    c, h = world["c"], world["h"]
    with world["app"].state.db.tx() as conn:
        a = _tender(conn, "D-7", days=13)
        b = _tender(conn, "D-8", days=30)
        dead = _tender(conn, "D-9", days=1)
        uid = _user(conn, "bdm@x")
    for n in (a, b, dead):
        c.put(f"/api/tenders/{n}/decision", json={"stage": "bidding"}, headers=h("bdm"))
    c.put(f"/api/tenders/{dead}/decision", json={"stage": "no_bid", "reason": "other"}, headers=h("bdm"))
    assert td.due_step(NOW + timedelta(days=13), NOW) == 14 and td.due_step(NOW + timedelta(days=5), NOW) == 7
    assert td.due_step(NOW + timedelta(days=1), NOW) == 2 and td.due_step(NOW + timedelta(days=15), NOW) is None and td.due_step(NOW - timedelta(days=1), NOW) is None
    with world["app"].state.db.tx() as conn:
        assert td.make_reminders(conn, NOW)["made"] == 1                          # a: 13 days left is the 14-day step; b is too far; the no-bid has none
        assert td.make_reminders(conn, NOW)["made"] == 0                          # once
        conn.execute("UPDATE procurement_notices SET deadline_at = deadline_at - interval '8 days' WHERE id=%s", (a,))
        assert td.make_reminders(conn, NOW)["made"] == 1                          # a moved deadline starts again, at its own step (5 days: the 7-day one)
        rows = conn.execute("SELECT days_before FROM tender_reminders WHERE user_id=%s ORDER BY days_before", (uid,)).fetchall()
        assert [r["days_before"] for r in rows] == [7, 14]
    brief = c.get("/api/today/brief", headers=h("bdm")).json()
    assert [(r["id"], r["step"]) for r in brief["tender_reminders"]] == [(a, 7)]                                    # the current deadline's step only
    assert c.get("/api/today/brief", headers=h("bdm2")).json()["tender_reminders"] == []                           # nobody else's


def test_today_shows_rival_moves_at_my_accounts_the_market_and_the_review_queue_to_those_who_review(world):
    from ri import competitors as ct
    c, h, e = world["c"], world["h"], world["env"]
    with world["app"].state.db.tx() as conn:
        conn.execute("UPDATE organizations SET in_master_list=true, list_eligibility='Eligible', entity_type='company', company_ownership='unknown', "
                     "country_code='GB', segment='Payments' WHERE id=%s", (e["bank"],))           # a target account
        ct.load_seed(conn)
        key = conn.execute("SELECT key FROM competitors WHERE NOT is_us AND retired_at IS NULL ORDER BY key LIMIT 1").fetchone()["key"]
        conn.execute("INSERT INTO competitor_cases(competitor_key, organization_id, status, confidence, year, url, url_hash, client_name) "
                     "VALUES (%s,%s,'read','high',%s,'https://example.invalid/case','hash-1','Example Bank')", (key, e["bank"], NOW.year))
        conn.execute("INSERT INTO competitor_moves(competitor_key, happened_on, move_type, headline, source_url, grade, impact, status, added_by, reviewed_by, reviewed_at) "
                     "VALUES (%s,%s,'offer','Launches a payments squad','https://example.invalid/m','official',1,'confirmed','collector:sitemap','auto:own-site',now())",
                     (key, NOW.date().isoformat()))
        conn.execute("INSERT INTO competitor_moves(competitor_key, happened_on, move_type, headline, source_url, grade, impact, status, added_by) "
                     "VALUES (%s,%s,'hiring','Hiring sales in DACH','https://example.invalid/h','official',2,'candidate','collector:careers')", (key, NOW.date().isoformat()))
    hub = c.get("/api/today/brief", headers=h("analyst")).json()["hub"]
    assert [m["headline"] for m in hub["rival_moves"]] == ["Launches a payments squad"]
    m = hub["rival_moves"][0]
    assert m["by_rule"] is True and m["rule"] == "own-site" and m["accounts"][0]["id"] == e["bank"] and m["accounts"][0]["basis"] == "case_study"
    assert hub["review"] == {"waiting": 1, "link": "/admin/competitor-moves"}                                           # analysts manage competitors
    assert c.get("/api/today/brief", headers=h("bdm")).json()["hub"]["review"] is None                              # sellers do not review
    assert hub["market"] is not None and hub["market"]["kind"] in ("patterns", "picture", "none", "pending")


def test_the_reminder_lane_runs_in_the_scheduler(conn):
    from ri.scheduler import LANE
    assert LANE["tender_reminders"].every_s == 3600 and LANE["tender_reminders"].can_pause


def test_peek_reads_what_is_kept_without_waiting_for_a_read():
    from ri.page_cache import PageCache
    now = [0.0]
    cache = PageCache(ttl=10, stale=60, clock=lambda: now[0])
    assert cache.peek("k") is None                                  # nothing kept
    cache.put("k", "v", cache.generation)
    assert cache.peek("k") == ("v", True)                           # fresh
    now[0] = 30
    assert cache.peek("k") == ("v", False)                          # past its time to live, still usable while a new read runs
    now[0] = 100
    assert cache.peek("k") is None                                  # too old to show


def test_migration_0142_copies_earlier_today_answers_once_and_only_for_real_tenders(world):
    """The copy runs on the production database at deploy: the latest answer per tender, the reason the seller gave beside it, and nothing for
    undone answers, other items, tenders that no longer exist or a second run."""
    from pathlib import Path
    sql = (Path(__file__).parents[1] / "migrations" / "0142_tender_decisions.sql").read_text()
    with world["app"].state.db.tx() as conn:
        n1, n2, n3 = _tender(conn, "M-1"), _tender(conn, "M-2"), _tender(conn, "M-3")
        uid = _user(conn, "bdm@x")
        ev = lambda key, outcome, minutes: conn.execute(   # noqa: E731
            "INSERT INTO product_events(user_id, event, detail, at) VALUES (%s,'today_item',%s::jsonb, now() - make_interval(mins => %s))",
            (uid, f'{{"key": "{key}", "outcome": "{outcome}"}}', minutes))
        ev(f"tender:{n1}", "bid", 30)
        ev(f"tender:{n1}", "no_bid", 10)                       # the latest answer wins
        ev(f"tender:{n2}", "bid", 20)
        ev(f"tender:{n3}", "no_bid", 5)
        ev("signal:00000000-0000-0000-0000-000000000000:00000000-0000-0000-0000-000000000001", "done", 5)          # not a tender
        ev("tender:00000000-0000-0000-0000-0000000000aa", "bid", 5)                                               # a tender that does not exist
        conn.execute("INSERT INTO signal_feedback(user_id, item_key, item_kind, useful, reason, shown_on) VALUES (%s,%s,'tender',false,'ghost_job','today')",
                     (uid, f"tender:{n1}"))
        conn.execute("DROP TABLE tender_reminders; DROP TABLE tender_decisions;")                                  # as before the migration
        conn.execute(sql)
        conn.execute(sql)                                                                                          # re-runnable
        got = {r["notice_id"]: r for r in conn.execute("SELECT notice_id::text, stage, reason, via, decided_by FROM tender_decisions").fetchall()}
    assert set(got) == {n1, n2, n3}
    assert (got[n1]["stage"], got[n1]["reason"], got[n1]["via"], got[n1]["decided_by"]) == ("no_bid", "other", "backfill", "bdm@x")   # ghost job is filed under other
    assert got[n2]["stage"] == "bidding" and got[n2]["reason"] is None
    assert got[n3]["stage"] == "no_bid" and got[n3]["reason"] == "not_stated"                                       # a no bid with no reason on record
