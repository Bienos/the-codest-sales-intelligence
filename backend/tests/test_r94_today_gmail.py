"""Today (round 94): an email a contact wrote straight to the seller's Gmail is a reply on Today like a campaign reply, one per person with
Lemlist; and "Recent conversations" lists the last week of email with contacts, so the seller sees what moved even when nothing is left to
answer. Gmail is a FAKE (httpx.MockTransport): no network."""
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from test_r4_crm_notify import mk_user
from test_r29_buying_signals import person
from test_r36_today import SECRET, _brief, world  # noqa: F401  (world is a fixture)
from test_r54_gmail import CID, CLIENT_SECRET, REFRESH, FakeGoogle

from ri import vault
from ri.api import today as td
from ri.api.app import create_app
from ri.api.auth import make_dev_token
from ri.config import Settings
from ri.connections import gmail_api, gmail_sync, store
from ri.db import Database, qa

KEY = vault.new_key()


def _now(minutes_ago: int = 0) -> datetime:
    """The real clock (never before today's midnight): the brief is built at request time."""
    now = datetime.now(timezone.utc)
    return max(now - timedelta(minutes=minutes_ago), now.replace(hour=0, minute=0, second=1, microsecond=0))


def _ago(minutes: int) -> datetime:
    return datetime.now(timezone.utc) - timedelta(minutes=minutes)


def _pid(conn, name):
    return str(conn.execute("select id from people where full_name=%s", (name,)).fetchone()["id"])


def _uid(conn, email):
    return str(conn.execute("select id from users where email=%s", (email,)).fetchone()["id"])


def _mail(conn, uid, pid, at, direction="in", ext="g1", subject="Re: claims platform", snippet="Yes, Tuesday works for us", thread="18c2f0a9b7d4e611",
          visibility="owner"):
    conn.execute("insert into contact_interactions(user_id, channel, external_id, person_id, direction, occurred_at, title, gist, visibility, meta) "
                 "values (%s,'email',%s,%s,%s,%s,%s,%s,%s,%s)",
                 (uid, ext, pid, direction, at, subject, snippet, visibility, f'{{"thread": "{thread}"}}' if thread else "{}"))


def _lemlist(conn, pid, at, aid="r1", kind="emailsReplied", campaign="c1", step=None, by=None, subject=None):
    conn.execute("insert into lemlist_activities(id, type, email, campaign_id, campaign_name, person_id, happened_at, sequence_step, send_user_email, subject) "
                 "values (%s,%s,'x@prime.example',%s,%s,%s,%s,%s,%s,%s)",
                 (aid, kind, campaign, "Claims platforms" if campaign else None, pid, at, step, by, subject))


def _replies(b):
    return [a for a in b["actions"] + b["queue"] if a["kind"] == "reply"]


# ------------------------------------------------------------------ Gmail replies on Today
def test_an_email_a_contact_wrote_to_your_gmail_is_a_reply_on_today(world, conn):
    ada, bdm = _pid(conn, "Ada Clarke"), _uid(conn, "bdm@x")
    _mail(conn, bdm, ada, _ago(90))
    conn.commit()
    b = _brief(world)
    [r] = _replies(b)
    assert r["via"] == "gmail" and r["channels"] == ["gmail"] and r["person"]["name"] == "Ada Clarke" and r["organization"]["name"] == "Prime Insurer"
    assert r["gmail"] == {"subject": "Re: claims platform", "snippet": "Yes, Tuesday works for us", "url": "https://mail.google.com/mail/u/0/#all/18c2f0a9b7d4e611"}
    assert r["title"] == "Re: claims platform" and r["reply"] is None                       # no composer: it is answered in Gmail
    assert r["key"] == f"reply:{ada}:{_ago(90):%Y%m%d}" and b["actions"][0]["key"] == r["key"]          # replies come first
    assert any(n["kind"] == "reply" and n["via"] == "gmail" for n in b["new"])
    # Done / Not now work as for every other item
    assert world["c"].post("/api/today/brief/items", headers=world["h"]("bdm"), json={"key": r["key"], "outcome": "done", "kind": "reply"}).status_code == 200
    assert _replies(_brief(world)) == []


