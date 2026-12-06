"""Hiring signals from stored job ads: hard-to-fill roles (CAP-03, the daily lane), two roles in our stacks (CAP-04, a cluster that counts only
matching ads) and QA or reliability roles (CAP-06). Company names are invented; nothing here reads a job board."""
from datetime import datetime, timedelta, timezone

import pytest

from ri.db import q1, qa
from ri.events.structured import emit_job_event
from ri.ingest.process import finish_event
from ri.scheduler import run_maintenance
from ri.signals import hiring
from ri.signals.baseline import import_baseline
from ri.signals.persist import sync_rule_versions

NOW = datetime(2026, 11, 27, 9, 0, tzinfo=timezone.utc)


@pytest.fixture()
def org(conn):
    import_baseline(conn); sync_rule_versions(conn)
    oid = str(conn.execute("insert into organizations(display_name, country_code, segment, in_master_list) values ('Synthetic Fjord Bank','NO','Banking',true) returning id").fetchone()["id"])
    conn.commit()
    return oid


def ad(conn, org, job_id, title, *, posted_days=None, seen_days=1, first_days=None, open_status="open", closed_days=None, tech=(), etype="permanent"):
    posted = NOW - timedelta(days=posted_days) if posted_days is not None else None
    first = NOW - timedelta(days=first_days if first_days is not None else (posted_days if posted_days is not None else 1))
    closed = NOW - timedelta(days=closed_days) if closed_days is not None else None
    return str(conn.execute(
        "insert into job_postings(provider, board, job_id, organization_id, employer_name, title, employment_type, posted_at, open_status, closed_at, url, tech_keywords, "
        "first_seen_at, last_seen_at) values ('greenhouse','fjordbank',%s,%s,'Synthetic Fjord Bank',%s,%s,%s,%s,%s,%s,%s,%s,%s) returning id",
        (job_id, org, title, etype, posted, open_status, closed, f"https://boards.example.invalid/fjordbank/{job_id}", list(tech), first, NOW - timedelta(days=seen_days))).fetchone()["id"])


def signals(conn, rule):
    return qa(conn, "select s.*, e.attrs, e.summary from signals s join events e on e.id=s.event_id where s.rule_id=%s order by e.summary", (rule,))


# ---------------------------------------------------------------- CAP-03: hard-to-fill roles
def test_the_lane_turns_long_open_and_reposted_roles_into_signals_once(conn, org):
    ad(conn, org, "1", "Senior Java Engineer, Payments", posted_days=80, tech=["java"])                       # open 80 days: hard to fill
    ad(conn, org, "2", "Backend Engineer", posted_days=10)                                                     # new: not yet
    ad(conn, org, "3", "Senior Java Developer (m/w/d)", posted_days=120, open_status="closed", closed_days=20)  # the first ad, closed
    ad(conn, org, "4", "Senior Java-Developer (f/m/x)", posted_days=5)                                         # the same role posted again
    ad(conn, org, "5", "Platform Engineer", posted_days=90, seen_days=12)                                     # no longer listed
    ad(conn, org, "6", "Talent Pool Software Engineering", posted_days=200)                                   # always open by design
    ad(conn, org, "7", "HR Business Partner", posted_days=200)                                                 # not an engineering role
    ad(conn, org, "9", "Senior Java Engineer, Core", posted_days=900)                                         # open 2.5 years: a standing ad
    ad(conn, org, "10", "Data Engineer", posted_days=35)                                                     # over a month: they still need people
    ad(conn, org, "11", "Frontend Engineer", posted_days=25)                                                  # under a month: not yet
    conn.execute("insert into job_postings(provider, board, job_id, employer_name, title, posted_at, first_seen_at, last_seen_at) "
                 "values ('greenhouse','other','8','Unknown Co','Java Engineer',%s,%s,%s)", (NOW - timedelta(days=90), NOW - timedelta(days=90), NOW))   # no account
    conn.commit()

    out = hiring.emit_hard_to_fill(conn, NOW)
    conn.commit()
    assert out == {"hard_to_fill_events": 3, "hard_to_fill_signals": 2, "hard_to_fill_more": 0}
    got = {s["attrs"]["job_id"]: s for s in signals(conn, "CAP-03")}
    # ad 1 became hard to fill 50 days ago (the day it passed 30 days open): it has its event, but that is old news, not a signal now
    assert set(got) == {"4", "10"}
    old = q1(conn, "select event_at, pub_at, attrs, summary, verification_status, proven from events where event_type='job_hard_to_fill' and attrs->>'job_id'='1'")
    assert old["attrs"]["days_open"] == 80 and not old["attrs"]["reposted"] and old["summary"].endswith("still open after 80 days.")
    assert old["event_at"] == NOW - timedelta(days=50) and old["pub_at"] == NOW - timedelta(days=1)
    assert old["verification_status"] == "verified" and old["proven"]
    assert got["4"]["attrs"]["reposted"] and got["4"]["attrs"]["previous_closed_at"] and "posted again" in got["4"]["summary"]
    assert got["4"]["effective_from"] == NOW - timedelta(days=5)                           # a repost: from the day it was first seen
    assert got["10"]["effective_from"] == NOW - timedelta(days=5)                          # 35 days open: it passed 30 days five days ago
    assert got["10"]["expires_at"] == NOW + timedelta(days=25)
    assert got["10"]["demand_tier"] == "D3" and got["10"]["strength"] == 1
    a = got["10"]["attrs"]
    assert a["fit"]["service"] == "team_extension" and a["summary_pl"].endswith("otwarte od 35 dni.") and a["summary_pl_checked"]
    from ri.events.fit import pending
    assert pending(conn, 100) == [] or all(r["event_type"] != "job_hard_to_fill" for r in pending(conn, 100))     # no AI fit spend on these

    again = hiring.emit_hard_to_fill(conn, NOW + timedelta(days=1))
    assert again["hard_to_fill_events"] == 0 and len(signals(conn, "CAP-03")) == 2                        # one event per ad, ever


