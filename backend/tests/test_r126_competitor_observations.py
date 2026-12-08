"""Competitor observations (migration 0125): every profile fact is also appended as typed, dated history. Numbers only where the source gave
one, dates only as precise as the source, unknown read times stay unknown, the same fact is recorded once, rows are never changed, and our
own firm's figures are never recorded."""
import json
from datetime import datetime, timedelta, timezone

import psycopg
import pytest
from fastapi.testclient import TestClient

from ri import competitor_observations as co
from ri import competitor_sources as cs
from ri import competitor_watch as cw
from ri import competitors as ct
from ri.api.app import create_app
from ri.api.auth import make_dev_token
from ri.config import Settings
from ri.db import Database

SECRET = "x" * 32
NOW = datetime(2026, 12, 1, 6, 0, tzinfo=timezone.utc)


class HttpError(RuntimeError):
    def __init__(self, status):
        super().__init__(str(status))
        self.response = type("R", (), {"status_code": status})()


def obs(conn, key, predicate=None):
    return conn.execute("select * from competitor_observations where competitor_key=%s" + (" and predicate=%s" if predicate else "") + " order by id",
                        (key, predicate) if predicate else (key,)).fetchall()


def test_a_fact_becomes_typed_rows_without_invented_numbers_or_dates():
    r = co.rows("headcount", {"value": "320+ people", "n": 320, "source": "https://x", "asOf": "2026-11", "grade": "reported"})
    assert [(x["predicate"], x["value_num"], x["value_text"], x["unit"], x["as_of"]) for x in r] == [("headcount", 320, "320+ people", "people", "2026-11")]
    rev = co.rows("revenue", {"value": "PLN 89.4m in 2025", "source": "https://x", "asOf": "2025", "grade": "reported"})
    assert rev[0]["value_num"] is None and rev[0]["value_text"] == "PLN 89.4m in 2025" and rev[0]["as_of"] == "2025"   # words stay words
    assert co.rows("ownership", {"value": "Founder-led", "asOf": "", "grade": ""})[0]["as_of"] is None                  # unknown stays unknown
    assert co.rows("ownership", {"value": "Founder-led", "asOf": "", "grade": ""})[0]["grade"] is None
    assert co.rows("revenue", {"value": "Not found", "asOf": "2026-11"}) == [] and co.rows("ownership", {"value": "Not found (private)"}) == []
    assert co.rows("revenue", {"value": "Not found for the group; the Ukrainian entity fell about 10% in H1 2025"})[0]["value_text"].endswith("H1 2025")
    assert co.as_of("2026-11-27T10:00:00Z") == "2026-11-27" and co.as_of("Q3 2025") is None
    clutch = {"rating": 4.8, "reviews": 78, "rate": "$50-99/hr", "min": "$25,000+", "asOf": "2026-11", "grade": "reported"}
    assert {x["predicate"] for x in co.rows("clutch", clutch)} == {"clutch.rating", "clutch.reviews", "clutch.rate", "clutch.min"}
    assert {x["predicate"] for x in co.rows("clutch", clutch, only=("clutch.rating", "clutch.reviews"))} == {"clutch.rating", "clutch.reviews"}
    assert co.rows("aws", {"listed": True, "tier": "Select", "certifications": True})[0]["predicate"] == "aws.tier"           # a bool is not a count
    assert co.rows("fs", {"score": 3}) == [] and co.rows("headcount", "320") == []                                          # our own scores are not evidence


