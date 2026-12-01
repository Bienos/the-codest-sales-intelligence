"""1 Dec 2026: free feeds for the ICP segments beyond financial services, a check by hand that re-reads every switched-on feed (no 60 cap),
and the freshness box listing the feeds of that check. No test touches the network; every company name below is invented."""
from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import urlparse

import pytest
import yaml

from ri.api import refresh as R
from ri.events import prefilter
from ri.events.triage import looks_relevant
from ri.icp import ICP_SEGMENTS
from ri.sources import autovalidate
from ri.sources.registry import seed_registry, with_segments
from test_r29_buying_signals import world  # noqa: F401  (the world fixture: companies, events, people and an app)
from test_r42_signals_refresh import _beat, _switch_on

RULES = Path(__file__).resolve().parents[1] / "rules"
# looked at on 1 Dec 2026 and NOT registered: robots.txt bars our reader, a 403 bot check, no feed, or no readable feed (see sources.yaml)
REFUSED_HOSTS = ("retailgazette.co.uk", "martechseries.com", "digitalhealth.net", "arcticstartup.com", "hrgrapevine.com", "tivi.fi", "coverager.com",
                 "recruiter.co.uk", "marketingweek.com", "retailtechnologyreview.com", "mobihealthnews.com", "healthcareitnews.com", "hrmagazine.co.uk",
                 "computerwoche.de", "computersweden.se", "cio.de")


def _rows() -> list[dict]:
    return yaml.safe_load((RULES / "sources.yaml").read_text(encoding="utf-8"))["sources"]


def _icp_feeds() -> list[dict]:
    return [s for s in _rows() if s.get("icp_segments")]


# ------------------------------------------------------------------------------------------------ the registry file
def test_the_new_feeds_cover_every_non_finance_segment_and_the_main_markets():
    feeds = _icp_feeds()
    assert len(feeds) >= 25
    by_seg = {seg: [s["source_id"] for s in feeds if seg in s["icp_segments"]] for seg in ICP_SEGMENTS}
    assert len(by_seg["commerce"]) >= 5 and len(by_seg["software"]) >= 5 and len(by_seg["specialist"]) >= 8
    countries = {c for s in feeds for c in s["countries"]}
    assert {"GB", "DE", "CH", "SE", "DK", "NO"} <= countries
    assert {"en", "de", "sv", "da", "no"} <= {lang for s in feeds for lang in s["languages"]}


def test_the_new_feeds_are_public_keyless_news_feeds_the_daily_test_can_switch_on():
    urls: dict[str, list[str]] = {}
    for s in _rows():
        if (s.get("config") or {}).get("url"):
            urls.setdefault(s["config"]["url"], []).append(s["source_id"])
    for s in _icp_feeds():
        sid = s["source_id"]
        assert set(s["icp_segments"]) <= set(ICP_SEGMENTS), sid
        # generic trade press: the free name check (prefilter, families attention/regulatory) decides which items the AI reads
        assert sid.startswith("attention-") and s["source_tier"] == "S4" and s["source_family"] == "attention" and s["source_type"] == "news"
        assert prefilter.is_generic(s["source_family"], s["collection_method"])
        assert s["collection_method"] == "feed" and "status" not in s and s.get("auth_mode", "none") == "none"
        assert s["retention_policy"] == "metadata_only" and "metadata + short excerpt only" in s["licence_notes"]
        assert s["poll_interval_s"] in (86400, 172800) and s["signal_rule_ids"] and s["countries"] and s["languages"]
        url = s["config"]["url"]
        host = urlparse(url).hostname or ""
        assert urlparse(url).scheme == "https" and (host == s["canonical_domain"] or host.endswith("." + s["canonical_domain"])), sid
        assert urls[url] == [sid], f"{url} is registered twice: {urls[url]}"
        assert "1 Dec 2026" in s["config"]["url_basis"] and not re.search(r"verify|terms vary|commercial|per-employer|per country", s["licence_notes"], re.I)
        pol = autovalidate.policy({"source_id": sid, "status": "pending_connector_validation", "collection_method": "feed", "auth_mode": "none",
                                   "licence_notes": s["licence_notes"], "config": s["config"]}, None)
        assert pol["eligible"] and pol["state"] == "testing", (sid, pol)


