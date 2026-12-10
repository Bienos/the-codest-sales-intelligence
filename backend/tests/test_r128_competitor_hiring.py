"""Competitor hiring (migration 0127): a competitor's own job board is read with the account scan's job readers and kept advert by advert
(native ids, first and last seen, closed dates). An advert closes only after two complete listings in a row without it; a failed or
unfinished read closes nothing; account boards still close at the first miss; and a rival's adverts never become account hiring signals."""
import json
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from ri import competitor_hiring as ch
from ri import competitor_watch as cw
from ri import competitors as ct
from ri.ingest.pipeline import close_unseen_jobs, upsert_job
from ri.signals import hiring
from ri.sources.base import FetchBatch, RawItem

NOW = datetime(2026, 12, 1, 6, 0, tzinfo=timezone.utc)


def track(conn, key, **kw):
    conn.execute("update competitors set profile = jsonb_set(profile, '{track}', coalesce(profile->'track', '{}'::jsonb) || %s::jsonb) where key=%s",
                 (json.dumps(kw), key))
    return next(c for c in cw.tracked(conn, lean=True) if c["key"] == key)


def lever(*jobs):
    body = [{"id": jid, "text": title, "categories": {"location": loc, "commitment": "Full-time"}, "createdAt": 1764000000000,
             "hostedUrl": f"https://jobs.lever.co/acme/{jid}", "descriptionPlain": "Python and AWS"} for jid, title, loc in jobs]

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "api.lever.co" and request.url.path == "/v0/postings/acme"
        return httpx.Response(200, json=body)
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def rows(conn, key):
    return {r["job_id"]: r for r in conn.execute("select * from job_postings where competitor_key=%s", (key,)).fetchall()}


def test_only_job_systems_with_a_shared_reader_and_a_plain_board_name_are_read():
    assert ch.board({"track": {"ats": {"kind": "lever", "slug": "acme"}}}) == ("lever", "acme")
    assert ch.board({"track": {"ats": {"kind": "recruitee", "slug": "swmansion"}}}) == ("recruitee", "swmansion")
    assert ch.board({"track": {"ats": {"kind": "traffit", "slug": "tsh"}}}) is None                      # no shared reader: counts only
    assert ch.board({"track": {"ats": {"kind": "teamtailor", "slug": "https://careers.example.com/jobs.rss"}}}) is None
    assert ch.board({"track": {"nfj": "Acme"}}) is None


def test_account_boards_close_at_the_first_miss_and_competitor_boards_at_the_second(conn):
    rec = {"provider": "lever", "board": "b", "title": "Engineer", "employment_type": "permanent"}
    for jid in ("1", "2"):
        upsert_job(conn, {**rec, "job_id": jid}, None, NOW)
    assert len(close_unseen_jobs(conn, "lever", "b", {"1"}, NOW)) == 1                        # the default is unchanged: closed at once
    upsert_job(conn, {**rec, "job_id": "2"}, None, NOW)                                         # reopened
    assert close_unseen_jobs(conn, "lever", "b", {"1"}, NOW, close_after=2) == []
    got = {r["job_id"]: r for r in conn.execute("select * from job_postings where board='b'").fetchall()}
    assert got["2"]["open_status"] == "open" and got["2"]["missed_scans"] == 1
    upsert_job(conn, {**rec, "job_id": "2"}, None, NOW)                                         # seen again: the count starts over
    assert conn.execute("select missed_scans from job_postings where job_id='2' and board='b'").fetchone()["missed_scans"] == 0
    assert close_unseen_jobs(conn, "lever", "b", {"1"}, NOW, close_after=2) == []
    assert len(close_unseen_jobs(conn, "lever", "b", {"1"}, NOW + timedelta(days=7), close_after=2)) == 1
    with pytest.raises(ValueError):
        close_unseen_jobs(conn, "lever", "b", set(), NOW, close_after=0)


def test_a_competitor_board_is_kept_advert_by_advert(conn):
    ct.load_seed(conn)
    c = track(conn, "neontri", ats={"kind": "lever", "slug": "acme"})
    first = ch.scan(conn, c, http=lever(("a", "Senior Python Developer", "Warsaw"), ("b", "Account Executive", "London")), now=NOW)
    assert first["firstScan"] and first["opened"] == 0 and first["complete"] and len(first["jobs"]) == 2 and first["url"] == "https://jobs.lever.co/acme"
    r = rows(conn, "neontri")
    assert set(r) == {"a", "b"} and all(x["organization_id"] is None for x in r.values())          # a rival's row is not an account's
    assert r["a"]["posted_at"] is not None and r["a"]["first_seen_at"] is not None
    second = ch.scan(conn, c, http=lever(("a", "Senior Python Developer", "Warsaw"), ("c", "ML Engineer", "Remote")), now=NOW + timedelta(days=7))
    assert (second["opened"], second["closed"], second["pending"], len(second["jobs"])) == (1, 0, 1, 3)   # "b" missed once: still open
    third = ch.scan(conn, c, http=lever(("a", "Senior Python Developer", "Warsaw"), ("c", "ML Engineer", "Remote")), now=NOW + timedelta(days=14))
    assert (third["opened"], third["closed"], len(third["jobs"])) == (0, 1, 2)
    r = rows(conn, "neontri")
    assert r["b"]["open_status"] == "closed" and r["b"]["closed_at"] == NOW + timedelta(days=14) and r["b"]["last_seen_at"] == NOW
    assert hiring.find(conn, NOW + timedelta(days=14)) == []                                       # never an account hiring signal
    h = ch.history(conn, "neontri")
    assert h["counts"] == {"open": 2, "closed": 1, "pending": 0} and {i["jobId"] for i in h["items"]} == {"a", "b", "c"}
    assert [i["jobId"] for i in ch.history(conn, "neontri", status="closed")["items"]] == ["b"]


