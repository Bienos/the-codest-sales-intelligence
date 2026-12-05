"""Rules that were active but could never fire (code audit, 1 Dec 2026):
  * SRC-02 and the supplier-panel path of SRC-06 need the panel's official address, which extraction never kept;
  * REL-03 needs a relationship_changed event, which nothing produced;
  * PRG-*, SRC-04 and SRC-05 accept S1-S3 only, so a press report (S4) never counted, even when the company's own site said the same.
Pages, people and companies are invented; nothing reads the network or calls a model."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from test_r1_pipeline import env  # noqa: F401  (fixture: baseline, rules, an account "Example Bank")

from ri.db import jb
from ri.events.confirm import confirm_event, confirms, key_terms
from ri.events.extract import process_document
from ri.ingest.process import finish_event
from ri.signals.moves import emit_contact_moves
from ri.signals.persist import sync_rule_versions
from ri.verify.fetch import Page

NOW = datetime.now(timezone.utc)
ANCHOR = "Kestrel Bank opens its software engineering supplier panel for applications"


class Reader:
    version = "fake:dead-rules"

    def __init__(self, events):
        self.events = events

    async def extract(self, *, title, text, published_at):
        return {"events": self.events}


def bank(conn, name="Kestrel Bank", domain="kestrelbank.example", eligible=True):
    oid = str(conn.execute(
        "insert into organizations(display_name, canonical_domain, country_code, segment, entity_type, company_ownership, in_master_list, list_eligibility) "
        "values (%s,%s,'GB','Banking','company','unknown',true,%s) returning id", (name, domain, "Eligible" if eligible else None)).fetchone()["id"])
    return oid


def doc(conn, source_id, url, text, meta=None, published_days_ago=2):
    """A page with its own publication date: news with no date of its own never becomes a signal (engine.gate)."""
    return str(conn.execute(
        "insert into source_documents(source_id, external_id, version_key, canonical_url, title, published_at, content_hash, change_status, content_text, raw_meta) "
        "values (%s,%s,'v1',%s,'t',%s,'h','new',%s,%s) returning id",
        (source_id, url, url, NOW - timedelta(days=published_days_ago), text, jb(meta or {}))).fetchone()["id"])


def signals(conn, rule):
    return conn.execute("select s.*, e.attrs from signals s join events e on e.id=s.event_id where s.rule_id=%s", (rule,)).fetchall()


def panel_event(stated=None, labour=False):
    attrs = {"panel_open_for_applications": True, "it_services_scope": True}
    if labour:
        attrs["contingent_labour_call"] = True
    if stated:
        attrs["authoritative_url"] = stated
    return {"event_type": "supplier_panel_opened", "subject_name": "Kestrel Bank", "summary": "Kestrel Bank opens a software supplier panel",
            "attrs": attrs, "claims": [{"predicate": "panel_opened", "anchor": ANCHOR}]}


def run_doc(conn, doc_id, events, org):
    process_document(conn, doc_id, Reader(events), resolve_org=lambda name: org)
    eids = [str(r["id"]) for r in conn.execute("select event_id as id from event_documents where document_id=%s", (doc_id,)).fetchall()]
    for e in eids:
        finish_event(conn, e)
    return eids


# ------------------------------------------------------------------ SRC-02 and SRC-06 (supplier panel)
def test_a_panel_on_the_buyers_own_site_keeps_its_stated_address_and_fires_src_02(conn, env):
    org = bank(conn)
    text = f"{ANCHOR}. Apply at https://kestrelbank.example/suppliers/apply before the end of the year. " * 3
    d = doc(conn, "corporate-ir-newsrooms", "https://kestrelbank.example/suppliers", text)
    [eid] = run_doc(conn, d, [panel_event("https://kestrelbank.example/suppliers/apply")], org)
    attrs = conn.execute("select attrs from events where id=%s", (eid,)).fetchone()["attrs"]
    assert attrs["authoritative_url"] == "https://kestrelbank.example/suppliers/apply"
    assert len(signals(conn, "SRC-02")) == 1


def test_the_page_itself_counts_when_it_is_the_buyers_site_and_a_labour_call_fires_src_06(conn, env):
    org = bank(conn)
    d = doc(conn, "corporate-ir-newsrooms", "https://kestrelbank.example/procurement/panel", f"{ANCHOR}. Contractors wanted. " * 3)
    [eid] = run_doc(conn, d, [panel_event("https://made-up.example/apply", labour=True)], org)       # a stated address that is not on the page is not kept
    attrs = conn.execute("select attrs from events where id=%s", (eid,)).fetchone()["attrs"]
    assert attrs["authoritative_url"] == "https://kestrelbank.example/procurement/panel"
    assert len(signals(conn, "SRC-06")) == 1 and len(signals(conn, "SRC-02")) == 1


def test_a_press_article_about_a_panel_is_not_the_panels_official_address(conn, env):
    org = bank(conn)
    d = doc(conn, "corporate-ir-newsrooms", "https://news.example/story/1", f"{ANCHOR}. " * 3)
    [eid] = run_doc(conn, d, [panel_event()], org)
    assert "authoritative_url" not in conn.execute("select attrs from events where id=%s", (eid,)).fetchone()["attrs"]
    assert signals(conn, "SRC-02") == []


# ------------------------------------------------------------------ REL-03 (a known contact in a new role)
def person(conn, name, *, crm=True, suppressed=False, linkedin=None):
    pid = str(conn.execute("insert into people(full_name, suppressed, linkedin_url) values (%s,%s,%s) returning id", (name, suppressed, linkedin)).fetchone()["id"])
    if crm:
        conn.execute("insert into crm_persons(crm_id, person_id, name) values ((select coalesce(max(crm_id),0)+1 from crm_persons), %s, %s)", (pid, name))
    return pid


def job(conn, pid, org, title, days_ago):
    conn.execute("insert into employment(person_id, organization_id, title, observed_at) values (%s,%s,%s,%s)", (pid, org, title, NOW - timedelta(days=days_ago)))


def test_a_known_contact_who_moves_to_a_target_account_fires_rel_03_once(conn, env):
    old, new = bank(conn, "Old Mutual Bank", "oldmutual.example", eligible=False), bank(conn)
    ann = person(conn, "Ann Example")
    job(conn, ann, old, "Head of Payments", 400)
    job(conn, ann, new, "Chief Technology Officer", 5)
    stranger = person(conn, "Bo Unknown", crm=False)                     # never in Pipedrive, never talked to
    job(conn, stranger, old, "Engineer", 400)
    job(conn, stranger, new, "Engineer", 5)
    out = emit_contact_moves(conn, NOW)
    assert out["moves_recorded"] == 1 and out["move_signals"] == 1
    [s] = signals(conn, "REL-03")
    assert str(s["organization_id"]) == new and s["attrs"]["previous_org_id"] == old and s["attrs"]["known_via"] == ["pipedrive"]
    assert emit_contact_moves(conn, NOW)["moves_recorded"] == 0                     # a second run adds nothing


def test_a_suppressed_contact_or_an_intern_title_gives_an_event_but_no_signal(conn, env):
    old, new = bank(conn, "Old Mutual Bank", "oldmutual.example", eligible=False), bank(conn)
    quiet = person(conn, "Cy Quiet", suppressed=True)
    job(conn, quiet, old, "CIO", 300)
    job(conn, quiet, new, "CIO", 3)
    intern = person(conn, "Di Intern")
    job(conn, intern, old, "Analyst", 300)
    job(conn, intern, new, "Engineering Intern", 3)
    out = emit_contact_moves(conn, NOW)
    assert out["moves_recorded"] == 2 and out["move_signals"] == 0 and signals(conn, "REL-03") == []


def test_a_people_search_that_finds_a_known_contact_at_a_target_account_is_a_move(conn, env):
    old, new = bank(conn, "Old Mutual Bank", "oldmutual.example", eligible=False), bank(conn)
    ed = person(conn, "Ed Example", crm=False, linkedin="https://www.linkedin.com/in/ed-example")
    uid = conn.execute("insert into users(email, display_name, role) values ('seller@x','Seller','bdm') returning id").fetchone()["id"]
    conn.execute("insert into contact_interactions(user_id, channel, external_id, person_id, occurred_at) values (%s,'email','m1',%s, now() - interval '200 days')", (uid, ed))
    job(conn, ed, old, "Head of Engineering", 500)
    conn.execute("insert into people_candidates(organization_id, linkedin_url, name, title, found_by) values (%s,'https://www.linkedin.com/in/ed-example','Ed Example','VP Engineering','exa')", (new,))
    out = emit_contact_moves(conn, NOW)
    assert out["moves_recorded"] == 1 and out["move_signals"] == 1
    assert signals(conn, "REL-03")[0]["attrs"]["known_via"] == ["conversation"]


# ------------------------------------------------------------------ PRG / SRC-04 / SRC-05 from the press, once confirmed first-party
PROGRAMME = {"event_type": "programme_announced", "subject_name": "Kestrel Bank", "summary": "Kestrel Bank replaces its core banking platform with Temenos Transact",
             "attrs": {"programme_domain": "core_banking", "named_systems": ["Temenos Transact"], "has_dated_milestones": True, "programme_status": "implementation"},
             "claims": [{"predicate": "programme", "anchor": "Kestrel Bank will move to Temenos Transact by 2027"}]}
PRESS = "Trade press: Kestrel Bank will move to Temenos Transact by 2027, in three phases. " * 3


def test_a_press_report_waits_for_first_party_confirmation_and_then_fires(conn, env):
    org = bank(conn)
    d = doc(conn, "verify-original-page", "https://news.example/kestrel-core", PRESS, {"links": ["https://kestrelbank.example/news/core-programme"]})
    [eid] = run_doc(conn, d, [PROGRAMME], org)
    assert signals(conn, "PRG-01") == []                                           # press alone: never
    assert conn.execute("select count(*) n from jobs where kind='confirm_event'").fetchone()["n"] == 1
    fetched = []

    def fetch(url):
        fetched.append(url)
        return Page(url, "Kestrel Bank news", "Kestrel Bank chooses Temenos Transact for its new core banking platform.", None, "h")
    out = confirm_event(conn, eid, fetch=fetch)
    assert out["status"] == "confirmed" and out["tier"] == "S2" and fetched == ["https://kestrelbank.example/news/core-programme"]
    [s] = signals(conn, "PRG-01")
    assert s["attrs"]["confirmed_url"] == "https://kestrelbank.example/news/core-programme" and s["attrs"]["confirmed_term"] == "Temenos Transact"
    assert s["rule_version"] == "1.1.0"


def test_a_page_off_the_companys_site_or_one_that_does_not_name_the_system_confirms_nothing(conn, env):
    org = bank(conn)
    d = doc(conn, "verify-original-page", "https://news.example/kestrel-core-2", PRESS,
            {"links": ["https://blog.example/kestrel", "https://kestrelbank.example/about"]})
    [eid] = run_doc(conn, d, [PROGRAMME], org)

    def fetch(url):
        return Page(url, "x", "Kestrel Bank is a bank. Temenos Transact is mentioned here." if "blog" in url else "Kestrel Bank, about us.", None, "h")
    assert confirm_event(conn, eid, fetch=fetch)["status"] == "not_confirmed"
    assert signals(conn, "PRG-01") == []
    assert conn.execute("select attrs->'confirm_checked'->>'result' r from events where id=%s", (eid,)).fetchone()["r"] == "not_confirmed"


def test_a_page_already_stored_from_the_companys_site_confirms_without_a_request(conn, env):
    org = bank(conn)
    doc(conn, "corporate-ir-newsrooms", "https://kestrelbank.example/news/2026/core", "Kestrel Bank selects Temenos Transact as its core platform.")
    d = doc(conn, "verify-original-page", "https://news.example/kestrel-core-3", PRESS)
    [eid] = run_doc(conn, d, [PROGRAMME], org)

    def fetch(url):
        raise AssertionError("no request needed")
    assert confirm_event(conn, eid, fetch=fetch)["status"] == "confirmed" and len(signals(conn, "PRG-01")) == 1


def test_the_confirmation_check_reads_names_and_terms():
    ev = {"attrs": {"named_systems": ["Temenos Transact", "Kestrel"], "programme_name": "Project Falcon"}, "other_entity_roles": [{"name": "Accenture", "role": "si"}]}
    terms = key_terms(ev, "Kestrel Bank")
    assert terms == ["Temenos Transact", "Project Falcon", "Accenture"]
    assert confirms("Kestrel Bank picks Accenture.", "Kestrel Bank plc", "kestrelbank.example", terms) == "Accenture"
    assert confirms("Some other bank picks Accenture.", "Kestrel Bank plc", "kestrelbank.example", terms) is None


def test_a_new_rule_version_retires_the_one_before_it(conn, env):
    conn.execute("insert into signal_rule_versions(rule_id, version, status, definition) select rule_id, '1.0.0', 'active', definition - 'confirmed_source_tiers' "
                 "from signal_rule_versions where rule_id='PRG-01' and version='1.1.0'")
    sync_rule_versions(conn)
    rows = {r["version"]: r["status"] for r in conn.execute("select version, status from signal_rule_versions where rule_id='PRG-01'").fetchall()}
    assert rows == {"1.0.0": "retired", "1.1.0": "active"}
