"""Build 15: AI-search visibility, checked quarterly. A fixed set of buyer questions that never names us, asked several times each; the check
counts how often we are named, which tracked rivals are and which pages are cited. Switched off by default. The model here is a fake."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from test_r64_forecast import SECRET

from ri import ai_visibility as V
from ri import competitors as ct
from ri.api.app import create_app
from ri.config import Settings
from ri.db import Database

NOW = datetime(2026, 12, 5, 10, tzinfo=timezone.utc)
ON = Settings(ai_visibility_enabled=True, ai_visibility_runs=2, anthropic_api_key="k", anthropic_monthly_token_cap=1e6)


def test_the_question_set_is_fixed_versioned_spread_and_never_names_us():
    qs = V.question_set()
    assert qs["version"] and 25 <= len(qs["questions"]) <= 40
    assert len({q["id"] for q in qs["questions"]}) == len(qs["questions"])
    assert not [q["id"] for q in qs["questions"] if V.names_us(q["text"]) or "codest" in q["text"].lower()]
    assert {q["language"] for q in qs["questions"]} == {"en", "de", "pl"}
    assert {q["market"] for q in qs["questions"]} >= {"dach", "uk", "nordics", "poland"}
    assert {q["persona"] for q in qs["questions"]} >= {"cto", "engineering_lead", "procurement", "founder"}


def _answer(text, urls=(), searches=2):
    blocks = [{"type": "server_tool_use", "id": "s1", "name": "web_search", "input": {"query": "x"}},
              {"type": "web_search_tool_result", "tool_use_id": "s1", "content": [{"type": "web_search_result", "url": u, "title": "t"} for u in urls]},
              {"type": "text", "text": text, "citations": [{"type": "web_search_result_location", "url": u, "title": "t", "cited_text": "c"} for u in urls]}]
    return {"content": blocks, "stop_reason": "end_turn", "usage": {"input_tokens": 900, "output_tokens": 200, "server_tool_use": {"web_search_requests": searches}}}


def test_an_answer_is_read_for_us_rivals_in_order_and_cited_pages(conn):
    ct.load_seed(conn)
    firms = V.brands(conn)
    a = V.read_answer(_answer("Good options: STX Next, then The Codest (thecodest.co) and TSH. Netguru too. Also tsh-like vendors.",
                              ["https://www.thecodest.co/case-studies/x", "https://clutch.co/pl/developers"]))
    assert a["searches"] == 2 and a["cited"][0].startswith("https://www.thecodest.co")
    j = V.judge(a["text"], a["cited"], firms)
    assert j["named_us"] and j["our_position"] == 2 and j["cited_us"]
    assert j["rivals"][:3] == ["stx-next", "the-software-house", "netguru"]
    assert V.judge("Ask Codestar Labs or tsh for help.", [], firms) == {"named_us": False, "our_position": None, "rivals": [], "cited_us": False}


def test_a_check_runs_in_batches_counts_how_often_we_are_named_and_is_off_by_default(conn):
    ct.load_seed(conn)
    conn.commit()
    assert V.schedule(conn, NOW, Settings()) == 0 and V.ready(Settings()) == "switched off"
    assert V.ready(Settings(ai_visibility_enabled=True)) == "no AI key or monthly token cap"
    assert V.schedule(conn, NOW, ON) == 1
    assert V.schedule(conn, NOW, ON) == 0                                                    # one at a time
    run = conn.execute("select * from ai_visibility_runs").fetchone()
    assert run["runs_per_question"] == 2 and run["questions"] == len(V.question_set()["questions"])
    asked: list[tuple[str, int]] = []

    def ask(q, attempt):
        asked.append((q, attempt))
        if len(asked) == 3:
            raise RuntimeError("network")
        if "Germany" in q or "Deutschland" in q:
            return {**_answer("Try The Codest or Netguru.", ["https://thecodest.co/"]), "_cost": 0.03}
        return {**_answer("Try STX Next."), "_cost": 0.03}

    total = run["questions"] * 2
    jobs = 0
    while True:
        res = V.step(conn, str(run["id"]), ask)
        jobs += 1
        if res["status"] != "running":
            break
    assert res["status"] == "done" and jobs == -(-total // V.BATCH) and len(asked) == total     # every question twice, none asked again
    s = V.summary(conn)
    assert s["run"]["status"] == "done" and s["run"]["errors"] == 1 and s["answers"] == total - 1
    assert s["named"] == 4                                                                    # Q01 and Q21, twice each
    assert s["rivals"][0]["key"] == "stx-next" and s["sites"][0]["host"] == "thecodest.co"
    q01 = next(q for q in s["questions"] if q["id"] == "Q01")
    assert q01["rate"] == 1.0 and q01["median_position"] == 1
    assert {g["key"] for g in s["by_language"]} == {"en", "de", "pl"}
    assert V.history(conn)[0]["rate"] == s["rate"]
    # the next check waits a quarter, counted from when this one started (the database clock, not the test's NOW)
    started = conn.execute("select started_at from ai_visibility_runs where id = %s", (run["id"],)).fetchone()["started_at"]
    assert V.schedule(conn, started + timedelta(days=30), ON) == 0 and V.schedule(conn, started + timedelta(days=V.EVERY_DAYS + 1), ON) == 1


def test_a_spent_budget_stops_the_check(conn):
    from ri.sources.base import BudgetExceeded
    ct.load_seed(conn)
    rid = V.start(conn, ON, "mgr@x")

    def ask(q, attempt):
        raise BudgetExceeded("cap")
    assert V.step(conn, rid, ask)["status"] == "stopped"
    assert conn.execute("select status, stop_reason from ai_visibility_runs where id=%s", (rid,)).fetchone()["stop_reason"] == "the month's AI budget is spent"


def test_the_api_shows_the_check_and_only_a_manager_starts_one_when_switched_on(conn, db_url):
    from test_r4_crm_notify import mk_user

    from ri.api.auth import make_dev_token
    mk_user(conn, "mgr@x", "sales_manager", 700)
    mk_user(conn, "bdm@x", "bdm", 555)
    ct.load_seed(conn)
    conn.commit()
    h = lambda who: {"Authorization": f"Bearer {make_dev_token(SECRET, who + '@x')}"}            # noqa: E731
    db = Database(db_url, max_size=4)
    try:
        c = TestClient(create_app(Settings(env="development", auth_mode="dev", dev_auth_secret=SECRET), db=db))
        r = c.get("/api/ai-visibility", headers=h("bdm"))
        assert r.status_code == 200, r.text
        d = r.json()
        assert d["enabled"] is False and d["blocked"] == "switched off" and d["latest"] is None and d["can_run"] is False
        assert len(d["question_set"]["questions"]) == len(V.question_set()["questions"])
        assert c.post("/api/ai-visibility/run", headers=h("bdm")).status_code == 403
        assert c.post("/api/ai-visibility/run", headers=h("mgr")).status_code == 409
        on = TestClient(create_app(Settings(env="development", auth_mode="dev", dev_auth_secret=SECRET, ai_visibility_enabled=True,
                                            anthropic_api_key="k", anthropic_monthly_token_cap=1e6), db=db))
        r = on.post("/api/ai-visibility/run", headers=h("mgr"))
        assert r.status_code == 200, r.text
        assert on.post("/api/ai-visibility/run", headers=h("mgr")).status_code == 409                     # one at a time
        assert conn.execute("select count(*) n from jobs where kind='ai_visibility'").fetchone()["n"] == 1
        assert on.get("/api/ai-visibility", headers=h("mgr")).json()["latest"]["run"]["status"] == "running"
    finally:
        db.close()