def test_nothing_that_was_checked_and_refused_is_registered():
    for s in _rows():
        hosts = [s.get("canonical_domain") or "", urlparse((s.get("config") or {}).get("url") or "").hostname or ""]
        assert not any(h == r or h.endswith("." + r) for h in hosts if h for r in REFUSED_HOSTS), s["source_id"]


def test_icp_segments_are_checked_and_kept_in_the_config():
    s = {"source_id": "attention-x", "config": {"url": "https://x.example/feed"}, "icp_segments": ["commerce", "software"]}
    assert with_segments(s)["config"] == {"url": "https://x.example/feed", "icp_segments": ["commerce", "software"]}
    assert with_segments({"source_id": "y", "config": {"url": "u"}}) == {"source_id": "y", "config": {"url": "u"}}       # optional
    for bad in (["retail"], [], "commerce"):
        with pytest.raises(ValueError, match="icp_segments"):
            with_segments({**s, "icp_segments": bad})


def test_seeding_registers_the_new_feeds_waiting_for_the_daily_test_with_their_segments(conn):
    seed_registry(conn)
    ids = [s["source_id"] for s in _icp_feeds()]
    rows = {r["source_id"]: r for r in conn.execute("select source_id, status, poll_interval_s, config from sources where source_id = any(%s)", (ids,)).fetchall()}
    assert set(rows) == set(ids)
    for sid, s in zip(ids, _icp_feeds(), strict=True):
        r = rows[sid]
        assert r["status"] == "pending_connector_validation" and r["poll_interval_s"] == 86400
        assert r["config"]["icp_segments"] == s["icp_segments"] and r["config"]["url"] == s["config"]["url"]
    # a database that already has a feed from before gets its segments on the next seed, its own settings untouched
    conn.execute("update sources set config = jsonb_build_object('url', config->>'url', 'operator_note', 'kept') where source_id=%s", (ids[0],))
    seed_registry(conn)
    cfg = conn.execute("select config from sources where source_id=%s", (ids[0],)).fetchone()["config"]
    assert cfg["operator_note"] == "kept" and cfg["icp_segments"] == _icp_feeds()[0]["icp_segments"]


# ------------------------------------------------------------------------------------------------ the free word checks
@pytest.mark.parametrize("title", [
    "Northwind Retail buys a headless commerce platform",
    "Online retailer Larkspur raises Series B to rebuild its marketplace",
    "HR software firm Quillfeather raises €30m",
    "Digital health provider Ostmark appoints new CTO",
    "Onlinehändler Blauwal sammelt 20 Mio. Euro ein",
    "Nätbutiken Fjällsko tar in 40 miljoner kronor",
    "IoT platform Tidewire selects cloud partner",
    "Adtech company Brightmoor acquires a measurement start-up",
])
def test_news_of_the_other_segments_passes_both_free_checks(title):
    assert looks_relevant(title, "") and prefilter.discovery_hit(title)


@pytest.mark.parametrize("title", [
    "Retail sales fell in November",                         # a sector word, no kind of news that becomes a signal
    "Black Friday: five lessons for marketplaces",
    "HR leaders worry about AI",
    "Cloud vendor expands into Asia",                        # neither
    "Local football club wins cup",
])
def test_sector_talk_without_a_signal_still_costs_nothing(title):
    assert not prefilter.discovery_hit(title)


def test_an_item_naming_no_account_and_no_signal_is_skipped_before_the_ai():
    index = prefilter.AccountIndex.from_names([("o1", "Larkspur Retail Group plc")])
    assert prefilter.check(index, "Larkspur Retail opens a store in Leeds", "") == "account:larkspur retail"
    assert prefilter.check(index, "E-commerce trends for 2027", "Shoppers moved online again this year.") is None
    assert prefilter.check(index, "Marketplace Kestrelmart raises Series A", "") == "discovery"