class Unfinished:
    """A reader that answers but says it could not read the whole listing."""
    provider = "fake"

    def __init__(self, client, board, **kw):
        self.board = board

    async def fetch(self, cursor, limit):
        return FetchBatch([], None, False, NOW, complete_listing=False)

    def canonicalize(self, item: RawItem):  # pragma: no cover - no items
        raise AssertionError


def test_a_failed_or_unfinished_read_closes_nothing(conn, monkeypatch):
    ct.load_seed(conn)
    c = track(conn, "neontri", ats={"kind": "lever", "slug": "acme"})
    ch.scan(conn, c, http=lever(("a", "Senior Python Developer", "Warsaw")), now=NOW)
    gone = httpx.AsyncClient(transport=httpx.MockTransport(lambda request: httpx.Response(404)))
    for day in (7, 14):
        with pytest.raises(Exception):
            ch.scan(conn, c, http=gone, now=NOW + timedelta(days=day))
    assert rows(conn, "neontri")["a"]["open_status"] == "open" and rows(conn, "neontri")["a"]["missed_scans"] == 0
    monkeypatch.setattr(ch, "readers", lambda: {"lever": Unfinished})
    for day in (21, 28):
        out = ch.scan(conn, c, http=None, now=NOW + timedelta(days=day))
        assert out["complete"] is False and out["closed"] == 0
    assert rows(conn, "neontri")["a"]["open_status"] == "open" and rows(conn, "neontri")["a"]["missed_scans"] == 0


def test_the_checkpoint_runs_before_the_network_read_with_nothing_open(conn):
    ct.load_seed(conn)
    c = track(conn, "neontri", ats={"kind": "lever", "slug": "acme"})
    states = []
    ch.scan(conn, c, http=lever(("a", "Engineer", "Warsaw")), now=NOW, checkpoint=lambda: states.append(conn.info.transaction_status.name))
    assert states == ["IDLE"]


# ------------------------------------------------------------------ the careers check: one basis, moves only between complete reads
def nfj(name, n, total):
    body = {"postings": [{"name": name, "reference": f"R{i}", "title": "Python Developer", "location": {"places": [{"city": "Warsaw"}]}} for i in range(n)],
            "totalCount": total}
    return lambda url, b: json.dumps(body)


def mix(conn, key):
    return conn.execute("select profile->'roleMix' m from competitors where key=%s", (key,)).fetchone()["m"]


def moves(conn, key):
    return [m["headline"] for m in conn.execute("select headline from competitor_moves where competitor_key=%s and added_by='collector:careers' "
                                                "order by headline", (key,)).fetchall()]


def test_no_fluff_jobs_is_complete_only_when_the_page_holds_every_result_and_moves_need_two_complete_reads(conn):
    from ri import competitor_sources as cs
    ct.load_seed(conn)
    c = track(conn, "neontri", nfj="Neontri")
    cs.careers(conn, [c], lambda url: "", nfj("Neontri", 4, 4), NOW)
    m = mix(conn, "neontri")
    assert m["basis"] == "nfj" and m["complete"] and m["total"] == 4 and m["grade"] == "reported"
    cs.careers(conn, [c], lambda url: "", nfj("Neontri", 20, 60), NOW + timedelta(days=8))      # a full first page of 60 results
    m = mix(conn, "neontri")
    assert not m["complete"] and moves(conn, "neontri") == []                                       # a cut-off page is not a hiring change
    w = conn.execute("select completeness from competitor_watch where competitor_key='neontri' and check_name='careers'").fetchone()
    assert w["completeness"] == "partial"
    cs.careers(conn, [c], lambda url: "", nfj("Neontri", 12, 12), NOW + timedelta(days=16))        # complete again, but after a partial read: baseline
    assert moves(conn, "neontri") == []
    cs.careers(conn, [c], lambda url: "", nfj("Neontri", 2, 2), NOW + timedelta(days=24))
    assert moves(conn, "neontri") == ["Hiring down: 12 to 2 open roles"]
    got = conn.execute("select grade from competitor_moves where competitor_key='neontri' and added_by='collector:careers'").fetchone()
    assert got["grade"] == "reported"                                                               # a job board's count, not the firm's own system


