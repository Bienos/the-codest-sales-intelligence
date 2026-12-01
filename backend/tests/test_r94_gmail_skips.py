"""Gmail sync (round 94): nothing is skipped silently any more. A search Gmail refuses is split and tried again, so one long search or one
refused address never hides the other contacts of its group; every skipped search or message is counted by reason, and the log names only
the reason and the exception type. A fast path reads the last two days of mail first, so a reply shows within the hour. Google and Gmail
are FAKES (httpx.MockTransport): no network, invented names and addresses."""
import logging
from datetime import timedelta

from test_r54_gmail import NOW, OWN, fake, mk_person, msg, rows, sync, world  # noqa: F401  (fake and world are fixtures)

from ri.connections import gmail_api, gmail_sync, store
from ri.db import qa


def _only(conn, emails):
    """Keep only these contacts (the world has a few already)."""
    conn.execute("UPDATE people SET suppressed = true WHERE NOT (lower(work_email) = ANY(%s))", ([e.lower() for e in emails],))
    conn.commit()


# ------------------------------------------------------------------ a refused search never hides the other contacts
def test_a_search_gmail_refuses_for_its_length_is_split_and_later_searches_stay_short(conn, fake, world):
    uid = world["uid"]
    emails = [f"firstname.lastname{i:02d}@a-rather-long-bank-domain.example" for i in range(10)]
    for i, e in enumerate(emails):
        mk_person(conn, f"Long {i}", e, world["bank"])
        fake.mailbox.append(msg(f"m{i:02d}", e, OWN, f"Subject {i}", "x", days_ago=10 + i))
    _only(conn, emails)
    fake.max_q = 700                                                            # Gmail refuses longer searches
    out = sync(conn, uid)
    assert len(rows(conn, uid)) == 10 and out["new_interactions"] == 10 and out["contacts_checked"] == 10
    assert out["skipped"] == {"search_rejected": 0, "not_found": 0, "metadata_error": 0, "store_error": 0} and "skipped_why" not in out
    assert max(len(q) for q in fake.lists) > 700 and out["searches"] == len(fake.lists) + len(fake.fast_lists)      # refused, then split
    learned = store.get(conn, uid, "gmail")["cursor"]["query_max"]
    assert gmail_sync.MIN_QUERY_CHARS <= learned <= 700                          # what went through, not what was refused
    # the next pass packs its searches that short: nothing is refused any more
    fake.lists.clear()
    again = sync(conn, uid, now=NOW + timedelta(days=8))
    assert again["deep"] is True and fake.lists and all(len(q) <= learned for q in fake.lists) and again["contacts_checked"] == 10
    assert again["searches"] == len(fake.lists) + 1                             # one fast search, then one per group: none refused


def test_searches_are_packed_by_length_as_well_as_by_count():
    after = NOW.date()
    short = [f"a{i}@b.example" for i in range(25)]
    assert [len(g) for g in gmail_sync.pack(short, after)] == [10, 10, 5]
    long_ = [f"someone.with.a.long.name{i:02d}@a-very-long-company-domain-name.example" for i in range(10)]
    groups = gmail_sync.pack(long_, after)
    assert sum(len(g) for g in groups) == 10 and len(groups) > 1 and all(len(gmail_sync.build_query(g, after)) <= gmail_sync.MAX_QUERY_CHARS for g in groups)


def test_one_address_gmail_refuses_is_skipped_alone_and_counted(conn, fake, world, caplog):
    uid = world["uid"]
    emails = [f"b{i:02d}@bank.example" for i in range(12)]
    for i, e in enumerate(emails):
        mk_person(conn, f"Batch {i}", e, world["bank"])
        fake.mailbox.append(msg(f"m{i:02d}", e, OWN, f"Private subject {i}", "Private snippet", days_ago=5 + i))
    _only(conn, emails)
    fake.refuse = {"b03@bank.example"}
    caplog.set_level(logging.INFO)
    out = sync(conn, uid)
    assert set(rows(conn, uid)) == {f"m{i:02d}" for i in range(12)} - {"m03"}               # the other eleven, the group's nine included
    assert out["skipped"]["search_rejected"] == 1 and out["skipped_messages"] == 0 and out["contacts_checked"] == 12
    assert out["skipped_why"] == {"search_rejected": {"GmailError 400": 1}}
    assert "query_max" not in store.get(conn, uid, "gmail")["cursor"]                          # one bad address says nothing about length
    warn = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert any("search_rejected=1" in w and "GmailError 400" in w for w in warn)
    assert "bank.example" not in caplog.text and "Private" not in caplog.text


def test_each_skipped_message_is_counted_under_its_reason(conn, fake, world, monkeypatch, caplog):
    uid = world["uid"]
    fake.mailbox = [msg("m-gone", "jane.doe@bank.example", OWN, "Deleted", "x", days_ago=5), msg("m-odd", "jane.doe@bank.example", OWN, "Odd", "x", days_ago=6),
                    msg("m-refused", "jane.doe@bank.example", OWN, "Secret words", "x", days_ago=7), msg("m-ok", "jane.doe@bank.example", OWN, "Fine", "x", days_ago=8)]
    fake.gone, fake.malformed = {"m-gone"}, {"m-odd"}
    real = store.upsert_interaction

    def refuse_one(conn_, **kw):
        if kw["external_id"] == "m-refused":
            raise RuntimeError("the database said no")
        return real(conn_, **kw)

    monkeypatch.setattr(store, "upsert_interaction", refuse_one)
    caplog.set_level(logging.WARNING)
    out = sync(conn, uid)
    assert set(rows(conn, uid)) == {"m-ok"}
    assert out["skipped"] == {"search_rejected": 0, "not_found": 1, "metadata_error": 1, "store_error": 1} and out["skipped_messages"] == 3
    assert out["skipped_why"] == {"not_found": {"GmailNotFound 404": 1}, "metadata_error": {"ValueError": 1}, "store_error": {"RuntimeError": 1}}
    assert "Secret words" not in caplog.text and "the database said no" not in caplog.text and "jane" not in caplog.text
    assert store.get(conn, uid, "gmail")["status"] == "connected"