def test_a_role_is_dated_when_it_became_hard_to_fill_not_when_we_noticed():
    """The 30 Nov 2026 spike: a newly read job board brought hundreds of ads open for months, all dated the day of the check."""
    seen = datetime(2026, 9, 1, tzinfo=timezone.utc)
    assert hiring.became_hard_to_fill(seen - timedelta(days=10), seen, False) == seen + timedelta(days=20)    # posted before we first saw it
    assert hiring.became_hard_to_fill(None, seen, False) == seen + timedelta(days=30)                         # no posting date: from first seen
    assert hiring.became_hard_to_fill(seen + timedelta(days=3), seen, False) == seen + timedelta(days=30)     # a later "posted" never moves it on
    assert hiring.became_hard_to_fill(seen - timedelta(days=90), seen, True) == seen                           # a repost: the day we saw it


def test_the_migration_redates_old_signals_and_lets_them_lapse(conn, org):
    """0116 does to signals made before the fix what the lane now does: dated when the role became hard to fill, expired 30 days on."""
    from pathlib import Path
    from ri.events.store import store_event
    from ri.signals.engine import load_rules
    today = datetime.now(timezone.utc).replace(microsecond=0)
    made = {}
    for job, posted, first, reposted in (("old", 120, 120, False), ("fresh", 40, 40, False), ("again", 200, 3, True)):
        attrs = {"provider": "greenhouse", "board": "fjordbank", "job_id": job, "title": "Java Engineer", "reposted": reposted,
                 "posted_at": (today - timedelta(days=posted)).isoformat(), "first_seen_at": (today - timedelta(days=first)).isoformat()}
        eid, _ = store_event(conn, event_type="job_hard_to_fill", subject_name="Synthetic Fjord Bank", subject_org_id=org, summary=job, attrs=attrs,
                             key_parts=("greenhouse", "fjordbank", job, "m116"), event_at=today, pub_at=today, claim_ids=[], document_ids=[],
                             origin_group=f"official:{job}")
        made[job] = str(conn.execute(
            "insert into signals(event_id, rule_id, rule_version, organization_id, strength, demand_tier, verification_status, effective_from, expires_at, reason_code) "
            "values (%s,'CAP-03',%s,%s,1,'D3','verified',%s,%s,'hard_to_fill_role') returning id",
            (eid, next(r["version"] for r in load_rules() if r["id"] == "CAP-03"), org, today, today + timedelta(days=30))).fetchone()["id"])
    ahead = q1(conn, "select id from signals where id=%s", (made["fresh"],))["id"]
    conn.execute("update signals set rule_id='COM-02', effective_from=%s where id=%s", (today + timedelta(days=25), ahead))
    conn.commit()
    conn.execute(Path(__file__).resolve().parents[1].joinpath("migrations", "0116_cap03_dates_and_future_signals.sql").read_text())
    conn.commit()
    rows = {r["id"]: r for r in qa(conn, "select id::text, status, effective_from, expires_at from signals where id = any(%s::uuid[])", (list(made.values()),))}
    assert rows[made["old"]]["status"] == "expired" and rows[made["old"]]["effective_from"] == today - timedelta(days=90)
    assert rows[made["again"]]["status"] == "active" and rows[made["again"]]["effective_from"] == today - timedelta(days=3)
    assert rows[made["fresh"]]["effective_from"] <= datetime.now(timezone.utc)                           # never starts in the future
    assert q1(conn, "select count(*) n from audit_events where operation='signal_expired' and record_id=%s", (made["old"],))["n"] == 1


