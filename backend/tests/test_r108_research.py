"""Build 3: research and interview log, with a roll-up by audience group (docs/plans/playbooks-into-the-platform-2026-12-05.md)."""
from __future__ import annotations

from pathlib import Path

import pytest

from test_r28_profiles import env, org, person  # noqa: F401 - fixtures used by name

SEED = Path(__file__).resolve().parents[1] / "migrations" / "0102_research.sql"


@pytest.fixture(autouse=True)
def scripts(conn):
    """The scripts are seeded by migration 0102; the test database is emptied after each test, so put them back."""
    sql = SEED.read_text(encoding="utf-8")
    conn.execute(sql[sql.index("INSERT INTO research_scripts"):sql.index("ON CONFLICT (id) DO NOTHING;") + len("ON CONFLICT (id) DO NOTHING")])
    conn.commit()


def _log(c, h, who="bdm", **kw):
    body = {"script_id": "market_four", "channel": "linkedin", "status": "held", "held_at": "2026-12-01", **kw}
    r = c.post("/api/research/conversations", json=body, headers=h(who))
    assert r.status_code == 200, r.text
    return r.json()["id"]


def test_a_conversation_keeps_the_question_as_it_was_asked(conn, env):  # noqa: F811
    c, h, o, p = env["c"], env["h"], env["o"], env["p"]
    s = c.get("/api/research/scripts", headers=h("bdm")).json()
    assert {x["id"] for x in s["items"]} >= {"market_four", "win_interview", "loss_interview", "pilot_card1"} and s["can_edit"] is False
    four = next(x for x in s["items"] if x["id"] == "market_four")
    assert [q["key"] for q in four["questions"]] == ["challenges", "selection", "gaps", "value_anchor"]
    assert four["questions"][3]["text"] == "What would be worth €1,000 to you in this area right now?"
    # who it was with, and the group and market it defaults to: a person brings their company
    sub = c.get(f"/api/research/subject?person={p['ada']}", headers=h("bdm")).json()
    assert sub["org"]["id"] == o["open"] and sub["audience_group"] == "enterprises" and sub["market"] == "uk"
    assert c.get(f"/api/research/subject?org={o['theirs']}", headers=h("bdm")).status_code == 404        # not the reader's account
    assert c.post("/api/research/conversations", json={"script_id": "market_four", "channel": "call"}, headers=h("bdm")).status_code == 422   # nobody named
    bad = {"script_id": "market_four", "person_id": p["ada"], "answers": [{"key": "invented", "answer": "x"}]}
    assert c.post("/api/research/conversations", json=bad, headers=h("bdm")).status_code == 422
    cid = _log(c, h, person_id=p["ada"], summary="Hiring is slow in payments.",
               answers=[{"key": "challenges", "answer": "Two senior roles open since spring.", "tags": ["pain"], "theme": "Hiring is slow",
                         "quote": "We lose a quarter every time a senior engineer leaves."},
                        {"key": "value_anchor", "answer": "A second pair of eyes on our payments code review.", "tags": ["value_anchor"]},
                        {"key": "gaps", "answer": "   "}])                        # an empty answer is not stored
    d = c.get(f"/api/research/conversations/{cid}", headers=h("bdm")).json()
    assert d["org"]["id"] == o["open"] and d["person"]["name"] == "Ada Clarke" and d["audience_group"] == "enterprises" and d["market"] == "uk"
    assert [a["key"] for a in d["answers"]] == ["challenges", "value_anchor"] and d["script"]["version"] == 1
    # a manager rewords the script: the version goes up and the old answer keeps the question as it was asked
    assert c.put("/api/research/scripts/market_four", json={"title": "x", "questions": [{"key": "a", "text": "b"}]}, headers=h("bdm")).status_code == 403
    qs = [{"key": q["key"], "text": q["text"]} for q in four["questions"]]
    qs[0]["text"] = "What is hardest about engineering hiring right now?"
    r = c.put("/api/research/scripts/market_four", json={"title": four["title"], "intro": four["intro"], "hint": four["hint"], "questions": qs}, headers=h("mgr"))
    assert r.status_code == 200 and r.json() == {"version": 2, "changed": ["questions"]}
    dup = [{"key": "a", "text": "one"}, {"key": "a", "text": "two"}]
    assert c.put("/api/research/scripts/market_four", json={"title": "x", "questions": dup}, headers=h("mgr")).status_code == 422
    d = c.get(f"/api/research/conversations/{cid}", headers=h("bdm")).json()
    assert d["answers"][0]["question"] == "What are your biggest challenges in [area] right now?"
    assert (d["script"]["version"], d["script"]["current_version"]) == (1, 2)
    # editing the old conversation keeps it too; a question it never answered cannot be added from the newer version
    keep = [{"key": a["key"], "answer": a["answer"], "tags": a["tags"], "theme": a["theme"], "quote": a["quote"]} for a in d["answers"]]
    body = {"script_id": "market_four", "person_id": p["ada"], "org_id": o["open"], "channel": "call", "status": "held", "held_at": "2026-12-01", "answers": keep}
    assert c.put(f"/api/research/conversations/{cid}", json={**body, "answers": [*keep, {"key": "selection", "answer": "new"}]}, headers=h("bdm")).status_code == 422
    assert c.put(f"/api/research/conversations/{cid}", json=body, headers=h("bdm2")).status_code == 403          # not theirs to change
    assert c.put(f"/api/research/conversations/{cid}", json=body, headers=h("bdm")).status_code == 200
    d = c.get(f"/api/research/conversations/{cid}", headers=h("bdm")).json()
    assert d["answers"][0]["question"] == "What are your biggest challenges in [area] right now?" and d["channel"] == "call"
    # the person's and the company's pages list it
    assert [x["id"] for x in c.get(f"/api/research/conversations?person={p['ada']}", headers=h("bdm")).json()["items"]] == [cid]
    assert [x["id"] for x in c.get(f"/api/research/conversations?org={o['open']}", headers=h("bdm")).json()["items"]] == [cid]
    audit = conn.execute("select operation from audit_events where operation like 'research_%%' order by at").fetchall()
    assert [a["operation"] for a in audit] == ["research_conversation_logged", "research_script_changed", "research_conversation_changed"]


