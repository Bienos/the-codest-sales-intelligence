"""Daily brief email and the Google Calendar connection (round 128). Google is a FAKE (httpx.MockTransport); names and addresses are invented."""
from datetime import datetime, time, timedelta, timezone
from urllib.parse import parse_qs, urlparse
from zoneinfo import ZoneInfo

import httpx
import pytest

from ri.api import connections_gmail as cg
from ri.connections import gcal_api, gmail_api, gmail_send, store
from ri.db import q1, qa
from ri.notify import daily_brief as db_
from test_r54_gmail import ACCESS, CB, KEY, OWN, REDIRECT, REFRESH, FakeGoogle, _tokens, app_world, fake, mk_org, mk_user, settings  # noqa: F401

WAW = ZoneInfo("Europe/Warsaw")
TUE_0800 = datetime(2026, 12, 8, 8, 0, tzinfo=WAW).astimezone(timezone.utc)       # a Tuesday, after the 07:30 send time
CFG = db_.Config(to=(OWN,), at=time(7, 30), tz=WAW, days=frozenset(range(5)))


class Sink:
    def __init__(self, fail: bool = False):
        self.sent: list[tuple[str, str, str, str]] = []
        self.fail = fail

    def send_message(self, to, subject, text, html=None):
        if self.fail:
            raise RuntimeError("smtp down")
        self.sent.append((to, subject, text, html))


class CalendarGoogle(FakeGoogle):
    """The Gmail fake plus the Calendar events list."""

    def __init__(self):
        super().__init__()
        self.events: list[dict] = []
        self.calendar_calls: list[httpx.URL] = []

    def handler(self, req):
        if req.url.host == "www.googleapis.com" and req.url.path == "/calendar/v3/calendars/primary/events":
            if req.headers.get("authorization") != f"Bearer {ACCESS}":
                return self._err(401, "authError")
            self.calendar_calls.append(req.url)
            return httpx.Response(200, json={"items": self.events})
        return super().handler(req)


@pytest.fixture()
def gcal(monkeypatch):
    g = CalendarGoogle()
    monkeypatch.setattr(gmail_api, "TRANSPORT", g.transport())
    monkeypatch.setattr(gmail_api, "PACE_S", 0)
    monkeypatch.setattr(gmail_api, "_sleep", lambda s: None)
    return g


def user_row(conn, uid):
    return q1(conn, "SELECT * FROM users WHERE id=%s", (uid,))


# ------------------------------------------------------------------ settings
def test_config_reads_the_list_the_time_and_the_zone():
    c = db_.config({"RI_DAILY_BRIEF_TO": " Pat@TheCodest.co, nobody , pat@thecodest.co", "RI_DAILY_BRIEF_AT": "06:45", "RI_DAILY_BRIEF_TZ": "Europe/London"})
    assert c.to == ("pat@thecodest.co",) and c.at == time(6, 45) and str(c.tz) == "Europe/London" and c.days == frozenset(range(5))
    d = db_.config({})
    assert d.to == () and d.at == time(7, 30) and str(d.tz) == "Europe/Warsaw"
    assert db_.config({"RI_DAILY_BRIEF_AT": "soon", "RI_DAILY_BRIEF_TZ": "Mars/Base"}).at == time(7, 30)


def test_due_follows_local_time_and_working_days():
    assert db_.due(CFG, TUE_0800)
    assert not db_.due(CFG, datetime(2026, 12, 8, 7, 0, tzinfo=WAW))                    # before 07:30 in Warsaw
    assert not db_.due(CFG, datetime(2026, 12, 12, 9, 0, tzinfo=WAW))                   # Saturday
    # summer time: 07:30 in Warsaw is 05:30 UTC, not 06:30
    assert db_.due(CFG, datetime(2026, 7, 7, 5, 31, tzinfo=timezone.utc)) and not db_.due(CFG, datetime(2026, 7, 7, 5, 29, tzinfo=timezone.utc))


