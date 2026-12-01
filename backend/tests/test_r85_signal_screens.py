"""Three designed screens: the signal directory (with each signal's measured outcome), campaigns from a signal recipe (signals that must
all be true at the same company), and signals at competitors' clients. Names are invented; nothing calls Lemlist or Pipedrive."""
import json
from datetime import datetime, timedelta, timezone

from test_r11_hunters import _org, _signal
from test_r23_people_campaigns import NOW, market, settings  # noqa: F401  (pytest fixture)
from test_r65_competitors import api  # noqa: F401  (pytest fixture)

from ri import signal_outcomes as so
from ri.db import q1
from ri.ingest.process import finish_event

T = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)


# ------------------------------------------------------------------ measured outcome per signal
def _first_seen(conn, org, rule, days_ago):
    _signal(conn, org, rule)
    conn.execute("update signals set created_at=%s where organization_id=%s and rule_id=%s", (T - timedelta(days=days_ago), org, rule))


def _crm(conn, crm_id, org):
    conn.execute("insert into crm_organizations(crm_id, name, organization_id) values (%s,'x',%s)", (crm_id, org))


def test_measured_outcome_counts_meetings_and_new_deals_within_60_days_of_the_first_signal(conn):
    orgs = [_org(conn, f"Synthetic Bank {i}", "GB", "Bank", 1000, f"b{i}.example") for i in range(13)]
    for i, o in enumerate(orgs[:12]):
        _first_seen(conn, o, "COM-01", 100 + i)                    # first seen 100 to 111 days ago: settled
        _crm(conn, i + 1, o)
    _first_seen(conn, orgs[12], "COM-01", 20)                       # too recent to have had its 60 days: not in the rate
    when = lambda o_days, after: T - timedelta(days=o_days) + timedelta(days=after)        # noqa: E731
    # bank 0: a meeting on the company 10 days after; bank 1: a meeting on one of its deals; bank 2: a new deal 30 days after
    conn.execute("insert into crm_activities(crm_id, crm_org_id, type, done, done_at) values (1, 1, 'meeting', true, %s)", (when(100, 10),))
    conn.execute("insert into crm_deals(crm_id, crm_org_id, title, status, add_time) values (50, 2, 'old', 'open', %s)", (T - timedelta(days=400),))
    conn.execute("insert into crm_activities(crm_id, crm_deal_id, type, due_at) values (2, 50, 'meeting', %s)", (when(101, 5),))
    conn.execute("insert into crm_deals(crm_id, crm_org_id, title, status, add_time) values (51, 3, 'new', 'open', %s)", (when(102, 30),))
    # not counted: a call (not a meeting), a meeting 90 days after, a deal before the signal
    conn.execute("insert into crm_activities(crm_id, crm_org_id, type, done, done_at) values (3, 4, 'call', true, %s)", (when(103, 3),))
    conn.execute("insert into crm_activities(crm_id, crm_org_id, type, done, done_at) values (4, 5, 'meeting', true, %s)", (when(104, 90),))
    conn.execute("insert into crm_deals(crm_id, crm_org_id, title, status, add_time) values (52, 6, 'before', 'open', %s)", (when(105, -3),))
    # a rule with few companies: too few to tell
    _first_seen(conn, orgs[0], "SRC-01", 90)
    uid = conn.execute("insert into users(email, display_name, role) values ('s@x','s','bdm') returning id").fetchone()["id"]
    uid2 = conn.execute("insert into users(email, display_name, role) values ('t@x','t','bdm') returning id").fetchone()["id"]
    for u, useful, key in ((uid, True, "a"), (uid2, False, "a"), (uid, True, "b")):
        conn.execute("insert into signal_feedback(user_id, item_key, item_kind, rule_id, useful, reason, updated_at) values (%s,%s,'signal','COM-01',%s,%s,%s)",
                     (u, key, useful, None if useful else "other", T - timedelta(days=5)))
    r = so.measured(conn, now=T)
    by = {x["rule_id"]: x for x in r["rules"]}
    com = by["COM-01"]
    assert (com["n"], com["meetings"], com["met"], com["deals"], com["in_crm"], com["recent"]) == (12, 3, 2, 1, 12, 1)
    assert com["enough"] and com["rate"] == 3 / 12
    assert com["useful"] == {"yes": 2, "no": 1}
    src = by["SRC-01"]
    assert (src["n"], src["enough"], src["rate"], src["useful"]) == (1, False, None, {"yes": 0, "no": 0})       # "too few to tell"
    # a window that starts after the first signals sees none of them
    short = {x["rule_id"]: x for x in so.measured(conn, now=T, days=90)["rules"]}["COM-01"]
    assert (short["n"], short["recent"]) == (0, 1)


