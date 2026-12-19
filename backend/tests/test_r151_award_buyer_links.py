"""Awarded public contracts are linked to our accounts through the shared company matcher (only when it says auto_link), a name that matched
nothing is remembered so it is not tried every day, and a near-miss is never linked. Names are invented."""
from ri import renewals


def _org(conn, name, country="PL"):
    return str(conn.execute("INSERT INTO organizations(display_name, country_code, entity_type, in_master_list) VALUES (%s,%s,'company',true) RETURNING id", (name, country)).fetchone()["id"])


def _award(conn, notice, buyer, country="PL", relevant=True):
    conn.execute("INSERT INTO awarded_contracts(notice_id, buyer_name, buyer_country, title, cpv, winners, awarded_on, end_basis, relevant) "
                 "VALUES (%s,%s,%s,'IT services',ARRAY['72000000'],ARRAY['Vendor Alpha'],'2026-01-10','assumed',%s)", (notice, buyer, country, relevant))


def _row(conn, notice):
    return conn.execute("SELECT buyer_org_id::text AS org, buyer_checked_at FROM awarded_contracts WHERE notice_id=%s", (notice,)).fetchone()


def test_a_buyer_written_another_way_is_linked_by_the_matcher_and_a_near_miss_is_not(conn):
    bank = _org(conn, "Northwind Bank")
    _award(conn, "A1", "NORTHWIND BANK")                      # exact, case-insensitive
    _award(conn, "A2", "Northwind Bank S.A.")                 # the matcher normalises the legal form
    _award(conn, "A3", "Northwind Banking Software Sp. z o.o.")   # a different company with a similar name: never linked
    _award(conn, "A4", "Ministry of Examples")                # not an account of ours
    _award(conn, "A5", "Orphan Bank S.A.", relevant=False)      # an award that is not relevant, from a buyer nothing else names: not looked at
    _award(conn, "A6", "Northwind Bank S.A.", relevant=False)   # the same buyer as A2: linked along with it
    conn.commit()
    linked = renewals.link_buyers(conn)
    conn.commit()
    assert linked >= 2
    assert _row(conn, "A1")["org"] == bank and _row(conn, "A2")["org"] == bank
    assert _row(conn, "A3")["org"] is None and _row(conn, "A4")["org"] is None
    assert _row(conn, "A5")["org"] is None and _row(conn, "A5")["buyer_checked_at"] is None
    assert _row(conn, "A6")["org"] == bank


def test_a_name_that_matched_nothing_is_remembered_and_retried_only_after_a_month(conn):
    _award(conn, "B1", "Ministry of Examples")
    conn.commit()
    renewals.link_buyers(conn)
    first = _row(conn, "B1")["buyer_checked_at"]
    assert first is not None
    renewals.link_buyers(conn)
    assert _row(conn, "B1")["buyer_checked_at"] == first                       # not tried again the next day
    conn.execute("UPDATE awarded_contracts SET buyer_checked_at = now() - interval '31 days' WHERE notice_id='B1'")
    org = _org(conn, "Ministry of Examples")                                   # an account that appeared since
    conn.commit()
    renewals.link_buyers(conn)
    assert _row(conn, "B1")["org"] == org                                      # found on the retry (here by exact name)


def test_a_run_is_bounded(conn, monkeypatch):
    for i in range(5):
        _award(conn, f"C{i}", f"Unknown Buyer {i}")
    conn.commit()
    monkeypatch.setattr(renewals, "RESOLVE_PER_RUN", 2)
    renewals.link_buyers(conn)
    done = conn.execute("SELECT count(*) n FROM awarded_contracts WHERE buyer_checked_at IS NOT NULL").fetchone()["n"]
    assert done == 2                                                           # the rest wait for the next run
