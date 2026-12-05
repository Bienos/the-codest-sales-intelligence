"""Build 5, the Exa and Claude way to re-check past champions: one Exa search of public profiles for the name and the company we know them at,
then one small model call that picks the profile and reads where they work now. A profile is only shown to the model when the name agrees
and it names the company we know them at; a company the model names is only believed when the profile says it. Exa and the model are fakes."""
from __future__ import annotations

import json

from test_r1_pipeline import env  # noqa: F401  (fixture: baseline, rules)
from test_r109_champions import NOW, client, company, human, won

from ri import champions as C, usage
from ri.config import Settings
from ri.signals.moves import emit_contact_moves

ST = Settings(exa_api_key="e", exa_monthly_cap_usd=20.0, anthropic_api_key="k", anthropic_monthly_token_cap=1e6)


def profile(name, now_at, title, past, url=None):
    text = f"# {name}\n{title} at {now_at}\n## Experience\n### [{now_at}](https://x)\n#### {title}\n### [{past}](https://y)\n#### CTO\n## Education\n"
    return {"url": url or f"https://www.linkedin.com/in/{name.lower().replace(' ', '-')}", "title": f"{name} - {title} - {now_at} | LinkedIn",
            "author": name, "text": text}


class FakeExa:
    def __init__(self, results):
        self.results, self.bodies = results, []

    async def __call__(self, body):
        self.bodies.append(body)
        return {"results": self.results, "costDollars": {"total": 0.007}}


class FakeModel:
    def __init__(self, answer):
        self.answer, self.users = answer, []

    async def __call__(self, system, user):
        self.users.append(user)
        return json.dumps(self.answer), 1200, 60, "claude-haiku-5-5"


def test_only_same_name_profiles_that_name_the_company_reach_the_model_and_a_made_up_company_is_refused():
    p = {"full_name": "Liv Berg", "org_name": "Acme Insurance", "domain": "acme.example", "linkedin_url": None}
    results = [profile("Liv Bergstrom", "Nordbank", "CTO", "Acme Insurance"),              # another name
               profile("Liv Berg", "Nordbank", "CTO", "Globex"),                           # same name, never at Acme
               profile("Liv Berg", "Nordbank", "Head of Engineering", "Acme Insurance", url="https://de.linkedin.com/in/liv-berg-1/")]
    cands = C.profile_candidates(results, p)
    assert [c["url"] for c in cands] == ["https://www.linkedin.com/in/liv-berg-1"]
    # the profile we already hold for them comes first, whatever it says
    held = C.profile_candidates(results, {**p, "linkedin_url": "https://www.linkedin.com/in/liv-bergstrom"})
    assert held[0]["url"] == "https://www.linkedin.com/in/liv-bergstrom"
    ok = C.read_match(json.dumps({"match": 1, "current_company": "Nordbank", "current_title": "Head of Engineering", "reason": "r"}), cands)
    assert ok["company_name"] == "Nordbank" and ok["evidence_url"] == "https://www.linkedin.com/in/liv-berg-1"
    assert C.read_match(json.dumps({"match": 1, "current_company": "Initech", "current_title": "CTO", "reason": "r"}), cands) is None   # not in the profile
    assert C.read_match(json.dumps({"match": 2, "current_company": "Nordbank", "current_title": None, "reason": "r"}), cands) is None   # no such profile
    assert C.read_match(json.dumps({"match": None, "current_company": None, "current_title": None, "reason": "unsure"}), cands) is None


