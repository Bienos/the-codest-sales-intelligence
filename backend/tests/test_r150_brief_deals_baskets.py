"""The morning email's deal recap (the pipeline the Forecast reads) and the week's buying signals by basket, as data and as email bars."""
from datetime import UTC, datetime, timedelta, timezone
from uuid import uuid4

from ri.config import Settings
from ri.notify import daily_brief as db_
from ri.notify.deals_recap import basket_week, deal_recap, html_baskets, html_deals, text_deals

NOW = datetime(2026, 12, 18, 7, 0, tzinfo=UTC)
STAGES = [(81, "New", 1, 0), (73, "Discovery", 5, 20), (75, "Validation", 7, 60), (77, "Won", 9, 100), (82, "Lost", 10, 0)]
S = Settings(pipedrive_pipeline_id=2, forecast_pipeline_id=10)


def _pipeline(conn):
    for sid, name, order, prob in STAGES:
        conn.execute("INSERT INTO crm_stages(crm_id, pipeline_id, name, order_nr, deal_probability, is_deleted, synced_at) VALUES (%s,10,%s,%s,%s,false,now())",
                     (sid, name, order, prob))
    conn.execute("INSERT INTO crm_stages(crm_id, pipeline_id, name, order_nr, deal_probability, is_deleted, synced_at) VALUES (7,2,'DISCOVERY',3,25,false,now())")

    def deal(i, title, stage, status, value, cur="EUR", owner=5, added=40, changed=40, won=None, lost=None, pipeline=10):
        conn.execute("INSERT INTO crm_deals(crm_id, title, owner_id, stage_id, pipeline_id, status, value, currency, add_time, stage_change_time, won_time, lost_time) "
                     "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                     (i, title, owner, stage, pipeline, status, value, cur, NOW - timedelta(days=added), NOW - timedelta(days=changed),
                      NOW - timedelta(hours=won) if won else None, NOW - timedelta(hours=lost) if lost else None))
    deal(1, "Acme core migration", 73, "open", 100000, changed=10)
    deal(2, "Birch data team", 75, "open", 50000, changed=5 / 24)                       # moved to Validation 5 hours ago
    deal(3, "Cedar QA", 81, "open", 10000, added=2 / 24, changed=2 / 24)                 # new 2 hours ago
    deal(4, "Delta payments", 73, "open", 20000, "XYZ", changed=45)                       # no rate for XYZ; stuck 45 days
    deal(5, "Echo platform", 77, "won", 80000, won=3)
    deal(6, "Fox app", 82, "lost", 5000, lost=4)
    deal(7, "Someone else's", 73, "open", 99000, owner=9)
    deal(8, "Old pipeline deal", 7, "open", 1000000, pipeline=2)
    conn.commit()


def test_recap_reads_the_forecast_pipeline_and_this_sellers_deals(conn):
    _pipeline(conn)
    r = deal_recap(conn, S, 5, NOW, NOW - timedelta(days=1))
    assert r["pipeline_id"] == 10 and r["scope"] == "yours"
    assert [x["stage"] for x in r["stages"]] == ["New", "Discovery", "Validation"]                # Won and Lost are not where open work sits
    assert {x["stage"]: x["deals"] for x in r["stages"]} == {"New": 1, "Discovery": 2, "Validation": 1}
    assert r["open"] == 4 and r["value"] == 160000 and r["no_rate"] == 1                         # Delta (XYZ) counted, value left out
    assert r["weighted"] == 0 + 20000 + 30000
    moves = {m["title"]: m["what"] for m in r["moves"]}
    assert moves == {"Birch data team": "moved to Validation", "Cedar QA": "new in New", "Echo platform": "won", "Fox app": "lost"}
    assert [x["title"] for x in r["stuck"]] == ["Delta payments", "Acme core migration"] or [x["title"] for x in r["stuck"]] == ["Delta payments"]
    assert all(x["days"] >= 30 for x in r["stuck"])
    team = deal_recap(conn, S, None, NOW, NOW - timedelta(days=1))
    assert team["scope"] == "team" and team["open"] == 5                                        # the other seller's deal too, never the old pipeline
    assert deal_recap(conn, Settings(pipedrive_pipeline_id=99), 5, NOW, NOW) is None             # no stages synced: nothing to say


