"""Build 9, the meeting kit: readiness before the technical team is booked, the invite with the agenda and the recording note in three
languages, consent noted for each meeting, and after the call two drafts in two model calls (the second never sees the summary). The model
is a fake; people and companies are invented."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from ri import meeting_kit as M
from ri import people_merge as pm
from ri.api.app import create_app
from ri.connections import bluedot
from ri.db import Database
from test_r28_profiles import env, settings  # noqa: F401 - fixture used by name

NOW = datetime(2026, 12, 7, 9, 0, tzinfo=timezone.utc)
SUMMARY = ("Ada Clarke explained that card disputes take nine days to settle because the dispute service is a single old module. "
           "They want disputes settled within two days by the end of 2027. We discussed splitting the dispute service out first, "
           "with a small team working beside theirs. Next step: Ada sends the current architecture diagram, and we send a proposal outline. "
           "Open question: whether the card scheme rules change in 2027. Call Ada on +44 20 7946 0958 or ada@kestrel.example.")


def kit(**kw):
    base = {"title": "Disputes platform", "kind": "technical", "planned_at": NOW + timedelta(days=3), "language": "en",
            "problem": "Card disputes take nine days to settle.", "agenda": "Introductions\nYour challenge\nNext steps", "agenda_shared_at": None}
    return {**base, **kw}


# ------------------------------------------------------------------ before the call
def test_readiness_names_what_is_missing_and_wants_the_agenda_a_day_ahead():
    r = M.readiness(kit(problem="", agenda=""), [], NOW)
    assert r["missing"] == ["problem", "buyer", "attendees", "agenda", "agenda_shared"] and not r["ready"] and not r["book_technical"]
    people = [{"name": "Ada Clarke", "is_buyer": True}]
    late = M.readiness(kit(agenda_shared_at=NOW + timedelta(days=2, hours=12)), people, NOW)       # shared 12 hours before the call: too late
    assert late["missing"] == ["agenda_shared"]
    ok = M.readiness(kit(agenda_shared_at=NOW), people, NOW)
    assert ok["ready"] and ok["book_technical"]
    assert ok["info"] == [{"key": "consent", "ok": False, "label": "Recording consent asked for this meeting"}]   # shown, never blocking
    assert not M.readiness(kit(kind="discovery", agenda_shared_at=NOW), people, NOW)["book_technical"]
    assert M.readiness(kit(agenda_shared_at=NOW), [{"name": "Dan Nowak", "is_buyer": False}], NOW)["missing"] == ["buyer"]


@pytest.mark.parametrize("lang,greeting,keep", [
    ("en", "Hello Ada and Dan,", "We keep the recording and the transcript for 30 days."),
    ("de", "Guten Tag,", "Aufzeichnung und Transkript bewahren wir 30 Tage auf."),
    ("pl", "Dzień dobry,", "Nagranie i transkrypcję przechowujemy przez 30 dni."),
])
def test_the_invite_in_three_languages_passes_the_brand_rules(lang, greeting, keep):
    people = [{"name": "Ada Clarke"}, {"name": "Dan Nowak"}]
    out = M.invite(kit(language=lang, agenda=""), people, owner_name="Piotr Example", retention_days=30, no_training=False)
    assert out["body"].startswith(greeting) and keep in out["body"] and M.NOTE_TAKER in out["body"]
    assert out["body"].endswith("Piotr Example") and "1. " in out["body"] and "3. " in out["body"]      # the standard three-point agenda
    assert out["review"] == {"passed": True, "breaks": []}, out["review"]
    assert [w["code"] for w in out["warnings"]] == ["default_agenda"]
    assert {"en": "Thursday 10 December", "de": "Donnerstag, 10. Dezember", "pl": "czwartek, 10 grudnia"}[lang] in out["subject"]


def test_until_retention_is_set_the_invite_says_so_and_training_is_claimed_only_when_checked():
    out = M.invite(kit(), [{"name": "Ada Clarke"}], owner_name=None, retention_days=0, no_training=False)
    assert "[how long we keep recordings]" in out["body"] and "retention_not_set" in [w["code"] for w in out["warnings"]]
    assert "train" not in out["body"]
    checked = M.invite(kit(), [], owner_name=None, retention_days=30, no_training=True)
    assert "they are not used to train AI models." in checked["body"] and checked["body"].startswith("Hello,")
    assert "Introductions" in checked["body"] and checked["warnings"] == []          # its own agenda: no warning


# ------------------------------------------------------------------ after the call
def test_the_model_reads_the_summary_without_addresses_or_names():
    t = M.prepared_summary(SUMMARY, ["Ada Clarke"])
    assert "Ada" not in t and "[attendee]" in t and "[phone]" in t and "[email]" in t
    assert "nine days" in t and "2027" in t


class FakeModel:
    def __init__(self, write_answer=None):
        self.seen: dict[str, str] = {}
        self.write_answer = write_answer

    def __call__(self, step):
        def call(system, user):
            self.seen[step] = user
            if step == "extract":
                return json.dumps({"challenge": "Card disputes take nine days to settle.", "desired_outcome": "Disputes settled within two days by 2027.",
                                   "solution_discussed": "Split the dispute service out first.", "scope": ["dispute service"], "why_us": [],
                                   "next_steps": ["They send the architecture diagram", "We send a proposal outline"], "open_questions": ["Card scheme rules in 2027"],
                                   "numbers": ["nine days", "two days"], "mood": "excited"})
            return json.dumps(self.write_answer or {
                "follow_up": {"subject": "Disputes platform: next step", "body": "Thank you for the time today.\n\nDisputes take nine days to settle today, "
                              "and you want two.\n\nAs agreed, please send the architecture diagram and we will send a proposal outline."},
                "outline": {"title": "Disputes platform", "sections": [{"heading": h, "points": ["To be confirmed with the client"]} for h in M.SECTIONS]}})
        return call


def _api_kit(e, who="bdm"):
    c, h = e["c"], e["h"]
    r = c.post("/api/meeting-kits", json={"organization_id": e["o"]["open"], "title": "Disputes platform", "kind": "technical",
                                          "planned_at": (datetime.now(timezone.utc) + timedelta(days=3)).isoformat(), "problem": "Card disputes take nine days.",
                                          "agenda": "Introductions\nYour challenge\nNext steps"}, headers=h(who))
    assert r.status_code == 200, r.text
    return r.json()["id"]


def test_two_steps_write_the_drafts_and_the_second_never_sees_the_summary(conn, env):  # noqa: F811
    kid = _api_kit(env)
    conn.execute("update meeting_kits set summary=%s where id=%s", (SUMMARY, kid))
    conn.execute("insert into meeting_kit_people(kit_id, person_id, is_buyer) values (%s,%s,true)", (kid, env["p"]["ada"]))
    conn.commit()
    fake = FakeModel()
    out = M.run_job(conn, {"id": "j1", "payload": {"kit_id": kid}}, call_factory=fake)
    assert out == {"status": "ready", "passed": True}
    assert "Ada" not in fake.seen["extract"] and "[attendee]" in fake.seen["extract"]
    assert "nine days to settle because" not in fake.seen["write"] and "Card disputes take nine days" in fake.seen["write"]      # notes only
    k = conn.execute("select * from meeting_kits where id=%s", (kid,)).fetchone()
    assert k["drafts_status"] == "ready" and "mood" not in k["extracted"] and k["outline"]["sections"][0]["heading"] == "Your challenge"
    assert k["review"]["follow_up"]["passed"] and k["follow_up"]["subject"] == "Disputes platform: next step"
    bad = FakeModel({"follow_up": {"subject": "A seamless next step!", "body": "We cut it to 3 days — guaranteed."},
                     "outline": {"title": "Codest proposal", "sections": [{"heading": "Why us", "points": ["A world-class team"]}]}})
    assert M.run_job(conn, {"id": "j2", "payload": {"kit_id": kid}}, call_factory=bad) == {"status": "ready", "passed": False}
    review = conn.execute("select review from meeting_kits where id=%s", (kid,)).fetchone()["review"]
    codes = {b["code"] for b in review["follow_up"]["breaks"]}
    assert {"avoid_word", "exclamation", "em_dash", "number_not_in_source"} <= codes
    assert {b["code"] for b in review["outline"]["breaks"]} >= {"brand_name", "avoid_word"}

    def broken(step):
        return lambda s, u: "not json"
    assert M.run_job(conn, {"id": "j3", "payload": {"kit_id": kid}}, call_factory=broken)["status"] == "failed"
    assert conn.execute("select drafts_status, drafts_error from meeting_kits where id=%s", (kid,)).fetchone()["drafts_error"].startswith("ValueError")


# ------------------------------------------------------------------ the API
def test_planning_readiness_agenda_and_consent_through_the_api(conn, env):  # noqa: F811
    c, h = env["c"], env["h"]
    assert c.post("/api/meeting-kits", json={"organization_id": env["o"]["theirs"], "title": "X"}, headers=h("bdm")).status_code == 404   # not their account
    kid = _api_kit(env)
    k = c.get(f"/api/meeting-kits/{kid}", headers=h("bdm")).json()
    assert k["readiness"]["missing"] == ["buyer", "attendees", "agenda_shared"] and k["invite"]["warnings"][0]["code"] == "retention_not_set"
    assert c.put(f"/api/meeting-kits/{kid}/people", json={"people": [{"person_id": env["p"]["fay"]}]}, headers=h("bdm")).status_code == 404   # not visible
    r = c.put(f"/api/meeting-kits/{kid}/people", json={"people": [{"person_id": env["p"]["ada"], "is_buyer": True}, {"person_id": env["p"]["dan"]}]},
              headers=h("bdm"))
    assert r.status_code == 200 and r.json() == {"people": 2}
    assert c.post(f"/api/meeting-kits/{kid}/agenda-shared", headers=h("bdm")).status_code == 200
    k = c.get(f"/api/meeting-kits/{kid}", headers=h("bdm")).json()
    assert k["readiness"]["ready"] and k["readiness"]["book_technical"] and k["invite"]["body"].startswith("Hello Ada and Dan,")
    assert {a["name"]: a["is_buyer"] for a in k["attendees"]} == {"Ada Clarke": True, "Dan Nowak": False}
    # someone else may look but not change it; a sales lead may
    assert c.get(f"/api/meeting-kits/{kid}", headers=h("bdm2")).status_code == 200
    assert c.put(f"/api/meeting-kits/{kid}/consent", json={"consent": "agreed"}, headers=h("bdm2")).status_code == 403
    assert c.put(f"/api/meeting-kits/{kid}/consent", json={"consent": "agreed", "note": "All three agreed at the start."}, headers=h("mgr")).status_code == 200
    # a changed agenda has not been shared
    body = {"title": "Disputes platform", "kind": "technical", "planned_at": k["planned_at"], "problem": k["problem"], "agenda": "Introductions\nA demo"}
    assert c.put(f"/api/meeting-kits/{kid}", json=body, headers=h("bdm")).json()["agenda_unshared"] is True
    k = c.get(f"/api/meeting-kits/{kid}", headers=h("bdm")).json()
    assert k["readiness"]["missing"] == ["agenda_shared"] and k["consent_detail"]["value"] == "agreed" and k["consent_detail"]["by"] == "mgr@x"
    assert [x["id"] for x in c.get("/api/meeting-kits", headers=h("bdm")).json()["items"]] == [kid]
    ops = [r["operation"] for r in conn.execute("select operation from audit_events where record_id=%s order by at", (kid,))]
    assert {"meeting_kit_planned", "meeting_kit_people", "meeting_kit_agenda_shared", "meeting_kit_consent", "meeting_kit_changed"} <= set(ops)


def test_the_bluedot_meeting_fills_the_whole_summary_and_drafts_wait_for_the_key(conn, env, db_url):  # noqa: F811
    c, h = env["c"], env["h"]
    kid = _api_kit(env)
    assert c.put(f"/api/meeting-kits/{kid}/people", json={"people": [{"person_id": env["p"]["ada"], "is_buyer": True}]}, headers=h("bdm")).status_code == 200
    long = SUMMARY + " " + "We also walked through the release process in detail. " * 20
    bluedot.handle_delivery(conn, env["u"]["bdm2"], {"meeting_id": "bd-77", "title": "Kestrel disputes", "summary": long,
                                                     "attendees": [{"email": "ada@kestrel.example"}], "start_time": datetime.now(timezone.utc).isoformat()})
    conn.commit()
    items = c.get(f"/api/meeting-kits/{kid}/bluedot", headers=h("bdm")).json()["items"]
    assert len(items) == 1 and items[0]["title"] == "Kestrel disputes" and len(items[0]["gist"]) <= bluedot.GIST_CHARS
    pick = {"meeting_user_id": items[0]["user_id"], "meeting_key": items[0]["key"]}
    assert c.put(f"/api/meeting-kits/{kid}/summary", json={**pick, "meeting_key": "other"}, headers=h("bdm")).status_code == 404
    r = c.put(f"/api/meeting-kits/{kid}/summary", json=pick, headers=h("bdm"))
    assert r.status_code == 200 and r.json()["source"] == "bluedot"
    k = c.get(f"/api/meeting-kits/{kid}", headers=h("bdm")).json()
    assert k["after"]["summary"] == bluedot.text_of(long) and k["status"] == "held"
    assert c.post(f"/api/meeting-kits/{kid}/drafts", headers=h("bdm")).status_code == 409             # no AI key: the kit works without drafts
    db = Database(db_url, max_size=2)
    try:
        ready = TestClient(create_app(settings(anthropic_api_key="a", anthropic_monthly_token_cap=1e6), db=db))
        assert ready.post(f"/api/meeting-kits/{kid}/drafts", headers=h("bdm")).json() == {"status": "queued"}
        assert ready.post(f"/api/meeting-kits/{kid}/drafts", headers=h("bdm")).json() == {"status": "queued"}      # a second press waits for the first
    finally:
        db.close()
    assert conn.execute("select count(*) n from jobs where kind='meeting_drafts'").fetchone()["n"] == 1


def test_erasing_an_attendee_takes_what_was_said_and_a_merge_keeps_the_kit(conn, env):  # noqa: F811
    kid = _api_kit(env)
    ghost = str(conn.execute("insert into people(full_name) values ('Dan N.') returning id").fetchone()["id"])
    conn.execute("insert into employment(person_id, organization_id) values (%s,%s)", (ghost, env["o"]["open"]))
    conn.execute("insert into meeting_kit_people(kit_id, person_id, is_buyer) values (%s,%s,true), (%s,%s,false), (%s,%s,false)",
                 (kid, ghost, kid, env["p"]["dan"], kid, env["p"]["ada"]))
    conn.execute("update meeting_kits set summary='What was said.', follow_up='{\"subject\": \"s\", \"body\": \"b\"}', drafts_status='ready' where id=%s", (kid,))
    conn.commit()
    pm.merge_person(conn, env["p"]["dan"], ghost)
    conn.commit()
    rows = {str(r["person_id"]): r["is_buyer"] for r in conn.execute("select person_id, is_buyer from meeting_kit_people where kit_id=%s", (kid,))}
    assert rows == {env["p"]["dan"]: True, env["p"]["ada"]: False}                               # the ghost's buyer mark carried over
    assert conn.execute("select summary from meeting_kits where id=%s", (kid,)).fetchone()["summary"] == "What was said."
    conn.execute("update people set erased_at=now() where id=%s", (env["p"]["ada"],))
    conn.commit()
    k = conn.execute("select * from meeting_kits where id=%s", (kid,)).fetchone()
    assert (k["summary"], k["follow_up"], k["drafts_status"], k["title"]) == (None, None, "none", "Disputes platform")
    assert conn.execute("select count(*) n from meeting_kit_people where kit_id=%s", (kid,)).fetchone()["n"] == 1