def test_a_move_found_through_exa_and_claude_writes_the_new_job_with_its_profile_and_costs_dollars(conn, env):  # noqa: F811
    acme, nord = company(conn, "Acme Insurance", "acme.example", target=False), company(conn, "Nordbank", "nordbank.example")
    client(conn, acme, 501, owner=9001)
    conn.execute("insert into users(email, display_name, role, pipedrive_user_id) values ('kim@x','Kim Owner','bdm',9001)")
    liv = human(conn, "Liv Berg", acme, crm_id=71)
    won(conn, 3001, 501, 71, owner=9001)
    conn.commit()
    look, how = C.lookup_for(conn, ST)
    assert how["provider"] == "exa" and how["unit"] == "usd" and how["cap"] == 3.0
    assert C.lookup_for(conn, Settings(apollo_api_key="a"))[1]["provider"] == "apollo"       # Apollo only when Exa or the AI key is missing
    assert C.lookup_for(conn, Settings())[0] is None
    exa = FakeExa([profile("Liv Berg", "Nordbank", "Head of Engineering", "Acme Insurance")])
    model = FakeModel({"match": 1, "current_company": "Nordbank", "current_title": "Head of Engineering", "reason": "Same name, Acme in history."})
    look = C.exa_lookup(conn, ST, post=exa, ask=model)
    out = C.recheck(conn, enabled=True, cap=how["cap"], lookup=look, now=NOW, provider=how["provider"], unit=how["unit"], est=how["est"])
    assert out["checked"] == 1 and out["moved"] == 1, out
    assert exa.bodies[0]["query"] == "Liv Berg Acme Insurance" and "Company we know them at: Acme Insurance" in model.users[0]
    job = conn.execute("select organization_id::text o, title, evidence_url, verification_status from employment where person_id=%s and valid_to is null",
                       (liv,)).fetchone()
    assert (job["o"], job["title"], job["verification_status"]) == (nord, "Head of Engineering", "provider_reported")
    assert job["evidence_url"] == "https://www.linkedin.com/in/liv-berg"
    check = conn.execute("select provider, outcome, credits from champion_checks where person_id=%s", (liv,)).fetchone()
    model_cost = (1200 * 0.10 + 60 * 0.50) / 1_000_000
    assert (check["provider"], check["outcome"]) == ("exa", "moved") and abs(float(check["credits"]) - (0.007 + model_cost)) < 1e-4
    spent = conn.execute("select spent, unit from provider_budgets where provider='exa' and kind='champion_recheck' and period=%s", (usage.period_now(),)).fetchone()
    assert spent["unit"] == "usd" and abs(float(spent["spent"]) - (0.007 + model_cost)) < 1e-4
    logged = conn.execute("select query, cost_usd from provider_usage where provider='exa' and operation='champion_recheck'").fetchone()
    assert logged["query"] is None and float(logged["cost_usd"]) == 0.007                    # the search is in Usage, without the person's name
    assert emit_contact_moves(conn, NOW)["move_signals"] == 1
    attrs = conn.execute("select e.attrs from signals s join events e on e.id=s.event_id where s.rule_id='REL-03'").fetchone()["attrs"]
    assert attrs["former_champion"] is True and attrs["champion_client"] == "Acme Insurance"


def test_no_matching_profile_costs_only_the_search_and_a_profile_still_at_the_client_is_same(conn, env):  # noqa: F811
    acme = company(conn, "Acme Insurance", "acme.example")
    client(conn, acme, 501)
    ann, ben = human(conn, "Ann One", acme, crm_id=80), human(conn, "Ben Two", acme, crm_id=81)
    won(conn, 4000, 501, 80)
    won(conn, 4001, 501, 81)
    conn.commit()
    exa = FakeExa([profile("Ben Two", "Acme Insurance", "CTO", "Initech")])
    model = FakeModel({"match": 1, "current_company": "Acme Insurance", "current_title": "CTO", "reason": "Still there."})
    out = C.recheck(conn, enabled=True, cap=3.0, lookup=C.exa_lookup(conn, ST, post=exa, ask=model), now=NOW, provider="exa", unit="usd", est=C.EXA_EST)
    assert out["checked"] == 2 and out["not_found"] == 1 and out["same"] == 1 and out["moved"] == 0
    assert len(model.users) == 1                                                             # Ann had no matching profile: the model was not asked
    rows = {r["person_id"]: r for r in conn.execute("select person_id::text, outcome, credits from champion_checks").fetchall()}
    assert rows[ann]["outcome"] == "not_found" and float(rows[ann]["credits"]) == 0.007
    assert rows[ben]["outcome"] == "same"
    assert conn.execute("select count(*) n from employment where person_id=%s", (ben,)).fetchone()["n"] == 1
