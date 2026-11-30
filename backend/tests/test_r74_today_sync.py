"""Today keeps up with what was already done: a reply someone has written back to leaves the list by itself (from a connected Gmail, from
this app, or from Lemlist's inbox), and "Sync now" reads Lemlist and the person's own Gmail at once instead of at the next hourly run."""
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from test_r4_crm_notify import mk_user
from test_r36_today import NOW, SECRET, _brief, world  # noqa: F401  (world is a fixture)

from ri import vault
from ri.api.app import create_app
from ri.api.auth import make_dev_token
from ri.config import Settings
from ri.connections import store
from ri.db import Database, qa

KEY = vault.new_key()


def _person(conn, name):
    return str(conn.execute("select id from people where full_name=%s", (name,)).fetchone()["id"])


def _uid(conn, email):
    return str(conn.execute("select id from users where email=%s", (email,)).fetchone()["id"])


def _reply(conn, pid, at, aid="r1"):
    conn.execute("insert into lemlist_activities(id, type, email, campaign_id, campaign_name, person_id, happened_at) "
                 "values (%s,'emailsReplied','ada@prime.example','c1','Claims platforms',%s,%s)", (aid, pid, at))


def _gmail(conn, uid, pid, at, direction="out", ext="g1"):
    conn.execute("insert into contact_interactions(user_id, channel, external_id, person_id, direction, occurred_at, title, visibility) "
                 "values (%s,'email',%s,%s,%s,%s,'Re: claims','owner')", (uid, ext, pid, direction, at))


def _today(minutes_ago: int = 0) -> datetime:
    """A moment that is surely today (UTC) when the request is made: the real clock, never before today's midnight. NOW is fixed when the
    module loads, so in the first minutes after midnight (or when a long run crosses it) "NOW" or "5 minutes ago" is yesterday, and an
    answer stamped then rightly does not count as done today; that made these tests fail only around midnight UTC."""
    now = datetime.now(timezone.utc)
    return max(now - timedelta(minutes=minutes_ago), now.replace(hour=0, minute=0, second=1, microsecond=0))


def _waiting(b):
    return [a["person"]["name"] for a in b["actions"] + b["queue"] if a["kind"] == "reply"]


def _answered(b):
    return {d["key"]: d for d in b["done_today"] if d["outcome"] == "answered"}


# ------------------------------------------------------------------ replies answered elsewhere
def test_a_reply_answered_in_gmail_leaves_the_list_and_counts_as_done_today(world, conn):
    ada = _person(conn, "Ada Clarke")
    _reply(conn, ada, NOW - timedelta(days=1))
    conn.commit()
    assert _waiting(_brief(world)) == ["Ada Clarke"]

    # an email Ada sent us, or one someone else sent with both of us on copy, is not an answer
    bdm = _uid(conn, "bdm@x")
    _gmail(conn, bdm, ada, NOW, direction="in", ext="g-in")
    _gmail(conn, bdm, ada, NOW, direction="both", ext="g-both")
    # nor is an email the seller wrote BEFORE her reply
    _gmail(conn, bdm, ada, NOW - timedelta(days=2), ext="g-old")
    conn.commit()
    assert _waiting(_brief(world)) == ["Ada Clarke"]

    _gmail(conn, bdm, ada, _today())
    conn.commit()
    b = _brief(world)
    assert _waiting(b) == []
    done = list(_answered(b).values())
    assert len(done) == 1 and done[0]["kind"] == "reply" and done[0]["slot"] == "today" and done[0]["label"] == "Prime Insurer"
    assert done[0]["answer"]["via"] == "gmail" and done[0]["answer"]["by_you"] is True and done[0]["answer"]["person"] == "Ada Clarke"
    # it counts towards today's progress: the list does not refill in its place
    assert len(b["actions"]) + len([d for d in b["done_today"] if d["slot"] == "today"]) <= 7


def test_a_colleagues_answer_counts_without_showing_what_they_wrote(world, conn):
    ada = _person(conn, "Ada Clarke")
    _reply(conn, ada, NOW - timedelta(days=1))
    ola = mk_user(conn, "ola@x", "bdm")
    _gmail(conn, ola, ada, _today())
    conn.commit()
    b = _brief(world)
    assert _waiting(b) == []
    answer = next(iter(_answered(b).values()))["answer"]
    assert answer["by_you"] is False and answer["by"] == "ola" and answer["via"] == "gmail"
    assert "Re: claims" not in str(b)                                      # the subject stays with its owner


def test_still_waiting_puts_it_back_until_the_next_answer(world, conn):
    ada = _person(conn, "Ada Clarke")
    _reply(conn, ada, NOW - timedelta(days=1))
    bdm = _uid(conn, "bdm@x")
    _gmail(conn, bdm, ada, _today(minutes_ago=5))
    conn.commit()
    key = next(iter(_answered(_brief(world))))
    r = world["c"].post("/api/today/brief/items", headers=world["h"]("bdm"), json={"key": key, "outcome": "undo"})
    assert r.status_code == 200
    b = _brief(world)
    assert _waiting(b) == ["Ada Clarke"] and not _answered(b)
    # a newer email to her takes it off again
    _gmail(conn, bdm, ada, datetime.now(timezone.utc) + timedelta(seconds=1), ext="g2")     # the real clock: NOW is fixed when the module loads
    conn.commit()
    assert _waiting(_brief(world)) == []


