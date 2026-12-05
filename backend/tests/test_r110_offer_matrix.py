"""Build 7, the offer matrix: candidate offers scored 1–5 by several people, the strategic filter first, averages and spread, and the
research answers behind each score shown only to who may see the account. Names are invented."""
from __future__ import annotations

import json

import pytest
from test_r28_profiles import env, org, person  # noqa: F401 - fixtures used by name

from ri.api import offer_matrix as om


@pytest.fixture(autouse=True)
def empty(conn):
    """Migration 0104 seeds the four entry offers; a fresh test database still has them, so start each test from none."""
    conn.execute("delete from offer_candidates")
    conn.commit()


def conversation(conn, oid, *, quote, answer="We need a working prototype before the budget round.", tags=("value_anchor",)):
    conn.execute("insert into research_scripts(id, kind, title, questions) values ('market_four','market','Market research','[]') on conflict do nothing")
    cid = str(conn.execute("insert into research_conversations(script_id, script_version, organization_id, audience_group, channel, held_at, interviewer) "
                           "values ('market_four',1,%s,'banks','call',now(),'bdm@x') returning id", (oid,)).fetchone()["id"])
    conn.execute("insert into research_answers(conversation_id, question_key, question, answer, tags, quote) values (%s,'worth','What would be worth it?',%s,%s,%s)",
                 (cid, answer, list(tags), quote))
    conn.commit()
    return cid


def all_scores(**kw):
    return {"scores": {k: {"score": kw.get(k, 3)} for k in om.KEYS}}


def test_scores_average_spread_and_the_strategic_filter_come_first(conn, env):  # noqa: F811
    c, h = env["c"], env["h"]
    r = c.post("/api/offer-matrix/candidates", json={"name": "Rapid AI Prototyping", "offer_key": "rapid_ai_prototyping"}, headers=h("bdm"))
    proto = r.json()["id"]
    assert c.post("/api/offer-matrix/candidates", json={"name": "rapid ai prototyping "}, headers=h("bdm2")).status_code == 409   # one per name
    assert c.post("/api/offer-matrix/candidates", json={"name": "X", "offer_key": "not_ours"}, headers=h("bdm")).status_code == 422
    r = c.post("/api/offer-matrix/candidates", json={"name": "A broad platform rebuild"}, headers=h("bdm2"))
    assert r.status_code == 200, r.text
    wide = r.json()["id"]
    c.post("/api/offer-matrix/candidates", json={"name": "Not scored yet"}, headers=h("mgr"))
    assert c.post("/api/offer-matrix/candidates", json={"name": "No"}, headers=h("analyst")).status_code == 403   # analysts do not score
    # three people score the prototype; two the rebuild, which fails the strategy filter despite a high value
    c.put(f"/api/offer-matrix/candidates/{proto}/scores", json=all_scores(strategic_fit=5, dream_outcome=4, likelihood=4, usp=2), headers=h("bdm"))
    c.put(f"/api/offer-matrix/candidates/{proto}/scores", json=all_scores(strategic_fit=4, dream_outcome=5, likelihood=2, usp=3), headers=h("bdm2"))
    c.put(f"/api/offer-matrix/candidates/{proto}/scores", json=all_scores(strategic_fit=4, dream_outcome=4, likelihood=4, usp=4), headers=h("mgr"))
    c.put(f"/api/offer-matrix/candidates/{wide}/scores", json=all_scores(strategic_fit=2, dream_outcome=5, likelihood=5, time_delay=5, client_effort=5, usp=5), headers=h("bdm"))
    c.put(f"/api/offer-matrix/candidates/{wide}/scores", json=all_scores(strategic_fit=2, dream_outcome=5, likelihood=5, time_delay=5, client_effort=5, usp=5), headers=h("bdm2"))
    m = c.get("/api/offer-matrix", headers=h("bdm")).json()
    assert [x["name"] for x in m["candidates"]] == ["Rapid AI Prototyping", "Not scored yet", "A broad platform rebuild"]
    p, w = m["candidates"][0], m["candidates"][2]
    assert p["status"] == "passes" and w["status"] == "set_aside" and m["candidates"][1]["status"] == "not_scored"
    assert p["criteria"]["strategic_fit"] == {**p["criteria"]["strategic_fit"], "avg": 4.33, "spread": 1, "n": 3, "disagree": False}
    assert p["criteria"]["likelihood"]["spread"] == 2 and p["criteria"]["likelihood"]["disagree"] is True       # the scorers should talk
    assert p["value"] == round((4.33 + 3.33 + 3 + 3 + 3) / 5, 2) and p["value_complete"] and p["scorers"] == 3
    assert p["offer_name"] == "Rapid AI Prototyping" and p["mine"]["usp"]["score"] == 2
    assert w["value"] == 5.0                                                     # strategy comes first, whatever the value
    # taking a score back
    c.put(f"/api/offer-matrix/candidates/{proto}/scores", json={"scores": {"usp": {"score": None}}}, headers=h("bdm"))
    p = c.get("/api/offer-matrix", headers=h("bdm")).json()["candidates"][0]
    assert "usp" not in p["mine"] and p["criteria"]["usp"]["n"] == 2
    # only who added a candidate, or sales leadership, renames or archives it
    assert c.put(f"/api/offer-matrix/candidates/{wide}", json={"name": "Renamed"}, headers=h("bdm")).status_code == 403
    assert c.delete(f"/api/offer-matrix/candidates/{wide}", headers=h("mgr")).status_code == 200
    assert "A broad platform rebuild" not in [x["name"] for x in c.get("/api/offer-matrix", headers=h("bdm")).json()["candidates"]]
    assert conn.execute("select count(*) n from audit_events where operation like 'offer_%%'").fetchone()["n"] >= 9