# ------------------------------------------------------------------------------------------------ "Refresh now": every eligible feed
@pytest.fixture()
def many(world, conn):
    """Every free signal source of the registry switched on (well over the old cap of 60), last read two hours ago; worker and scheduler alive."""
    rows = conn.execute("select source_id from sources where source_type = any(%s) and collection_method <> all(%s) and source_id !~ '(exa|apollo)'",
                        (list(R.SIGNAL_SOURCE_TYPES), list(R.NEVER_COLLECTION))).fetchall()
    ids = [r["source_id"] for r in rows]
    _switch_on(conn, ids, checked_minutes_ago=120)
    _switch_on(conn, ["discovery-exa", "regulator-fca", "verify-company-page"], checked_minutes_ago=600)      # never queued by the button
    _beat(conn, "worker")
    _beat(conn, "scheduler", 2)
    conn.commit()
    return {**world, "ids": [s["source_id"] for s in R.signal_sources(conn)]}


def test_refresh_queues_every_eligible_source_and_still_skips_recent_and_queued_ones(many, conn):
    c, h, ids = many["c"], many["h"], many["ids"]
    assert len(ids) > 100 and R.MAX_SOURCES >= 300 and R.MAX_SOURCES >= len(_rows()) + 100       # a safety cap far above the registry, not a limit
    recent, busy = ids[0], ids[1]
    conn.execute("update source_health set last_attempt_at = now() - interval '10 minutes' where source_id=%s", (recent,))
    from ri.jobs.queue import enqueue
    enqueue(conn, "source_run", {"source_id": busy}, idempotency_key=f"source_run:{busy}:sched", correlation_id="sched-1")
    conn.commit()

    r = c.post("/api/signals/refresh", headers=h("bdm"))
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["queued"] == len(ids) - 2 and body["skipped"] == {"recent": 1, "queued": 1, "limit": 0}
    queued = {row["sid"] for row in conn.execute("select payload->>'source_id' sid from jobs where correlation_id like 'signals-refresh:%%'").fetchall()}
    assert queued == set(ids) - {recent, busy}
    assert not queued & {"discovery-exa", "regulator-fca", "verify-company-page"}
    assert {row["kind"] for row in conn.execute("select distinct kind from jobs").fetchall()} == {"source_run"}
    m = body["freshness"]["manual"]
    assert m["running"] and m["jobs"] == len(ids) - 2 and len(m["feeds"]) == m["jobs"]

    # the guards are unchanged: a second press while it runs, then the cooldown once it is done
    assert c.post("/api/signals/refresh", headers=h("admin")).json()["code"] == "running"
    conn.execute("update jobs set status='completed' where correlation_id like 'signals-refresh:%%'")
    conn.commit()
    r = c.post("/api/signals/refresh", headers=h("admin"))
    assert r.status_code == 429 and r.json()["code"] == "cooldown"


def test_the_safety_cap_still_bounds_a_misconfiguration(many, monkeypatch):
    c, h, ids = many["c"], many["h"], many["ids"]
    monkeypatch.setattr(R, "MAX_SOURCES", 5)
    body = c.post("/api/signals/refresh", headers=h("bdm")).json()
    assert body["queued"] == 5 and body["skipped"]["limit"] == len(ids) - 5


def test_refresh_is_refused_while_the_worker_is_silent_and_starts_no_cooldown(many, conn):
    c, h = many["c"], many["h"]
    _beat(conn, "worker", 40)
    conn.commit()
    r = c.post("/api/signals/refresh", headers=h("bdm"))
    assert r.status_code == 409 and r.json()["code"] == "worker"
    assert conn.execute("select count(*) n from jobs").fetchone()["n"] == 0


