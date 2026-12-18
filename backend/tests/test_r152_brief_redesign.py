"""The morning email redesign (18 Dec feedback): tenders judged on their main code and the summary's own fit, companies explained (what
happened, why it matters, why hot), only confirmed rival moves, the calendar's real problem said, and no "EUR 0" for deals without values.
Names and addresses are invented; Google is a fake."""
from datetime import UTC, datetime, time, timedelta
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from test_r54_gmail import KEY, OWN, REFRESH, mk_user, settings  # noqa: F401
from test_r128_daily_brief import CalendarGoogle, user_row

from ri.connections import gcal_api, gmail_api, store
from ri.notify import brief_layout as bl
from ri.notify import daily_brief as db_
from ri.notify import intel

WAW = ZoneInfo("Europe/Warsaw")
TUE = datetime(2026, 12, 8, 8, 0, tzinfo=WAW).astimezone(UTC)
CFG = db_.Config(to=(OWN,), at=time(7, 30), tz=WAW, days=frozenset(range(5)))


# ------------------------------------------------------------------ tenders
def test_an_unread_notice_is_judged_on_its_main_code_not_any_code():
    base = {"summary": None, "buyer_sector": "banking", "country": "POL", "deadline_at": TUE + timedelta(days=20)}
    network = intel.score_tender({**base, "service_codes": ["32420000", "32424000", "72261000"], "title": "Czechia – Network equipment – DWDM"}, TUE)
    assert network["service"] == 0 and "not software work" in network["why"]["service"]
    licence = intel.score_tender({**base, "service_codes": ["48000000", "72267000"], "title": "Poland – Software package – Dostawa licencji"}, TUE)
    assert licence["service"] == 1
    it = intel.score_tender({**base, "service_codes": ["72000000"], "title": "IT services"}, TUE)
    assert it["service"] == 2 and "not read in full yet" in it["why"]["service"]          # never a full 3 for a notice nobody has read
    lic_title = intel.score_tender({**base, "service_codes": ["72268000"], "title": "Beschaffung von Lizenzen des Herstellers Sonatype"}, TUE)
    assert lic_title["service"] == 1 and "licences" in lic_title["why"]["service"]


def test_the_summarys_own_weak_fit_lowers_the_work_score():
    n = {"summary": {"work_type": "maintenance_support", "fit": {"level": "weak", "reason": "A security service, not engineering."}},
         "service_codes": ["72000000"], "buyer_sector": "banking", "country": "SWE", "deadline_at": TUE + timedelta(days=3)}
    sc = intel.score_tender(n, TUE)
    assert sc["service"] == 1 and "weak" in sc["why"]["service"] and intel.fit_word(sc["total"]) == "Weak fit"
    assert intel.score_tender({**n, "deadline_at": TUE + timedelta(hours=2)}, TUE)["why"]["timing"] == "closes today"


def test_a_tender_card_explains_the_fit_in_words():
    sc = intel.score_tender({"summary": None, "service_codes": ["72000000"], "buyer_sector": "banking", "country": "DEU",
                             "deadline_at": TUE + timedelta(days=9)}, TUE)
    t = {"score": sc["total"], "fit": intel.fit_word(sc["total"]), "parts": sc, "days_left": 9, "buyer": "Example Bank <AG>",
         "title": "Germany – Software package and information systems – Beschaffung", "explained": False, "deadline": TUE + timedelta(days=9),
         "country": "DEU", "url": "https://ted.europa.eu/x", "requirements": []}
    html = bl.tender_html(t)
    assert "Example Bank &lt;AG&gt;" in html and "Beschaffung" in html and "Germany – Software package" not in html
    assert "has not read this notice yet" in html and "Closes" in html and "in 9 days" in html and "S 2/3" not in html
    assert "Bank, in a market we sell to" in html and "Read the notice" in html


# ------------------------------------------------------------------ companies showing buying signals
def _signal(conn, org, rule, summary, event_type="engineering_job_opened", verified=True, hours=5):
    ev = conn.execute("INSERT INTO events(event_key, event_type, summary, extraction_model_version) VALUES (%s,%s,%s,'t') RETURNING id",
                      (uuid4().hex, event_type, summary)).fetchone()["id"]
    when = TUE - timedelta(hours=hours)
    conn.execute("INSERT INTO signals(event_id, rule_id, rule_version, organization_id, strength, demand_tier, status, verification_status, effective_from, "
                 "reason_code, created_at) VALUES (%s,%s,'1',%s,2,'D3','active',%s,%s,'test',%s)",
                 (ev, rule, org, "verified" if verified else "unverified", when, when))


def test_companies_are_explained_and_only_checked_engineering_signals_count(conn):
    def org(name, score, band, groups):
        o = conn.execute("INSERT INTO organizations(display_name, country_code) VALUES (%s,'GB') RETURNING id", (name,)).fetchone()["id"]
        conn.execute("INSERT INTO account_scores(organization_id, score, band, groups, signal_count) VALUES (%s,%s,%s,%s,%s)", (o, score, band, groups, 6))
        return o
    a = org("Alpha Bank", 14.5, "hot", ["CAP", "COM", "SRC"])
    b = org("Beta Retail", 10.7, "hot", ["CAP", "SRC"])
    c = org("Gamma Pay", 6.0, "warm", ["CAP"])
    _signal(conn, a, "CAP-05", "Alpha Bank: Senior AI Engineer (permanent)")
    _signal(conn, b, "SRC-10", "Beta Retail: DC Team Leader warehouse picking. The ad mentions external partners.", "job_mentions_external_vendor")
    _signal(conn, c, "CAP-01", "Gamma Pay: Backend Developer", verified=False)
    conn.commit()
    out = intel.signals(conn, TUE, OWN, TUE.date(), 30)
    assert [s["org"] for s in out] == ["Alpha Bank"]                   # a warehouse job and an unchecked signal are not reasons to call
    s = out[0]
    assert s["basket"] == "Hiring capacity" and "production" in s["why"].lower() and s["signal_count"] == 6
    assert set(s["kinds"]) == {"Hiring capacity", "Business change", "Buying route"}
    html = bl.company_html(s, "https://app")
    assert "What happened:" in html and "Why it matters:" in html and "Why hot:" in html and "Account score 14.5: 6 live signals of 3 kinds" in html


