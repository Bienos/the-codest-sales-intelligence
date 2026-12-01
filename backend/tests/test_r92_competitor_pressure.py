"""1 Dec 2026: Competitors, "Pressure". Each rival's pressure (0-100) comes only from its confirmed, sourced trouble moves of the last 180 days,
weighted by kind, impact, grade and recency; it is crossed with the clients it names in its case studies that are on our list, and how many
of those show a buying signal of their own. Only the reader's accounts are counted or named. Names are invented."""
from datetime import date, datetime, timedelta, timezone

from test_r11_hunters import _org, _signal
from test_r65_competitors import api  # noqa: F401  (pytest fixture)

from ri import competitor_pressure as cp
from ri import competitor_trouble as tr

TODAY = date(2026, 12, 1)


def _m(headline, day, kind="leadership", impact=3, grade="official", i=0):
    return {"id": f"m{i}-{headline[:6]}", "happened_on": day, "move_type": kind, "headline": headline, "source_url": "https://x.invalid/" + str(i),
            "grade": grade, "impact": impact}


def test_trouble_kinds_include_delivery_failures_and_mergers_and_routine_moves_are_not_pressure():
    assert cp.pressure_kind("hiring", "Announces 200 redundancies in Poland") == ("cuts", 35)
    assert cp.pressure_kind("leadership", "Investigation into agreements; figures restated") == ("distress", 40)
    assert cp.pressure_kind("results", "FY2025 revenue flat; EBITDA down 21% and a pre-tax loss") == ("distress", 30)
    assert cp.pressure_kind("leadership", "Interim CEO replaces founder-CEO") == ("leadership", 25)
    assert cp.pressure_kind("client", "Loses its largest client, a UK insurer") == ("delivery", 30)
    assert cp.pressure_kind("client", "Bank terminates the contract with the firm after a failed migration") == ("delivery", 30)
    assert cp.pressure_kind("ma_sold", "Acquired by a US integrator") == ("ownership", 25)
    assert cp.pressure_kind("capital", "Merges with a Baltic rival") == ("ownership", 25)
    assert cp.pressure_kind("ma_buy", "Takes a majority stake in an Estonian firm") == ("ownership", 12.5)
    assert cp.pressure_kind("leadership", "Robert Scholz becomes CEO") is None
    # "Joins the ... partner network" is a partnership, not an ownership change (the old pattern matched it case-insensitively)
    assert cp.pressure_kind("partner", "Joins the Claude Partner Network at Select status") is None
    assert tr.trouble_kind("partner", "Joins the Mastercard Start Path programme") is None
    assert tr.trouble_kind("ma_sold", "Joins Accenture") == "ownership"


def test_score_weighs_kind_impact_grade_and_recency_counts_a_kind_once_in_full_and_ignores_old_or_vague_dates():
    s, parts, ev, other = cp.score_moves([_m("Announces 200 redundancies", "2026-12-01", "hiring")], TODAY)
    assert s == 35 and parts == [{"kind": "cuts", "points": 35.0, "moves": 1}] and ev[0]["points"] == 35.0 and other == 0
    # a reported, medium-impact layoff 90 days old: 35 x 0.8 x 0.85 x 0.625
    s, _, ev, _ = cp.score_moves([_m("Announces 200 redundancies", "2026-09-02", "hiring", impact=2, grade="reported")], TODAY)
    assert ev[0]["points"] == 14.9 and s == 15
    # three articles on cuts: the second counts half, the third a quarter
    s, parts, _, _ = cp.score_moves([_m("Layoffs announced", "2026-12-01", "hiring", i=1), _m("Restructuring of the UK office", "2026-12-01", "hiring", i=2),
                                     _m("Job cuts in Kraków", "2026-12-01", "hiring", i=3)], TODAY)
    assert parts[0]["points"] == 61.3 and parts[0]["moves"] == 3 and s == 61
    # capped at 100
    many = [_m(h, "2026-11-30", t, i=n) for n, (h, t) in enumerate([("Layoffs announced", "hiring"), ("Investigation opened; results restated", "leadership"),
                                                                     ("Interim CEO appointed", "leadership"), ("Loses its largest client", "client"),
                                                                     ("Acquired by a rival", "ma_sold"), ("Profit warning issued", "results")])]
    assert cp.score_moves(many, TODAY)[0] == 100
    # not counted: older than 180 days, a year only, a date in the future; a non-trouble move is "other"
    s, parts, ev, other = cp.score_moves([_m("Layoffs announced", "2026-05-01", "hiring"), _m("Layoffs announced", "2026", "hiring", i=1),
                                          _m("Layoffs announced", "2026-12-20", "hiring", i=2), _m("Launches an AI framework", "2026-11-01", "offer", i=3)], TODAY)
    assert (s, parts, ev, other) == (0, [], [], 1)
    assert cp.quadrant(35, 2) == "call" and cp.quadrant(35, 0) == "watch" and cp.quadrant(10, 1) == "steady" and cp.quadrant(0, 0) == "quiet"


def _case(conn, key, org, url):
    conn.execute("insert into competitor_cases(competitor_key, url, url_hash, status, client_name, organization_id, year, finance) "
                 "values (%s,%s,md5(%s),'read','x',%s,2025,true)", (key, url, url, org))