def test_only_your_own_gmail_counts_and_only_people_at_target_accounts(world, conn):
    ada, bdm = _pid(conn, "Ada Clarke"), _uid(conn, "bdm@x")
    ola = mk_user(conn, "ola@x", "bdm")
    _mail(conn, ola, ada, _ago(30), subject="Ola's private thread", ext="g-ola")             # a colleague's mailbox
    person(conn, world["o"]["outside"], "Otto Outside", "otto@outside.example")
    _mail(conn, bdm, _pid(conn, "Otto Outside"), _ago(30), ext="g-otto")                     # not a target account
    person(conn, world["o"]["p1"], "Sam Quiet", "sam@prime.example", suppressed=True)
    _mail(conn, bdm, _pid(conn, "Sam Quiet"), _ago(30), ext="g-sam")                         # asked not to be contacted
    _mail(conn, bdm, ada, _ago(60 * 24 * 9), ext="g-old")                                    # older than a week
    _mail(conn, bdm, ada, _ago(20), direction="both", ext="g-both")                          # a colleague wrote, both of us on copy
    conn.commit()
    b = _brief(world)
    assert [r["person"]["name"] for r in _replies(b)] == [] and "Ola's private thread" not in str(b)
    assert [r["person"]["name"] for r in _replies(_brief(world, "analyst"))] == []


def test_a_gmail_reply_answered_afterwards_leaves_the_list(world, conn):
    ada, bdm = _pid(conn, "Ada Clarke"), _uid(conn, "bdm@x")
    _mail(conn, bdm, ada, _ago(120))
    _mail(conn, bdm, ada, _now(5), direction="out", ext="g-answer", subject="Re: Re: claims platform")
    conn.commit()
    b = _brief(world)
    assert _replies(b) == []
    [done] = [d for d in b["done_today"] if d["outcome"] == "answered"]
    assert done["answer"]["via"] == "gmail" and done["answer"]["by_you"] is True and done["answer"]["person"] == "Ada Clarke"


def test_one_reply_per_person_across_lemlist_and_gmail(world, conn):
    ada, bdm = _pid(conn, "Ada Clarke"), _uid(conn, "bdm@x")
    _lemlist(conn, ada, _ago(240))
    _mail(conn, bdm, ada, _ago(235))                                  # Lemlist sends from the seller's mailbox: the same reply lands in Gmail
    conn.commit()
    [r] = _replies(_brief(world))
    assert r["via"] == "lemlist" and r["channels"] == ["lemlist", "gmail"] and r["title"] == "Claims platforms" and r["gmail"] is None
    _mail(conn, bdm, ada, _ago(30), ext="g-later", subject="One more thing", snippet="Also, the budget is approved")
    conn.commit()
    [r] = _replies(_brief(world))
    assert r["via"] == "gmail" and r["channels"] == ["gmail", "lemlist"] and r["gmail"]["snippet"] == "Also, the budget is approved"


def test_a_thread_id_that_does_not_look_like_one_gives_no_link(world, conn):
    ada, bdm = _pid(conn, "Ada Clarke"), _uid(conn, "bdm@x")
    _mail(conn, bdm, ada, _ago(30), thread="javascript:alert(1)")
    conn.commit()
    [r] = _replies(_brief(world))
    assert r["gmail"]["url"] is None
    assert td.gmail_link("18c2f0a9b7d4e611") == "https://mail.google.com/mail/u/0/#all/18c2f0a9b7d4e611" and td.gmail_link(None) is None


