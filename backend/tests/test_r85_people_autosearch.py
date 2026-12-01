"""Free automatic people search (lane ``people_autosearch``): which accounts get one (a verified core signal, fewer than three people in its
buyers' roles, not searched in 30 days), the daily cap, and that it can only ever call Apollo's free search: no reveal, no email, no credits,
no Lemlist, no Pipedrive. Every Apollo answer comes from a mock transport. Company and person names are invented."""
import ast
import asyncio
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from ri.db import q1, qa
from ri.enrichment import people_autosearch as pa
from ri.enrichment.providers import SEARCH_URL, ApolloProvider
from ri.events.store import add_claim, store_event
from ri.scheduler import LANE, run_maintenance
from ri.signals.baseline import import_baseline
from ri.signals.persist import sync_rule_versions
from ri.sources.base import PolicyBlocked

NOW = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)
READY = SimpleNamespace(apollo_api_key="test-key", people_autosearch_per_day=40)


@pytest.fixture()
def base(conn):
    import_baseline(conn); sync_rule_versions(conn)
    conn.commit()
    return conn


def account(conn, name, *, website=True):
    return str(conn.execute(
        "insert into organizations(display_name, canonical_domain, country_code, segment, entity_type, company_ownership, in_master_list, list_eligibility) "
        "values (%s,%s,'GB','Banking','company','private',true,'Eligible') returning id",
        (name, f"{name.lower().replace(' ', '')}.example" if website else None)).fetchone()["id"])


def signal(conn, org, rule="MAN-01", *, status="active", verification="verified", strength=2):
    claim = add_claim(conn, subject="x", predicate="p", obj={}, doc_id=None, anchor=None)
    eid, _ = store_event(conn, event_type="technology_leader_appointed", subject_name="x", subject_org_id=org, summary=f"{rule} at {org}", attrs={},
                         key_parts=(rule, org), event_at=NOW, pub_at=NOW, claim_ids=[claim], document_ids=[])
    conn.execute("insert into signals(event_id, rule_id, rule_version, organization_id, strength, demand_tier, status, verification_status, effective_from, reason_code) "
                 "values (%s,%s,'1.0.0',%s,%s,'D4',%s,%s,%s,'r')", (eid, rule, org, strength, status, verification, NOW - timedelta(days=3)))


def person(conn, org, name, title):
    pid = conn.execute("insert into people(full_name) values (%s) returning id", (name,)).fetchone()["id"]
    conn.execute("insert into employment(person_id, organization_id, title) values (%s,%s,%s)", (pid, org, title))
    return str(pid)


def queued(conn):
    return sorted(r["display_name"] for r in qa(conn, "select o.display_name from people_searches ps join organizations o on o.id=ps.organization_id "
                                                      "where ps.requested_by=%s", (pa.REQUESTED_BY,)))


# ------------------------------------------------------------------ roles
def test_titles_come_from_buyer_roles_and_the_trackers_who_to_contact(base):
    assert pa.titles_from_contact_text("Sourcing lead + CIO") == ["Sourcing lead", "CIO"]
    assert pa.titles_from_contact_text("Head/VP Eng of that team") == ["VP Engineering"]
    assert pa.titles_from_contact_text("The new leader or a direct report") == [] and pa.titles_from_contact_text("The person") == []
    by = pa.titles_by_rule(base)
    assert by["MAN-01"][:2] == ["CTO", "Chief Technology Officer"]                     # buyer role technology_leader
    assert "Head of Procurement" in by["SRC-01"] and "VP Engineering" in by["COM-01"]  # buyer roles, then "CTO / VP Eng"
    assert len(pa.titles_for(["MAN-01", "SRC-01", "COM-01", "CAP-02"], by)) == pa.MAX_TITLES
    assert pa.titles_for(["NOPE-1"], by) == pa.FALLBACK_TITLES


def test_a_role_is_held_by_titles_that_name_it_at_a_senior_level():
    roles = ["CTO", "Head of Engineering", "IT Procurement Manager"]
    assert pa.role_matches("Chief Technology Officer", roles) and pa.role_matches("Group CTO", roles)
    assert pa.role_matches("Engineering Director", roles) and pa.role_matches("VP of Engineering, Payments", roles)
    assert not pa.role_matches("Software Engineer", roles) and not pa.role_matches("Chief Financial Officer", roles)
    assert not pa.role_matches("Technical Accountant", roles) and not pa.role_matches(None, roles)