def test_a_count_only_job_system_and_a_change_of_basis(conn):
    from ri import competitor_sources as cs
    ct.load_seed(conn)
    c = track(conn, "neontri", ats={"kind": "traffit", "slug": "neo"}, nfj="Neontri")
    url = "https://neo.traffit.com/public/job_posts/published"
    posts = lambda n: json.dumps([{"advert": {"name": f"Role {i}", "values": []}} for i in range(n)])   # noqa: E731
    asked = []
    cs.careers(conn, [c], lambda u, **kw: posts(100) if u == url else "", lambda u, b: asked.append(u) or "{}", NOW)
    m = mix(conn, "neontri")
    assert m["basis"] == "ats_counts" and not m["complete"] and asked == []            # a full Traffit page may have more behind it
    cs.careers(conn, [c], lambda u, **kw: posts(10) if u == url else "", None, NOW + timedelta(days=8))
    assert mix(conn, "neontri")["complete"] and moves(conn, "neontri") == []          # the previous read was partial: baseline
    c = track(conn, "neontri", ats={"kind": "lever", "slug": "acme"})
    many = [(f"j{i}", "Engineer", "Warsaw") for i in range(30)]
    cs.careers(conn, [c], lambda u: "", None, NOW + timedelta(days=16), http=lever(*many))
    assert mix(conn, "neontri")["basis"] == "ats" and moves(conn, "neontri") == []     # a new basis starts a new baseline: 10 -> 30 is not news
    cs.careers(conn, [c], lambda u: "", None, NOW + timedelta(days=24), http=lever(*many, *[(f"k{i}", "Engineer", "Warsaw") for i in range(20)]))
    assert moves(conn, "neontri") == ["Hiring up: 30 to 50 open roles"]
    life = mix(conn, "neontri")["lifecycle"]
    assert life["opened"] == 20 and life["closed"] == 0 and not life["firstScan"]


def test_the_check_job_reads_the_board_through_the_checkpoint(conn, monkeypatch):
    ct.load_seed(conn)
    track(conn, "neontri", ats={"kind": "lever", "slug": "acme"})
    conn.execute("update competitors set profile = profile - 'track' where key <> 'neontri' and not is_us")
    monkeypatch.setattr(ch, "client", lambda: lever(("a", "Engineer", "Warsaw")))
    renewed = []
    out = cw.run_check(conn, "careers", fetch=lambda url: "", post=None, now=NOW, renew=lambda: renewed.append(conn.info.transaction_status.name))
    assert out["careers_checked"] == 1 and set(rows(conn, "neontri")) == {"a"} and renewed       # the lease was renewed before the board was read


def test_the_source_plan_says_which_careers_sources_keep_an_advert_history():
    from ri import competitor_sourceplan as sp
    assert sp.derived({"track": {"ats": {"kind": "lever", "slug": "acme"}}}, "careers") == ("active", None)
    status, why = sp.derived({"track": {"ats": {"kind": "traffit", "slug": "tsh"}}}, "careers")
    assert status == "active" and why.startswith("counts only")


def test_api_lists_a_firms_adverts_for_readers_only(conn, db_url):
    from fastapi.testclient import TestClient

    from ri.api.app import create_app
    from ri.api.auth import make_dev_token
    from ri.config import Settings
    from ri.db import Database
    ct.load_seed(conn)
    c = track(conn, "neontri", ats={"kind": "lever", "slug": "acme"})
    ch.scan(conn, c, http=lever(("a", "Engineer", "Warsaw")), now=NOW)
    for email, role in (("bdm@x", "bdm"), ("comp@x", "compliance")):
        conn.execute("insert into users(email, display_name, role, team) values (%s,%s,%s,'t1')", (email, email.split("@")[0], role))
    conn.commit()
    db = Database(db_url, max_size=4)
    try:
        app = create_app(Settings(env="development", auth_mode="dev", dev_auth_secret="x" * 32), db=db)
        cl = TestClient(app)
        h = lambda who: {"Authorization": f"Bearer {make_dev_token('x' * 32, who + '@x')}"}   # noqa: E731
        assert cl.get("/api/competitors/neontri/jobs", headers=h("comp")).status_code == 403
        assert cl.get("/api/competitors/nope/jobs", headers=h("bdm")).status_code == 404
        assert cl.get("/api/competitors/neontri/jobs?status=gone", headers=h("bdm")).status_code == 422
        got = cl.get("/api/competitors/neontri/jobs", headers=h("bdm")).json()
        assert got["counts"]["open"] == 1 and got["items"][0]["jobId"] == "a" and got["items"][0]["status"] == "open"
    finally:
        db.close()
