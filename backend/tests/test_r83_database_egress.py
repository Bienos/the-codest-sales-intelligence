"""Database egress (Supabase bills every byte a query sends back): the hot paths read only what they use, and the same answer is not read again
and again. Each test pins one of the savings so a later change cannot quietly bring the old traffic back."""
import json
from datetime import UTC, datetime, timedelta

from test_r2_initiatives import CORE, NOW, env, mk_event  # noqa: F401  (fixtures and helpers)
from test_r23_people_campaigns import market  # noqa: F401  (fixture)

from ri.access import Principal
from ri.assistant.tools import ReadCache
from ri.ingest.process import finish_event
from ri.initiatives.lifecycle import refresh
from ri.jobs.queue import claim, enqueue
from ri.signals import persist

ADMIN = Principal(user_id="u", email="a@x", role="admin", team="t", pipedrive_user_id=None)


# ------------------------------------------------------------------------------------------------ the assistant's look-ups
def test_read_cache_answers_repeats_until_they_expire_and_never_shares_a_mutable_copy(monkeypatch):
    clock = [100.0]
    monkeypatch.setattr("ri.assistant.tools.time.monotonic", lambda: clock[0])
    c = ReadCache(ttl=120, max_bytes=1000, max_item=400)
    key = ("user-1", "bdm", "team", "/api/today", "{}")
    c.put(key, b'{"items": [1, 2]}')
    first = c.get(key)
    first["items"].append(3)                                   # a caller changing its answer...
    assert c.get(key) == {"items": [1, 2]}                     # ...never changes what the next caller gets
    assert c.get(("user-2", "bdm", "team", "/api/today", "{}")) is None      # another person never gets this person's rows
    clock[0] += 121
    assert c.get(key) is None                                  # stale answers are read again


def test_read_cache_stays_within_its_byte_budget():
    c = ReadCache(ttl=120, max_bytes=100, max_item=60)
    c.put(("a",), b"[" + b"1," * 20 + b"1]")                   # 43 bytes
    c.put(("big",), b"[" + b"1," * 40 + b"1]")                 # 83 bytes: larger than one item may be, not kept
    assert c.get(("big",)) is None and c.get(("a",)) is not None
    c.put(("b",), b"[" + b"2," * 20 + b"2]")
    c.put(("c",), b"[" + b"3," * 20 + b"3]")                   # 129 bytes in all: the oldest goes
    assert c.get(("a",)) is None and c.get(("b",)) is not None and c.get(("c",)) is not None


# ------------------------------------------------------------------------------------------------ the job queue
def test_claim_answers_none_when_idle_and_the_whole_job_when_there_is_one(conn):
    assert claim(conn, "w") is None
    jid, _ = enqueue(conn, "noop", {"x": 1})
    job = claim(conn, "w")
    assert str(job["id"]) == jid and job["kind"] == "noop" and job["payload"] == {"x": 1} and job["status"] == "claimed" and job["attempts"] == 1
    assert claim(conn, "w") is None


# ------------------------------------------------------------------------------------------------ signal rules
def test_active_rules_are_read_again_only_when_the_active_set_changes(env, conn):  # noqa: F811
    first = persist.active_rules(conn)
    assert first and first == persist.active_rules(conn)
    first[0]["id"] = "CHANGED"                                 # the cached set cannot be changed through a returned copy
    assert persist.active_rules(conn)[0]["id"] != "CHANGED"
    rid = conn.execute("select rule_id from signal_rule_versions where status='active' order by rule_id limit 1").fetchone()["rule_id"]
    conn.execute("update signal_rule_versions set definition = definition || '{\"note\": \"edited\"}'::jsonb where rule_id=%s and status='active'", (rid,))
    assert persist.active_rules(conn)[0].get("note") == "edited"


# ------------------------------------------------------------------------------------------------ initiative refresh
def test_a_stale_initiative_is_noted_once_not_rewritten_every_five_minutes(env, conn):  # noqa: F811
    finish_event(conn, mk_event(conn, env, env["bank"], "implementation_launched", {**CORE, "programme_name": "Atlas"}, days_ago=300), now=NOW)
    assert refresh(conn, NOW)["stale_flagged"] == 1
    before = conn.execute("select xmin::text as v, research_gaps from initiatives").fetchone()
    assert refresh(conn, NOW)["stale_flagged"] == 1            # still reported as stale...
    after = conn.execute("select xmin::text as v, research_gaps from initiatives").fetchone()
    assert after == before                                     # ...but the row is not written again
    assert sum(1 for g in after["research_gaps"] if str(g).startswith("STALE:")) == 1