# ------------------------------------------------------------------ who gets it, and how often
def test_only_listed_active_users_get_it_once_a_day(conn, monkeypatch):
    ann = mk_user(conn)
    mk_user(conn, "bob@thecodest.test")
    mk_user(conn, "gone@thecodest.test", active=False)
    conn.commit()
    monkeypatch.setattr(db_, "is_quiet", lambda d: False)
    cfg = db_.Config(to=(OWN, "gone@thecodest.test", "stranger@example.test"), at=CFG.at, tz=WAW, days=CFG.days)
    sink = Sink()
    out = db_.step(conn, settings(public_url="https://app.test"), sink, now=TUE_0800, cfg=cfg)
    assert [s[0] for s in sink.sent] == [OWN] and out["daily_brief_sent"] == 1 and out["daily_brief_not_users"] == 2
    again = db_.step(conn, settings(), sink, now=TUE_0800 + timedelta(minutes=5), cfg=cfg)
    assert "daily_brief_sent" not in again and len(sink.sent) == 1                     # never twice the same day
    row = q1(conn, "SELECT * FROM notifications_sent WHERE kind='daily_brief'")
    assert row["recipient"] == OWN and row["status"] == "sent" and row["dedup_key"] == f"daily_brief|2026-12-08|email|{OWN}"
    db_.step(conn, settings(), sink, now=TUE_0800 + timedelta(days=1), cfg=cfg)        # next day: again
    assert len(sink.sent) == 2
    # nobody listed, no sender, or before the time: nothing at all
    assert db_.step(conn, settings(), sink, now=TUE_0800 + timedelta(days=2), cfg=db_.Config((), CFG.at, WAW, CFG.days)) == {}
    assert db_.step(conn, settings(), None, now=TUE_0800 + timedelta(days=2), cfg=cfg)["daily_brief_no_sender"] == 1
    assert not qa(conn, "SELECT 1 FROM notifications_sent WHERE dedup_key LIKE 'daily_brief|2026-12-10%%'")    # nothing recorded: it goes once a sender is there
    assert ann


def test_a_quiet_day_sends_nothing_but_is_worked_out_only_once(conn, monkeypatch):
    mk_user(conn)
    conn.commit()
    calls = []
    real = db_.compose
    monkeypatch.setattr(db_, "compose", lambda *a, **k: calls.append(1) or real(*a, **k))
    sink = Sink()
    out = db_.step(conn, settings(), sink, now=TUE_0800, cfg=CFG)
    assert out == {"daily_brief_skipped": 1} and sink.sent == []
    db_.step(conn, settings(), sink, now=TUE_0800 + timedelta(minutes=5), cfg=CFG)
    assert len(calls) == 1 and q1(conn, "SELECT status FROM notifications_sent WHERE kind='daily_brief'")["status"] == "skipped"
    monday = datetime(2026, 12, 7, 8, 0, tzinfo=WAW)                                    # Monday opens the week: it goes even when quiet
    assert db_.step(conn, settings(), sink, now=monday, cfg=CFG) == {"daily_brief_sent": 1}


def test_a_failed_send_is_recorded_and_does_not_stop_the_scheduler(conn, monkeypatch):
    mk_user(conn)
    conn.commit()
    monkeypatch.setattr(db_, "is_quiet", lambda d: False)
    out = db_.step(conn, settings(), Sink(fail=True), now=TUE_0800, cfg=CFG)
    assert out == {"daily_brief_failed": 1}
    row = q1(conn, "SELECT status, error FROM notifications_sent WHERE kind='daily_brief'")
    assert row["status"] == "failed" and "smtp down" in row["error"]


def test_reading_the_brief_does_not_count_as_a_today_visit(conn):
    uid = mk_user(conn)
    conn.commit()
    db_.compose(conn, settings(), user_row(conn, uid), TUE_0800, CFG)
    assert not qa(conn, "SELECT 1 FROM product_events WHERE event='today_viewed'")


