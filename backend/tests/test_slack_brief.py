"""Team brief in Slack: public facts only, opt-in, once per working day, quiet days post nothing, unreviewed moves labelled as such."""
import json
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from ri import competitors as ct
from ri.notify import slack_brief as sb
from ri.notify.digest import ConsoleSink
from ri.db import q1, qa
from ri.sources.registry import seed_registry

WAW = ZoneInfo("Europe/Warsaw")
TUE = datetime(2026, 12, 8, 8, 30, tzinfo=WAW).astimezone(timezone.utc)       # a Tuesday after 08:00
MON = datetime(2026, 12, 7, 8, 30, tzinfo=WAW).astimezone(timezone.utc)
CFG = sb.Config(True, time(8, 0), WAW, frozenset(range(5)))
BASE = "https://ri.example"


class Broken:
    channel = "slack"

    def send(self, recipient, text):
        raise OSError("webhook down")


def tender(conn, nid, *, days, published, level="strong", title="Digital banking platform", reason="A bank buying a delivery team.", source="procurement-uk-fts"):
    seed_registry(conn)
    summary = {"title_en": title, "fit": {"level": level, "reason": reason}} if level else None
    conn.execute("""INSERT INTO procurement_notices(source_id, notice_id, buyer_name, country, title, status, deadline_at, official_url, published_at, summary)
                    VALUES (%s,%s,'Northern Bank','GB','UK - IT services - platform','open',%s,%s,%s,%s)""",
                 (source, nid, datetime.now(timezone.utc) + timedelta(days=days, hours=2), f"https://tenders.example/{nid}", published, json.dumps(summary) if summary else None))
    conn.commit()


def move(conn, headline, *, confirm, impact=2):
    return ct.add_move(conn, "neontri", {"date": "2026-12-07", "type": "market", "headline": headline, "detail": None, "sowhat": "Enters our Nordic accounts" if confirm else None,
                                         "source": "https://neontri.com/news/x", "grade": "official", "impact": impact}, "alice@thecodest.co" if confirm else "watch", confirm=confirm)


def test_new_and_closing_tenders_are_picked_by_fit_and_window(conn):
    tender(conn, "N-1", days=20, published=TUE - timedelta(hours=5))                          # new, strong
    tender(conn, "N-2", days=25, published=TUE - timedelta(hours=6), level="possible")        # new, possible
    tender(conn, "OLD", days=40, published=TUE - timedelta(days=4))                           # not new
    tender(conn, "SOON", days=5, published=TUE - timedelta(days=9))                           # closing this week
    tender(conn, "WEAK", days=20, published=TUE - timedelta(hours=2), level="weak")            # the AI says no
    tender(conn, "BLIND", days=20, published=TUE - timedelta(hours=2), level=None)            # no fit check yet: not claimed as a fit
    t = sb.tenders(conn, TUE, 1)
    assert [x["id"] is not None and x["fit"] for x in t["new"]] == ["strong", "possible"]
    assert t["new_total"] == 2
    assert [x["url"].rsplit("/", 1)[1] for x in t["closing"]] == ["SOON"]


def test_competitor_facts_and_unreviewed_stay_apart(conn):
    ct.load_seed(conn)
    cid = move(conn, "Neontri opens a Stockholm office", confirm=True)
    move(conn, "Neontri rumoured to hire in Oslo", confirm=False, impact=3)
    conn.commit()
    conn.execute("UPDATE competitor_moves SET reviewed_at=%s WHERE id=%s", (TUE - timedelta(hours=3), cid))
    conn.commit()
    d = sb.compose(conn, TUE, CFG)
    text = sb.render(d, BASE)
    assert "Competitor moves, confirmed" in text and "Stockholm office" in text and "So what: Enters our Nordic accounts" in text
    assert "not yet reviewed" in text and "Oslo" in text
    assert text.index("Stockholm") < text.index("not yet reviewed") < text.index("Oslo")


def test_text_is_escaped_and_only_https_links(conn):
    d = {"date": TUE.date(), "weekday": "Tuesday", "monday": False, "market": None, "quiet": False,
         "moves": {"confirmed": [], "confirmed_total": 0, "unreviewed": [], "unreviewed_new": 0, "waiting": 0},
         "tenders": {"new": [{"title": "<!channel> & co", "buyer": "B", "country": "GB", "days_left": 3, "deadline": TUE, "value_eur": 2_500_000, "fit": "strong",
                              "reason": "ok", "url": "javascript:alert(1)", "id": "1"}], "new_total": 1, "closing": [], "closing_total": 0}}
    text = sb.render(d, BASE)
    assert "<!channel>" not in text and "&lt;!channel&gt; &amp; co" in text
    assert "javascript:" not in text and "~€2.5M" in text and "(AI assessment)" in text


def test_posts_once_a_day_only_when_on_and_after_the_hour(conn):
    tender(conn, "N-1", days=20, published=TUE - timedelta(hours=5))
    slack = ConsoleSink()
    assert sb.step(conn, slack, BASE, TUE - timedelta(hours=1), CFG) == {}                        # before 08:00 Warsaw
    assert sb.step(conn, slack, BASE, TUE + timedelta(days=4), CFG) == {}                         # Saturday
    assert sb.step(conn, slack, None, TUE, CFG) == {}                                             # no address for links
    assert sb.step(conn, slack, BASE, TUE, sb.Config(False, CFG.at, WAW, CFG.days)) == {}         # not switched on
    assert not slack.sent
    assert sb.step(conn, slack, BASE, TUE, CFG) == {"slack_brief": "sent"}
    assert sb.step(conn, slack, BASE, TUE + timedelta(minutes=5), CFG) == {}                      # once a day
    assert len(slack.sent) == 1 and "Digital banking platform" in slack.sent[0][1]
    assert q1(conn, "SELECT status FROM notifications_sent WHERE kind='slack_brief'")["status"] == "sent"


def test_quiet_day_posts_nothing_and_a_broken_webhook_does_not_raise(conn):
    slack = ConsoleSink()
    assert sb.step(conn, slack, BASE, TUE, CFG) == {"slack_brief": "skipped"} and not slack.sent
    conn.execute("DELETE FROM notifications_sent")
    tender(conn, "N-1", days=20, published=TUE - timedelta(hours=5))
    assert sb.step(conn, Broken(), BASE, TUE, CFG) == {"slack_brief": "failed"}
    assert qa(conn, "SELECT status, error FROM notifications_sent WHERE kind='slack_brief'")[0]["status"] == "failed"


def test_monday_looks_back_over_the_weekend_and_adds_the_market(conn):
    tender(conn, "FRI", days=20, published=MON - timedelta(days=2, hours=3))
    assert sb.compose(conn, MON, CFG)["tenders"]["new_total"] == 1 and sb.compose(conn, MON, CFG)["market"] is not None
    d = sb.compose(conn, TUE, CFG)
    assert d["tenders"]["new_total"] == 0 and d["market"] is None