# ------------------------------------------------------------------------------------------------ open tenders
def _notice(conn, nid, *, days=20, summary=None, detail=None, value=None):
    conn.execute(
        "insert into procurement_notices(source_id, notice_id, buyer_name, title, status, deadline_at, official_url, country, service_codes, "
        "published_at, last_status_check_at, source_detail, summary, value_if_reported, scope, procedure) "
        "values ('procurement-ted',%s,'Stadt Beispiel',%s,'open',%s,%s,'DEU',%s,%s,now(),%s,%s,%s,%s,'open')",
        (nid, f"Deutschland – IT-Dienste – Projekt {nid}", datetime.now(UTC) + timedelta(days=days, hours=1), f"https://ted.europa.eu/en/notice/-/detail/{nid}",
         ["72000000"], datetime.now(UTC) - timedelta(days=3), json.dumps(detail) if detail else None, json.dumps(summary) if summary else None, value,
         None if isinstance(detail, dict) and detail.get("description") else f"Scope of {nid}"))


def test_light_tender_items_hydrate_to_exactly_what_the_full_list_returns(conn):
    from ri.sources import registry
    registry.seed_registry(conn)
    fit = {"title_en": "Portal rebuild", "summary_en": "A long summary " * 40, "fit": {"level": "strong", "why": "ours"}, "work_type": "development",
           "contract_months": 24, "price_weight": 40, "internal_note": "not shown"}
    _notice(conn, "N1", summary=fit, detail={"value": 250000, "currency": "EUR", "value_basis": "estimated", "lot_count": 2, "duration": "24 months",
                                              "description": "D" * 900, "selection": "S" * 700, "place": "Berlin"})
    _notice(conn, "N2", days=40, summary={"title_en": "", "fit": {"level": "weak"}}, detail={"value": "not a number", "currency": "EUR"})
    _notice(conn, "N3", days=5, value=150000)
    _notice(conn, "N4", days=9, summary={"title_en": "Data platform", "fit": {}, "work_type": ""}, detail={"description": "short"})
    conn.commit()
    from ri.tender_sector import arrange
    from ri.tenders import hydrate, open_tenders
    for kw in ({}, {"sort": "fit"}, {"sort": "value", "fit": "possible"}, {"work_type": "development"}, {"min_value": 100000}):
        full = open_tenders(conn, ADMIN, min_days=0, limit=100, **kw)
        light = open_tenders(conn, ADMIN, min_days=0, limit=100, hydrated=False, **kw)
        assert {k: v for k, v in light.items() if k != "items"} == {k: v for k, v in full.items() if k != "items"}
        assert hydrate(conn, light["items"]) == full["items"], kw
    full = {i["notice_id"]: i for i in open_tenders(conn, ADMIN, min_days=0, limit=100)["items"]}
    assert full["N1"]["scope"] is not None and full["N1"]["summary"]["title_en"] == "Portal rebuild" and "internal_note" not in full["N1"]["summary"]
    assert full["N1"]["value_eur"] == 250000 and full["N1"]["lots"] == 2
    assert full["N1"]["worth"]["duration"] == "24 months" and full["N1"]["worth"]["award"] == {"price": 40, "quality": 60}
    assert full["N2"]["summary"] is None and full["N2"]["summary_state"] != "written" and full["N2"]["value"] is None
    # the chips and counts work on light items exactly as on full ones
    light = open_tenders(conn, ADMIN, min_days=0, limit=100_000, hydrated=False, sector="")["items"]
    heavy = open_tenders(conn, ADMIN, min_days=0, limit=100_000, sector="")["items"]
    a = arrange(light, view="all", region="", min_days=0, sort="fit")
    b = arrange(heavy, view="all", region="", min_days=0, sort="fit")
    assert a[1] == b[1] and a[2] == b[2] and [i["id"] for i in a[0]] == [i["id"] for i in b[0]]


# ------------------------------------------------------------------------------------------------ the people list
def test_a_people_page_is_filled_in_exactly_like_the_full_list(conn, market):  # noqa: F811
    from test_r23_people_campaigns import principal

    from ri.api.people import people_rows
    from ri.signals.seller import leading_signals
    c, h = market["c"], market["h"]
    page = c.get("/api/people?size=200&suppressed=true", headers=h("bdm")).json()["items"]
    assert page
    full = {i["id"]: i for i in people_rows(conn, principal(conn, "bdm@x"), "")}            # every row read whole, as the list used to
    signals = leading_signals(conn, sorted({i["company"]["id"] for i in full.values()}))
    for item in page:
        want = json.loads(json.dumps(full[item["id"]], default=str))
        assert {k: item[k] for k in want} == want, item["name"]
        s = signals.get(item["company"]["id"])
        assert (item["signal"] or {}).get("summary") == (s or {}).get("summary") and (item["signal"] or {}).get("tier") == (s or {}).get("demand_tier")