def test_answers_from_this_app_and_lemlists_inbox_count_but_campaign_steps_do_not(world, conn):
    ada = _person(conn, "Ada Clarke")
    _reply(conn, ada, NOW - timedelta(days=1))
    # the campaign's next step is not an answer
    conn.execute("insert into lemlist_activities(id, type, email, campaign_id, campaign_name, person_id, happened_at, sequence_step) "
                 "values ('s2','emailsSent','ada@prime.example','c1','Claims platforms',%s,%s,1)", (ada, NOW - timedelta(hours=1)))
    conn.commit()
    assert _waiting(_brief(world)) == ["Ada Clarke"]
    # an email from Lemlist's inbox (no campaign) is
    conn.execute("insert into lemlist_activities(id, type, email, person_id, happened_at, send_user_email) "
                 "values ('m1','emailsSent','ada@prime.example',%s,%s,'bdm@x')", (ada, _today()))
    conn.commit()
    b = _brief(world)
    assert _waiting(b) == [] and next(iter(_answered(b).values()))["answer"]["via"] == "lemlist"
    assert next(iter(_answered(b).values()))["answer"]["by_you"] is True


def test_an_answer_sent_from_this_app_counts_and_one_from_yesterday_is_not_done_today(world, conn):
    ada = _person(conn, "Ada Clarke")
    _reply(conn, ada, NOW - timedelta(days=3))
    conn.execute("insert into lemlist_replies(idempotency_key, reply_to_activity_id, person_id, body_text, body_hash, status, created_by, sent_at) "
                 "values ('k1','r1',%s,'Thanks Ada','h','sent','bdm@x',%s)", (ada, NOW - timedelta(days=2)))
    conn.commit()
    b = _brief(world)
    assert _waiting(b) == [] and _answered(b) == {}            # answered two days ago: simply gone, not part of today's progress
    # a failed send is not an answer
    conn.execute("update lemlist_replies set status='failed'")
    conn.commit()
    assert _waiting(_brief(world)) == ["Ada Clarke"]


# ------------------------------------------------------------------ Sync now
@pytest.fixture()
def synced(world, db_url, conn):
    db = Database(db_url, max_size=3)
    app = create_app(Settings(env="development", auth_mode="dev", dev_auth_secret=SECRET, vault_key=KEY, lemlist_api_key="lem-test-key"), db=db)
    yield TestClient(app)
    db.close()


def _h(who):
    return {"Authorization": f"Bearer {make_dev_token(SECRET, who + '@x')}"}


def test_sync_now_reads_lemlist_and_your_gmail_once_and_then_waits(synced, conn):
    c = synced
    bdm = _uid(conn, "bdm@x")
    st = c.get("/api/today/sync", headers=_h("bdm")).json()
    assert st["lemlist"]["configured"] is True and st["gmail"]["connected"] is False and st["next_at"] is None
    store.connect(conn, KEY, bdm, "gmail", secret="refresh-token")
    conn.commit()

    r = c.post("/api/today/sync", headers=_h("bdm")).json()
    assert sorted(r["queued"]) == ["gmail", "lemlist"] and r["wait_s"] == 0
    assert r["status"]["lemlist"]["running"] is True and r["status"]["gmail"]["running"] is True and r["status"]["next_at"]
    jobs = qa(conn, "select kind, payload, correlation_id from jobs order by kind")
    assert [(j["kind"], j["correlation_id"]) for j in jobs] == [("gmail_sync", "today-sync"), ("lemlist_sync", "today-sync")]
    assert jobs[0]["payload"] == {"user_id": bdm}

    # a second press within two minutes queues nothing and says how long to wait
    again = c.post("/api/today/sync", headers=_h("bdm")).json()
    assert again["queued"] == [] and 0 < again["wait_s"] <= 121
    assert len(qa(conn, "select id from jobs")) == 2

    # the brief carries the same status, so the page shows it on first load
    sync = c.get("/api/today/brief", headers=_h("bdm")).json()["sync"]
    assert sync["gmail"]["connected"] is True and sync["lemlist"]["running"] is True

    # finished, and past the wait: the next press reads again (never a second job while one is on its way)
    conn.execute("update jobs set status='completed', idempotency_key = idempotency_key || '-old'")
    conn.execute("update product_events set at = at - interval '3 minutes' where event='today_sync'")
    conn.commit()
    st = c.get("/api/today/sync", headers=_h("bdm")).json()
    assert st["lemlist"]["running"] is False and st["lemlist"]["last_at"] and st["next_at"] is None
    assert sorted(c.post("/api/today/sync", headers=_h("bdm")).json()["queued"]) == ["gmail", "lemlist"]


def test_sync_now_without_lemlist_or_gmail_queues_nothing_and_needs_today(world, conn):
    c, h = world["c"], world["h"]
    r = c.post("/api/today/sync", headers=h("bdm"))
    assert r.status_code == 200 and r.json()["queued"] == [] and r.json()["status"]["lemlist"]["configured"] is False
    assert qa(conn, "select id from jobs") == []
    assert c.post("/api/today/sync", headers=h("mkt")).status_code == 403
    assert c.get("/api/today/sync", headers=h("mkt")).status_code == 403
