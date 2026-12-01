"""Job boards guessed from a company's name on every career system with a public interface (1 Dec 2026: 164 companies had a careers page
but only 50 a job board). A guess is kept only when the board names this company; a miss is not asked again for 30 days; a careers link
that redirects to a job board is that board. Every site and board here is a fake transport; names are invented."""
from __future__ import annotations

import asyncio
import json

import httpx
import pytest

from ri.sources.account_scan import (GUESS_PROVIDERS, board_at, board_identity, discover, guess_slugs, names_company_in_text, probe_boards,
                                     run_scan)
from ri.sources.registry import seed_registry

NAME, DOMAIN = "Kestrel Payments Ltd", "kestrelpay.example"
HOSTS = {"greenhouse": "boards-api.greenhouse.io", "lever": "api.lever.co", "ashby": "api.ashbyhq.com", "smartrecruiters": "api.smartrecruiters.com",
         "workable": "apply.workable.com", "recruitee": "kestrel.recruitee.com", "personio": "kestrel.jobs.personio.de", "teamtailor": "kestrel.teamtailor.com"}


def board_body(provider: str, company: str | None, text: str = "") -> httpx.Response:
    """What each career system's public interface answers for a board (shapes as in ats.py / ats_more.py)."""
    if provider == "greenhouse":
        return httpx.Response(200, json={"name": company})
    if provider == "smartrecruiters":
        return httpx.Response(200, json={"content": [{"company": {"name": company}}]})
    if provider == "workable":
        return httpx.Response(200, json={"name": company, "jobs": []})
    if provider == "recruitee":
        return httpx.Response(200, json={"offers": [{"id": 1, "title": "Engineer", "company_name": company, "description": text}]})
    if provider == "lever":
        return httpx.Response(200, json=[{"text": "Backend Engineer", "descriptionPlain": text}])
    if provider == "ashby":
        return httpx.Response(200, json={"jobs": [{"title": "Backend Engineer", "descriptionPlain": text}]})
    if provider == "personio":
        sub = f"<subcompany>{company}</subcompany>" if company else ""
        return httpx.Response(200, text=f"<workzag-jobs><position><id>1</id>{sub}<name>Engineer</name></position></workzag-jobs>")
    return httpx.Response(200, text=f"<rss><channel><title>{company}</title></channel></rss>")


@pytest.mark.parametrize("provider", GUESS_PROVIDERS)
def test_every_career_system_is_read_for_the_company_it_names(provider):
    named = provider not in ("lever", "ashby")
    good = board_body(provider, "Kestrel Payments" if named else None, "Join Kestrel Payments in London. kestrelpay.example")
    name, texts = board_identity(provider, good)
    assert (name == "Kestrel Payments") if named else names_company_in_text(NAME, DOMAIN, texts)
    other = board_body(provider, "Kestrel Airlines" if named else None, "Fly with Kestrel Airlines")
    name, texts = board_identity(provider, other)
    assert (name == "Kestrel Airlines") if named else not names_company_in_text(NAME, DOMAIN, texts)
    assert board_identity(provider, httpx.Response(404)) == (None, [])


def _transport(answers: dict[str, httpx.Response], seen: list[str]):
    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(f"{req.url.host}{req.url.path}")
        if req.url.path == "/robots.txt":
            return httpx.Response(404)
        for host, resp in answers.items():
            if req.url.host == host:
                return resp
        if req.url.host == DOMAIN or req.url.host == f"www.{DOMAIN}":
            return httpx.Response(200, text='<html><body><a href="/careers">Careers</a></body></html>') if req.url.path in ("/", "/careers") else httpx.Response(404)
        return httpx.Response(404)
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def test_a_guess_is_kept_only_when_the_board_names_this_company_and_every_answer_is_reported():
    seen: list[str] = []
    answers = {"api.lever.co": board_body("lever", None, "We are Kestrel Payments, building payments at kestrelpay.example"),
               "apply.workable.com": board_body("workable", "Kestrel Airlines"),
               "api.smartrecruiters.com": httpx.Response(429, headers={"Retry-After": "60"})}
    outcomes: list = []
    hits = asyncio.run(probe_boards(_transport(answers, seen), DOMAIN, NAME, outcomes=outcomes))
    assert guess_slugs(DOMAIN, NAME) == ["kestrelpay", "kestrel"]
    assert hits == [("lever", "kestrelpay")]
    got = {(p, s): o for p, s, o, _ in outcomes}
    assert got[("workable", "kestrelpay")] == "miss" and got[("greenhouse", "kestrel")] == "miss"
    assert ("smartrecruiters", "kestrelpay") not in got                         # a 429 says nothing: asked again next time
    assert not any(p == "lever" and s == "kestrel" for p, s in got)              # one board per system is enough