# ------------------------------------------------------------------ the lane
def test_only_accounts_with_a_verified_core_signal_and_few_known_buyers_are_queued(base):
    conn = base
    signal(conn, account(conn, "Alpha Bank"), "MAN-01")
    signal(conn, account(conn, "Beta Bank"), "CAP-01")                           # a "test" signal: not core
    signal(conn, account(conn, "Gamma Bank"), "MAN-01", status="expired")
    signal(conn, account(conn, "Delta Bank"), "MAN-01", verification="unverified")
    signal(conn, account(conn, "No Site Bank", website=False), "MAN-01")
    full = account(conn, "Epsilon Bank")
    signal(conn, full, "MAN-01")
    for n, t in (("A One", "CTO"), ("B Two", "Chief Information Officer"), ("C Three", "Chief Digital Officer")):
        person(conn, full, n, t)                                                    # three in the buyers' roles already
    two = account(conn, "Zeta Bank")
    signal(conn, two, "MAN-01")
    person(conn, two, "D Four", "CTO"); person(conn, two, "E Five", "Head of Marketing"); person(conn, two, "F Six", "Software Engineer")
    recent, old = account(conn, "Eta Bank"), account(conn, "Theta Bank")
    signal(conn, recent, "COM-01"); signal(conn, old, "COM-01")
    conn.execute("insert into people_searches(organization_id, requested_by, status, created_at) values (%s,'seller@x','done',%s)", (recent, NOW - timedelta(days=10)))
    conn.execute("insert into people_searches(organization_id, requested_by, status, created_at) values (%s,'seller@x','done',%s)", (old, NOW - timedelta(days=31)))
    conn.commit()
    out = pa.schedule(conn, NOW, READY)
    assert out["queued"] == 3 and queued(conn) == ["Alpha Bank", "Theta Bank", "Zeta Bank"]
    job = q1(conn, "select * from jobs where kind='people_autosearch' and payload->'rules' ? 'MAN-01' limit 1")
    # the ICP map's first persona for a digital bank leads, then the champions and the rule's buyer roles
    assert job["payload"]["titles"][0] == "Director of AI Engineering" and "CTO" in job["payload"]["titles"] and job["max_attempts"] == 1
    assert pa.schedule(conn, NOW + timedelta(hours=1), READY)["queued"] == 0         # each account at most once in 30 days


def test_the_daily_cap_the_switch_and_the_key(base):
    conn = base
    for i in range(7):
        signal(conn, account(conn, f"Bank {i}"))
    conn.commit()
    assert pa.schedule(conn, NOW, SimpleNamespace(apollo_api_key=None, people_autosearch_per_day=40))["held_by"] == "not_set_up"
    assert pa.schedule(conn, NOW, SimpleNamespace(apollo_api_key="k", people_autosearch_per_day=0))["held_by"] == "off"
    cap = SimpleNamespace(apollo_api_key="k", people_autosearch_per_day=6)
    assert pa.schedule(conn, NOW, cap)["queued"] == pa.PER_RUN == 5
    second = pa.schedule(conn, NOW + timedelta(hours=1), cap)
    assert second["queued"] == 1 and second["queued_today"] == 6
    assert pa.schedule(conn, NOW + timedelta(hours=2), cap)["held_by"] == "daily_limit"
    assert len(queued(conn)) == 6 and q1(conn, "select count(*) n from people_searches")["n"] == 6


def test_the_lane_is_pausable_and_runs_in_the_scheduler(base, monkeypatch):
    lane = LANE["people_autosearch"]
    assert lane.can_pause and lane.main and lane.queues == pa.KIND and lane.every_s == 3600
    monkeypatch.delenv("APOLLO_API_KEY", raising=False)
    run_maintenance(base, NOW)
    row = q1(base, "select * from scheduler_lanes where lane='people_autosearch'")
    assert row["last_error"] is None and row["last_result"]["held_by"] == "not_set_up"
    from ri.jobs.handlers import build_handlers
    assert pa.KIND in build_handlers(connector_factory=lambda sid: None)


# ------------------------------------------------------------------ the search
class FakeApollo:
    def __init__(self, people):
        self.people, self.requests = people, []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append((request.method, str(request.url), json.loads(request.content or b"{}")))
        return httpx.Response(200, json={"people": self.people})


PEOPLE = [{"id": "a1", "first_name": "Anna", "last_name_obfuscated": "Sm***h", "title": "Chief Technology Officer", "seniority": "c_suite",
           "organization": {"name": "Alpha Bank"}, "linkedin_url": "https://uk.linkedin.com/in/Anna-Example/"},
          {"id": "a2", "name": "Ben Known", "title": "Head of Engineering", "organization": {"name": "Alpha Bank"}},
          {"id": "a3", "name": "Cara New", "title": "VP Engineering", "seniority": "vp", "organization": {"name": "Alpha Bank"}, "email": "cara@alpha.example"}]


