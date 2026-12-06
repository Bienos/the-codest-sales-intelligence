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
