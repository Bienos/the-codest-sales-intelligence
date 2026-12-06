"""Insights (GET /api/insights): four panels (signals, campaigns, tenders, competitors), each three numbers, one chart and one action, read
from what the app already holds. Company and firm names are invented."""
from datetime import timedelta

from test_r36_today import NOW, TODAY, world  # noqa: F401  (pytest fixture)


def test_four_panels_with_three_numbers_a_chart_and_an_action_each(world, conn):  # noqa: F811
    conn.execute("insert into competitors(key, name, origin, profile, updated_by) values ('rivalsoft','Rivalsoft','PL','{}','test')")
    # A1 ends in three months at one of our accounts; A2 ends too late; A3 is a city: public bodies in general are not our market
    for nid, days, buyer, org in (("A1", 90, "Quiet Bank", world["o"]["quiet"]), ("A2", 400, "Quiet Bank", world["o"]["quiet"]), ("A3", 90, "Gmina Przyklad", None)):
        conn.execute("insert into awarded_contracts(notice_id, buyer_name, buyer_country, buyer_org_id, title, cpv, winners, awarded_on, expected_end, end_basis, "
                     "relevant) values (%s,%s,'POL',%s,'IT maintenance','{72000000}','{\"Rivalsoft S.A.\"}',%s,%s,'stated',true)",
                     (nid, buyer, org, TODAY - timedelta(days=300), TODAY + timedelta(days=days)))
    conn.execute("insert into procurement_notices(source_id, notice_id, buyer_name, title, status, deadline_at, official_url, country, service_codes, "
                 "published_at, summary) values ('procurement-ted','I-1','Stadt Beispiel','Deutschland – IT-Dienste – x','open',%s,'https://ted.europa.eu/x',"
                 "'DEU','{72000000}',%s,'{\"title_en\": \"x\", \"fit\": {\"level\": \"strong\"}, \"v\": 2}')", (NOW + timedelta(days=20), NOW - timedelta(days=1)))
    conn.commit()
    r = world["c"].get("/api/insights", headers=world["h"]("bdm"))
    assert r.status_code == 200, r.text
    out = r.json()
    for panel in ("signals", "campaigns", "tenders", "competitors"):
        p = out[panel]
        assert len(p["numbers"]) == 3 and p["chart"]["title"] and p["action"]["label"] and p["action"]["to"].startswith("/"), panel
        assert all(n["to"].startswith("/") for n in p["numbers"]), panel                  # every number links to the list behind it
    assert len(out["signals"]["chart"]["bars"]) == 8                                  # eight weeks
    assert out["signals"]["numbers"][0]["value"] >= 1                                   # Kestrel Pay's funding round (a core signal)
    t = {n["key"]: n["value"] for n in out["tenders"]["numbers"]}
    assert t["open"] == 1 and t["strong"] == 1
    assert {b["label"]: b["value"] for b in out["tenders"]["chart"]["bars"]}["Strong fit"] == 1
    c = {n["key"]: n["value"] for n in out["competitors"]["numbers"]}
    assert c["ending"] == 1                                                             # A1 only
    assert out["competitors"]["chart"]["bars"] == [{"label": "Rivalsoft", "value": 3, "key": "rivalsoft"}]
    assert world["c"].get("/api/insights", headers=world["h"]("nobody")).status_code in (401, 403)


def test_numbers_carry_their_context_and_the_page_leads_with_what_stands_out(world, conn):  # noqa: F811
    """Each number may say how it moved and carry a small graph; the signal weeks count expired signals too (else old weeks shrink);
    the highlights rank what matters and each links to its list."""
    from ri.insights import WEEKS, _change, _highlights
    assert _change(12, 10, vs="x") == {"value": 20, "unit": "%", "vs": "x", "prev": 10, "better": True}
    assert _change(3.1, 2.0, vs="x", unit="pt", good="down")["better"] is False          # a bounce rate going up is bad news
    assert _change(5, 0, vs="x") is None and _change(None, 4, vs="x") is None
    from ri.signal_verdicts import is_core
    first = world["c"].get("/api/insights", headers=world["h"]("bdm")).json()
    # a core signal that has since expired still counts in the week it was found (counting only active ones shrinks the weeks gone by)
    src = next(r for r in conn.execute("select id, rule_id from signals where status = 'active' and organization_id is not null").fetchall() if is_core(r["rule_id"]))
    conn.execute("update signals set status = 'expired' where id = %s", (src["id"],))
    conn.commit()
    out = world["c"].get("/api/insights", headers=world["h"]("bdm")).json()
    assert sum(b["value"] for b in out["signals"]["chart"]["bars"]) == sum(b["value"] for b in first["signals"]["chart"]["bars"]) >= 1
    s = {n["key"]: n for n in out["signals"]["numbers"]}
    assert len(s["companies"]["spark"]) == WEEKS and s["companies"]["spark_kind"] == "line"
    assert s["with_deal"]["of"] == s["companies"]["value"]
    weeks = out["signals"]["chart"]["bars"]
    from ri.insights import _average_since_first
    assert out["signals"]["chart"]["ref"]["value"] == _average_since_first([b["value"] for b in weeks])
    assert _average_since_first([0, 0, 0, 0, 0, 43, 96, 639]) == 259.3       # the weeks before the first signal are not quiet weeks
    assert _average_since_first([0, 0]) is None
    c = {n["key"]: n for n in out["campaigns"]["numbers"]}
    assert c["bounce_rate"]["limits"] == [2.0, 5.0]
    t = {n["key"]: n for n in out["tenders"]["numbers"]}
    assert len(t["open"]["spark"]) == WEEKS and t["open"]["spark_kind"] == "columns"
    assert all(h["to"].startswith("/") and h["tone"] in ("warn", "up", "down", "info") and h["text"] for h in out["highlights"])
    assert "_facts" not in out["signals"] and len(out["highlights"]) <= 4
    # ranking: a bad bounce rate comes before a good campaign
    hl = _highlights({"companies": 5, "with_deal": 0, "several": 0, "change": None},
                     {"bounce": 6.0, "bounce_state": "bad", "warn": 2, "reply": 3.0, "reply_change": None, "best": {"label": "Nordic banks", "value": 7.9}},
                     {"soon": 2, "planned": 0}, {"first": None, "trouble": 0})
    assert [h["key"] for h in hl] == ["bounce", "tenders_soon", "best_campaign"]
    assert hl[1]["text"] == "2 strong-fit tenders close within 14 days: decide bid or no bid."