# ------------------------------------------------------------------------------------------------ job postings behind the best-fit service
def test_job_postings_read_engineering_roles_and_one_posting_per_company(conn):
    from ri.solutions import ENG_TITLE, _jobs
    def org(name):
        return str(conn.execute("insert into organizations(display_name, country_code) values (%s,'GB') returning id", (name,)).fetchone()["id"])
    def job(o, jid, title, days, team=None):
        conn.execute("insert into job_postings(provider, board, job_id, organization_id, title, team, employment_type, posted_at, open_status, url, tech_keywords, last_seen_at) "
                     "values ('greenhouse','b',%s,%s,%s,%s,'permanent',now() - make_interval(days => %s),'open',%s,'{}',now())",
                     (jid, o, title, team, days, f"https://jobs.example/{jid}"))
    bank, shop = org("Hiring Bank"), org("Shop Ltd")
    titles = ["Senior Backend Engineer", "Branch Cashier", "QA Lead", "Mortgage Adviser", "Head of AI", "Chair of the Board", "Retail Assistant"]
    for n, t in enumerate(titles):
        job(bank, f"b{n}", t, n + 1)
    job(bank, "b-team", "Analyst", 30, team="Data Platform")
    job(shop, "s1", "Store Manager", 2)
    job(shop, "s2", "Cashier", 1)
    rows = _jobs(conn, [bank, shop])
    got = {(r["org"], r["title"]) for r in rows}
    wanted = {(bank, t) for t in titles + ["Analyst"] if ENG_TITLE.search(t + (" Data Platform" if t == "Analyst" else ""))}
    assert wanted <= got                                                        # every engineering role the evidence counts is there
    assert (bank, "Chair of the Board") not in got and (bank, "Mortgage Adviser") not in got
    assert {r["title"] for r in rows if r["org"] == shop} == {"Cashier"}        # a company hiring no engineers still has open roles


# ------------------------------------------------------------------------------------------------ competitor tracker
def test_award_winners_are_read_again_only_when_they_change(conn, monkeypatch):
    import ri.competitors as ct
    from ri.competitors import winner_keys
    ct._WINNER_KEYS.clear()
    stamp = iter(range(1, 100))
    def award(nid, winners, relevant=True):
        # each write stamped as its own commit would be (inside this one test transaction now() never moves)
        conn.execute("insert into awarded_contracts(notice_id, winners, end_basis, relevant, updated_at) values (%s,%s,'assumed',%s, "
                     "'2026-01-01'::timestamptz + %s * interval '1 minute')", (nid, winners, relevant, next(stamp)))
    award("A1", ["STX Next S.A."])
    award("A2", ["Endava Ltd", "Accenture"])
    award("A3", ["Not Relevant GmbH"], relevant=False)
    assert winner_keys(conn) == {"STX Next S.A.": "stxnext", "Endava Ltd": "endava", "Accenture": "accenture"}
    reads = []
    real_qa = ct.qa
    monkeypatch.setattr(ct, "qa", lambda c, q, *a: (reads.append(q), real_qa(c, q, *a))[1])
    assert "Endava Ltd" in winner_keys(conn) and not reads                                    # unchanged: the names are not read again
    award("A4", ["Software Mind sp. z o.o."])
    assert winner_keys(conn)["Software Mind sp. z o.o."] == "softwaremind" and len(reads) == 1  # a new winner is seen at once
    conn.execute("update awarded_contracts set relevant=false, updated_at=updated_at + interval '1 hour' where notice_id='A1'")
    assert "STX Next S.A." not in winner_keys(conn)                                          # and one that no longer counts drops out
    # a write the fingerprint cannot see (stamped earlier than the newest row) still shows once the names are old enough
    conn.execute("insert into awarded_contracts(notice_id, winners, end_basis, relevant, updated_at) values ('A5', '{Late Commit Ltd}', 'assumed', true, '2025-01-01')")
    assert "Late Commit Ltd" not in winner_keys(conn)
    monkeypatch.setattr(ct, "WINNER_KEYS_MAX_AGE", -1)
    assert "Late Commit Ltd" in winner_keys(conn)


def test_award_relevance_recheck_moves_the_winner_fingerprint(conn):
    """recheck_awards can make an award count or stop counting: it must set updated_at, or winner_keys would not notice."""
    from ri.renewals import recheck_awards
    conn.execute("insert into awarded_contracts(notice_id, title, winners, end_basis, relevant, relevance_v, updated_at) "
                 "values ('R1', 'Software development services', '{Some Firm}', 'assumed', false, 'old-rule', '2020-01-01')")
    assert recheck_awards(conn) >= 1
    at = conn.execute("select updated_at > '2020-01-01' as moved from awarded_contracts where notice_id='R1'").fetchone()
    assert (at["moved"] if isinstance(at, dict) else at[0]) is True