# ------------------------------------------------------------------ what it says
def test_pipedrive_activities_due_today_are_listed_in_time_order(conn):
    uid = mk_user(conn)
    conn.execute("UPDATE users SET pipedrive_user_id=77 WHERE id=%s", (uid,))
    acme = mk_org(conn, "Acme Corp", "acme.test")
    conn.execute("INSERT INTO crm_organizations(crm_id, organization_id, name) VALUES (5, %s, 'Acme Corp')", (acme,))
    day = datetime(2026, 12, 8, tzinfo=WAW)
    for i, (h, subj, done, owner) in enumerate([(14, "Demo", False, 77), (9, "Discovery call", False, 77), (11, "Done already", True, 77),
                                                 (10, "Someone else's", False, 12)]):
        conn.execute("INSERT INTO crm_activities(crm_id, crm_org_id, type, subject, done, due_at, owner_id) VALUES (%s,5,'call',%s,%s,%s,%s)",
                     (100 + i, subj, done, day + timedelta(hours=h), owner))
    conn.execute("INSERT INTO crm_activities(crm_id, type, subject, done, due_at, owner_id) VALUES (200,'call','Tomorrow',false,%s,77)", (day + timedelta(days=1, hours=9),))
    conn.commit()
    d = db_.compose(conn, settings(), user_row(conn, uid), TUE_0800, CFG)
    assert [a["subject"] for a in d["pipedrive"]] == ["Discovery call", "Demo"] and d["pipedrive"][0]["company"] == "Acme Corp"
    text = db_.render(d, "https://app.test", CFG)["text"]
    assert "09:00  Call: Discovery call  (Acme Corp)" in text and text.index("Discovery call") < text.index("Demo")


def test_html_escapes_everything_and_text_has_no_markup(conn, monkeypatch):
    uid = mk_user(conn)
    conn.commit()
    d = db_.compose(conn, settings(), user_row(conn, uid), TUE_0800, CFG)
    d["plan"] = [db_.plan_line({"kind": "signal", "organization": {"id": "o1", "name": "<script>alert(1)</script>"}, "text": "New CTO & more",
                                 "contacts": [{"name": "Jan Example", "title": "CTO"}], "fit": {"name": "Team extension"}})]
    d["plan_minutes"] = 15
    msg = db_.render(d, "https://app.test/", CFG)
    assert "<script>" not in msg["html"] and "&lt;script&gt;" in msg["html"] and "New CTO &amp; more" in msg["html"]
    assert "Reach out to <script>alert(1)</script>" in msg["text"] and "Ask for: Jan Example, CTO · Offer: Team extension" in msg["text"]
    assert "https://app.test/accounts/o1" in msg["text"] and msg["subject"].startswith("Your day, Tue 8 Dec: 1 action")


def test_plan_lines_say_what_to_do_for_each_kind():
    assert db_.plan_line({"kind": "reply", "person": {"name": "Jan"}, "organization": {"name": "Acme"}})["what"] == "Reply to Jan (Acme)"
    t = db_.plan_line({"kind": "tender", "decide": True, "buyer": "City of Example", "days_left": 1, "title": "Mobile app"})
    assert t["what"] == "Bid or no bid: City of Example, closes tomorrow" and t["minutes"] == 30 and t["path"] == "/today"


# ------------------------------------------------------------------ Google Calendar
def test_calendar_events_today_are_read_live_named_by_company_and_not_stored(conn, gcal):
    uid = mk_user(conn)
    mk_org(conn, "Acme Corp", "acme.test")
    store.connect(conn, KEY, uid, "gcal", secret=REFRESH, label=OWN, scopes=gcal_api.CALENDAR_SCOPE)
    conn.commit()
    me = {"email": OWN, "self": True, "responseStatus": "accepted"}
    gcal.events = [
        {"id": "e1", "summary": "Discovery: Acme", "start": {"dateTime": "2026-12-08T10:00:00+01:00"}, "end": {"dateTime": "2026-12-08T10:30:00+01:00"},
         "attendees": [me, {"email": "Jan@Acme.test"}, {"email": "room@resource.test", "resource": True}], "hangoutLink": "https://meet.google.com/abc"},
        {"id": "e2", "summary": "Declined thing", "start": {"dateTime": "2026-12-08T12:00:00+01:00"}, "attendees": [{**me, "responseStatus": "declined"}]},
        {"id": "e3", "status": "cancelled", "summary": "Gone", "start": {"dateTime": "2026-12-08T13:00:00+01:00"}},
        {"id": "e4", "eventType": "workingLocation", "summary": "Office", "start": {"date": "2026-12-08"}},
        {"id": "e5", "summary": "Team lunch", "start": {"date": "2026-12-08"}, "end": {"date": "2026-12-09"}},
    ]
    d = db_.compose(conn, settings(), user_row(conn, uid), TUE_0800, CFG)
    cal = d["calendar"]
    assert cal["connected"] and cal["error"] is None and [e["title"] for e in cal["events"]] == ["Discovery: Acme", "Team lunch"]
    assert cal["events"][0]["companies"][0]["name"] == "Acme Corp" and cal["events"][0]["video"] == "https://meet.google.com/abc"
    q = gcal.calendar_calls[0].params
    assert q["singleEvents"] == "true" and q["timeMin"] == "2026-12-07T23:00:00+00:00" and q["timeMax"] == "2026-12-08T23:00:00+00:00"
    text = db_.render(d, "https://app.test", CFG)["text"]
    assert "10:00  Discovery: Acme  (Acme Corp)" in text and "all day  Team lunch" in text
    assert not qa(conn, "SELECT 1 FROM contact_interactions")                           # nothing from the calendar is kept
    assert store.get(conn, uid, "gcal")["last_sync_at"] is not None