def test_customer_facing_and_off_market_roles_are_not_hard_to_fill(conn, org):
    """Hand-check of 5 Dec 2026: value, implementation and professional-services "engineers" are customer-facing work, and a role based only
    outside the UK, DACH, the Nordics, Poland, the rest of Europe and the US is not one we would fill. A US or remote role is kept."""
    where = {"1": "Oslo, Norway", "2": "London", "3": "United States", "4": "TCMi - Bengaluru", "5": "US - Seattle", "6": "Remote", "7": "Toronto"}
    ad(conn, org, "1", "Senior Java Engineer", posted_days=40)
    ad(conn, org, "2", "Lead Value Engineer", posted_days=40)
    ad(conn, org, "3", "Integration Engineer, Professional Services", posted_days=40)
    ad(conn, org, "4", "Site Reliability Engineer", posted_days=40)
    ad(conn, org, "5", "Staff Software Engineer", posted_days=40)
    ad(conn, org, "6", "Platform Engineer", posted_days=40)
    ad(conn, org, "7", "Backend / API Engineer", posted_days=40)
    for job_id, loc in where.items():
        conn.execute("update job_postings set location=%s where job_id=%s", (loc, job_id))
    conn.commit()
    hiring.emit_hard_to_fill(conn, NOW)
    got = {s["attrs"]["job_id"]: s["attrs"]["job_market"] for s in signals(conn, "CAP-03")}
    assert got == {"1": "core", "5": "secondary", "6": "unknown"}


def test_every_job_rule_and_the_lane_leave_out_the_same_titles_and_markets():
    from ri.signals.engine import load_rules
    job_rules = [r for r in load_rules() if set(r["required_event_types"]) & set(hiring.JOB_EVENT_TYPES)]
    assert {r["id"] for r in job_rules} == {"CAP-01", "CAP-02", "CAP-03", "CAP-04", "CAP-05", "CAP-06"}
    for rule in job_rules:
        words = {w for ex in rule["exclusions"] if ex.get("attr") == "title" for w in ex["contains_any"]}
        assert set(hiring.EARLY_CAREER) <= words, rule["id"]
        assert set(hiring.NOT_ENGINEERING) <= words, rule["id"]
        assert {"attr": "job_market", "eq": "other"} in rule["exclusions"], rule["id"]
        assert rule.get("recheck_older_versions") is True, rule["id"]      # signals made before these lists are judged again
    cap03 = next(r for r in job_rules if r["id"] == "CAP-03")
    assert set(hiring.TALENT_POOL) <= {w for ex in cap03["exclusions"] if ex.get("attr") == "title" for w in ex["contains_any"]}


def test_new_job_ads_store_their_market(conn, org):
    from ri.sources.jobs_market import PLACES_VERSION
    places = ("London", "Bengaluru, India", "Remote", "AU: New South Wales Remote Worker")
    rows = {loc: ad(conn, org, loc, "Senior Java Engineer", posted_days=3) for loc in places}
    for loc, rid in rows.items():
        conn.execute("update job_postings set location=%s where id=%s", (loc, rid))
    conn.commit()
    markets = {}
    for loc, rid in rows.items():
        eid = emit_job_event(conn, rid, "new", now=NOW)
        a = q1(conn, "select attrs from events where id=%s", (eid,))["attrs"]
        assert a["job_market_v"] == PLACES_VERSION                          # so a later correction of the place lists finds it
        markets[loc] = a["job_market"]
    assert markets == {"London": "core", "Bengaluru, India": "other", "Remote": "unknown", "AU: New South Wales Remote Worker": "other"}


