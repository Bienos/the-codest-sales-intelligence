"""Migrations 0094 and 0095: search and list indexes that the queries actually use, the workbook signal out of the JSON, one person record per
LinkedIn profile and one current job per person per company, with nothing a source told us lost on the way."""
import itertools
import json

import psycopg
import pytest

from ri.api.search import CLAIM_SEARCH_TEXT, DOC_SEARCH_TEXT, ORG_SEARCH_TEXT, all_like, tokens
from ri.people import linkedin_key, new_person
from ri.people_merge import one_record_per_profile
from ri.sheets.reconcile import _ensure_job
from test_r3_opportunity import env  # noqa: F401  (fixture)
from test_r4_api import world  # noqa: F401  (fixture)

_ROWS = itertools.count(1)


def org(conn, name, **cols):
    keys = ["display_name", *cols]
    return str(conn.execute(f"insert into organizations({', '.join(keys)}) values ({', '.join(['%s'] * len(keys))}) returning id",   # noqa: S608
                            (name, *cols.values())).fetchone()["id"])


def research(conn, oid, row, kind="master_account"):
    n = next(_ROWS)
    link = conn.execute("insert into account_source_links(source_system, source_file_id, sheet_id, sheet_title, row_identity, row_number, imported_hash, "
                        "raw_company_name, observed_at, organization_id) values ('google_sheets','wb','s','MASTER',%s,%s,'h','x',now(),%s) returning id",
                        (f"r{n}", n, oid)).fetchone()["id"]
    conn.execute("insert into legacy_account_research(organization_id, source_link_id, kind, original, observed_at) values (%s,%s,%s,%s,now())",
                 (oid, link, kind, json.dumps(row)))


def uses_index(conn, sql, params, index):
    conn.execute("set local enable_seqscan = off")
    plan = "\n".join(r["QUERY PLAN"] for r in conn.execute("explain " + sql, params))
    return index in plan, plan


# ------------------------------------------------------------------ search
@pytest.mark.parametrize("table,alias,text,index", [
    ("organizations", "o", ORG_SEARCH_TEXT, "organizations_search_fold_trgm"),
    ("source_documents", "d", DOC_SEARCH_TEXT, "source_documents_search_fold_trgm"),
    ("verification_requests", "v", CLAIM_SEARCH_TEXT, "verification_requests_search_fold_trgm"),
])
def test_each_search_expression_is_the_one_its_index_covers(conn, table, alias, text, index):
    """If the query's expression drifts from the index's by one character, the database silently reads the whole table again."""
    where, args = all_like(text, tokens("krakow fintech"))
    ok, plan = uses_index(conn, f"select 1 from {table} {alias} where {where}", args, index)
    assert ok, plan


def test_the_company_named_like_the_search_comes_first(world):
    c, h = world["c"], world["h"]
    with world["app"].state.db.tx() as conn:
        org(conn, "Aurora Holdings", canonical_domain="aurora-holdings.example")
        org(conn, "Nordic Aurora Bank")
        org(conn, "Aurora")
        research(conn, org(conn, "Polar Lights Ltd"), {"Notes": "Partner of Aurora in the Nordics"})
    items = next(g for g in c.get("/api/search?q=aurora", headers=h("analyst")).json()["groups"] if g["key"] == "accounts")["items"]
    names = [i["title"] for i in items]
    assert names[0] == "Aurora" and names[1] == "Aurora Holdings"                # exact name, then names that start with it
    assert names[-1] == "Polar Lights Ltd"                                       # a workbook-only mention after every name hit
    assert set(names) == {"Aurora", "Aurora Holdings", "Nordic Aurora Bank", "Polar Lights Ltd"}


# ------------------------------------------------------------------ the Accounts list's signal column
def test_workbook_signal_column_follows_the_json(conn):
    oid = org(conn, "Signal Co")
    research(conn, oid, {"Strongest buying signal": "New CTO hired"})
    research(conn, oid, {"Verified Buying Signal": "Core banking RFP"}, kind="priority_outreach")
    research(conn, oid, {"Strongest Buying Signal": ""})
    got = sorted((r["list_signal"] or "-") for r in conn.execute("select list_signal from legacy_account_research where organization_id=%s", (oid,)))
    assert got == ["-", "Core banking RFP", "New CTO hired"]
    conn.execute("update legacy_account_research set original = original || '{\"Strongest buying signal\": \"Changed\"}' where kind='master_account' "
                 "and organization_id=%s and original ? 'Strongest buying signal'", (oid,))
    assert conn.execute("select count(*) n from legacy_account_research where list_signal='Changed'").fetchone()["n"] == 1


# ------------------------------------------------------------------ one person per LinkedIn profile
def test_linkedin_key_is_the_same_in_python_and_sql(conn):
    for url in ("https://www.linkedin.com/in/Ada-Example/?trk=x", "http://uk.linkedin.com/in/ada-example", "linkedin.com/in/ada-example/",
                " https://de.linkedin.com/in/ADA-EXAMPLE#about", "https://www.linkedin.com/company/example", "https://example.com/in/ada", None, ""):
        assert conn.execute("select ri_linkedin_key(%s) k", (url,)).fetchone()["k"] == linkedin_key(url), url
    assert linkedin_key("https://uk.linkedin.com/in/Ada-Example/") == "/in/ada-example"
    assert linkedin_key("https://www.linkedin.com/company/example") is None


