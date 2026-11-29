"""30 Nov 2026: two extension rules (rules/signal_extensions.csv), end to end.

* SRC-07 pre-tender notice: Find a Tender planning releases (UK1 pipeline, UK2 preliminary market engagement, UK3 planned procurement) are
  kept now instead of being dropped, stored with status 'planning', and a software one at one of our accounts becomes a pre-tender signal.
  TED prior information notices stored before the rule existed are judged by it once (lane new_rules_backfilled).
* SRC-08 known outsourcer: a competitor case study whose named client matches one of our accounts becomes an event and a low-strength
  signal for two years from the page's date. It never appears among the signals offered for outreach.
No network: Find a Tender, pages and the model are faked."""
from datetime import datetime, timedelta, timezone

import httpx

from test_r1_pipeline import NOW, activate, client, env, ocds  # noqa: F401  (fixtures and helpers)
from test_r80_competitor_cases import CASE, FakeAsk, answer, budget_on, site, t1

from ri import competitor_cases as cc
from ri import competitors as ct
from ri.ingest.pipeline import run_source
from ri.ingest.process import process_run
from ri.signals.persist import backfill_new_rules
from ri.sources.procurement import FindTenderConnector


def signals(conn, rule):
    return conn.execute("select s.*, e.attrs from signals s join events e on e.id=s.event_id where s.rule_id=%s order by s.created_at", (rule,)).fetchall()


def test_find_a_tender_planning_release_becomes_a_pre_tender_signal(conn, env):
    activate(conn, "procurement-uk-fts")
    uk3 = ocds("ocds-x-101", ["planning"], "planned", "2027-03-01T12:00:00Z")
    uk1_update = ocds("ocds-x-102", ["planningUpdate"], "active", "2027-05-01T12:00:00Z")
    goods = {**ocds("ocds-x-103", ["planning"], "planned", "2027-03-01T12:00:00Z"),
             "tender": {"title": "Office furniture", "status": "planned", "items": [{"classification": {"id": "39100000"}}]}}
    body = {"releases": [uk3, uk1_update, goods, ocds("ocds-x-104", ["tender"], "active", "2026-12-20T12:00:00Z")], "links": {}}
    c = FindTenderConnector(client(lambda r: httpx.Response(200, json=body)), now_fn=lambda: NOW)
    res = run_source(conn, c, resolve_org=lambda n: env["org"])
    process_run(conn, res, resolve_org=lambda n: env["org"], now=NOW)
    st = {r["notice_id"]: r["status"] for r in conn.execute("select notice_id, status from procurement_notices")}
    assert st == {"ocds-x-101": "planning", "ocds-x-102": "planning", "ocds-x-104": "open"}       # furniture never stored
    pre = signals(conn, "SRC-07")
    assert {s["attrs"]["notice_id"] for s in pre} == {"ocds-x-101", "ocds-x-102"}
    assert all(s["demand_tier"] == "D2" and s["strength"] == 2 for s in pre)
    assert pre[0]["expires_at"] - pre[0]["effective_from"] == timedelta(days=365)
    assert [s["attrs"]["notice_id"] for s in signals(conn, "SRC-01")] == ["ocds-x-104"]             # the open tender stays SRC-01


def test_notices_stored_before_the_rule_existed_are_judged_once(conn, env):
    from ri.events.structured import emit_procurement_events
    from ri.ingest.process import finish_event
    nid = conn.execute("insert into procurement_notices(source_id, notice_id, buyer_name, buyer_org_id, title, status, official_url, country, service_codes, "
                       "published_at, last_status_check_at) values ('procurement-ted','111-2026','Example Bank',%s,'Prior information notice: core banking "
                       "software development services','planning','https://ted.europa.eu/en/notice/-/detail/111-2026','GBR','{72200000}',%s,%s) returning id",
                       (env["org"], NOW - timedelta(days=30), NOW)).fetchone()["id"]
    eid = emit_procurement_events(conn, str(nid), "new")
    conn.execute("update signal_rule_versions set status='defined_not_activated' where rule_id='SRC-07'")   # as before the rule was switched on
    finish_event(conn, eid, now=NOW)
    conn.execute("update events set first_observed_at = now() - interval '2 days' where id=%s", (eid,))
    conn.execute("update signal_rule_versions set status='active', created_at=now() - interval '1 day' where rule_id='SRC-07'")
    conn.commit()
    assert signals(conn, "SRC-07") == []
    out = backfill_new_rules(conn, NOW)
    assert out == {"events_judged": 1, "signals_made": 1, "more": 0}
    assert backfill_new_rules(conn, NOW)["events_judged"] == 0                                         # judged once
    ev = conn.execute("select attrs from events where id=%s", (eid,)).fetchone()["attrs"]
    assert ev["rules_judged"] == ["SRC-07@1.0.0"]
    assert {s["rule_id"] for s in conn.execute("select rule_id from signals where event_id=%s", (eid,))} == {"SRC-07"}   # only the new rule ran


def test_a_competitor_case_naming_our_account_is_a_known_outsourcer_signal_never_offered_for_outreach(conn, env):
    ct.load_seed(conn)
    budget_on(conn)
    firm = t1(conn)
    conn.execute("insert into organization_aliases(organization_id,alias,alias_norm) values (%s,'Kestrel Bank','kestrel bank')", (env["org"],))
    conn.commit()
    base = firm["url"].rstrip("/")
    paths = ["/case-studies/kestrel-bank", "/case-studies/anonymous-insurer", "/case-studies/old-work"]
    pages = {"/case-studies/old-work": CASE.replace("2026-05-04", "2022-02-01")}
    ask = FakeAsk({base + paths[1]: answer(client_name="", client_described="a Nordic insurer", quote=""),
                   base + paths[2]: answer()})
    now = datetime(2026, 11, 30, 9, 0, tzinfo=timezone.utc)
    out = cc.run(conn, fetch=site(firm["url"], paths, pages), ask=ask, now=now, only=firm["key"])
    assert out["read"] == 3 and out["linked"] == 2
    evs = conn.execute("select * from events where event_type='competitor_client_case' order by attrs->>'case_date' desc").fetchall()
    assert len(evs) == 2                                         # the anonymous case gives no event: it is not about an account
    assert all(str(e["subject_org_id"]) == env["org"] for e in evs)
    assert [e["verification_status"] for e in evs] == ["verified", "stale"]          # a 2022 case study is past the two-year window
    assert evs[0]["attrs"]["competitor"] == firm["name"] and evs[0]["attrs"]["case_date"] == "2026-05-04"
    sig = signals(conn, "SRC-08")
    assert len(sig) == 1 and sig[0]["attrs"]["case_date"] == "2026-05-04"           # the 2022 case is older than two years: no signal
    assert sig[0]["demand_tier"] == "D4" and sig[0]["strength"] == 1
    assert sig[0]["expires_at"].date().isoformat() == "2028-05-03"
    # never offered for a signal campaign, and refused if asked for
    from ri.outbound.signal_campaigns import NO_OUTREACH, signal_options
    from ri.access import Principal
    admin = Principal(user_id="u", email="a@x", role="admin", team="t", pipedrive_user_id=None)
    assert "SRC-08" in NO_OUTREACH and "SRC-08" not in {o["rule_id"] for o in signal_options(conn, admin)}
    # reading the same pages again makes no second event
    cc.run(conn, fetch=site(firm["url"], paths, pages), ask=FakeAsk(), now=now + timedelta(days=8), only=firm["key"])
    assert conn.execute("select count(*) n from events where event_type='competitor_client_case'").fetchone()["n"] == 2