def test_deal_bars_and_text_escape_and_show_every_stage(conn):
    _pipeline(conn)
    conn.execute("UPDATE crm_deals SET title='<b>Acme</b> & co' WHERE crm_id=2")
    conn.commit()
    r = deal_recap(conn, S, 5, NOW, NOW - timedelta(days=1))
    style = {"e": db_._e, "NAVY": db_.NAVY, "PINK": db_.PINK, "PURPLE": db_.PURPLE, "LINE": db_.LINE, "TINT1": db_.TINT1, "MUTED": db_.MUTED,
             "BODY": db_.BODY, "P": db_.P, "SMALL": db_.SMALL, "SANS": db_.SANS, "MONO": db_.MONO}
    html = "".join(html_deals(r, "https://app", style))
    assert "<b>Acme</b>" not in html and "&lt;b&gt;Acme&lt;/b&gt; &amp; co" in html
    assert all(s in html for s in ("New", "Discovery", "Validation")) and "without a rate" in html
    text = "\n".join(text_deals(r))
    assert "4 open" in text and "<" not in text.replace("<b>Acme</b>", "")


def test_baskets_count_this_week_against_the_last(conn):
    def sig(rule, days):
        ev = conn.execute("INSERT INTO events(event_key, event_type, summary, extraction_model_version) VALUES (%s,'programme_announced','x','t') RETURNING id", (uuid4().hex,)).fetchone()["id"]
        when = NOW - timedelta(days=days)
        conn.execute("INSERT INTO signals(event_id, rule_id, rule_version, strength, demand_tier, status, verification_status, effective_from, reason_code, created_at) "
                     "VALUES (%s,%s,'1',2,'D3','active','verified',%s,'test',%s)", (ev, rule, when, when))
    for rule, days in [("CAP-01", 1), ("CAP-02", 2), ("CAP-01", 9), ("COM-01", 3), ("PRG-01", 10), ("PRG-01", 11), ("NEG-01", 1), ("CAP-01", 30)]:
        sig(rule, days)
    conn.commit()
    bw = basket_week(conn, NOW)
    b = {x["basket"]: (x["companies"], x["companies_before"]) for x in bw["rows"]}
    assert b == {"Hiring capacity": (2, 1), "Business change": (1, 0), "Programme": (0, 2)}
    assert bw["rows"][0]["basket"] == "Hiring capacity" and bw["rows"][0]["explain"]
    # signals on only three of seven days: the collection, not the market, decides the count, so no change is shown and the email says why
    assert not bw["comparable"] and "collection was paused" in bw["why_not"]
    from ri.notify.brief_layout import baskets_html
    html = baskets_html(bw)
    assert "No change is shown" in html and "-2" not in html
    assert "+1" in baskets_html({**bw, "comparable": True, "why_not": None})


def test_a_bulk_scan_week_is_not_compared(conn):
    from ri.notify.deals_recap import _week_check
    start = NOW - timedelta(days=7)
    even = {(start + timedelta(days=i)).date(): 10 for i in range(7)}
    assert _week_check(even, start) is None
    lump = {**even, (start + timedelta(days=3)).date(): 500}
    assert "one bulk scan" in _week_check(lump, start)


