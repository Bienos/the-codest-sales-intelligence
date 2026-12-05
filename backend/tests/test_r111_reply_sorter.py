"""Build 8, the reply sorter: every lemlist reply gets one label for what it asks us to do, by fixed rules first and Claude Haiku next; a
person's label always wins; Today places the reply by its label and brings "not now" back on its date; the Pipedrive note waits for an
approval. People and companies are invented."""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone

import pytest
from test_r29_buying_signals import person
from test_r36_today import _brief, world  # noqa: F401 - fixture used by name

from ri import reply_sorter as R

NOW = datetime.now(timezone.utc)
TODAY = NOW.date()


@pytest.mark.parametrize("text,subject,label,sure", [
    ("I am out of the office until 3 January with limited access to email.", None, "out_of_office", True),
    ("Hello", "Automatic reply: Your note", "out_of_office", True),
    ("Ich bin bis zum 6. Januar nicht im Büro.", "Abwesenheitsnotiz", "out_of_office", True),
    ("Jestem poza biurem do 7 stycznia.", None, "out_of_office", True),
    ("I am away until the 20th. For urgent matters contact Tomasz.", None, "out_of_office", True),
    ("W pilnych sprawach proszę dzwonić do biura.", None, "out_of_office", True),
    ("Please unsubscribe me from this list.", None, "no", True),
    ("Proszę mnie usunąć z listy.", None, "no", True),
    ("Thanks, but we are not interested.", None, "no", False),
    ("Kein Interesse, danke.", None, "no", False),
    ("I no longer work at Acme, please contact our CTO instead.", None, "wrong_person", False),
    ("Nie jestem właściwą osobą, przekazałem dalej.", None, "wrong_person", False),
    ("Not right now, maybe in Q2.", None, "not_now", False),
    ("Hej, inte just nu. Hör av dig efter sommaren.", None, "not_now", False),
    ("Let's talk next week, what time works for you?", None, "interested", False),
    ("Chętnie porozmawiam, proszę o więcej informacji.", None, "interested", False),
    ("Who are you?", None, None, False),
])
def test_the_fixed_rules_in_four_languages(text, subject, label, sure):
    got, certain, _ = R.by_rules(text, subject)
    assert (got, certain) == (label, sure)


def test_revive_dates_and_what_the_model_may_read():
    d = date(2026, 12, 5)
    assert R.revive_date("Come back in March, please.", d) == date(2027, 3, 1)
    assert R.revive_date("Not now. Next quarter perhaps.", d) == date(2027, 1, 8)
    assert R.revive_date("Odezwij się w przyszłym roku.", d) == date(2027, 1, 15)
    assert R.revive_date("Nach dem Sommer gerne.", d) == date(2027, 9, 1)
    assert R.revive_date("Try again in 2 months.", d) == date(2027, 2, 5)
    assert R.revive_date("In Q2 we will know more.", d) == date(2027, 4, 1)
    assert R.revive_date("I may be interested later.", d) == d + timedelta(days=R.DEFAULT_REVIVE)     # "may" alone is not May
    assert R.revive_date("Not now.", d) == d + timedelta(days=R.DEFAULT_REVIVE)
    t = R.prepare("Sounds good. Call me on +48 600 100 200 or write to anna.lund@acme.example, see https://acme.example/x. "
                  "Free from 2027-01-12.\n\nBest regards,\nAnna Lund\nHead of Platform, Acme", name="Anna Lund")
    assert t == "Sounds good. Call me on [phone] or write to [email], see [link] Free from 2027-01-12."
    assert len(R.prepare("x" * 5000)) == R.MAX_CHARS


def reply(conn, aid, pid, *, text=None, subject=None, days=1.0, kind="emailsReplied", campaign="Claims platforms"):
    conn.execute("insert into lemlist_activities(id, type, email, campaign_id, campaign_name, person_id, happened_at, subject, body_text, body_source, "
                 "body_clean_version) values (%s,%s,'x@y.example','c1',%s,%s,%s,%s,%s,%s,99)",
                 (aid, kind, campaign, pid, NOW - timedelta(days=days), subject, text, "api" if text else None))
    conn.commit()


def labels(conn):
    return {r["activity_id"]: r for r in conn.execute("select * from reply_labels").fetchall()}


