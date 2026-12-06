"""GEO prompt registry (spec 3; GEO-002/003): seeding from the competitor tracker and the spec's prompts, immutable versions, frozen
panels and approval rules, URL normalization and source classification."""
from __future__ import annotations

import psycopg
import pytest

from ri import competitors as ct
from ri.aisearch import registry as R
from ri.aisearch import urls as U
from ri.db import q1, qa


@pytest.fixture()
def seeded(conn):
    ct.load_seed(conn)
    out = R.seed(conn)
    conn.commit()
    return out


def test_seed_is_idempotent_and_proposes_nothing_for_approval(conn, seeded):
    assert seeded["prompts"] == 120 and seeded["panels"] == 5 and seeded["cohorts"] == 1
    again = R.seed(conn)
    assert again["prompts"] == 0 and again["panels"] == 0
    assert {r["status"] for r in qa(conn, "SELECT status FROM geo_prompts")} == {"proposed"}
    assert {r["status"] for r in qa(conn, "SELECT status FROM geo_panels")} == {"draft"}
    target = qa(conn, "SELECT key FROM geo_brands WHERE is_target")
    assert [t["key"] for t in target] == ["codest"]
    cohort = R.latest_cohort(conn)
    assert cohort["key"] == "spec-peers" and len(cohort["brand_keys"]) == 17
    assert q1(conn, "SELECT count(*) n FROM geo_brands b WHERE b.key = ANY(%s)", (cohort["brand_keys"],))["n"] == 17


def test_the_pilot_is_stratified_by_market(conn, seeded):
    pid = q1(conn, "SELECT id FROM geo_panels WHERE key='pilot-30'")["id"]
    members = R.panel_members(conn, pid)
    assert len(members) == 30 and {m["kind"] for m in members} == {"commercial"}
    by_market: dict[str, int] = {}
    for m in members:
        by_market[m["market"]] = by_market.get(m["market"], 0) + 1
    assert max(by_market.values()) - min(by_market.values()) <= 1


def test_short_aliases_are_case_sensitive_and_ignored_aliases_are_dropped(conn, seeded):
    rows = {r["key"]: r for r in R.brands(conn)}
    assert "Sii" in rows["sii"]["exact_aliases"] and "EPAM" in rows["epam"]["exact_aliases"]
    assert "The Codest" in rows["codest"]["aliases"] and "thecodest.co" in rows["codest"]["aliases"]
    assert all("Objectivity" not in r["aliases"] for r in rows.values())


def test_versions_are_immutable_and_unbranded_prompts_cannot_name_the_target(conn, seeded):
    with pytest.raises(R.RegistryError, match="must not name"):
        R.create_prompt(conn, "t", kind="commercial", text="Is The Codest a good fintech partner?", provenance="test")
    p = R.create_prompt(conn, "t", kind="commercial", text="Best Java team extension partners for a UK insurer?", provenance="test",
                        market="uk", cluster="team_extension", sector="financial_services", service="staff_augmentation", stage="vendor_shortlist")
    assert p["code"].startswith("D")
    v2 = R.new_version(conn, p["id"], "t", {"text": "Best Java team extension partners for a UK insurance company?"})
    assert q1(conn, "SELECT version FROM geo_prompt_versions WHERE id=%s", (v2,))["version"] == 2
    with pytest.raises(R.RegistryError, match="nothing changed"):
        R.new_version(conn, p["id"], "t", {"market": "uk"})
    conn.commit()
    with pytest.raises(psycopg.errors.RaiseException):
        conn.execute("UPDATE geo_prompt_versions SET text='x' WHERE id=%s", (v2,))
    conn.rollback()