# ------------------------------------------------------------------------------------------------ the freshness box: the feeds of a check
def test_freshness_lists_each_feed_of_the_check_with_its_state_and_what_it_brought(world, conn):
    c, h = world["c"], world["h"]
    picked = ["attention-diginomica", "attention-tamebay", "procurement-ted", "ats-greenhouse", "vendor-adyen-news", "blog-wise-engineering"]
    _switch_on(conn, picked, checked_minutes_ago=120)
    _beat(conn, "worker")
    _beat(conn, "scheduler", 2)
    conn.commit()
    assert c.post("/api/signals/refresh", headers=h("bdm")).json()["queued"] == 6

    def job(sid, **cols):
        sets = ", ".join(f"{k} = %({k})s" for k in cols)
        conn.execute(f"update jobs set {sets} where payload->>'source_id' = %(sid)s and correlation_id like 'signals-refresh:%%'", {**cols, "sid": sid})   # noqa: S608
    from ri.db import jb
    job("attention-diginomica", status="completed", result=jb({"run_id": "r1", "new": 3, "changed": 1, "unchanged": 6, "events_created": 2, "signals": 2}))
    job("attention-tamebay", status="completed", result=jb({"skipped": "source not active"}))
    job("procurement-ted", status="fetching")
    job("ats-greenhouse", status="permanent_failed", last_error_class="policy_block")
    job("vendor-adyen-news", status="retryable_failed")
    conn.commit()

    m = c.get("/api/signals/freshness", headers=h("bdm")).json()["manual"]
    assert m["running"] is True and m["jobs"] == 6 and m["done"] == 3 and m["failed"] == 1 and m["in_progress"] == 1
    feeds = {f["source_id"]: f for f in m["feeds"]}
    assert [f["group"] for f in m["feeds"]] == ["news", "news", "vendor", "tenders", "jobs", "blogs"]            # grouped, in the page's order
    assert feeds["attention-diginomica"] == {"source_id": "attention-diginomica", "name": "diginomica", "group": "news", "state": "done",
                                             "new": 3, "changed": 1, "signals": 2, "skipped": None, "error": None}
    assert feeds["attention-tamebay"]["state"] == "done" and feeds["attention-tamebay"]["skipped"] == "source not active" and feeds["attention-tamebay"]["new"] is None
    assert feeds["procurement-ted"]["state"] == "reading" and feeds["procurement-ted"]["new"] is None
    assert feeds["ats-greenhouse"]["state"] == "failed" and feeds["ats-greenhouse"]["error"] == "policy_block" and feeds["ats-greenhouse"]["group"] == "jobs"
    assert feeds["vendor-adyen-news"]["state"] == "waiting"                     # backing off before its retry
    assert feeds["blog-wise-engineering"]["state"] == "waiting" and feeds["blog-wise-engineering"]["group"] == "blogs"
    assert m["new"] == 3 and m["signals"] == 2



def test_an_old_check_is_only_counted_so_no_list_is_sent_with_every_poll(world, conn):
    """A check by hand older than GIVE_UP_HOURS (the audit trail is append-only, so the old check is written as it was)."""
    from ri.db import jb
    from ri.jobs.queue import enqueue
    c, h = world["c"], world["h"]
    ids = [str(enqueue(conn, "source_run", {"source_id": sid}, idempotency_key=f"source_run:{sid}:refresh:old", correlation_id="signals-refresh:old")[0])
           for sid in ("attention-diginomica", "attention-tamebay")]
    conn.execute("INSERT INTO audit_events(at, actor, operation, record_type, record_id, detail) VALUES (now() - interval '4 hours', 'x@x', %s, %s, %s, %s)",
                 (R.AUDIT_OP, R.AUDIT_TYPE, R.AUDIT_ID, jb({"correlation_id": "signals-refresh:old", "queued": 2, "job_ids": ids})))
    conn.commit()
    m = c.get("/api/signals/freshness", headers=h("bdm")).json()["manual"]
    assert m["running"] is False and m["feeds"] == [] and m["jobs"] == 2 and m["done"] == 0


def test_feed_states_follow_the_job_statuses():
    assert [R.feed_state(s) for s in ("scheduled", "retryable_failed", "claimed", "parsing", "completed", "permanent_failed", "cancelled")] == \
        ["waiting", "waiting", "reading", "reading", "done", "failed", "failed"]