def test_erasing_a_person_removes_their_answers_and_keeps_the_count(conn, env):  # noqa: F811
    c, h, p = env["c"], env["h"], env["p"]
    cid = _log(c, h, person_id=p["dan"], summary="Talked about payments.", meeting_ref="bluedot:123",
               answers=[{"key": "challenges", "answer": "Settlement is slow.", "tags": ["pain"], "quote": "Settlement takes days."}])
    _log(c, h, person_id=p["ada"], answers=[{"key": "challenges", "answer": "Hiring.", "tags": ["pain"]}])
    conn.execute("update people set erased_at = now() where id=%s", (p["dan"],))
    conn.commit()
    left = conn.execute("select count(*) n from research_answers where conversation_id=%s", (cid,)).fetchone()["n"]
    row = conn.execute("select summary, meeting_ref from research_conversations where id=%s", (cid,)).fetchone()
    assert left == 0 and row["summary"] is None and row["meeting_ref"] is None
    r = c.get("/api/research/rollup", headers=h("bdm")).json()
    assert r["held"] == 2 and r["by_group"]["enterprises"] == 2                     # the conversation still counts
    assert next(x for x in r["heard"] if x["tag"] == "pain")["answers"] == 1
    d = c.get(f"/api/research/conversations/{cid}", headers=h("bdm")).json()
    assert d["person"] is None and d["person_erased"] is True and d["answers"] == []
    # deleting the person's row does the same
    other = _log(c, h, person_id=p["ada"], answers=[{"key": "gaps", "answer": "No one does AI code review.", "tags": ["gap"]}])
    conn.execute("delete from employment where person_id=%s", (p["ada"],))
    conn.execute("delete from person_sources where person_id=%s", (p["ada"],))
    conn.execute("delete from people where id=%s", (p["ada"],))
    conn.commit()
    assert conn.execute("select count(*) n from research_answers where conversation_id=%s", (other,)).fetchone()["n"] == 0
    assert conn.execute("select person_id from research_conversations where id=%s", (other,)).fetchone()["person_id"] is None