def test_the_email_carries_both_sections_and_a_broken_one_is_left_out(conn, monkeypatch):
    from test_r54_gmail import mk_user
    _pipeline(conn)
    uid = mk_user(conn)
    conn.execute("UPDATE users SET pipedrive_user_id=5 WHERE id=%s", (uid,))
    conn.commit()
    user = conn.execute("SELECT * FROM users WHERE id=%s", (uid,)).fetchone()
    d = db_.compose(conn, S, user, now=NOW)
    assert d["deals"] and d["deals"]["open"] == 4
    out = db_.render(d, "https://app")
    assert "Your deals" in out["html"] and "YOUR DEALS" in out["text"]
    monkeypatch.setattr("ri.notify.deals_recap.deal_recap", lambda *a, **k: 1 / 0)
    d2 = db_.compose(conn, S, user, now=NOW)
    assert d2["deals"] is None and "Your deals" not in db_.render(d2, "https://app")["html"]


def test_competitors_and_market_ranks_rivals_compares_themes_and_escapes(conn, monkeypatch):
    from ri import market_pulse as mp
    from ri.access import Principal
    from ri.notify import market_review as mr

    def mv(firm, key, days, kind, head, impact=2):
        return {"competitor_key": key, "name": firm, "origin": "PL", "n": 100, "pl": True, "happened_on": (NOW - timedelta(days=days)).date().isoformat(),
                "move_type": kind, "headline": head, "so_what": None, "source_url": f"https://{key}.example/news", "impact": impact}
    moves = [mv("STX <Next>", "stx", 2, "offer", "Launches an AI <b>delivery</b> offer"), mv("STX <Next>", "stx", 10, "market", "Opens Nordics"),
             mv("10Clouds", "tc", 5, "hiring", "Hires a CTO"), mv("Netguru", "ng", 40, "offer", "Older offer"), mv("Netguru", "ng", 45, "offer", "Older still")]
    monkeypatch.setattr(mp, "recent_moves", lambda conn, now: moves)
    monkeypatch.setattr(mp, "demand", lambda conn, p, now: {"days": 90, "regions": [{"key": "UK", "label": "UK", "now": 40, "before": 30, "pct": 33},
                                                                                     {"key": "PL", "label": "Poland", "now": 0, "before": 0, "pct": None}]})
    monkeypatch.setattr(mp, "job_market", lambda conn, now: {"offers": 12345, "change_4w": -4.2})
    p = Principal("u", "a@x", "admin", "", None, frozenset({"competitors.read", "accounts.read"}))
    r = mr.review(conn, p, NOW)
    assert [a["firm"] for a in r["active"]] == ["STX <Next>", "10Clouds"] and r["active"][0]["moves"] == 2
    assert (r["moves_now"], r["moves_before"]) == (3, 2)
    offer = next(t for t in r["themes"] if t["key"] == "offer")
    assert (offer["now"], offer["before"]) == (1, 2)
    assert [x["label"] for x in r["demand"]] == ["UK"]                       # a region with nothing either side is not listed
    style = {"e": db_._e, "NAVY": db_.NAVY, "PINK": db_.PINK, "PURPLE": db_.PURPLE, "TINT1": db_.TINT1, "MUTED": db_.MUTED, "BODY": db_.BODY,
             "P": db_.P, "SMALL": db_.SMALL, "SANS": db_.SANS, "MONO": db_.MONO}
    html = "".join(mr.html(r, "https://app", style))
    assert "STX &lt;Next&gt;" in html and "<b>delivery</b>" not in html and "+33%" in html and "12,345 active offers" in html
    assert "COMPETITORS AND MARKET" in "\n".join(mr.text(r))
    # without the competitor permission, no rival is named
    seller = Principal("u", "a@x", "bdm", "", None, frozenset({"accounts.read"}))
    assert "active" not in mr.review(conn, seller, NOW)


def test_the_email_has_the_competitors_and_market_card_and_survives_its_failure(conn, monkeypatch):
    from test_r54_gmail import mk_user

    from ri import market_pulse as mp
    uid = mk_user(conn)
    conn.execute("UPDATE users SET role='admin' WHERE id=%s", (uid,))
    conn.commit()
    user = conn.execute("SELECT * FROM users WHERE id=%s", (uid,)).fetchone()
    monkeypatch.setattr(mp, "job_market", lambda conn, now: {"offers": 9000, "change_4w": 3})
    d = db_.compose(conn, S, user, now=NOW)
    assert d["market"] and "The market" in db_.render(d, "https://app")["html"] and "Hiring market in Poland" in db_.render(d, "https://app")["html"]
    monkeypatch.setattr(mp, "job_market", lambda conn, now: 1 / 0)
    d2 = db_.compose(conn, S, user, now=NOW)
    assert d2["market"] is None and "Good morning" in db_.render(d2, "https://app")["html"]