# ------------------------------------------------------------------ Recent conversations
def test_recent_conversations_say_who_wrote_last_and_who_waits(world, conn):
    ada, cat, bdm = _pid(conn, "Ada Clarke"), _pid(conn, "Cat Lind"), _uid(conn, "bdm@x")
    person(conn, world["o"]["p2"], "Dan Reply", "dan@second.example")
    dan = _pid(conn, "Dan Reply")
    ola = mk_user(conn, "ola@x", "bdm")
    _mail(conn, bdm, ada, _ago(60), subject="Re: claims platform")                                 # Ada wrote to me: waiting for me
    _lemlist(conn, ada, _ago(60 * 30), aid="s1", kind="emailsSent", step=1, by="bdm@x", subject="Claims platforms, part 2")   # a campaign step before
    _mail(conn, bdm, cat, _ago(60 * 48), direction="out", ext="g-cat", subject="Intro from The Codest")   # I wrote to Cat: waiting for her
    _lemlist(conn, dan, _ago(60 * 50), aid="r-dan", subject="Re: Payments")                          # Dan answered a campaign
    _lemlist(conn, dan, _ago(60 * 49), aid="m-dan", kind="emailsSent", campaign=None, by="ola@x", subject="Re: Re: Payments")   # Ola answered in Lemlist
    _mail(conn, ola, cat, _ago(10), direction="in", ext="g-ola-cat", subject="Ola's private words")  # a colleague's mailbox is not listed
    conn.commit()
    conv = _brief(world)["conversations"]
    assert conv["days"] == 7 and conv["total"] == 3 and conv["more"] == 0
    assert [i["person"]["name"] for i in conv["items"]] == ["Ada Clarke", "Cat Lind", "Dan Reply"]           # newest first
    a, c, d = conv["items"]
    assert a["status"] == "waiting_you" and a["organization"]["name"] == "Prime Insurer" and a["emails"] == 2
    assert [(e["way"], e["via"], e["subject"], e["step"], e["by"]) for e in a["events"]] == [
        ("in", "gmail", "Re: claims platform", None, None), ("step", "lemlist", "Claims platforms, part 2", 2, "you")]
    assert a["events"][1]["campaign"] == "Claims platforms"
    assert c["status"] == "waiting_them" and [(e["way"], e["by"]) for e in c["events"]] == [("out", "you")]
    assert d["status"] == "answered" and d["answer"]["by"] == "ola" and d["answer"]["by_you"] is False and d["answer"]["via"] == "lemlist"
    assert [(e["way"], e["by"]) for e in d["events"]] == [("out", "ola"), ("in", None)]
    assert "Ola's private words" not in str(conv)


def test_a_colleagues_gmail_answer_counts_without_its_words(world, conn):
    ada, bdm = _pid(conn, "Ada Clarke"), _uid(conn, "bdm@x")
    ola = mk_user(conn, "ola@x", "bdm")
    _mail(conn, bdm, ada, _ago(120))
    _mail(conn, ola, ada, _ago(10), direction="out", ext="g-ola", subject="Ola's private answer")
    conn.commit()
    [a] = _brief(world)["conversations"]["items"]
    assert a["status"] == "answered" and a["answer"]["by"] == "ola" and "Ola's private answer" not in str(a)


def test_one_email_seen_in_lemlist_and_gmail_is_one_line(world, conn):
    ada, bdm = _pid(conn, "Ada Clarke"), _uid(conn, "bdm@x")
    _lemlist(conn, ada, _ago(60 * 5), aid="s1", kind="emailsSent", step=0, by="bdm@x", subject="Claims platforms")
    _mail(conn, bdm, ada, _ago(60 * 5 - 1), direction="out", ext="g-copy", subject="Claims platforms")
    _lemlist(conn, ada, _ago(60), aid="r1", subject="Re: Claims platforms")
    _mail(conn, bdm, ada, _ago(59), ext="g-reply", subject="Re: Claims platforms")
    conn.commit()
    [a] = _brief(world)["conversations"]["items"]
    assert [(e["way"], sorted(e["channels"]), e["step"]) for e in a["events"]] == [("in", ["gmail", "lemlist"], None), ("step", ["gmail", "lemlist"], 1)]
    assert a["emails"] == 2 and a["status"] == "waiting_you"