def test_a_company_counts_once_from_its_first_signal_of_a_kind(conn):
    o = _org(conn, "Synthetic Repeat Bank", "GB", "Bank", 1000, "repeat.example")
    _first_seen(conn, o, "CAP-01", 30)                                                       # first seen 30 days ago, so recent
    conn.execute("insert into events(event_key,event_type,subject_org_id,summary,extraction_model_version,verification_status) values ('k2','funding_announced',%s,'s','t','verified')", (o,))
    eid = conn.execute("select id from events where event_key='k2'").fetchone()["id"]
    conn.execute("insert into signals(event_id, rule_id, rule_version, organization_id, strength, demand_tier, verification_status, effective_from, reason_code, created_at) "
                 "values (%s,'CAP-01','1.0.0',%s,2,'D4','verified', now(), 'r', %s)", (eid, o, T - timedelta(days=500)))   # but it first showed it long ago
    assert [x for x in so.measured(conn, now=T)["rules"] if x["rule_id"] == "CAP-01"] == []


# ------------------------------------------------------------------ the directory (Signal library)
def test_library_signals_carry_the_directory_fields(conn, market):  # noqa: F811
    c, h = market["c"], market["h"]
    r = c.get("/api/library/signals", headers=h("bdm"))
    assert r.status_code == 200, r.text
    d = r.json()
    by = {i["rule_id"]: i for i in d["items"]}
    com = by["COM-01"]
    assert com["verdict"] == "core" and com["evidence_grade"] == "A" and com["family"] == "COM" and com["outreach"] is True
    assert com["live"] == 3                     # Kestrel, Fenwick, Quiet Bank; Harbour is another seller's, Old News has expired
    assert com["play"] and com["angle"].startswith("New funding")
    assert com["outcome"]["n"] == 0 and com["outcome"]["rate"] is None and d["outcomes"]["min_companies"] == 10
    assert by["SRC-01"]["commercial_questions"][0].startswith("Is The Codest eligible")
    assert by["NEG-05"]["verdict"] is None and by["NEG-05"]["outreach"] is False and by["NEG-05"]["outcome"] is None
    assert by["PRG-06"]["live"] == 1
    assert c.get("/api/signals/measured", headers=h("bdm")).json()["follow_days"] == 60


# ------------------------------------------------------------------ campaigns from a recipe
def add_signal(conn, oid, name, domain, kind="payments"):
    """A second verified signal at an existing company, the way the pipeline stores one."""
    etype, attrs, text = {"payments": ("programme_announced", {"programme_domain": "payments_rail", "named_systems": ["SEPA Instant"], "programme_status": "implementation"},
                                       f"{name} starts a SEPA Instant programme")}[kind]
    when = NOW - timedelta(days=5)
    doc = conn.execute("insert into source_documents(source_id, external_id, version_key, canonical_url, title, published_at, content_text) values ('verify-original-page',%s,'1',%s,%s,%s,%s) returning id",
                       (f"d2-{name}", f"https://{domain}/news2", text, when, text)).fetchone()["id"]
    ev = conn.execute("insert into events(event_key,event_type,subject_org_id,pub_at,event_at,event_at_known,summary,attrs,other_entity_roles,extraction_model_version,verification_status,independent_origin_group) "
                      "values (%s,%s,%s,%s,%s,true,%s,%s,'[]','test','verified',%s) returning id", (f"e2-{name}", etype, oid, when, when, text, json.dumps({"source_tier": "S3", **attrs}), f"g2-{name}")).fetchone()["id"]
    cl = conn.execute("insert into claims(subject,predicate,object_json,evidence_anchor,anchor_verified,claim_kind,status,source_document_id) values (%s,'announced',%s,%s,true,'quote','supported',%s) returning id",
                      (name, json.dumps({"url": f"https://{domain}/news2"}), text, doc)).fetchone()["id"]
    conn.execute("insert into event_claims(event_id, claim_id) values (%s,%s)", (ev, cl))
    finish_event(conn, str(ev), now=NOW)
    conn.commit()