def test_a_malformed_link_is_skipped_not_fatal():
    from ri.sources.account_scan import parses
    from ri.sources.page_items import _parses
    assert not parses("http://[broken/path") and not _parses("https://[::1")
    assert parses("https://bank.example/careers") and parses("/news")


def test_every_new_section_names_its_source_and_the_email_says_how_to_read_it(conn):
    _pipeline(conn)
    from test_r54_gmail import mk_user
    uid = mk_user(conn)
    conn.execute("UPDATE users SET pipedrive_user_id=5 WHERE id=%s", (uid,))
    conn.execute("UPDATE crm_deals SET synced_at=%s", (NOW,))
    conn.commit()
    user = conn.execute("SELECT * FROM users WHERE id=%s", (uid,)).fetchone()
    d = db_.compose(conn, S, user, now=NOW)
    d["baskets"] = {"rows": [{"basket": "Hiring capacity", "explain": "", "companies": 3, "companies_before": 1, "signals": 4, "signals_before": 1}],
                    "comparable": True, "why_not": None, "window": (NOW - timedelta(days=7), NOW), "before": (NOW - timedelta(days=14), NOW - timedelta(days=7))}
    out = db_.render(d, "https://app")
    assert "Pipedrive, the pipeline the Forecast reads, last synced 18 Dec 07:00 UTC" in out["html"]
    assert out["html"].count("Source:</b>") >= 2 and "How to read this email:" in out["html"]
    assert "Source: Pipedrive" in out["text"] and "How to read this email:" in out["text"]


def test_market_now_points_carry_their_source(conn, monkeypatch):
    from ri import market_now as mn
    from ri.access import Principal
    monkeypatch.setattr(mn, "history", lambda conn: NOW - timedelta(days=25))
    ev = conn.execute("INSERT INTO events(event_key, event_type, summary, extraction_model_version, proven, first_observed_at) VALUES (%s,'engineering_job_opened','x','t',true,%s) RETURNING id",
                      (uuid4().hex, NOW - timedelta(days=2))).fetchone()["id"]
    org = conn.execute("INSERT INTO organizations(display_name, country_code) VALUES ('Src Co','GB') RETURNING id").fetchone()["id"]
    conn.execute("INSERT INTO signals(event_id, rule_id, rule_version, organization_id, strength, demand_tier, status, verification_status, effective_from, reason_code, created_at) "
                 "VALUES (%s,'CAP-01','1',%s,2,'D3','active','verified',%s,'test',%s)", (ev, org, NOW - timedelta(days=2), NOW - timedelta(days=2)))
    conn.commit()
    r = mn.build(conn, Principal("u", "a@x", "admin", "", None, frozenset({"accounts.read", "competitors.read"})), NOW)
    assert r["picture"] and all(x["source"]["t"] == mn.AREA_SOURCE[x["area"]] for x in r["picture"] + r["patterns"])