def test_new_south_wales_is_australia_not_wales():
    """5 Dec 2026: an Australian ad ("AU: New South Wales Remote Worker") was read as one in the UK, because "Wales" is on the UK list."""
    from ri.geo import places_named
    from ri.sources.jobs_market import country_of, location_tier, markets_in
    for loc in ("AU: New South Wales Remote Worker", "Sydney, New South Wales, Australia", "North Sydney, NSW, Australia", "New South Wales"):
        assert location_tier(loc) == "other", loc
    assert markets_in("Sydney, New South Wales") == [] and country_of("Sydney, New South Wales") == "other"
    assert location_tier("Cardiff, Wales") == "core" and location_tier("Wales, United Kingdom") == "core" and markets_in("Swansea, Wales") == ["GB"]
    assert location_tier("London or Sydney, New South Wales") == "core"           # an ad that also names a market of ours counts as that market
    assert places_named("a bank in New South Wales") == {"AU"} and places_named("a building society in Wales") == {"GB"}


def test_a_closed_role_ends_its_hard_to_fill_signal(conn, org):
    rid = ad(conn, org, "1", "Senior Java Engineer", posted_days=45)
    conn.commit()
    hiring.emit_hard_to_fill(conn, NOW)
    assert [s["status"] for s in signals(conn, "CAP-03")] == ["active"]
    conn.execute("update job_postings set open_status='closed', closed_at=%s where id=%s", (NOW, rid))
    eid = emit_job_event(conn, rid, "closed", now=NOW)
    finish_event(conn, eid, now=NOW)
    conn.commit()
    assert [s["status"] for s in signals(conn, "CAP-03")] == ["expired"]


def test_the_scheduler_runs_it_as_a_daily_lane(conn, org):
    ad(conn, org, "1", "Senior Java Engineer", posted_days=70)
    conn.commit()
    run_maintenance(conn, NOW)
    lane = q1(conn, "select * from scheduler_lanes where lane='hard_to_fill_roles'")
    assert lane["last_error"] is None and lane["last_result"]["hard_to_fill_events"] == 1
    run_maintenance(conn, NOW + timedelta(hours=3))                       # daily: not again three hours later
    assert q1(conn, "select runs from scheduler_lanes where lane='hard_to_fill_roles'")["runs"] == 1


def test_titles_compare_without_gender_tags_punctuation_or_case():
    assert hiring.norm_title("Senior Java Developer (m/w/d)") == hiring.norm_title("senior java-developer (f/m/x)") == "senior java developer"
    assert hiring.norm_title("QA Engineer (all genders)") == "qa engineer"


# ---------------------------------------------------------------- CAP-04 and CAP-06 on new ads
def _open(conn, org, job_id, title, tech, *, days=3):
    rid = ad(conn, org, job_id, title, posted_days=days, tech=tech)
    eid = emit_job_event(conn, rid, "new", now=NOW)          # None when the title is not an engineering role
    out = finish_event(conn, eid, now=NOW) if eid else None
    conn.commit()
    return out


def test_two_roles_in_our_stacks_make_one_signal_and_other_stacks_do_not_count(conn, org):
    _open(conn, org, "1", ".NET Developer", [".net", "azure"])
    _open(conn, org, "2", "Java Developer", ["java"])
    assert signals(conn, "CAP-04") == []                                  # one role in our stacks; the .NET role does not count
    _open(conn, org, "3", "Python Data Engineer", ["python"])
    got = signals(conn, "CAP-04")
    assert len(got) == 1 and got[0]["attrs"]["job_id"] == "3" and got[0]["demand_tier"] == "D3" and got[0]["strength"] == 2
    _open(conn, org, "4", "React Frontend Engineer", ["react", "typescript"])
    assert len(signals(conn, "CAP-04")) == 1                              # fires once, on the ad that completes the pair


def test_qa_and_reliability_roles_make_a_quality_signal(conn, org):
    _open(conn, org, "1", "QA Automation Engineer (m/w/d)", ["playwright"])
    _open(conn, org, "2", "Penetration Tester", [])
    got = signals(conn, "CAP-06")
    assert [s["attrs"]["job_id"] for s in got] == ["1"]


def test_the_new_rules_count_for_the_qa_and_team_extension_fit():
    from ri.solutions import RULE_SERVICE
    assert RULE_SERVICE["CAP-06"]["qa"] == 1.0 and RULE_SERVICE["CAP-03"]["team_extension"] > 0.5 and RULE_SERVICE["CAP-04"]["team_extension"] == 1.0