def test_the_sorter_labels_each_reply_once_rules_first_and_never_over_a_person(conn, world):  # noqa: F811
    oid = world["o"]["p1"]
    person(conn, oid, "Anna Lund", "anna.lund@prime.example")
    person(conn, oid, "Gone Person", "gone@prime.example")
    anna = str(conn.execute("select id from people where full_name='Anna Lund'").fetchone()["id"])
    gone = str(conn.execute("select id from people where full_name='Gone Person'").fetchone()["id"])
    reply(conn, "r_ooo", anna, text="Hi, I am out of the office until 3 January.", subject="Automatic reply: Claims platforms")
    reply(conn, "r_stop", anna, text="Please unsubscribe me.", days=2)
    reply(conn, "r_yes", anna, text="Anna here. Sounds relevant: let's set up a call. Write to anna.lund@prime.example.", days=3)
    reply(conn, "r_later", anna, text="Not this quarter. Come back in March.", days=4, kind="linkedinReplied")
    reply(conn, "r_odd", anna, text="Who gave you my name?", days=5)
    reply(conn, "r_mine", anna, text="Interesting!", days=6)
    reply(conn, "r_wait", anna, days=0.1)                                   # its words are still on their way from lemlist
    reply(conn, "r_empty", anna, days=3)                                    # they never came
    reply(conn, "r_old", anna, text="Let's talk.", days=40)                 # older than the window: left to people
    reply(conn, "r_gone", gone, text="Let's talk.", days=1)
    conn.execute("update people set erased_at=now() where id=%s", (gone,))
    conn.execute("insert into reply_labels(activity_id, person_id, label, source, set_by) values ('r_mine',%s,'no','person','bdm@x')", (anna,))
    conn.commit()

    asked = []

    def ask(system, user):
        asked.append(user)
        if "set up a call" in user:
            return json.dumps({"label": "interested", "revive_on": None, "reason": "Asks for a call."})
        if "Come back in March" in user:
            return json.dumps({"label": "not_now", "revive_on": None, "reason": "Timing; names March."})
        raise RuntimeError("the model is down")

    out = R.sort_replies(conn, ask=ask, now=NOW)
    got = labels(conn)
    assert {k: (v["label"], v["source"]) for k, v in got.items()} == {
        "r_ooo": ("out_of_office", "rule"), "r_stop": ("no", "rule"), "r_yes": ("interested", "model"), "r_later": ("not_now", "model"),
        "r_odd": ("unsure", "rule"), "r_mine": ("no", "person"), "r_empty": ("unsure", "rule")}
    assert got["r_later"]["revive_on"] == R.revive_date("Come back in March", TODAY) and got["r_yes"]["note"] == "Asks for a call."
    assert got["r_mine"]["set_by"] == "bdm@x"                               # the person's own label stands
    assert out["sorted"] == 6 and out["by_model"] == 2 and out["model_errors"] == 1 and out["waiting_for_words"] == 1
    # the model read three replies (never the away message or the request to stop), without the writer's name or address
    assert len(asked) == 3 and not any("Anna" in u or "anna.lund" in u for u in asked) and "[email]" in asked[0]
    assert conn.execute("select count(*) n from audit_events where operation='replies_sorted'").fetchone()["n"] == 1
    # a second run finds nothing new; without a model, the rules decide
    assert R.sort_replies(conn, ask=ask, now=NOW)["sorted"] == 0 and len(asked) == 3
    reply(conn, "r_de", anna, text="Kein Interesse, danke.", days=1)
    R.sort_replies(conn, now=NOW)
    assert (labels(conn)["r_de"]["label"], labels(conn)["r_de"]["source"]) == ("no", "rule")
    # a person changes a sorted label; the sorter leaves it
    c, h = world["c"], world["h"]
    assert c.put("/api/replies/r_yes/label", json={"label": "not_now", "revive_on": str(TODAY + timedelta(days=30))}, headers=h("bdm")).status_code == 200
    R.sort_replies(conn, ask=ask, now=NOW)
    assert (labels(conn)["r_yes"]["label"], labels(conn)["r_yes"]["source"]) == ("not_now", "person")
    # "not now" picked without a date takes the one the reply names, else 90 days on
    r = c.put("/api/replies/r_later/label", json={"label": "not_now"}, headers=h("bdm"))
    assert r.json()["revive_on"] == str(R.revive_date("Come back in March", TODAY))
    assert c.put("/api/replies/r_odd/label", json={"label": "not_now"}, headers=h("bdm")).json()["revive_on"] == str(TODAY + timedelta(days=R.DEFAULT_REVIVE))
    assert labels(conn)["r_odd"]["note"] is None                             # the sorter's reason goes with its label


def test_the_hourly_lane_queues_the_job_while_replies_wait(conn, world):  # noqa: F811
    from ri.jobs.handlers import build_handlers
    from ri.scheduler import LANE
    assert LANE["reply_sorter"].queues == "reply_sort"
    assert R.schedule(conn, NOW) == 0                                       # nothing waiting
    pid = str(conn.execute("select id from people where full_name='Ada Clarke'").fetchone()["id"])
    reply(conn, "r1", pid, text="Please call me tomorrow.")
    assert R.schedule(conn, NOW) == 1 and R.schedule(conn, NOW) == 0       # once an hour
    job = conn.execute("select * from jobs where kind='reply_sort'").fetchone()
    res = R.run_job(conn, job, ask_factory=lambda _c: lambda s, u: json.dumps({"label": "interested", "revive_on": None, "reason": "Asks for a call."}))
    assert res["sorted"] == 1 and res["ai"] is True
    handlers = build_handlers(connector_factory=lambda s: None)
    assert "reply_sort" in handlers and getattr(handlers["reply_sort"], "own_transactions", False)