def test_a_score_cites_research_and_the_quote_shows_only_to_who_may_see_the_account(conn, env):  # noqa: F811
    c, h, o = env["c"], env["h"], env["o"]
    seen = conversation(conn, o["open"], quote="A working prototype in six weeks would be worth it to us.")
    owned = conversation(conn, o["theirs"], quote="We pay for proof, not slides.")      # Harbour Bank belongs to bdm2
    cand = c.post("/api/offer-matrix/candidates", json={"name": "Rapid AI Prototyping"}, headers=h("bdm2")).json()["id"]
    # citing an answer one may not see is refused
    bad = {"scores": {"dream_outcome": {"score": 5, "evidence": [{"conversation_id": owned, "question_key": "worth"}]}}}
    assert c.put(f"/api/offer-matrix/candidates/{cand}/scores", json=bad, headers=h("bdm")).status_code == 422
    good = {"scores": {"dream_outcome": {"score": 5, "note": "They named the result.", "evidence": [{"conversation_id": seen, "question_key": "worth"},
                                                                                                     {"conversation_id": owned, "question_key": "worth"}]}}}
    assert c.put(f"/api/offer-matrix/candidates/{cand}/scores", json=good, headers=h("bdm2")).status_code == 200
    stored = conn.execute("select evidence from offer_scores").fetchone()["evidence"]
    assert len(stored) == 2 and json.loads(json.dumps(stored))[0]["question_key"] == "worth"
    mine = c.get("/api/offer-matrix", headers=h("bdm2")).json()["candidates"][0]["criteria"]["dream_outcome"]["scores"][0]
    assert sorted(e["text"] for e in mine["evidence"]) == ["A working prototype in six weeks would be worth it to us.", "We pay for proof, not slides."]
    other = c.get("/api/offer-matrix", headers=h("bdm")).json()["candidates"][0]["criteria"]["dream_outcome"]["scores"][0]
    assert [e["text"] for e in other["evidence"]] == ["A working prototype in six weeks would be worth it to us."] and other["hidden"] == 1
    # the picker lists quotes and value anchors from visible accounts only
    assert [x["text"] for x in c.get("/api/offer-matrix/quotes?q=prototype", headers=h("bdm")).json()["items"]] == ["A working prototype in six weeks would be worth it to us."]
    assert c.get("/api/offer-matrix/quotes?q=proof", headers=h("bdm")).json()["items"] == []
    # erasing the person behind an answer removes the answer; the score stays, without the quote
    pid = conn.execute("insert into people(full_name) values ('Quoted Person') returning id").fetchone()["id"]
    conn.execute("update research_conversations set person_id=%s where id=%s", (pid, seen))
    conn.execute("update people set erased_at=now() where id=%s", (pid,))
    conn.commit()
    mine = c.get("/api/offer-matrix", headers=h("bdm2")).json()["candidates"][0]["criteria"]["dream_outcome"]["scores"][0]
    assert [e["text"] for e in mine["evidence"]] == ["We pay for proof, not slides."] and mine["score"] == 5