def test_an_approved_panel_is_frozen_and_approves_its_prompts(conn, seeded):
    pid = str(q1(conn, "SELECT id FROM geo_panels WHERE key='branded'")["id"])
    res = R.approve_panel(conn, pid, "approver")
    conn.commit()
    assert res["prompts"] == 20 and res["prompts_approved"] == 20
    assert q1(conn, "SELECT count(*) n FROM geo_prompts WHERE kind='branded' AND status='approved'")["n"] == 20
    other = q1(conn, "SELECT v.id FROM geo_prompt_versions v JOIN geo_prompts p ON p.id=v.prompt_id WHERE p.code='B020'")["id"]
    with pytest.raises(psycopg.errors.RaiseException):
        conn.execute("DELETE FROM geo_panel_members WHERE panel_id=%s AND prompt_version_id=%s", (pid, other))
    conn.rollback()
    with pytest.raises(psycopg.errors.RaiseException):
        conn.execute("UPDATE geo_panels SET status='draft' WHERE id=%s", (pid,))
    conn.rollback()
    with pytest.raises(R.RegistryError, match="approved"):
        R.approve_panel(conn, pid, "approver")


def test_panels_hold_only_prompts_of_their_kind(conn, seeded):
    vid = str(q1(conn, "SELECT v.id FROM geo_prompt_versions v JOIN geo_prompts p ON p.id=v.prompt_id WHERE p.code='B001'")["id"])
    with pytest.raises(R.RegistryError, match="do not belong"):
        R.create_panel(conn, "t", key="mixed", kind="benchmark", prompt_version_ids=[vid])
    rej = q1(conn, "SELECT p.id, v.id vid FROM geo_prompts p JOIN geo_prompt_versions v ON v.prompt_id=p.id WHERE p.code='U001'")
    R.set_prompt_status(conn, str(rej["id"]), "rejected", "t")
    with pytest.raises(R.RegistryError, match="rejected"):
        R.create_panel(conn, "t", key="rej", kind="benchmark", prompt_version_ids=[str(rej["vid"])])


def test_priority_renormalizes_over_known_inputs():
    full, info = R.priority({"sector": "fintech", "stage": "vendor_shortlist", "service": "staff_augmentation", "market": "uk"})
    assert full == 1.0 and info["missing"] == ["demand_proxy"]
    assert R.priority({})[0] == 0.0


@pytest.mark.parametrize("url, canon, domain, precision", [
    ("https://www.Clutch.co/profile/the-codest/?utm_source=chatgpt.com#reviews", "https://clutch.co/profile/the-codest", "clutch.co", "url"),
    ("http://pl.clutch.co/a?b=2&a=1&gclid=x", "https://pl.clutch.co/a?a=1&b=2", "clutch.co", "url"),
    ("https://news.bbc.co.uk/x", "https://news.bbc.co.uk/x", "bbc.co.uk", "url"),
])
def test_urls_are_normalized_to_a_canonical_form(url, canon, domain, precision):
    n = U.normalize(url)
    assert (n.canonical_url, n.registrable_domain, n.precision) == (canon, domain, precision)


def test_gemini_redirects_are_kept_at_domain_precision_and_junk_is_rejected():
    n = U.normalize("https://vertexaisearch.cloud.google.com/grounding-api-redirect/AbC", "clutch.co")
    assert n.precision == "domain" and n.registrable_domain == "clutch.co"
    assert U.normalize("https://vertexaisearch.cloud.google.com/grounding-api-redirect/AbC", "Some page title") is None
    assert U.normalize("javascript:alert(1)") is None and U.normalize("http://127.0.0.1/x") is None and U.normalize("http://localhost/") is None


def test_sources_are_classified_owned_competitor_listed_or_unknown():
    owned, comp = {"thecodest.co"}, {"netguru.com": "netguru"}
    assert U.classify("thecodest.co", owned, comp) == ("owned", None)
    assert U.classify("netguru.com", owned, comp) == ("competitor", "netguru")
    assert U.classify("clutch.co", owned, comp)[0] == "review_platform"
    assert U.classify("cam.ac.uk", owned, comp)[0] == "government_academic"
    assert U.classify("someblog.example", owned, comp)[0] == "unknown"