def test_calendar_trouble_is_said_in_the_email_and_asks_to_reconnect(conn, gcal):
    uid = mk_user(conn)
    store.connect(conn, KEY, uid, "gcal", secret=REFRESH, label=OWN)
    conn.commit()
    gcal.revoked = True
    d = db_.compose(conn, settings(), user_row(conn, uid), TUE_0800, CFG)
    assert d["calendar"]["error"] == "Google Calendar needs connecting again (Connections page)."
    assert store.get(conn, uid, "gcal")["status"] == "needs_attention"
    assert "Note: Google Calendar needs connecting again" in db_.render(d, "https://app.test", CFG)["text"]
    other = mk_user(conn, "bob@thecodest.test")
    conn.commit()
    d2 = db_.compose(conn, settings(), user_row(conn, other), TUE_0800, CFG)
    assert not d2["calendar"]["connected"] and "Connect Google Calendar" in db_.render(d2, "https://app.test", CFG)["text"]


def test_gcal_sign_in_uses_the_gmail_callback_with_only_the_calendar_read_scope(app_world, conn):
    w = app_world["build"]()
    url = w["c"].post("/api/me/connections/gcal/start", headers=w["h"]).json()["url"]
    q = parse_qs(urlparse(url).query)
    assert q["scope"] == ["openid email https://www.googleapis.com/auth/calendar.events.readonly"] and q["redirect_uri"] == [REDIRECT]
    state = q["state"][0]
    assert cg.read_state(w["st"], state)["p"] == "gcal"
    # Google gave Gmail's scope only: nothing is connected
    w["fake"].codes["cal-code-1"] = _tokens()
    r = w["c"].get(CB, params={"code": "cal-code-1", "state": state}, follow_redirects=False)
    assert r.headers["location"].startswith("/connections?error=Calendar+read+access") and r.headers["location"].endswith("via=gcal")
    w["fake"].codes["cal-code-2"] = _tokens(scope=f"openid email {gcal_api.CALENDAR_SCOPE}")
    r = w["c"].get(CB, params={"code": "cal-code-2", "state": state}, follow_redirects=False)
    assert r.headers["location"] == "/connections?connected=gcal"
    row = store.get(conn, w["uid"], "gcal")
    assert row["status"] == "connected" and store.secret(conn, KEY, w["uid"], "gcal") == REFRESH
    assert store.get(conn, w["uid"], "gmail") is None and not qa(conn, "SELECT 1 FROM jobs WHERE kind='gmail_sync'")     # no mail sync for a calendar
    listing = w["c"].get("/api/me/connections", headers=w["h"]).json()["items"]
    assert {i["provider"]: i["status"] for i in listing}["gcal"] == "connected"
    assert w["c"].post("/api/me/connections/gcal/sync", headers=w["h"]).status_code == 400
    assert w["c"].post("/api/me/connections/gcal/disconnect", headers=w["h"], json={}).status_code == 200
    assert w["fake"].revokes == [REFRESH] and store.get(conn, w["uid"], "gcal")["status"] == "disconnected"


def test_a_state_for_an_unknown_provider_is_refused():
    st = settings()
    with pytest.raises(ValueError):
        cg.make_state(st, "u1", REDIRECT, provider="outlook")
    assert cg.read_state(st, cg.make_state(st, "u1", REDIRECT))["p"] == "gmail"