def _move(conn, key, headline, days_ago, move_type="hiring", status="confirmed", grade="official", impact=3):
    day = (datetime.now(timezone.utc).date() - timedelta(days=days_ago)).isoformat()
    conn.execute("insert into competitor_moves(competitor_key, happened_on, move_type, headline, source_url, grade, impact, status, added_by, so_what) "
                 "values (%s,%s,%s,%s,%s,%s,%s,%s,'test','Their clients may want a second supplier.')",
                 (key, day, move_type, headline, f"https://{key}.invalid/{abs(hash(headline))}", grade, impact, status))
    return day


def test_api_pressure_crosses_trouble_with_the_readers_clients_and_their_own_signals(conn, api):  # noqa: F811
    c, h = api
    ids = {r["display_name"]: str(r["id"]) for r in conn.execute("select id, display_name from organizations")}
    kestrel, other = ids["Kestrel Bank"], ids["Other Bank"]                          # Kestrel is the bdm's; Other Bank belongs to another seller
    quiet = _org(conn, "Quiet Mutual", "GB", "Insurance", 900, "quiet.example")      # no owner: open to every seller
    _case(conn, "software-mind", kestrel, "https://softwaremind.com/case/kestrel")
    _case(conn, "software-mind", other, "https://softwaremind.com/case/other")
    _case(conn, "software-mind", quiet, "https://softwaremind.com/case/quiet")
    _case(conn, "netguru", kestrel, "https://netguru.com/case/kestrel")
    _signal(conn, kestrel, "COM-01")                                                 # the client's own buying signal
    _signal(conn, other, "PRG-06")
    _signal(conn, quiet, "SRC-08")                                                   # the rival's case study: never the client's own signal
    day = _move(conn, "software-mind", "Announces 120 redundancies in its UK office", 2)
    _move(conn, "software-mind", "Interim CEO appointed", 1, move_type="leadership", status="candidate")      # not reviewed: not pressure
    conn.commit()

    d = c.get("/api/competitors/pressure", headers=h("admin")).json()
    by = {i["key"]: i for i in d["items"]}
    sm, ng = by["software-mind"], by["netguru"]
    assert sm["score"] >= d["high"] == cp.HIGH and sm["level"] == "high" and sm["quadrant"] == "call"
    assert [p["kind"] for p in sm["parts"]] == ["cuts"] and sm["parts"][0]["label"] == "Layoffs or restructuring"
    e = sm["evidence"][0]
    assert (e["date"], e["kind"], e["grade"], e["impact"]) == (day, "cuts", "official", 3) and e["source"].startswith("https://software-mind.invalid/")
    assert len(sm["evidence"]) == 1                                                  # the candidate move is not counted
    assert (sm["clients"], sm["with_signal"]) == (3, 2)
    assert {t["name"] for t in sm["top_clients"]} == {"Kestrel Bank", "Other Bank"} and all(t["signal"]["rule_id"] in ("COM-01", "PRG-06") for t in sm["top_clients"])
    assert sm["reason"].startswith("Layoffs or restructuring (") and "2 of 3 named clients on our list show a buying signal of their own" in sm["reason"]
    # netguru: a client with a signal, no trouble recorded (a routine new CEO is not trouble)
    assert ng["score"] == 0 and ng["evidence"] == [] and ng["level"] == "none" and ng["quadrant"] == "steady"
    assert ng["reason"].startswith("No trouble recorded in 180 days") and (ng["clients"], ng["with_signal"]) == (1, 1)
    # a firm with no client of ours and no trouble is left out; the order puts "worth a call" first
    assert "sii" not in by and d["items"][0]["key"] == "software-mind" and d["items"][0]["rank"] == 1
    assert d["counts"]["call"] >= 1 and d["window_days"] == 180

    # a seller sees only their own and open accounts: Other Bank is neither counted nor named
    mine = {i["key"]: i for i in c.get("/api/competitors/pressure", headers=h("bdm")).json()["items"]}
    assert (mine["software-mind"]["clients"], mine["software-mind"]["with_signal"]) == (2, 1)
    assert [t["name"] for t in mine["software-mind"]["top_clients"]] == ["Kestrel Bank"]
    # marketing may read competitors but sees no accounts: the rival's trouble only
    mk = {i["key"]: i for i in c.get("/api/competitors/pressure", headers=h("mkt")).json()["items"]}
    assert mk["software-mind"]["clients"] == 0 and mk["software-mind"]["quadrant"] == "watch" and "netguru" not in mk
    # Polish labels and reason
    pl = {i["key"]: i for i in c.get("/api/competitors/pressure?lang=pl", headers=h("admin")).json()["items"]}
    assert pl["software-mind"]["parts"][0]["label"] == "Zwolnienia lub restrukturyzacja" and pl["netguru"]["reason"].startswith("Brak zapisanych kłopotów")
    assert c.get("/api/competitors/pressure", headers=h("comp")).status_code == 403
    assert c.get("/api/competitors/pressure?lang=de", headers=h("admin")).status_code == 422