def _link_and_signal(conn, deal_id, name, rule="CAP-01", tier="S2", hours=5):
    org = conn.execute("INSERT INTO organizations(display_name, country_code) VALUES (%s,'GB') RETURNING id", (name,)).fetchone()["id"]
    conn.execute("INSERT INTO crm_organizations(crm_id, organization_id, name, link_status) VALUES (%s,%s,%s,'linked')", (900 + deal_id, org, name))
    conn.execute("UPDATE crm_deals SET crm_org_id=%s WHERE crm_id=%s", (900 + deal_id, deal_id))
    src = f"test-{tier}-{uuid4().hex[:4]}"
    conn.execute("INSERT INTO sources(source_id, display_name, source_tier, source_type, source_family, provider, collection_method) "
                 "VALUES (%s,%s,%s,'test','test','test','test') ON CONFLICT DO NOTHING", (src, src, tier))
    doc = conn.execute("INSERT INTO source_documents(source_id, external_id, version_key, fetched_at, title, canonical_url) VALUES (%s,%s,'v1',now(),'t',%s) RETURNING id",
                       (src, uuid4().hex, f"https://{name.lower().replace(' ', '')}.example/careers")).fetchone()["id"]
    when = NOW - timedelta(hours=hours)
    ev = conn.execute("INSERT INTO events(event_key, event_type, summary, extraction_model_version, proven, first_observed_at, origin_document_id) "
                      "VALUES (%s,'engineering_job_opened','Four backend roles open for the payments platform','t',true,%s,%s) RETURNING id",
                      (uuid4().hex, when, doc)).fetchone()["id"]
    conn.execute("INSERT INTO signals(event_id, rule_id, rule_version, organization_id, strength, demand_tier, status, verification_status, effective_from, "
                 "reason_code, created_at, independent_origin_groups) VALUES (%s,%s,'1',%s,2,'D3','active','verified',%s,'test',%s,'{g1}')", (ev, rule, org, when, when))
    return org


def test_exceptions_first_news_at_deals_and_the_thirty_second_summary(conn):
    from ri.notify.deals_recap import confidence, deal_news
    _pipeline(conn)
    # Acme (1) has a call booked tomorrow; Birch (2) and Cedar (3) have nothing booked; Delta (4) only a done task
    conn.execute("INSERT INTO crm_activities(crm_id, crm_deal_id, type, subject, done, due_at) VALUES (1,1,'call','Next call',false,%s)", (NOW + timedelta(days=1),))
    conn.execute("INSERT INTO crm_activities(crm_id, crm_deal_id, type, subject, done, due_at) VALUES (2,4,'task','Old task',true,%s)", (NOW + timedelta(days=1),))
    _link_and_signal(conn, 2, "Birch Bank")
    conn.commit()
    r = deal_recap(conn, S, 5, NOW, NOW - timedelta(days=1))
    assert {x["title"] for x in r["no_next_step"]} == {"Birch data team", "Cedar QA", "Delta payments"} and r["no_next_total"] == 3
    assert r["unlinked"] == 3                                               # only Birch is linked to a company
    news = deal_news(conn, S, 5, NOW, 1)
    assert [n["company"] for n in news] == ["Birch Bank"] and news[0]["deal"] == "Birch data team" and news[0]["basket"] == "Hiring capacity"
    assert news[0]["tier"] == "S2" and confidence("S2", 1) == "The company's own site; quote checked on the page"
    assert news[0]["url"] == "https://birchbank.example/careers" and "hiring" in news[0]["why"].lower()
    assert deal_news(conn, S, 9, NOW, 1) == []                              # another seller's deals: not theirs
    from test_r54_gmail import mk_user
    uid = mk_user(conn)
    conn.execute("UPDATE users SET pipedrive_user_id=5 WHERE id=%s", (uid,))
    conn.commit()
    user = conn.execute("SELECT * FROM users WHERE id=%s", (uid,)).fetchone()
    d = db_.compose(conn, S, user, now=NOW)
    lines = db_.bluf(d)
    assert "3 of your open deals have no next step booked." in lines and any(x.startswith("News at your deals: Birch Bank") for x in lines)
    assert "Won: Echo platform." in lines
    out = db_.render(d, "https://app")
    html = out["html"]
    assert html.index("Today in 30 seconds") < html.index("Your deals") < html.index("News at your open deals")
    assert "no next step booked in Pipedrive" in html and "Why it matters:" in html and "The company&#x27;s own site" in html
    assert "TODAY IN 30 SECONDS" in out["text"] and "NEWS AT YOUR OPEN DEALS" in out["text"]