# ------------------------------------------------------------------ the page's preview and test send
def test_preview_and_test_send(app_world, conn, monkeypatch):
    w = app_world["build"](public_url="https://app.test")
    r = w["c"].get("/api/me/daily-brief", headers=w["h"])
    assert r.status_code == 200
    body = r.json()
    assert body["on"] is False and body["send_at"] == "07:30" and body["subject"].startswith("Your day") and "<html" in body["html"] and "#0D124C" in body["html"]
    assert not qa(conn, "SELECT 1 FROM product_events WHERE event='today_viewed'")
    assert w["c"].post("/api/me/daily-brief/send", headers=w["h"]).status_code == 403          # not on the list
    monkeypatch.setenv("RI_DAILY_BRIEF_TO", OWN)
    assert w["c"].post("/api/me/daily-brief/send", headers=w["h"]).status_code == 409          # no email sender yet
    sink = Sink()
    import ri.api.daily_brief_api as api_mod
    monkeypatch.setattr(api_mod, "email_sink", lambda *a: sink)
    r = w["c"].post("/api/me/daily-brief/send", headers=w["h"])
    assert r.status_code == 200 and [s[0] for s in sink.sent] == [OWN]
    assert w["c"].post("/api/me/daily-brief/send", headers=w["h"]).status_code == 429          # not again straight away
    assert not qa(conn, "SELECT 1 FROM notifications_sent WHERE kind='daily_brief'")           # a test does not use up the day's brief


# ------------------------------------------------------------------ "Send from my Gmail" (Gmail API over HTTPS instead of SMTP)
class SendGoogle(FakeGoogle):
    def __init__(self):
        super().__init__()
        self.sends: list[bytes] = []
        self.send_status = 200

    def handler(self, req):
        if req.url.host == "gmail.googleapis.com" and req.url.path == "/gmail/v1/users/me/messages/send" and req.method == "POST":
            if req.headers.get("authorization") != f"Bearer {ACCESS}":
                return self._err(401, "authError")
            import base64
            import json
            self.sends.append(base64.urlsafe_b64decode(json.loads(req.content)["raw"]))
            if self.send_status != 200:
                return self._err(self.send_status, "backendError")
            return httpx.Response(200, json={"id": f"m{len(self.sends)}", "threadId": "t1"})
        return super().handler(req)


@pytest.fixture()
def gsend(monkeypatch):
    g = SendGoogle()
    monkeypatch.setattr(gmail_api, "TRANSPORT", g.transport())
    monkeypatch.setattr(gmail_api, "PACE_S", 0)
    monkeypatch.setattr(gmail_api, "_sleep", lambda s: None)
    return g


def _connect_send(conn, uid):
    store.connect(conn, KEY, uid, "gmail_send", secret=REFRESH, label=OWN, scopes=f"openid email {gmail_send.SEND_SCOPE}")
    conn.commit()


def test_the_brief_goes_through_their_own_gmail_before_smtp(conn, gsend, monkeypatch):
    uid = mk_user(conn)
    _connect_send(conn, uid)
    monkeypatch.setattr(db_, "is_quiet", lambda d: False)
    smtp = Sink()
    out = db_.step(conn, settings(public_url="https://app.test"), smtp, now=TUE_0800, cfg=CFG)
    assert out == {"daily_brief_sent": 1} and smtp.sent == [] and len(gsend.sends) == 1
    mime = gsend.sends[0].decode()
    assert f"To: {OWN}" in mime and f"From: Sales OS <{OWN}>" in mime and "Subject: Your day" in mime and "text/html" in mime
    # works with no SMTP set up at all
    assert db_.step(conn, settings(), None, now=TUE_0800 + timedelta(days=1), cfg=CFG) == {"daily_brief_sent": 1}


def test_a_gmail_server_error_is_sent_once_and_recorded_failed(conn, gsend, monkeypatch):
    uid = mk_user(conn)
    _connect_send(conn, uid)
    monkeypatch.setattr(db_, "is_quiet", lambda d: False)
    gsend.send_status = 500
    assert db_.step(conn, settings(), None, now=TUE_0800, cfg=CFG) == {"daily_brief_failed": 1}
    assert len(gsend.sends) == 1                                         # never retried: a send must not go out twice
    assert q1(conn, "SELECT status FROM notifications_sent WHERE kind='daily_brief'")["status"] == "failed"