def test_a_recipe_finds_only_companies_where_every_must_signal_is_live(conn, market):  # noqa: F811
    c, h, o = market["c"], market["h"], market["o"]
    add_signal(conn, o["open"], "Kestrel Pay", "kestrel.example")                     # Kestrel now shows funding AND a payments programme
    anyof = c.post("/api/signal-campaigns/preview", json={"rule_ids": ["COM-01", "PRG-06"]}, headers=h("bdm")).json()
    assert anyof["companies"] == 4 and anyof["match"] == "any"                         # one of them is enough: as before
    both = c.post("/api/signal-campaigns/preview", json={"rule_ids": ["COM-01", "PRG-06"], "match": "all"}, headers=h("bdm"))
    assert both.status_code == 200, both.text
    d = both.json()
    assert d["match"] == "all" and d["companies"] == 1 and [i["company"] for i in d["items"]] == ["Kestrel Pay"]
    k = d["items"][0]
    assert k["rules"] == ["COM-01", "PRG-06"] and k["family_counts"] == {"COM": 1, "PRG": 1}
    # live counts for the recipe: three people on file at Kestrel, all three can be emailed, nobody is in a campaign yet
    assert (d["people_on_file"], d["people_with_email"], d["people_in_campaign"]) == (3, 3, 0)
    assert {x["rule_id"] for x in d["plays"]} == {"COM-01", "PRG-06"} and next(x for x in d["plays"] if x["rule_id"] == "PRG-06")["play"]["id"] == "SP-04"
    assert d["draft"]["company"] == "Kestrel Pay" and d["draft"]["body"].startswith("Hello Ada,") and "{{" not in d["draft"]["body"]
    assert "@" not in both.text
    # must show funding, and either a payments programme or a tender: still Kestrel only
    mixed = c.post("/api/signal-campaigns/preview", json={"rule_ids": ["COM-01"], "match": "all", "any_rule_ids": ["PRG-06", "SRC-01"]}, headers=h("bdm")).json()
    assert [i["company"] for i in mixed["items"]] == ["Kestrel Pay"]
    # an either-of signal must also be one that may be used for outreach
    assert c.post("/api/signal-campaigns/preview", json={"rule_ids": ["COM-01"], "match": "all", "any_rule_ids": ["SRC-08"]}, headers=h("bdm")).status_code == 422

    # the saved draft keeps the recipe, and a rebuild uses it again
    r = c.post("/api/signal-campaigns", json={"rule_ids": ["COM-01", "PRG-06"], "match": "all", "per_account": 2}, headers=h("bdm"))
    assert r.status_code == 200, r.text
    cid = r.json()["id"]
    row = q1(conn, "select name, rule_ids, filters from signal_campaigns where id=%s", (cid,))
    assert row["rule_ids"] == ["COM-01", "PRG-06"] and row["filters"]["match"] == "all" and row["filters"]["all_rule_ids"] == ["COM-01", "PRG-06"]
    assert " and " in row["name"]
    det = c.get(f"/api/signal-campaigns/{cid}", headers=h("bdm")).json()
    assert {m["company"] for m in det["members"]} == {"Kestrel Pay"}
    assert c.post(f"/api/signal-campaigns/{cid}/rebuild", headers=h("bdm")).json()["accounts"] == 1
    # an "any" campaign still behaves as before
    cid2 = c.post("/api/signal-campaigns", json={"rule_ids": ["COM-01", "PRG-06"]}, headers=h("bdm")).json()["id"]
    assert "match" not in q1(conn, "select filters from signal_campaigns where id=%s", (cid2,))["filters"]
    assert c.get(f"/api/signal-campaigns/{cid2}", headers=h("bdm")).json()["summary"]["companies_with_signal"] == 4


# ------------------------------------------------------------------ signals at competitors' clients
def _case(conn, key, org, url, year=2025, ongoing=False):
    conn.execute("insert into competitor_cases(competitor_key, url, url_hash, status, client_name, organization_id, year, ongoing, finance) "
                 "values (%s,%s,md5(%s),'read','x',%s,%s,%s,true)", (key, url, url, org, year, ongoing))


def test_their_clients_lists_our_accounts_a_rival_names_with_their_own_signals_first(conn, api):  # noqa: F811
    c, h = api
    ids = {r["display_name"]: str(r["id"]) for r in conn.execute("select id, display_name from organizations")}
    kestrel, other = ids["Kestrel Bank"], ids["Other Bank"]
    quiet = _org(conn, "Quiet Mutual", "GB", "Insurance", 900, "quiet.example")
    _case(conn, "software-mind", kestrel, "https://softwaremind.com/case/kestrel", ongoing=True)
    _case(conn, "netguru", kestrel, "https://netguru.com/case/kestrel", year=2024)
    _case(conn, "software-mind", quiet, "https://softwaremind.com/case/quiet")
    _case(conn, "software-mind", other, "https://softwaremind.com/case/other")
    conn.execute("insert into competitor_cases(competitor_key, url, url_hash, status, client_name) values ('netguru','https://netguru.com/case/anon',md5('a'),'read','Unknown Ltd')")
    _signal(conn, quiet, "COM-01")                                                      # the client's own buying signal
    _signal(conn, kestrel, "SRC-08")                                                    # the rival's case study: not the client's own signal
    conn.commit()
    d = c.get("/api/competitors/clients", headers=h("admin")).json()
    assert [i["name"] for i in d["items"]] == ["Quiet Mutual", "Kestrel Bank", "Other Bank"]        # the one with its own signal first
    assert (d["clients"], d["with_signal"]) == (3, 1)
    q = d["items"][0]
    assert q["has_signal"] and [s["rule_id"] for s in q["signals"]] == ["COM-01"] and q["signals"][0]["verdict"] == "core" and q["family_counts"] == {"COM": 1}
    k = d["items"][1]
    assert not k["has_signal"] and k["signals"] == [] and {r["key"] for r in k["rivals"]} == {"software-mind", "netguru"}
    sm = next(r for r in k["rivals"] if r["key"] == "software-mind")
    assert sm["cases"][0]["url"] == "https://softwaremind.com/case/kestrel" and sm["cases"][0]["ongoing"] is True
    # a seller sees only accounts in their scope: Other Bank belongs to another seller
    mine = c.get("/api/competitors/clients", headers=h("bdm")).json()
    assert "Other Bank" not in {i["name"] for i in mine["items"]} and "Kestrel Bank" in {i["name"] for i in mine["items"]}
    assert c.get("/api/competitors/clients", headers=h("comp")).status_code == 403