def test_a_search_saves_candidates_waiting_to_be_added_and_never_reveals(base):
    conn = base
    org = account(conn, "Alpha Bank")
    signal(conn, org)
    known = person(conn, org, "Ben Known", "Engineering Director")
    conn.commit()
    pa.schedule(conn, NOW, READY)
    job = q1(conn, "select * from jobs where kind='people_autosearch'")
    fake = FakeApollo(PEOPLE)
    out = pa.run(conn, job["payload"]["search_id"], rules=job["payload"]["rules"], titles=job["payload"]["titles"], api_key="test-key",
                 transport=httpx.MockTransport(fake))
    conn.commit()
    assert out["status"] == "done" and (out["found"], out["new"], out["already_known"]) == (3, 2, 1)
    assert len(fake.requests) == 1
    method, url, body = fake.requests[0]
    assert (method, url) == ("POST", SEARCH_URL) and body["q_organization_domains_list"] == ["alphabank.example"] and "CTO" in body["person_titles"]
    assert not any(k for k in body if "reveal" in k or "email" in k)
    rows = {r["name"]: r for r in qa(conn, "select * from people_candidates where organization_id=%s", (org,))}
    assert set(rows) == {"Anna Sm***h", "Ben Known", "Cara New"}
    a = rows["Anna Sm***h"]
    assert (a["provider"], a["status"], a["seniority"], a["linkedin_url"], a["found_by"]) == \
        ("apollo_search", "found", "C-level", "https://www.linkedin.com/in/anna-example", pa.REQUESTED_BY)
    assert rows["Ben Known"]["status"] == "already_known" and str(rows["Ben Known"]["person_id"]) == known
    assert rows["Cara New"]["seniority"] == "VP" and rows["Cara New"]["person_id"] is None
    s = q1(conn, "select * from people_searches where id=%s", (job["payload"]["search_id"],))
    assert s["status"] == "done" and s["new_candidates"] == 2 and s["exa_cost_usd"] == 0
    # nothing became a person, no address was stored, nothing was queued for Lemlist, Pipedrive or email, no approval was asked
    assert q1(conn, "select count(*) n from people")["n"] == 1 and q1(conn, "select count(*) n from people where work_email is not null")["n"] == 0
    assert q1(conn, "select count(*) n from contact_candidates")["n"] == 0 and q1(conn, "select count(*) n from approvals")["n"] == 0
    assert [r["kind"] for r in qa(conn, "select distinct kind from jobs")] == ["people_autosearch"]

    cara = SimpleNamespace(name="Cara New", title="VP Engineering", linkedin_url=None, company="Alpha Bank", seniority="vp")
    again = pa.save_found(conn, org, job["payload"]["search_id"], [cara], ["MAN-01"])
    assert again["new"] == 0 and again["skipped"] == 1                                 # the same person is never offered twice

    from ri.enrichment.exa_people import add_candidate
    added = add_candidate(conn, str(a["id"]), by="seller@x")
    assert q1(conn, "select system from person_sources where person_id=%s", (added["person_id"],))["system"] == "apollo_search"


def test_only_the_free_search_can_leave_never_a_reveal(base):
    with pytest.raises(PolicyBlocked):
        asyncio.run(pa.only_search(httpx.Request("POST", "https://api.apollo.io/api/v1/people/match")))
    with pytest.raises(PolicyBlocked):
        asyncio.run(pa.only_search(httpx.Request("GET", SEARCH_URL)))
    asyncio.run(pa.only_search(httpx.Request("POST", SEARCH_URL + "?page=1")))

    seen = []

    async def reveal_through_the_guard():
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r: seen.append(r) or httpx.Response(200, json={})),
                                     event_hooks={"request": [pa.only_search]}) as c:
            await ApolloProvider(c, "test-key").enrich_person("a1")
    with pytest.raises(PolicyBlocked):
        asyncio.run(reveal_through_the_guard())
    assert seen == []                                                               # refused before it was sent


def test_failures_are_recorded_and_the_module_cannot_send_or_write_elsewhere(base):
    conn = base
    org = account(conn, "Alpha Bank")
    sid = str(conn.execute("insert into people_searches(organization_id, requested_by) values (%s,%s) returning id", (org, pa.REQUESTED_BY)).fetchone()["id"])
    conn.commit()
    assert pa.run(conn, sid, rules=["MAN-01"], titles=["CTO"], api_key=None)["status"] == "failed"
    assert "APOLLO_API_KEY" in q1(conn, "select error from people_searches where id=%s", (sid,))["error"]
    down = httpx.MockTransport(lambda r: httpx.Response(429, json={}))
    assert pa.run(conn, sid, rules=["MAN-01"], titles=["CTO"], api_key="k", transport=down)["status"] == "failed"
    assert "RateLimited" in q1(conn, "select error from people_searches where id=%s", (sid,))["error"]

    tree = ast.parse(Path(pa.__file__).read_text(encoding="utf-8"))
    imported = {(n.module or "") + ":" + ",".join(a.name for a in n.names) for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    imported |= {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    assert not any(w in m.lower() for m in imported for w in ("lemlist", "pipedrive", "crm", "outbound", "smtp", "gmail", "notify", "approval", "contacts"))
    src = Path(pa.__file__).read_text(encoding="utf-8")
    assert "enrich_person" not in src and "people/match" not in src and "execute_reveal" not in src