def test_ordinary_messages_with_untidy_headers_are_read():
    big = ", ".join(f"r{i}@list.example" for i in range(2000))
    m = gmail_api.parse_metadata({"id": "m1", "threadId": "t1", "labelIds": ["SENT"], "snippet": "hi", "internalDate": "not-a-number",
                                  "payload": {"headers": [{"name": "To", "value": "Jane <jane.doe@bank.example>,"},                 # a trailing comma
                                                          {"name": "Cc", "value": "marek@bank.example; tom@other.example"},         # Outlook's semicolons
                                                          {"name": "Bcc", "value": big},
                                                          {"name": "Subject", "value": "=?x-unknown?B?SGVsbG8=?= there"},           # a charset nobody knows
                                                          {"name": "Date", "value": "Mon, 32 Foo 99999 25:61:00 +9999"}]}})        # and no From at all
    assert m.to == ("jane.doe@bank.example",) and m.cc == ("marek@bank.example", "tom@other.example") and m.sender == () and m.subject
    many = gmail_api.parse_metadata({"id": "m2", "payload": {"headers": [{"name": "To", "value": big}]}})
    assert len(many.to) == gmail_api.MAX_ADDRESSES


def test_a_sent_message_with_untidy_recipients_is_still_matched(conn, fake, world):
    uid = world["uid"]
    fake.mailbox = [msg("m-semi", OWN, "jane.doe@bank.example; marek@bank.example", "Hello both", "x", days_ago=5, labels=("SENT",))]
    sync(conn, uid)
    got = rows(conn, uid)
    assert got["m-semi"]["direction"] == "out" and str(got["m-semi"]["person_id"]) == world["p"]["jane"]


# ------------------------------------------------------------------ the fast path
def test_the_fast_path_finds_a_new_reply_before_the_rotation_reaches_that_contact(conn, fake, world, monkeypatch):
    uid = world["uid"]
    monkeypatch.setattr(gmail_sync, "GROUP_SIZE", 1)
    monkeypatch.setattr(gmail_sync, "MAX_CONTACTS_PER_RUN", 1)                 # this run's rotation looks only at jane
    fake.mailbox = [msg("m-tom", "Tom Other <tom@other.example>", OWN, "Re: Quote", "Yes, let's talk on Monday", days_ago=0, hours_ago=1),
                    msg("m-news", "news@stranger.example", OWN, "Newsletter", "Private newsletter text", days_ago=0, hours_ago=2),
                    msg("m-promo", "tom@other.example", OWN, "Sale", "50% off", days_ago=0, hours_ago=3, labels=("INBOX", "CATEGORY_PROMOTIONS")),
                    msg("m-old", "tom@other.example", OWN, "Old", "x", days_ago=5)]
    out = sync(conn, uid)
    got = rows(conn, uid)
    assert set(got) == {"m-tom"} and got["m-tom"]["direction"] == "in" and got["m-tom"]["gist"] == "Yes, let's talk on Monday"
    assert got["m-tom"]["meta"] == {"thread": "t-m-tom"} and str(got["m-tom"]["person_id"]) == world["p"]["tom"]
    assert out["fast"] == {"seen": 2, "read": 2, "new_interactions": 1} and out["new_interactions"] == 1 and out["contacts_checked"] == 1
    q = fake.fast_lists[0]
    assert q.startswith(f"after:{int((NOW - timedelta(days=2)).timestamp())} ") and "-in:chats" in q and "-category:promotions" in q and "-category:social" in q
    assert sorted(m for m, _ in fake.gets) == ["m-news", "m-tom"]               # the promotion is never read
    cur = store.get(conn, uid, "gmail")["cursor"]
    assert cur["fast_seen"] == ["m-news"] and cur["fast_at"] == NOW.isoformat()
    assert "Newsletter" not in str(cur) and qa(conn, "SELECT 1 FROM contact_interactions WHERE external_id='m-news'") == []
    # the next run reads nothing it looked at before
    again = sync(conn, uid, now=NOW + timedelta(hours=1))
    assert again["fast"]["read"] == 0 and sorted(m for m, _ in fake.gets) == ["m-news", "m-tom"]


def test_the_fast_path_and_the_rotation_never_read_one_message_twice_in_a_run(conn, fake, world):
    uid = world["uid"]
    fake.mailbox = [msg("m-odd", "jane.doe@bank.example", OWN, "Odd", "x", days_ago=1)]
    fake.malformed = {"m-odd"}
    out = sync(conn, uid)
    assert [m for m, _ in fake.gets] == ["m-odd"] and out["skipped"]["metadata_error"] == 1


def test_a_refused_fast_search_does_not_stop_the_rotation(conn, fake, world, monkeypatch):
    uid = world["uid"]
    fake.mailbox = [msg("m1", "jane.doe@bank.example", OWN, "Hello", "x", days_ago=5)]
    monkeypatch.setattr(gmail_sync, "fast_query", lambda now: "x" * 2000)
    fake.max_q = 1500
    out = sync(conn, uid)
    assert out["skipped"]["search_rejected"] == 1 and set(rows(conn, uid)) == {"m1"} and out["more"] is False
