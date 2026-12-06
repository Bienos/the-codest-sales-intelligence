"""Today as one inbox (docs/reviews/usability-review-2026-12-05.md): news at a company with an open deal comes first and names the deal, a strong
ICP tender asks for a bid or no-bid, a tracked rival's contract that ends soon is an opening, and "not relevant" takes an item off the list
with a reason. Company and firm names are invented."""
import json
from datetime import timedelta

from test_r36_today import NOW, TODAY, _brief, _names, world  # noqa: F401  (pytest fixture)


def _deal(conn, oid, title, stage="Passive"):
    n = conn.execute("select count(*) n from crm_organizations").fetchone()["n"]
    crm = 900 + n
    conn.execute("insert into crm_organizations(crm_id, organization_id, name, link_status) values (%s,%s,'x','linked') on conflict do nothing", (crm, oid))
    conn.execute("insert into crm_deals(crm_id, crm_org_id, title, status, stage_name, update_time) values (%s,%s,%s,'open',%s,now())", (crm + 5000, crm, title, stage))


def test_news_at_a_company_with_an_open_deal_comes_first_and_names_the_deal(world, conn):  # noqa: F811
    _deal(conn, world["o"]["p2"], "Second Bank - payments team")
    conn.commit()
    b = _brief(world)
    names = _names(b["actions"])
    assert names[0] == "Tender Bank" and names[1] == "Second Bank"                 # a tender closing in 5 days still leads
    sb = b["actions"][1]
    assert sb["deal"]["title"] == "Second Bank - payments team" and sb["deal"]["stage"] == "Passive"
    assert "deal" not in next(a for a in b["actions"] if a["organization"]["name"] == "Prime Insurer")


def _tender(conn, oid, *, days, fit):
    return str(conn.execute(
        "insert into procurement_notices(source_id, notice_id, buyer_name, title, status, deadline_at, official_url, country, service_codes, published_at, "
        "last_status_check_at, buyer_org_id, summary) values ('procurement-ted',%s,'Kreissparkasse Beispiel','Deutschland – IT-Dienste – Kernbanken','open',%s,"
        "'https://ted.europa.eu/en/notice/-/detail/1','DEU','{72000000}',%s,now(),%s,%s) returning id",
        (f"T-{days}-{fit}", NOW + timedelta(days=days, hours=2), NOW - timedelta(days=2), oid,
         json.dumps({"title_en": "Core banking development", "summary_en": "A bank buys development work.", "fit": {"level": fit}, "v": 2}))).fetchone()["id"])


def test_a_strong_icp_tender_asks_for_a_bid_or_no_bid_and_the_answer_takes_it_off(world, conn):  # noqa: F811
    tid = _tender(conn, world["o"]["quiet"], days=45, fit="strong")                 # 45 days out: on the list only because it fits well
    _tender(conn, world["o"]["closed"], days=45, fit="weak")                       # a weak fit that far out waits
    conn.commit()
    c, h = world["c"], world["h"]
    b = _brief(world)
    items = {a["key"]: a for a in b["actions"] + b["queue"]}
    assert f"tender:{tid}" in items and items[f"tender:{tid}"]["decide"] is True
    assert not any(a["kind"] == "tender" and a["days_left"] == 45 and a["key"] != f"tender:{tid}" for a in items.values())

    r = c.post("/api/today/brief/items", headers=h("bdm"), json={"key": f"tender:{tid}", "outcome": "no_bid", "kind": "tender", "slot": "today",
                                                                 "organization_id": world["o"]["quiet"], "label": "Quiet Bank"})
    assert r.status_code == 200
    assert c.post("/api/feedback", headers=h("bdm"), json={"key": f"tender:{tid}", "useful": False, "reason": "not_our_work", "shown_on": "today"}).status_code == 200
    b = _brief(world)
    assert f"tender:{tid}" not in {a["key"] for a in b["actions"] + b["queue"]}
    assert {"key": f"tender:{tid}", "outcome": "no_bid"}.items() <= next(d for d in b["done_today"] if d["key"] == f"tender:{tid}").items()
    fb = conn.execute("select item_kind, useful, reason, rule_id from signal_feedback where item_key=%s", (f"tender:{tid}",)).fetchone()
    assert (fb["item_kind"], fb["useful"], fb["reason"], fb["rule_id"]) == ("tender", False, "not_our_work", "SRC-01")


def test_not_relevant_takes_an_item_off_and_the_next_one_takes_its_place(world, conn):  # noqa: F811
    c, h = world["c"], world["h"]
    before = _brief(world)
    prime = next(a for a in before["actions"] if a["organization"]["name"] == "Prime Insurer")
    c.post("/api/today/brief/items", headers=h("bdm"), json={"key": prime["key"], "outcome": "dismissed", "organization_id": prime["organization"]["id"]})
    after = _brief(world)
    assert "Prime Insurer" not in _names(after["actions"] + after["queue"])
    assert prime["key"] not in {d["key"] for d in after["done_today"]}               # not counted as done: the list refills


def test_a_rivals_contract_ending_soon_is_an_opening(world, conn):  # noqa: F811
    conn.execute("insert into competitors(key, name, origin, profile, updated_by) values ('rivalsoft','Rivalsoft','PL','{}','test')")
    quiet = world["o"]["quiet"]

    def award(nid, *, org=None, country="GBR", days=90, basis="stated", winner="Rivalsoft Sp. z o.o."):
        conn.execute("insert into awarded_contracts(notice_id, buyer_name, buyer_country, buyer_org_id, title, cpv, winners, awarded_on, expected_end, end_basis, "
                     "relevant, official_url) values (%s,'Quiet Bank',%s,%s,'Core banking maintenance','{72000000}',%s,%s,%s,%s,true,'https://ted.europa.eu/x')",
                     (nid, country, org, [winner], TODAY - timedelta(days=700), TODAY + timedelta(days=days), basis))
    award("A1-2025", org=quiet)                                                     # at a target account, ending in 3 months: shown
    award("A2-2025", org=quiet, basis="assumed")                                    # an assumed end date: too loose to act on
    award("A3-2025", country="FRA")                                                 # outside our markets, not an account
    award("A6-2025")                                                                # a public body in our markets, not an account: not our market
    award("A4-2025", org=quiet, days=300)                                           # ends in ten months: later
    award("A5-2025", org=quiet, winner="Someone Else Ltd")                          # not a tracked rival
    conn.commit()
    b = _brief(world)
    rivals = [a for a in b["actions"] + b["queue"] if a["kind"] == "rival"]
    assert [a["key"] for a in rivals] == ["rival:A1-2025"]
    r = rivals[0]
    assert r["rivals"] == ["Rivalsoft"] and r["organization"]["name"] == "Quiet Bank" and r["days_left"] == 90
    assert "Rivalsoft won this contract" in r["text"] and r["source"]["url"] == "https://ted.europa.eu/x"