def test_a_campaign_step_alone_lists_nobody_and_the_list_is_capped(world, conn):
    bdm = _uid(conn, "bdm@x")
    _lemlist(conn, _pid(conn, "Cat Lind"), _ago(60), aid="s-cat", kind="emailsSent", step=0, by="bdm@x")
    for i in range(14):
        person(conn, world["o"]["p1"], f"Contact {i:02d}", f"c{i:02d}@prime.example")
        _mail(conn, bdm, _pid(conn, f"Contact {i:02d}"), _ago(100 + i), ext=f"g{i}")
    conn.commit()
    conv = _brief(world)["conversations"]
    assert conv["total"] == 14 and len(conv["items"]) == 12 and conv["more"] == 2
    assert "Cat Lind" not in [i["person"]["name"] for i in conv["items"]]


def test_conversations_need_the_contacts_permission_and_stay_out_of_the_sidebar_counts(world, conn, monkeypatch):
    from test_r78_nav_counts import _counts, _sync_threads

    from ri.api import today as td
    _mail(conn, _uid(conn, "bdm@x"), _pid(conn, "Ada Clarke"), _ago(30))
    conn.commit()
    assert world["c"].get("/api/today/brief", headers=world["h"]("mkt")).status_code == 403
    td._nav_cache.clear()
    _sync_threads(monkeypatch)
    assert _counts(world["c"], world["h"]("bdm"))["today"] >= 1
    assert _brief(world, "analyst")["conversations"] is None                             # no permission to see contacts


# ------------------------------------------------------------------ Sync now runs the fast path
@pytest.fixture()
def google(monkeypatch):
    g = FakeGoogle()
    monkeypatch.setattr(gmail_api, "TRANSPORT", g.transport())
    monkeypatch.setattr(gmail_api, "PACE_S", 0)
    monkeypatch.setattr(gmail_api, "_sleep", lambda s: None)
    return g


def test_sync_now_reads_new_gmail_first_and_the_reply_is_on_today(world, conn, db_url, google):
    bdm = _uid(conn, "bdm@x")
    st = Settings(env="development", auth_mode="dev", dev_auth_secret=SECRET, vault_key=KEY, google_client_id=CID, google_client_secret=CLIENT_SECRET,
                  allowed_email_domain="x")
    store.connect(conn, KEY, bdm, "gmail", secret=REFRESH, label="bdm@x", scopes=gmail_api.GMAIL_SCOPE)
    # the rotation has just been through Ada and is far from her again: only the fast path can see her new email
    store.record_sync(conn, bdm, "gmail", _ago(30), cursor={"account": "bdm@x", "pass_start": _ago(30).isoformat(), "pass_after": _ago(60 * 24).isoformat(),
                                                            "pass_deep": False, "last": "zzz@zzz.example"})
    conn.commit()
    google.mailbox = [{"id": "m-ada", "from": "Ada Clarke <ada@prime.example>", "to": "bdm@x", "cc": "", "subject": "Re: claims platform",
                       "snippet": "Can we talk tomorrow?", "ms": int(_ago(15).timestamp() * 1000), "labels": ["INBOX", "UNREAD"]}]
    db = Database(db_url, max_size=3)
    try:
        c = TestClient(create_app(st, db=db))
        h = {"Authorization": f"Bearer {make_dev_token(SECRET, 'bdm@x')}"}
        assert c.post("/api/today/sync", headers=h).json()["queued"] == ["gmail"]
        [job] = qa(conn, "select id, payload from jobs where kind='gmail_sync'")
        out = gmail_sync.run(conn, {"id": str(job["id"]), "payload": job["payload"]}, settings=st)
        assert out["fast"]["new_interactions"] == 1 and google.lists == []                 # found by the fast path, not the rotation
        [r] = [a for a in c.get("/api/today/brief", headers=h).json()["actions"] if a["kind"] == "reply"]
        assert r["via"] == "gmail" and r["person"]["name"] == "Ada Clarke" and r["gmail"]["snippet"] == "Can we talk tomorrow?"
        assert r["gmail"]["url"] is None                                                   # the fake's thread id ("t-m-ada") is not a Gmail one
    finally:
        db.close()
