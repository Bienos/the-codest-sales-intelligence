"""Target-market rules apply consistently across the seller workspace.

Round 33 (owner feedback): listed companies and mutuals are fine like privately held ones (only state-owned companies and public bodies are
not targets), and a company whose country or headcount is missing is "still being filled in" (Exa looks it up) rather than dropped."""
from fastapi.testclient import TestClient
from test_r4_crm_notify import mk_user

from ri.api.app import create_app
from ri.api.auth import make_dev_token
from ri.config import Settings
from ri.db import Database, jb


def test_private_finance_target_and_workbook_leads(conn, db_url):
    email = "research@x"
    secret = "x" * 32
    mk_user(conn, email, "admin")
    records = [
        ("Example UK Bank", "GB", "Banking", 501, "private", "company"),
        ("Example Swiss Payments", "CH", "Payments", 2200, "private", "company"),
        ("Example Nordic Insurance", "SE", "Insurance", 700, "private", "company"),
        ("Example Polish Bank", "PL", "Banking", 800, "private", "company"),
        ("Example French Asset Manager", "FR", "Asset management", 600, "private", "company"),
        ("Example International Lender", "CA", "Lending", 2001, "private", "company"),
        ("Example Too Small UK Bank", "GB", "Banking", 500, "private", "company"),
        ("Example Too Small International Bank", "US", "Banking", 2000, "private", "company"),
        ("Example Listed Bank", "GB", "Banking", 6000, "listed", "company"),
        ("Example State-owned Bank", "DE", "Banking", 6000, "state_owned", "company"),
        ("Example Unknown Ownership Bank", "NO", "Banking", 6000, "unknown", "company"),
        ("Example Public Body", "PL", "Insurance", 6000, "private", "public_body"),
        ("ZUS Example", "PL", "Insurance", 6000, "private", "company"),
        ("Zakład Ubezpieczeń Społecznych", "PL", "Insurance", 6000, "private", "company"),
        ("Example Bank Software Vendor", "GB", "Banking software", 9000, "private", "company"),     # Financial Software: ICP 01 since 1 Dec 2026
        ("Example Retailer", "GB", "Retail", 9000, "private", "company"),                         # Digital Commerce: ICP 02
        ("Example Software House", "GB", "Software house / nearshore development", 900, "private", "company"),   # a seller, never a target
        ("Example Telecom", "GB", "Telecommunications", 9000, "private", "company"),             # outside the ICP map
        ("Example Unknown Location Bank", None, "Banking", 9000, "private", "company"),
        ("Example Unknown Size Bank", "GB", "Banking", None, "private", "company"),
    ]
    ids = {}
    for index, (name, country, segment, headcount, owner, kind) in enumerate(records, 1):
        org = conn.execute(
            "INSERT INTO organizations(display_name, country_code, segment, employees_estimate, company_ownership, "
            "entity_type, company_profile_source_url, in_master_list) VALUES (%s,%s,%s,%s,%s,%s,%s,true) RETURNING id",
            (name, country, segment, headcount, owner, kind, "https://example.com/company" if owner != "unknown" else None),
        ).fetchone()["id"]
        ids[name] = str(org)
        link = conn.execute(
            "INSERT INTO account_source_links(organization_id, source_system, source_file_id, sheet_id, sheet_title, "
            "row_identity, row_number, imported_hash, raw_company_name, observed_at) "
            "VALUES (%s,'google_sheets','workbook','sheet','Shortlist',%s,%s,'hash',%s,now()) RETURNING id",
            (org, str(index), index, name),
        ).fetchone()["id"]
        conn.execute(
            "INSERT INTO legacy_account_research(organization_id, source_link_id, kind, original, observed_at) "
            "VALUES (%s,%s,'priority_outreach',%s,now())",
            (org, link, jb({"Strongest buying signal": "Replacing its payments platform",
                           "Primary source URL": f"https://example.com/news/{index}"})),
        )
    conn.commit()
    settings = Settings(env="development", auth_mode="dev", dev_auth_secret=secret, database_url=db_url)
    headers = {"Authorization": f"Bearer {make_dev_token(secret, email)}"}
    db = Database(db_url)
    try:
        with TestClient(create_app(settings, db=db), headers=headers) as client:
            # listed is fine since round 33; every segment of the ICP map since 1 Dec 2026 (financial software, digital commerce)
            expected = {record[0] for record in records[:6]} | {"Example Listed Bank", "Example Bank Software Vendor", "Example Retailer"}
            response = client.get("/api/leads?scope=target")
            assert response.status_code == 200
            assert {r["name"] for r in response.json()["items"]} == expected
            assert response.json()["facets"]["region"] == {**dict.fromkeys(["dach", "nordics", "poland", "europe", "international"], 1), "uk": 4}
            assert response.json()["facets"]["icp_segment"] == {"fs": 7, "banks": 1, "commerce": 1}
            # one list, three states: the switch counts each of them for the same filters
            filling = {"Example Unknown Ownership Bank", "Example Unknown Location Bank", "Example Unknown Size Bank"}
            assert response.json()["counts"] == {"target": 9, "review": len(filling), "other": 5}
            # the ICP segment filter, and the older finance focus (Financial Services and the strategic banks)
            by_icp = lambda seg: {r["name"] for r in client.get(f"/api/leads?scope=target&icp_segment={seg}").json()["items"]}      # noqa: E731
            assert by_icp("commerce") == {"Example Retailer"} and by_icp("banks") == {"Example Listed Bank"}
            assert by_icp("icp") == expected and by_icp("software") == set()
            assert "Example Bank Software Vendor" in by_icp("fs")
            assert {r["name"] for r in client.get("/api/leads?scope=target&focus=finance").json()["items"]} == expected - {"Example Retailer"}
            retailer = next(r for r in response.json()["items"] if r["name"] == "Example Retailer")
            assert (retailer["icp_segment"], retailer["icp_sector"], retailer["icp_fit"]) == ("commerce", "ecommerce", "med")
            page = client.get(f"/api/accounts/{ids['Example Retailer']}").json()["icp"]
            assert (page["segment"], page["segment_number"], page["sector"], page["hypothesis"], page["market"]) == ("commerce", "02", "ecommerce", True, "core")
            assert client.get(f"/api/accounts/{ids['Example Listed Bank']}").json()["icp"]["sector"] == "uk_banks"
            assert [r["name"] for r in client.get("/api/leads?scope=target&region=international").json()["items"]] == ["Example International Lender"]
            export = client.get("/api/leads.csv?scope=target&q=Swiss%20payments").text
            assert "Example Swiss Payments" in export
            assert "Example UK Bank" not in export
            leads = client.get("/api/prospects?target=true&lane=shortlist&region=dach&q=payments%20platform")
            assert leads.status_code == 200
            assert [r["organization"]["name"] for r in leads.json()["items"]] == ["Example Swiss Payments"]
            workbook = client.get("/api/prospects?workbook=true&lane=all&region=nordics").json()
            assert [(r["organization"]["name"], r["target_fit"]) for r in workbook["items"]] == [
                ("Example Nordic Insurance", True), ("Example Unknown Ownership Bank", False),
            ]
            excluded = client.get("/api/prospects?workbook=true&q=State-owned%20Bank").json()
            assert excluded["total"] == 0
            picked = client.post("/api/prospects/verify-batch", json={
                "workbook": True, "lane": "all", "region": "nordics", "q": "Unknown Ownership",
            })
            assert picked.json()["queued"] == 1
            assigned = client.get(f"/api/findings?scope=account&organization={ids['Example Swiss Payments']}").json()["leads"]
            assert [(r["url"], r["status"]) for r in assigned] == [("https://example.com/news/2", "not_checked")]
            review = client.get("/api/leads?scope=review").json()["items"]
            assert {r["name"] for r in review} == filling                # missing country or headcount: being filled in, not dropped
            assert {r["name"]: r["missing"] for r in review}["Example Unknown Size Bank"] == ["employees", "website"]
            other = {r["name"]: r["not_fit"] for r in client.get("/api/leads?scope=other").json()["items"]}
            assert other == {"Example Too Small UK Bank": "too_small", "Example Too Small International Bank": "too_small_outside_europe",
                             "Example State-owned Bank": "state_owned", "Example Software House": "seller", "Example Telecom": "not_icp"}
            review_today = client.get("/api/review-companies")
            assert review_today.status_code == 200
            assert review_today.json()["total"] == len(filling)
            candidate = next(r for r in review_today.json()["items"] if r["name"] == "Example Unknown Ownership Bank")
            assert candidate["name"] == "Example Unknown Ownership Bank"
            assert candidate["region"] == "nordics"
            assert candidate["signal"]["summary"] == "Replacing its payments platform"
            assert candidate["signal"]["verified"] is False
            assert candidate["signal"]["url"].startswith("https://example.com/news/")
            overview = client.get("/api/overview?target=true").json()
            assert overview["imported_accounts"] == len(records)
            assert overview["accounts"] == 9
            assert overview["ownership_to_check"] == overview["being_filled_in"] == len(review)
            profile = f"/api/accounts/{ids['Example Unknown Ownership Bank']}/company-profile"
            assert client.put(profile, json={"ownership": "private"}).status_code == 422
            assert client.put(profile, json={"ownership": "private", "source_url": "https://example.com/ownership"}).status_code == 200
            assert client.get("/api/leads?scope=target&region=nordics").json()["total"] == 2
            refreshed = client.get("/api/overview?target=true").json()
            assert refreshed["imported_accounts"] == len(records)
            assert refreshed["accounts"] == 10
            assert refreshed["ownership_to_check"] == len(filling) - 1
            assert client.get("/api/accounts/" + ids["ZUS Example"] + "?target=true").status_code == 404
            explorer = client.get("/api/explorer?target=true&entity=companies").json()
            assert explorer["count"] == 10
            search = client.get("/api/search?target=true&q=Example%20State-owned%20Bank").json()
            assert all(group["key"] != "accounts" for group in search["groups"])
            for path in ("/api/today", "/api/overview", "/api/feed", "/api/explorer?entity=events", "/api/explorer?entity=opportunities"):
                delimiter = "&" if "?" in path else "?"
                assert client.get(f"{path}{delimiter}target=true").status_code == 200
    finally:
        db.close()