# ------------------------------------------------------------------ rivals
def test_only_confirmed_rival_moves_are_shown_and_candidates_are_counted(conn):
    conn.execute("INSERT INTO competitors(key, name, origin, profile, updated_by) VALUES ('rx','Rival X','PL','{}','t')")

    def move(head, status, kind="client", so_what="Check our accounts."):
        conn.execute("INSERT INTO competitor_moves(competitor_key, happened_on, move_type, headline, so_what, source_url, grade, impact, status, added_by, "
                     "created_at, reviewed_at, reviewed_by) VALUES ('rx',%s,%s,%s,%s,'https://rx.example/n','reported',2,%s,'collector',%s,%s,%s)",
                     ((TUE - timedelta(days=1)).date().isoformat(), kind, head, so_what, status, TUE - timedelta(days=1),
                      TUE - timedelta(hours=3) if status == "confirmed" else None, "pat@x" if status == "confirmed" else None))
    move("Wins a bank contract", "confirmed")
    move("Blog: why AI matters", "confirmed", kind="content")
    move("Maybe opens Nordics", "candidate", kind="market")
    move("Another blog post", "candidate", kind="content")
    conn.commit()
    ms = intel.moves(conn, TUE, OWN, TUE.date())
    assert [m["headline"] for m in ms] == ["Wins a bank contract"] and ms[0]["type"] == "Client win"
    assert intel.moves_waiting(conn, TUE) == 1                         # the candidate move, not the blog post


# ------------------------------------------------------------------ calendar and deals
class SwitchedOff(CalendarGoogle):
    def handler(self, req):
        if req.url.host == "www.googleapis.com" and req.url.path == "/calendar/v3/calendars/primary/events":
            return self._err(403, "accessNotConfigured")
        return super().handler(req)


@pytest.fixture()
def off(monkeypatch):
    g = SwitchedOff()
    monkeypatch.setattr(gmail_api, "TRANSPORT", g.transport())
    monkeypatch.setattr(gmail_api, "PACE_S", 0)
    monkeypatch.setattr(gmail_api, "_sleep", lambda s: None)
    return g


def test_a_calendar_refused_by_google_says_why_in_the_email_and_on_the_connection(conn, off):
    uid = mk_user(conn)
    store.connect(conn, KEY, uid, "gcal", secret=REFRESH, label=OWN, scopes=gcal_api.CALENDAR_SCOPE)
    conn.commit()
    d = db_.compose(conn, settings(), user_row(conn, uid), TUE, CFG)
    assert "Google Calendar API is not switched on" in d["calendar"]["error"]
    row = store.get(conn, uid, "gcal")
    assert row["status"] == "needs_attention" and "not switched on" in row["last_error"]
    msg = db_.render(d, "https://app.test", CFG)
    assert "not switched on" in msg["text"] and "Needs attention" in msg["html"]


def test_deals_without_values_are_not_shown_as_zero():
    r = {"open": 41, "valued": 0, "value": 0, "weighted": 0, "currency": "EUR", "no_rate": 0, "stages": [{"stage": "New", "deals": 41, "value": 0}],
         "moves": [], "more_moves": 0, "stuck": [], "more_stuck": 0, "stuck_days": 30, "scope": "yours", "synced_at": None}
    from ri.notify.deals_recap import text_deals
    html = bl.deals_html({"deals": r}, "https://app")
    assert "EUR 0" not in html and "None has a value in Pipedrive" in html
    assert text_deals(r)[0] == "YOUR DEALS: 41 open; none has a value in Pipedrive yet"


def test_the_whole_email_reads_in_the_new_order(conn, monkeypatch):
    uid = mk_user(conn)
    conn.commit()
    d = db_.compose(conn, settings(), user_row(conn, uid), TUE, CFG)
    t = {"score": 9, "fit": "Strong fit", "parts": intel.score_tender({"summary": None, "service_codes": ["72000000"], "buyer_sector": "banking",
                                                                       "country": "POL", "deadline_at": TUE + timedelta(days=5)}, TUE),
         "days_left": 5, "buyer": "Bank Example", "title": "CRM", "explained": True, "summary": "A CRM.", "deadline": TUE + timedelta(days=5), "id": "1"}
    d["intel"] = {**(d.get("intel") or {}), "act": [t], "tenders": [], "signals": [], "moves": [], "moves_waiting": 3}
    d["market"] = {"window_days": 30, "active": [{"firm": "Rival X", "moves": 2}], "moves_now": 2, "moves_before": 1}
    html = db_.render(d, "https://app", CFG)["html"]
    assert html.index("In your calendar") < html.index("Tenders · 1") < html.index("The market")
    assert "3 more possible moves found this week are waiting" in html and "/admin/competitor-moves" in html