def test_misses_are_not_asked_again_for_30_days_and_a_hit_becomes_the_job_board(conn):
    seed_registry(conn)
    org = str(conn.execute("insert into organizations(display_name, canonical_domain, country_code) values (%s,%s,'GB') returning id", (NAME, DOMAIN)).fetchone()["id"])
    conn.commit()
    seen: list[str] = []
    run_scan(conn, org, client=_transport({}, seen), extractor=None, resolver=None, force_discover=True)
    ats_calls = [s for s in seen if any(h in s for h in HOSTS.values()) or "recruitee" in s or "personio" in s or "teamtailor" in s]
    assert len(ats_calls) >= len(GUESS_PROVIDERS) * 2 - 1
    misses = conn.execute("select count(*) n from ats_board_guesses where organization_id=%s and outcome='miss'", (org,)).fetchone()["n"]
    assert misses == len(GUESS_PROVIDERS) * 2
    seen.clear()
    run_scan(conn, org, client=_transport({}, seen), extractor=None, resolver=None, force_discover=True)
    assert not [s for s in seen if "greenhouse" in s or "lever" in s or "workable" in s or "ashby" in s]       # remembered: not asked again
    conn.execute("update ats_board_guesses set checked_at = now() - interval '31 days'")
    conn.commit()
    seen.clear()
    gh = {"boards-api.greenhouse.io": board_body("greenhouse", "Kestrel Payments")}
    out = run_scan(conn, org, client=_transport(gh, seen), extractor=None, resolver=None, force_discover=True)
    assert any("greenhouse" in s for s in seen)
    ep = conn.execute("select provider, board from account_endpoints where organization_id=%s and kind='job_board'", (org,)).fetchone()
    assert (ep["provider"], ep["board"]) == ("greenhouse", "kestrelpay") and any("name match" in n for n in out["notes"])
    assert conn.execute("select outcome, board_name from ats_board_guesses where provider='greenhouse' and slug='kestrelpay'").fetchone()["outcome"] == "hit"


def test_a_careers_link_that_redirects_to_a_job_board_is_that_board():
    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/robots.txt":
            return httpx.Response(404)
        if req.url.host == DOMAIN and req.url.path == "/":
            return httpx.Response(200, text='<a href="/careers">Careers</a>')
        if req.url.host == DOMAIN and req.url.path == "/careers":
            return httpx.Response(302, headers={"location": "https://kestrel.teamtailor.com/jobs"})
        if req.url.host == "kestrel.teamtailor.com":
            return httpx.Response(200, text="<html>Jobs</html>")
        return httpx.Response(404)
    d = asyncio.run(discover(httpx.AsyncClient(transport=httpx.MockTransport(handler)), DOMAIN, org_name=NAME))
    boards = [(e["provider"], e["board"]) for e in d["endpoints"] if e["kind"] == "job_board"]
    assert boards == [("teamtailor", "kestrel")] and d["guesses"] == []          # found on the way: nothing guessed
    assert board_at("https://boards.greenhouse.io/embed/job_board/js?for=kestrel") == ("greenhouse", "kestrel")
    assert json.dumps(d["notes"])                                                 # notes stay plain strings