def test_backfill_records_each_fact_once_with_an_unknown_read_time(conn):
    ct.load_seed(conn)
    added = co.backfill(conn)
    assert added > 300 and co.backfill(conn) == 0                                            # idempotent
    us = conn.execute("select key from competitors where is_us").fetchone()["key"]
    assert not obs(conn, us)                                                                 # our own figures are restricted: never recorded
    assert not conn.execute("select 1 from competitor_observations where observed_at is not null").fetchone()
    tsh = {r["predicate"]: r for r in obs(conn, "the-software-house")}
    assert tsh["headcount"]["value_num"] == 320 and tsh["headcount"]["as_of"] == "2026-11" and tsh["headcount"]["extractor"] == "profile"
    assert tsh["revenue"]["value_num"] is None and tsh["revenue"]["as_of"] == "2025"
    assert not conn.execute("select 1 from competitor_observations where value_text ilike 'not found%%' and value_text not like '%%;%%'").fetchone()
    kept = conn.execute("select count(*) n from competitor_observations where value_text ilike 'not found%%;%%'").fetchone()["n"]
    assert kept >= 1                                                    # "nothing found" is not a value; a note that goes on with a fact is kept


def test_rows_are_never_changed(conn):
    ct.load_seed(conn)
    co.backfill(conn)
    conn.commit()
    with pytest.raises(psycopg.errors.RaiseException):
        conn.execute("update competitor_observations set value_num = 1 where predicate='headcount'")
    conn.rollback()


def test_a_collector_read_is_observed_once_per_read_and_again_when_it_changes(conn):
    ct.load_seed(conn)

    def board(n):
        def fetch(url):
            if url == cw.JOBS_SITEMAP.format(0):
                return "<urlset>" + "".join(f"<url><loc>https://justjoin.it/job-offer/stx-next-role-{i}</loc></url>" for i in range(n)) + "</urlset>"
            raise HttpError(404)
        return fetch
    cw.open_roles(conn, cw.tracked(conn), board(30), NOW)
    cw.open_roles(conn, cw.tracked(conn), board(30), NOW + timedelta(hours=2))             # same day, same count: the same fact
    rows = obs(conn, "stx-next", "jobs.open")
    assert len(rows) == 1 and rows[0]["value_num"] == 30 and rows[0]["extractor"] == "collector:jobs" and rows[0]["observed_at"] == NOW
    assert rows[0]["completeness"] == "complete" and rows[0]["as_of"] == NOW.date().isoformat()
    cw.open_roles(conn, cw.tracked(conn), board(25), NOW + timedelta(days=8))
    assert [r["value_num"] for r in obs(conn, "stx-next", "jobs.open")] == [30, 25]          # history, not an overwrite


WIDGET = "<html><body>Acme Clutch Review Widget <span>4.9</span> <i>4.900000</i> <b>80 reviews</b> <q>“They shipped on time.”</q></body></html>"


def test_the_clutch_read_observes_only_what_the_widget_gave_and_a_deploy_does_not_redate_the_rest(conn):
    ct.load_seed(conn)
    tsh = next(c for c in cw.tracked(conn, lean=True) if c["key"] == "the-software-house")
    uid = (tsh.get("track") or {}).get("clutchUid")
    if not uid:
        conn.execute("update competitors set profile = jsonb_set(profile, '{track,clutchUid}', '123') where key='the-software-house'")
        tsh = next(c for c in cw.tracked(conn, lean=True) if c["key"] == "the-software-house")
    cs.clutch(conn, [tsh], lambda url: WIDGET, NOW)
    got = {r["predicate"]: r for r in obs(conn, "the-software-house")}
    assert set(got) == {"clutch.rating", "clutch.reviews"} and got["clutch.reviews"]["value_num"] == 80 and got["clutch.rating"]["observed_at"] == NOW
    fact = conn.execute("select profile->'clutch' c from competitors where key='the-software-house'").fetchone()["c"]
    assert fact["asOf"] == NOW.date().isoformat() and fact["rateAsOf"] == "2026-11"            # the research date stays with rate and minimum
    co.backfill(conn)                                                                              # what every deploy runs
    co.backfill(conn)
    rate = obs(conn, "the-software-house", "clutch.rate")
    assert len(rate) == 1 and rate[0]["as_of"] == "2026-11"                                        # not re-dated by the widget read
    legacy = {**fact, "asOf": "2026-12-01"}                                                        # written by the collector before rateAsOf existed
    legacy.pop("rateAsOf")
    assert {r["predicate"]: r["as_of"] for r in co.rows("clutch", legacy)}["clutch.rate"] is None   # unknown, not the widget's date


