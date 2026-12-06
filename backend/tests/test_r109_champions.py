"""Build 5: champion moved (docs/plans/playbooks-into-the-platform-2026-12-05.md). Past champions from won deals, a monthly look-up of where they
work now (switched off by default, capped), and REL-03 marked for a former champion. People and companies are invented; nothing reads the
network."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from test_r1_pipeline import env  # noqa: F401  (fixture: baseline, rules)

from ri import budget, champions as C, usage
from ri.crm.pipedrive import upsert_deal
from ri.signals.moves import emit_contact_moves

NOW = datetime.now(timezone.utc)


def company(conn, name, domain, *, target=True):
    return str(conn.execute(
        "insert into organizations(display_name, canonical_domain, country_code, segment, entity_type, company_ownership, in_master_list, list_eligibility) "
        "values (%s,%s,'GB','Banking','company','unknown',true,%s) returning id", (name, domain, "Eligible" if target else None)).fetchone()["id"])


def human(conn, name, org, title="CTO", *, crm_id=None, suppressed=False, days_ago=400):
    pid = str(conn.execute("insert into people(full_name, suppressed, linkedin_url) values (%s,%s,%s) returning id",
                           (name, suppressed, f"https://www.linkedin.com/in/{name.lower().replace(' ', '-')}")).fetchone()["id"])
    if crm_id:
        conn.execute("insert into crm_persons(crm_id, person_id, name) values (%s,%s,%s)", (crm_id, pid, name))
    conn.execute("insert into employment(person_id, organization_id, title, observed_at) values (%s,%s,%s,%s)", (pid, org, title, NOW - timedelta(days=days_ago)))
    return pid


def client(conn, org, crm_org, *, owner=None):
    conn.execute("insert into crm_organizations(crm_id, organization_id, name, owner_id, link_status) values (%s,%s,'Client','%s','linked')"
                 .replace("'%s','linked'", "%s,'linked'"), (crm_org, org, owner))


def won(conn, deal, crm_org, person_crm, *, owner=None, status="won", stage=None, qualification=None):
    conn.execute("insert into crm_deals(crm_id, crm_org_id, title, owner_id, status, stage_name, person_crm_id, won_time, qualification) "
                 "values (%s,%s,'Platform work',%s,%s,%s,%s,%s,%s)",
                 (deal, crm_org, owner, status, stage, person_crm, NOW - timedelta(days=200), None if qualification is None else __import__("json").dumps(qualification)))


class Look:
    """A fake people match: the employer each person is found at (None: not found)."""
    def __init__(self, found):
        self.found, self.calls = found, []

    def __call__(self, p):
        self.calls.append(p["full_name"])
        return self.found.get(p["full_name"])


def test_won_deal_contacts_and_named_champions_are_past_champions(conn, env):  # noqa: F811
    acme = company(conn, "Acme Insurance", "acme.example")
    client(conn, acme, 501, owner=9001)
    conn.execute("insert into users(email, display_name, role, pipedrive_user_id) values ('kim@x','Kim Owner','bdm',9001)")
    liv = human(conn, "Liv Berg", acme, crm_id=71)
    upsert_deal(conn, {"id": 3001, "org_id": 501, "person_id": {"value": 71}, "title": "Claims platform", "status": "won", "owner_id": 9001})
    assert conn.execute("select person_crm_id from crm_deals where crm_id=3001").fetchone()["person_crm_id"] == 71     # kept from Pipedrive
    max_ = human(conn, "Max Holm", acme, "Head of QA")
    won(conn, 3002, 501, None, owner=9001, status="open", stage="Active Delivery", qualification={"champion": "Max Holm, sponsor of the pilot"})
    bo = human(conn, "Bo Lost", acme, crm_id=72)
    won(conn, 3003, 501, 72, status="lost")                                       # a lost deal makes nobody a champion
    pool = C.pool(conn)
    assert set(pool) == {liv, max_}
    assert pool[liv]["reasons"] == ["deal_contact"] and pool[liv]["client_id"] == acme and pool[liv]["owner_id"] == 9001
    assert pool[max_]["reasons"] == ["qualification"]
    assert C.champion_of(conn, liv)["owner"] == "Kim Owner" and C.champion_of(conn, bo) is None
    # a seller's "not a champion" wins; a seller's mark adds someone
    conn.execute("update people set champion_mark=false where id=%s", (max_,))
    conn.execute("update people set champion_mark=true, champion_org_id=%s where id=%s", (acme, bo))
    assert set(C.pool(conn)) == {liv, bo} and C.pool(conn)[bo]["reasons"] == ["marked"]


def test_a_new_employer_from_the_check_makes_exactly_one_rel_03_marked_former_champion(conn, env):  # noqa: F811
    acme, nord = company(conn, "Acme Insurance", "acme.example", target=False), company(conn, "Nordbank", "nordbank.example")
    client(conn, acme, 501, owner=9001)
    conn.execute("insert into users(email, display_name, role, pipedrive_user_id) values ('kim@x','Kim Owner','bdm',9001)")
    liv = human(conn, "Liv Berg", acme, crm_id=71)
    won(conn, 3001, 501, 71, owner=9001)
    look = Look({"Liv Berg": {"company_name": "Nordbank", "company_domain": "https://www.nordbank.example/", "title": "Head of Engineering"}})
    assert C.recheck(conn, enabled=False, cap=100, lookup=look, now=NOW) == {"champion_recheck": "switched off"} and look.calls == []
    out = C.recheck(conn, enabled=True, cap=100, lookup=look, now=NOW)
    assert out["checked"] == 1 and out["moved"] == 1 and look.calls == ["Liv Berg"]
    jobs = conn.execute("select organization_id::text o, valid_to from employment where person_id=%s order by observed_at", (liv,)).fetchall()
    assert [j["o"] for j in jobs] == [acme, nord] and jobs[0]["valid_to"] is not None and jobs[1]["valid_to"] is None
    check = conn.execute("select outcome, company_name, credits from champion_checks where person_id=%s", (liv,)).fetchone()
    assert (check["outcome"], check["company_name"], float(check["credits"])) == ("moved", "Nordbank", 1.0)
    assert float(conn.execute("select spent from provider_budgets where provider='apollo' and kind='champion_recheck' and period=%s",
                              (usage.period_now(),)).fetchone()["spent"]) == 1.0
    assert conn.execute("select units from provider_usage where operation='champion_recheck'").fetchone()["units"] == 1   # in Usage
    r = emit_contact_moves(conn, NOW)
    assert r["move_signals"] == 1 and emit_contact_moves(conn, NOW)["moves_recorded"] == 0
    [s] = conn.execute("select s.organization_id::text o, e.attrs, e.summary from signals s join events e on e.id=s.event_id where s.rule_id='REL-03'").fetchall()
    assert s["o"] == nord and s["attrs"]["former_champion"] is True and s["attrs"]["champion_client"] == "Acme Insurance"
    assert s["attrs"]["champion_owner"] == "Kim Owner" and "championed our work at Acme Insurance" in s["summary"]
    # checked once a month: a second run the same month looks nobody up
    assert C.recheck(conn, enabled=True, cap=100, lookup=look, now=NOW + timedelta(days=3))["checked"] == 0 and look.calls == ["Liv Berg"]
    # the client book sees the champion has left
    assert C.left_clients(conn, [acme]) == {acme: [{"person_id": liv, "name": "Liv Berg", "now_at": "Nordbank", "title": "Head of Engineering"}]}


def test_the_cap_stops_the_look_ups_and_a_miss_costs_nothing(conn, env):  # noqa: F811
    acme = company(conn, "Acme Insurance", "acme.example")
    client(conn, acme, 501)
    names = ["Ann One", "Ben Two", "Cat Three"]
    for i, n in enumerate(names):
        human(conn, n, acme, crm_id=80 + i)
        won(conn, 4000 + i, 501, 80 + i)
    miss = Look({})
    out = C.recheck(conn, enabled=True, cap=1, lookup=miss, now=NOW)
    assert out["checked"] == 3 and out["not_found"] == 3 and out["stopped_by_cap"] is False           # not found: 0 credits, so the cap holds
    conn.execute("update people set champion_checked_at=null")
    conn.execute("delete from champion_checks")
    hit = Look({n: {"company_name": "Acme Insurance", "company_domain": "acme.example", "title": "CTO"} for n in names})
    out = C.recheck(conn, enabled=True, cap=1, lookup=hit, now=NOW + timedelta(days=1))
    assert out["checked"] == 1 and out["same"] == 1 and out["stopped_by_cap"] is True and len(hit.calls) == 1
    with __import__("pytest").raises(budget.BudgetExceeded):
        budget.reserve(conn, "apollo", "champion_recheck", usage.period_now(), 1, key="one-more")


def test_suppressed_or_erased_people_are_never_looked_up(conn, env):  # noqa: F811
    acme = company(conn, "Acme Insurance", "acme.example")
    client(conn, acme, 501)
    ann = human(conn, "Ann One", acme, crm_id=80, suppressed=True)
    ben = human(conn, "Ben Two", acme, crm_id=81)
    cat = human(conn, "Cat Three", acme, crm_id=82)
    for i, crm in enumerate((80, 81, 82)):
        won(conn, 4000 + i, 501, crm)
    conn.execute("insert into champion_checks(person_id, provider, outcome) values (%s,'apollo','same')", (ben,))
    conn.execute("update people set erased_at=now() where id=%s", (ben,))
    assert conn.execute("select count(*) n from champion_checks where person_id=%s", (ben,)).fetchone()["n"] == 0      # erasure removes the look-ups
    look = Look({})
    C.recheck(conn, enabled=True, cap=100, lookup=look, now=NOW)
    assert look.calls == ["Cat Three"]
    assert ann in C.pool(conn) and ben not in C.pool(conn)                         # suppressed: listed, never looked up; erased: gone