def test_the_rollup_counts_by_tag_and_group_and_names_only_visible_accounts(conn, env):  # noqa: F811
    c, h, o, p = env["c"], env["h"], env["o"], env["p"]
    _log(c, h, person_id=p["ada"], answers=[
        {"key": "challenges", "answer": "Hiring.", "tags": ["pain"], "theme": "Hiring is slow", "quote": "Roles stay open for months."},
        {"key": "selection", "answer": "References from banks.", "tags": ["choosing"], "theme": "References"},
        {"key": "value_anchor", "answer": "A code review.", "tags": ["value_anchor", "gap"]}])
    _log(c, h, org_id=o["open"], channel="call", answers=[{"key": "challenges", "answer": "Hiring again.", "tags": ["pain"], "theme": "Hiring is slow"}])
    _log(c, h, org_id=o["open"], status="planned", held_at=None, answers=[{"key": "challenges", "answer": "x", "tags": ["pain"], "theme": "Hiring is slow"}])
    _log(c, h, "bdm2", person_id=p["fay"], audience_group="banks", script_id="win_interview",
         answers=[{"key": "nearly_stopped", "answer": "Security review.", "tags": ["objection", "pain"], "theme": "Hiring is slow", "quote": "Our vendor team said no twice."}])
    r = c.get("/api/research/rollup", headers=h("bdm")).json()
    assert r["target"] == 10 and r["held"] == 3 and r["by_group"] == {"banks": 1, "enterprises": 2, "scale_ups": 0}       # planned ones do not count
    four = next(x for x in r["grid"] if x["script"]["id"] == "market_four")
    win = next(x for x in r["grid"] if x["script"]["id"] == "win_interview")
    assert four["groups"]["enterprises"] == 2 and win["groups"]["banks"] == 1
    pain = next(x for x in r["heard"] if x["tag"] == "pain")
    assert pain["answers"] == 3 and pain["themes"][0]["theme"] == "Hiring is slow" and pain["themes"][0]["conversations"] == 3
    quotes = [q["quote"] for q in pain["themes"][0]["quotes"]]
    assert quotes == ["Roles stay open for months."]                                 # counted team-wide, quoted only where the reader may look
    assert pain["themes"][0]["quotes"][0]["person"] == "Ada Clarke" and pain["themes"][0]["quotes"][0]["company"] == "Kestrel Pay Ltd"
    va = next(x for x in r["heard"] if x["tag"] == "value_anchor")
    assert va["answers"] == 1 and va["themes"][0]["theme"] is None                   # no theme: still counted
    r2 = c.get("/api/research/rollup", headers=h("bdm2")).json()
    assert "Our vendor team said no twice." in [q["quote"] for t in r2["heard"] for th in t["themes"] for q in th["quotes"]]
    only = c.get("/api/research/rollup?group=banks", headers=h("bdm")).json()
    assert only["held"] == 1 and next(x for x in only["heard"] if x["tag"] == "objection")["answers"] == 1
    assert c.get("/api/research/rollup?market=uk&script=market_four", headers=h("bdm")).json()["held"] == 2
    assert c.get("/api/research/rollup?since=2026-12-02", headers=h("bdm")).json()["held"] == 0
    assert c.get("/api/research/rollup", headers=h("comp")).status_code == 403


def test_send_to_pipedrive_asks_for_an_approval_and_writes_nothing(conn, env, monkeypatch):  # noqa: F811
    c, h, o, p = env["c"], env["h"], env["o"], env["p"]
    from ri.crm import pipedrive
    monkeypatch.setattr(pipedrive.PipedriveWriter, "add_note", lambda *a, **k: (_ for _ in ()).throw(AssertionError("no write")))
    mine = _log(c, h, person_id=p["ada"], answers=[{"key": "challenges", "answer": "Hiring.", "tags": ["pain"]}])
    assert c.get(f"/api/research/conversations/{mine}", headers=h("bdm")).json()["can"]["send"] is False      # Kestrel is not in Pipedrive
    assert c.post(f"/api/research/conversations/{mine}/pipedrive-note", json={"justification": "Keep the record"}, headers=h("bdm")).status_code == 409
    cid = _log(c, h, "bdm2", person_id=p["fay"], audience_group="banks", script_id="loss_interview", summary="Lost on proof.",
               answers=[{"key": "reason", "answer": "No bank references.", "tags": ["objection"], "quote": "Show us one bank."}])
    assert c.get(f"/api/research/conversations/{cid}", headers=h("bdm")).status_code == 404                  # not the reader's account
    assert c.get(f"/api/research/conversations/{cid}", headers=h("bdm2")).json()["can"]["send"] is True
    assert c.post(f"/api/research/conversations/{cid}/pipedrive-note", json={"justification": ""}, headers=h("bdm2")).status_code == 422
    r = c.post(f"/api/research/conversations/{cid}/pipedrive-note", json={"justification": "Keep the loss reason with the account"}, headers=h("bdm2"))
    assert r.status_code == 200, r.text
    a = conn.execute("select * from approvals where id=%s", (r.json()["approval_id"],)).fetchone()
    assert (a["kind"], a["operation"], a["status"], a["requested_by"]) == ("crm_write", "add_note", "pending", "bdm2@x")
    assert "Q: What was the main reason?" in a["payload"]["content"] and "Show us one bank." in a["payload"]["content"]
    assert "Fay" not in a["payload"]["content"]                                       # business answers only
    again = c.post(f"/api/research/conversations/{cid}/pipedrive-note", json={"justification": "Keep the loss reason with the account"}, headers=h("bdm2"))
    assert again.json()["approval_id"] == r.json()["approval_id"]                    # asking twice is one approval
    d = c.get(f"/api/research/conversations/{cid}", headers=h("bdm2")).json()
    assert d["pipedrive"]["approval"]["status"] == "pending"
