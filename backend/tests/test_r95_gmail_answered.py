"""Gmail sync (round 95): a search that matches nothing is an empty answer, not a refusal (Gmail answers 204 No Content when the `fields`
mask leaves nothing to return), and contacts who wrote to us and were not answered yet are checked first on every run, from the day they
wrote, so an answer sent from Gmail ticks their reply off on Today within the hour. Google and Gmail are FAKES: no network, invented names."""
from datetime import timedelta

import httpx
from test_r54_gmail import NOW, OWN, fake, mk_person, msg, rows, sync, world  # noqa: F401  (fake and world are fixtures)

from ri.connections import gmail_sync


def _only(conn, emails):
    conn.execute("UPDATE people SET suppressed = true WHERE NOT (lower(work_email) = ANY(%s))", ([e.lower() for e in emails],))
    conn.commit()


def test_a_search_that_matches_nothing_is_empty_not_refused(conn, fake, world):
    uid = world["uid"]
    emails = [f"quiet{i:02d}@bank.example" for i in range(12)]
    for i, e in enumerate(emails):
        mk_person(conn, f"Quiet {i}", e, world["bank"])
    _only(conn, emails)
    real = fake._list

    def no_content(u):                                     # what Gmail does: nothing found under the `fields` mask -> 204, no body
        r = real(u)
        return httpx.Response(204) if "messages" not in r.json() else r
    fake._list = no_content
    out = sync(conn, uid)
    assert out["skipped"]["search_rejected"] == 0 and "skipped_why" not in out
    assert out["contacts_checked"] == 12 and out["searches"] == 1 + 2            # the fast search, then one per group of 10: nothing split


def test_a_reply_answered_from_gmail_is_found_first_even_outside_the_fast_window(conn, fake, world, monkeypatch):
    uid = world["uid"]
    pid = mk_person(conn, "Hardy Buyer", "hardy@retailer.example", world["bank"])
    others = [f"z{i:02d}@zzz.example" for i in range(5)]
    for i, e in enumerate(others):
        mk_person(conn, f"Z {i}", e, world["bank"])
    _only(conn, ["hardy@retailer.example", *others])
    # they replied to a Lemlist campaign six days ago; the seller answered from Gmail five days ago
    conn.execute("INSERT INTO lemlist_activities(id, type, email, person_id, happened_at) VALUES ('act-1','emailsReplied','hardy@retailer.example',%s,%s)",
                 (pid, NOW - timedelta(days=6)))
    conn.commit()
    fake.mailbox = [msg("m-in", "Hardy Buyer <hardy@retailer.example>", OWN, "RE: suppliers", "Here is our rate card", days_ago=6),
                    msg("m-out", OWN, "hardy@retailer.example", "RE: suppliers", "Thanks, our rates are attached", days_ago=5, labels=("SENT",))]
    # this run's rotation only reaches the z addresses (they sort after "hardy"), and the fast path looks back two days only
    monkeypatch.setattr(gmail_sync, "MAX_CONTACTS_PER_RUN", 2)
    cur_last = {"pass_start": (NOW - timedelta(hours=2)).isoformat(), "pass_after": (NOW - timedelta(days=3)).isoformat(),
                "pass_deep": False, "last": "hardy@retailer.example"}
    from ri.connections import store
    store.record_sync(conn, uid, "gmail", NOW - timedelta(hours=2), cursor={"account": OWN, **cur_last})
    conn.commit()
    out = sync(conn, uid)
    got = rows(conn, uid)
    assert got["m-out"]["direction"] == "out" and got["m-in"]["direction"] == "in"     # found by the waiting check, from the day they wrote
    assert out["waiting_checked"] == 1
    # answered now: the next run does not check them first again
    again = sync(conn, uid, now=NOW + timedelta(hours=1))
    assert again["waiting_checked"] == 0