def test_a_profile_already_on_file_is_reused_and_the_database_refuses_a_second(conn):
    first, created = new_person(conn, full_name="Ada Example", linkedin_url="https://uk.linkedin.com/in/Ada-Example/?trk=1")
    assert created
    again, created = new_person(conn, full_name="A. Example", linkedin_url="https://www.linkedin.com/in/ada-example")
    assert (again, created) == (first, False)
    other, created = new_person(conn, full_name="Company Page", linkedin_url="https://www.linkedin.com/company/example")
    twin, created2 = new_person(conn, full_name="Company Page", linkedin_url="https://www.linkedin.com/company/example")
    assert created and created2 and other != twin                                  # a company page says nothing about who a person is
    conn.commit()
    with pytest.raises(psycopg.errors.UniqueViolation):
        conn.execute("insert into people(full_name, linkedin_url) values ('Copy', 'https://linkedin.com/in/ada-example')")
    conn.rollback()


def test_records_sharing_a_profile_are_folded_without_losing_jobs_or_a_do_not_contact_mark(conn):
    conn.execute("drop index if exists people_linkedin_key_uq")                   # as on the shared database before the fold
    a, b, c = org(conn, "Alpha"), org(conn, "Beta"), org(conn, "Gamma")
    keep = conn.execute("insert into people(full_name, linkedin_url) values ('Rebecca Dahlin', 'https://www.linkedin.com/in/rebeccadahlin') returning id").fetchone()["id"]
    drop = conn.execute("insert into people(full_name, linkedin_url, work_email, suppressed, suppression_reason, email_consent_at) values "
                        "('R. Dahlin', 'https://se.linkedin.com/in/RebeccaDahlin/', 'rebecca@beta.example', true, 'Do not contact (asked)', now()) "
                        "returning id").fetchone()["id"]
    conn.execute("insert into employment(person_id, organization_id, title) values (%s,%s,'CTO'), (%s,%s,'VP Engineering'), (%s,%s,NULL), (%s,%s,'Head of Data')",
                 (keep, a, drop, b, drop, a, drop, c))
    conn.commit()
    assert one_record_per_profile(conn, dry_run=True) == {"profiles": 1, "folded": 1, "errors": 0, "index": False}
    out = one_record_per_profile(conn)
    assert out == {"profiles": 1, "folded": 1, "errors": 0, "index": True}
    p = conn.execute("select * from people where linkedin_url ilike '%%rebeccadahlin%%'").fetchall()
    assert len(p) == 1
    keep = p[0]["id"]                                                              # whichever had more to keep (a tie here: same transaction)
    assert p[0]["suppressed"] and p[0]["suppression_reason"] == "Do not contact (asked)" and p[0]["email_consent_at"] is not None
    assert p[0]["work_email"] == "rebecca@beta.example"
    jobs = {(str(r["organization_id"]), r["title"]) for r in conn.execute("select organization_id, title from employment where person_id=%s", (keep,))}
    assert jobs == {(a, "CTO"), (b, "VP Engineering"), (c, "Head of Data")}      # their other companies' jobs came along
    archived = conn.execute("select * from employment_merged").fetchall()
    assert [str(r["organization_id"]) for r in archived] == [a] and archived[0]["kept_id"] is not None   # the doubled job at Alpha is kept, not lost
    assert conn.execute("select 1 from pg_indexes where indexname='people_linkedin_key_uq'").fetchone()
    assert one_record_per_profile(conn)["profiles"] == 0                          # a second run has nothing to do


# ------------------------------------------------------------------ one current job per person per company
def test_a_workbook_row_with_another_title_does_not_add_a_second_job(conn):
    oid = org(conn, "Jobs Co")
    pid = str(conn.execute("insert into people(full_name) values ('Jo') returning id").fetchone()["id"])
    _ensure_job(conn, pid, oid, None, None, None, None)
    _ensure_job(conn, pid, oid, "Chief Technology Officer", "Technology", "https://jobs.example/jo", None)
    _ensure_job(conn, pid, oid, "CTO", None, None, None)
    rows = conn.execute("select title, buyer_lane, evidence_url from employment where person_id=%s", (pid,)).fetchall()
    assert [(r["title"], r["buyer_lane"], r["evidence_url"]) for r in rows] == [("Chief Technology Officer", "Technology", "https://jobs.example/jo")]
    conn.commit()
    with pytest.raises(psycopg.errors.UniqueViolation):
        conn.execute("insert into employment(person_id, organization_id, title) values (%s,%s,'CTO')", (pid, oid))
    conn.rollback()
    conn.execute("update employment set valid_to=current_date where person_id=%s", (pid,))
    conn.execute("insert into employment(person_id, organization_id, title) values (%s,%s,'CTO')", (pid, oid))   # a past job and a current one is fine