def _items(b):
    return b["actions"] + (b["queue"] if isinstance(b["queue"], list) else [])


def test_today_places_a_reply_by_its_label_and_brings_not_now_back_on_its_date(conn, world):  # noqa: F811
    pid = str(conn.execute("select id from people where full_name='Ada Clarke'").fetchone()["id"])
    reply(conn, "a1", pid, text="Happy to talk, what time works?")
    conn.execute("insert into reply_labels(activity_id, person_id, label, source, set_by, note) values ('a1',%s,'interested','model',%s,'Asks for a call.')",
                 (pid, R.ACTOR))
    conn.commit()
    first = _brief(world)["actions"][0]
    assert first["kind"] == "reply" and first["reply"]["label"]["label"] == "interested" and first["reply"]["label"]["note"] == "Asks for a call."
    # a "no" falls behind the company's news (Today keeps one item a company); away messages leave the list
    conn.execute("update reply_labels set label='no' where activity_id='a1'")
    conn.commit()
    [prime] = [a for a in _items(_brief(world)) if (a.get("organization") or {}).get("id") == world["o"]["p1"]]
    assert prime["kind"] == "signal"
    conn.execute("update reply_labels set label='out_of_office' where activity_id='a1'")
    conn.commit()
    assert not any(a["kind"] == "reply" for a in _items(_brief(world)))
    # "not now": off the list until its date, then back as a follow-up with what they said
    conn.execute("update reply_labels set label='not_now', revive_on=%s where activity_id='a1'", (TODAY + timedelta(days=10),))
    conn.commit()
    assert not any(a["kind"] == "reply" or a["key"].startswith("revive:") for a in _items(_brief(world)))
    conn.execute("update reply_labels set revive_on=%s where activity_id='a1'", (TODAY,))
    conn.commit()
    [back] = [a for a in _items(_brief(world)) if a["key"].startswith("revive:")]
    assert back["kind"] == "follow_up" and back["person"]["name"] == "Ada Clarke" and back["revive"]["said"] == "Happy to talk, what time works?"
    # once someone has written to them since, it is off the list
    conn.execute("insert into contact_interactions(person_id, channel, external_id, direction, occurred_at, user_id) values (%s,'email','m1','out',now(),"
                 "(select id from users where email='bdm@x'))", (pid,))
    conn.commit()
    assert not any(a["key"].startswith("revive:") for a in _items(_brief(world)))


def test_the_pipedrive_note_waits_for_an_approval(conn, world):  # noqa: F811
    c, h = world["c"], world["h"]
    pid = str(conn.execute("select id from people where full_name='Ada Clarke'").fetchone()["id"])
    reply(conn, "a1", pid, text="Not this quarter. Come back in March.")
    conn.execute("insert into reply_labels(activity_id, person_id, label, source, set_by, revive_on) values ('a1',%s,'not_now','model',%s,'2027-03-01')",
                 (pid, R.ACTOR))
    conn.commit()
    body = {"justification": "Keep the account history in Pipedrive."}
    assert c.post("/api/replies/a1/pipedrive-note", json=body, headers=h("bdm")).status_code == 409        # the company is not linked yet
    conn.execute("insert into crm_organizations(crm_id, organization_id, name, owner_id, link_status) values (8811,%s,'Prime Insurer',555,'linked')",
                 (world["o"]["p1"],))
    conn.execute("insert into crm_persons(crm_id, person_id, name) values (91,%s,'Ada Clarke')", (pid,))
    conn.commit()
    assert c.post("/api/replies/a1/pipedrive-note", json=body, headers=h("analyst")).status_code == 403    # analysts do not propose CRM writes
    r = c.post("/api/replies/a1/pipedrive-note", json=body, headers=h("bdm"))
    assert r.status_code == 200, r.text
    payload = r.json()["diff"]["payload"]
    assert payload["person_id"] == 91 and "Label: Not now, try again on 2027-03-01." in payload["content"]
    assert "Come back in March." in payload["content"] and r.json()["status"] == "pending"
    a = conn.execute("select operation, target_id, status from approvals where id=%s", (r.json()["approval_id"],)).fetchone()
    assert (a["operation"], a["target_id"], a["status"]) == ("add_note", "8811", "pending")
