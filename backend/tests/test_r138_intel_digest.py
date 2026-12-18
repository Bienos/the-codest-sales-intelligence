"""The intelligence digest in the morning email (notify/intel.py): rule scores, plain-English items, new every day, no model call."""
from datetime import UTC, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from test_r3_opportunity import env  # noqa: F401  (fixture: seeds the sources)
from test_r54_gmail import OWN, mk_user, settings  # noqa: F401

from ri.db import jb, q1
from ri.notify import daily_brief as db_
from ri.notify import intel

WAW = ZoneInfo("Europe/Warsaw")
TUE = datetime(2026, 12, 8, 8, 0, tzinfo=WAW).astimezone(UTC)
CFG = db_.Config(to=(OWN,), at=time(7, 30), tz=WAW, days=frozenset(range(5)))
SUMMARY = {"title_en": "CRM development and maintenance", "summary_en": "The bank wants an outside team to maintain and develop its CRM.",
           "wants": ["CRM maintenance", "New features"], "work_type": "maintenance_support", "languages": ["pl"],
           "requirements": ["Licences supplied with the contract"], "fit": {"level": "strong", "reason": "Ongoing software development for a bank."},
           "buyer_note": "Polish state development bank"}


class Sink:
    def __init__(self):
        self.sent = []

    def send_message(self, to, subject, text, html=None):
        self.sent.append((to, subject, text, html))


def notice(conn, nid, *, days=25, sector="banking", country="POL", summary=SUMMARY, codes=("72000000",), first_seen=TUE - timedelta(hours=5),
           buyer="Bank Example"):
    summary = {**summary, "title_en": f"CRM work {nid}"} if summary else None
    return str(conn.execute(
        "INSERT INTO procurement_notices(source_id, notice_id, buyer_name, title, status, deadline_at, official_url, country, service_codes, "
        "published_at, first_seen_at, buyer_sector, summary) VALUES ('procurement-ted',%s,%s,%s,'open',%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id",
        (nid, buyer, f"Notice {nid}", TUE + timedelta(days=days), f"https://ted.europa.eu/en/notice/-/detail/{nid}", country, list(codes),
         TUE - timedelta(days=1), first_seen, sector, jb(summary) if summary else None)).fetchone()["id"])


def test_score_parts_are_rules_with_reasons():
    n = {"summary": SUMMARY, "service_codes": ["72000000"], "buyer_sector": "banking", "country": "POL", "deadline_at": TUE + timedelta(days=13, hours=2)}
    sc = intel.score_tender(n, TUE)
    assert (sc["service"], sc["buyer"], sc["access"], sc["timing"]) == (3, 3, 2, 1) and sc["total"] == 9
    far = {**n, "country": "FRA", "summary": {**SUMMARY, "languages": ["fr"], "requirements": ["ISO 27001 certificate"]}, "deadline_at": TUE + timedelta(days=3)}
    sc2 = intel.score_tender(far, TUE)
    assert sc2["buyer"] == 2 and sc2["access"] == 0 and sc2["timing"] == 0 and "French" in sc2["why"]["access"]
    hw = {"summary": None, "service_codes": ["48820000"], "buyer_sector": "banking", "country": "DEU", "deadline_at": None}
    assert intel.score_tender(hw, TUE)["service"] == 0                                     # 4882 is servers, not software


def test_the_email_carries_scored_tenders_and_does_not_repeat_them_tomorrow(conn, env):
    mk_user(conn)
    notice(conn, "100-2026")
    notice(conn, "101-2026", sector="not_icp", buyer="Stadtwerke Beispiel", summary=None)  # outside our sectors: never shown
    conn.commit()
    sink = Sink()
    assert db_.step(conn, settings(), sink, now=TUE, cfg=CFG) == {"daily_brief_sent": 1}
    to, subject, text, html = sink.sent[0]
    assert "new finding" in subject and "10/10 Strong fit - Bank Example (POL): CRM work 100-2026" in text and "Why it may fit us: Ongoing software development" in text
    assert "101-2026" not in text and "Strong fit" in html and "Watch out" in html and "Read the notice" in html
    assert "Market pulse" not in html and "S 3/3" not in html                             # raw collection counts and score codes are gone
    assert q1(conn, "SELECT count(*) AS n FROM digest_items WHERE kind='tender'")["n"] == 1
    wed = TUE + timedelta(days=1)
    notice(conn, "102-2026", first_seen=wed - timedelta(hours=3))
    conn.commit()
    db_.step(conn, settings(), sink, now=wed, cfg=CFG)
    text2 = sink.sent[1][2]
    assert "CRM work 102-2026" in text2 and "CRM work 100-2026" not in text2              # yesterday's tender is not shown again


def test_a_tender_closing_soon_moves_to_act_today_even_if_seen(conn, env):
    mk_user(conn)
    notice(conn, "200-2026", days=8)
    conn.commit()
    sink = Sink()
    db_.step(conn, settings(), sink, now=TUE, cfg=CFG)
    assert "DECIDE SOON" in sink.sent[0][2]
    db_.step(conn, settings(), sink, now=TUE + timedelta(days=1), cfg=CFG)
    assert "DECIDE SOON" in sink.sent[1][2]                                                 # still closing soon: shown again on purpose


def test_a_broken_digest_never_stops_the_brief(conn, monkeypatch):
    mk_user(conn)
    conn.commit()
    monkeypatch.setattr(intel, "build", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    monkeypatch.setattr(db_, "is_quiet", lambda d: False)
    sink = Sink()
    assert db_.step(conn, settings(), sink, now=TUE, cfg=CFG) == {"daily_brief_sent": 1}
    assert "NEW, WORTH A LOOK" not in sink.sent[0][2]


def test_health_flags_billing_errors_at_the_top(conn, env):
    mk_user(conn)
    notice(conn, "300-2026")
    conn.execute("INSERT INTO provider_usage(at, period, provider, operation, units, unit, status) VALUES (%s,'2026-12','exa','search',0,'searches','error:provider_billing')",
                 (TUE - timedelta(hours=2),))
    conn.commit()
    sink = Sink()
    db_.step(conn, settings(), sink, now=TUE, cfg=CFG)
    assert sink.sent[0][2].startswith("Good morning") and "NEEDS ATTENTION: 1 paid calls refused for credit" in sink.sent[0][2]
