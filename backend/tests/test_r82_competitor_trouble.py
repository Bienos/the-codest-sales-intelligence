"""30 Nov 2026: SRC-09, a competitor in trouble at a known client ("VEN-02" in the 29 Nov research). A confirmed medium or high-impact
competitor move that means trouble, crossed with the competitor's known clients among our accounts (its case studies, supplier research,
supplier records), becomes one event and one signal per account for 120 days. Never offered for outreach."""
from datetime import datetime, timedelta, timezone

from test_r1_pipeline import env  # noqa: F401  (fixture: baseline, rules, an account "Example Bank")

from ri import competitor_trouble as tr
from ri import competitors as ct

NOW = datetime(2026, 11, 30, 9, 0, tzinfo=timezone.utc)


def move(conn, key, headline, *, day="2026-11-10", kind="leadership", impact=3, status="confirmed", grade="official"):
    return str(conn.execute("insert into competitor_moves(competitor_key, happened_on, move_type, headline, source_url, grade, impact, status, added_by, so_what) "
                            "values (%s,%s,%s,%s,%s,%s,%s,%s,'test','Their clients may look for another supplier.') returning id",
                            (key, day, kind, headline, f"https://{key}.invalid/{abs(hash(headline))}", grade, impact, status)).fetchone()["id"])


def test_trouble_is_read_from_the_move_type_and_words():
    assert tr.trouble_kind("leadership", "Investigation into agreements that lacked economic substance; CFO resigned") == "investigation"
    assert tr.trouble_kind("ma_sold", "Acquired by a US group") == "ownership"
    assert tr.trouble_kind("leadership", "Interim CEO replaces founder-CEO") == "leadership"
    assert tr.trouble_kind("results", "Accounts: finance demand reduced significantly") == "demand"
    assert tr.trouble_kind("hiring", "Announces 200 redundancies in Poland") == "cuts"
    assert tr.trouble_kind("leadership", "Robert Scholz becomes CEO") is None            # a routine new CEO is not trouble
    assert tr.trouble_kind("offer", "Launches an AI delivery framework") is None
    assert tr.move_date("2026-10") == datetime(2026, 10, 1).date() and tr.move_date("2026") is None


def test_a_troubled_competitor_gives_each_known_client_one_signal_and_nothing_else_does(conn, env):
    ct.load_seed(conn)
    firm, other, third = [r["key"] for r in conn.execute("select key from competitors where not is_us and retired_at is null order by key limit 3")]
    bank = env["org"]
    shop = str(conn.execute("insert into organizations(display_name, country_code) values ('Example Retail','GB') returning id").fetchone()["id"])
    # known clients: a case study names the bank (firm); a supplier record names the retailer as a buyer from `other`
    conn.execute("insert into competitor_cases(competitor_key, url, url_hash, status, client_name, confidence, published_on, organization_id) "
                 "values (%s,'https://x.invalid/case','h1','read','Example Bank','high','2026-03-01',%s)", (firm, bank))
    other_name = conn.execute("select name from competitors where key=%s", (other,)).fetchone()["name"]
    conn.execute("insert into supplier_edges(supplier_name, buyer_org_id, supplier_role, relation) values (%s,%s,'vendor','contracted')", (other_name, shop))
    move(conn, firm, "Investigation into agreements; FY26 figures to be restated, guidance withdrawn")
    move(conn, other, "Accounts: finance demand reduced significantly", kind="results", impact=2, grade="reported")
    move(conn, firm, "Launches an AI delivery framework", kind="offer")                       # not trouble
    move(conn, firm, "CFO resigned", impact=1)                                                 # low impact
    move(conn, firm, "Layoffs announced", day="2026-05-02", kind="hiring")                     # older than 120 days
    move(conn, firm, "Interim CEO appointed", status="candidate")                              # not confirmed yet
    move(conn, third, "Acquired by a rival", kind="ma_sold")                                   # no known client of ours
    conn.commit()
    out = tr.emit(conn, NOW)
    # the research seed holds real troubled moves too (Endava, Scott Logic, Miquido); none of those firms has a known client here
    assert out["moves"] >= 3 and out["events"] == 2 and out["signals"] == 2
    sig = conn.execute("select s.*, e.attrs from signals s join events e on e.id=s.event_id where s.rule_id='SRC-09' order by e.attrs->>'competitor_key'").fetchall()
    by_org = {str(s["organization_id"]): s for s in sig}
    assert set(by_org) == {bank, shop}
    assert by_org[bank]["attrs"]["trouble_kind"] == "investigation" and by_org[bank]["attrs"]["client_basis"] == "case_study"
    assert by_org[shop]["attrs"]["trouble_kind"] == "demand" and by_org[shop]["attrs"]["client_basis"] == "finding"
    assert all(s["strength"] == 2 and s["demand_tier"] == "D3" for s in sig)
    assert by_org[bank]["expires_at"].date().isoformat() == "2027-03-10"                       # 120 days from the move
    assert tr.emit(conn, NOW)["events"] == 0                                                   # idempotent
    from ri.outbound.signal_campaigns import NO_OUTREACH
    assert {"SRC-08", "SRC-09"} <= NO_OUTREACH


def test_a_case_study_older_than_two_years_is_not_a_known_client(conn, env):
    ct.load_seed(conn)
    firm = conn.execute("select key from competitors where not is_us order by key limit 1").fetchone()["key"]
    conn.execute("insert into competitor_cases(competitor_key, url, url_hash, status, client_name, confidence, published_on, organization_id) "
                 "values (%s,'https://x.invalid/old','h2','read','Example Bank','high','2023-01-01',%s)", (firm, env["org"]))
    move(conn, firm, "Investigation into agreements; figures restated")
    conn.commit()
    assert tr.known_clients(conn, firm, NOW) == {} and tr.emit(conn, NOW)["events"] == 0