def test_send_sign_in_asks_only_for_gmail_send_and_needs_it(app_world, conn):
    w = app_world["build"]()
    url = w["c"].post("/api/me/connections/gmail_send/start", headers=w["h"]).json()["url"]
    q = parse_qs(urlparse(url).query)
    assert q["scope"] == [f"openid email {gmail_send.SEND_SCOPE}"] and q["redirect_uri"] == [REDIRECT]
    state = q["state"][0]
    w["fake"].codes["s1"] = _tokens()                                    # Gmail read scope only
    r = w["c"].get(CB, params={"code": "s1", "state": state}, follow_redirects=False)
    assert r.headers["location"].startswith("/connections?error=Sending+was+not+allowed") and r.headers["location"].endswith("via=gmail_send")
    w["fake"].codes["s2"] = _tokens(scope=f"openid email {gmail_send.SEND_SCOPE}")
    r = w["c"].get(CB, params={"code": "s2", "state": state}, follow_redirects=False)
    assert r.headers["location"] == "/connections?connected=gmail_send"
    assert store.secret(conn, KEY, w["uid"], "gmail_send") == REFRESH and store.get(conn, w["uid"], "gmail") is None
    assert not qa(conn, "SELECT 1 FROM jobs WHERE kind='gmail_sync'")
    assert w["c"].get("/api/me/daily-brief", headers=w["h"]).json()["gmail_send_connected"] is True
    assert w["c"].post("/api/me/connections/gmail_send/sync", headers=w["h"]).status_code == 400
    assert w["c"].post("/api/me/connections/gmail_send/disconnect", headers=w["h"], json={}).status_code == 200
    assert w["fake"].revokes == [REFRESH] and store.get(conn, w["uid"], "gmail_send")["status"] == "disconnected"


def test_test_send_uses_their_gmail_without_smtp(app_world, conn, monkeypatch):
    w = app_world["build"]()
    monkeypatch.setenv("RI_DAILY_BRIEF_TO", OWN)
    _connect_send(conn, w["uid"])
    body = w["c"].get("/api/me/daily-brief", headers=w["h"]).json()
    assert body["sender_ready"] is True and body["gmail_send_account"] == OWN
    sends = []
    monkeypatch.setattr(gmail_send.GmailApiSink, "send_message", lambda self, *a: sends.append(a))
    r = w["c"].post("/api/me/daily-brief/send", headers=w["h"])
    assert r.status_code == 200 and sends and sends[0][0] == OWN


class DisconnectingSink(Sink):
    """Fails like the scheduler's SMTP did on 14 Dec 2026, then works."""

    def __init__(self, failures: int):
        super().__init__()
        self.failures = failures

    def send_message(self, to, subject, text, html=None):
        if self.failures > 0:
            self.failures -= 1
            import smtplib
            raise smtplib.SMTPServerDisconnected("Connection unexpectedly closed")
        return super().send_message(to, subject, text, html)


def test_a_send_that_never_left_is_tried_again_on_later_ticks_at_most_three_times(conn, monkeypatch):
    mk_user(conn)
    conn.commit()
    monkeypatch.setattr(db_, "is_quiet", lambda d: False)
    sink = DisconnectingSink(failures=1)
    assert db_.step(conn, settings(), sink, now=TUE_0800, cfg=CFG) == {"daily_brief_failed": 1}
    assert db_.step(conn, settings(), sink, now=TUE_0800 + timedelta(minutes=5), cfg=CFG) == {"daily_brief_sent": 1}
    assert len(sink.sent) == 1 and q1(conn, "SELECT status FROM notifications_sent WHERE kind='daily_brief'")["status"] == "sent"
    assert db_.step(conn, settings(), sink, now=TUE_0800 + timedelta(minutes=10), cfg=CFG) == {}          # sent: never twice


def test_retries_stop_after_three_attempts_and_an_ambiguous_failure_is_not_retried(conn, monkeypatch):
    mk_user(conn)
    conn.commit()
    monkeypatch.setattr(db_, "is_quiet", lambda d: False)
    sink = DisconnectingSink(failures=10)
    for i in range(5):
        db_.step(conn, settings(), sink, now=TUE_0800 + timedelta(minutes=5 * i), cfg=CFG)
    assert sink.failures == 10 - db_.MAX_SEND_ATTEMPTS                   # three tries in all, then it waits for tomorrow
    assert not db_.not_delivered("RuntimeError: 500 from the server") and db_.not_delivered("SMTPServerDisconnected: closed")