def test_a_value_that_changes_back_is_recorded_again(conn):
    ct.load_seed(conn)
    for n in (30, 25, 30, 30):
        co.record(conn, "neontri", "jobs", {"n": n, "value": f"{n} offers", "source": "https://justjoin.it/", "asOf": "2026-12-01"},
                  extractor="collector:jobs", observed_at=NOW)
    assert [r["value_num"] for r in obs(conn, "neontri", "jobs.open")] == [30, 25, 30]


def test_a_person_s_fact_and_a_confirmed_headline_are_observed(conn):
    ct.load_seed(conn)
    ct.update_profile(conn, "neontri", {"headcount": {"value": "about 400 people", "n": 400, "source": "https://neontri.com/about", "asOf": "2026-12",
                                                      "grade": "official"}}, "mkt@x")
    h = obs(conn, "neontri", "headcount")[-1]
    assert h["value_num"] == 400 and h["extractor"] == "manual" and h["observed_at"] is None and h["grade"] == "official"
    mid = conn.execute("insert into competitor_moves(competitor_key, happened_on, move_type, headline, source_url, grade, impact, status, added_by, payload) "
                       "values ('neontri','2026-11-30','positioning','New homepage headline','https://neontri.com/#seen-2026-11-30','official',1,'candidate',"
                       "'collector:homepage',%s) returning id", (json.dumps({"hero": "Banking software, shipped", "url": "https://neontri.com/"}),)).fetchone()["id"]
    ct.review_move(conn, str(mid), status="confirmed", actor="mkt@x", so_what="none")
    hero = obs(conn, "neontri", "hero")[-1]
    assert hero["value_text"] == "Banking software, shipped" and hero["as_of"] == "2026-11-30" and hero["extractor"] == "collector:homepage+review"
    assert hero["observed_at"] is not None


# ------------------------------------------------------------------ the API
@pytest.fixture()
def api(conn, db_url):
    ct.load_seed(conn)
    co.backfill(conn)
    for email, role in (("bdm@x", "bdm"), ("comp@x", "compliance")):
        conn.execute("insert into users(email, display_name, role, team) values (%s,%s,%s,'t1')", (email, email.split("@")[0], role))
    conn.commit()
    db = Database(db_url, max_size=4)
    app = create_app(Settings(env="development", auth_mode="dev", dev_auth_secret=SECRET), db=db)
    yield TestClient(app), (lambda who: {"Authorization": f"Bearer {make_dev_token(SECRET, who + '@x')}"})
    db.close()


def test_api_history_pages_filters_and_access(api, conn):
    c, h = api
    assert c.get("/api/competitors/neontri/observations", headers=h("comp")).status_code == 403
    assert c.get("/api/competitors/nope/observations", headers=h("bdm")).status_code == 404
    us = conn.execute("select key from competitors where is_us").fetchone()["key"]
    assert c.get(f"/api/competitors/{us}/observations", headers=h("bdm")).status_code == 404               # our own row has no public history
    assert c.get("/api/competitors/neontri/observations?predicate=Bad!", headers=h("bdm")).status_code == 422
    first = c.get("/api/competitors/the-software-house/observations?limit=2", headers=h("bdm")).json()
    assert len(first["items"]) == 2 and first["nextBefore"]
    rest = c.get(f"/api/competitors/the-software-house/observations?limit=200&before={first['nextBefore']}", headers=h("bdm")).json()
    ids = [i["id"] for i in first["items"] + rest["items"]]
    assert len(ids) == len(set(ids)) and rest["nextBefore"] is None
    only = c.get("/api/competitors/the-software-house/observations?predicate=headcount", headers=h("bdm")).json()["items"]
    assert only and {i["predicate"] for i in only} == {"headcount"} and only[0]["value"] == 320 and only[0]["observedAt"] is None
