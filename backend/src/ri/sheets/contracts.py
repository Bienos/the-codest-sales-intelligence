"""Sheet schema contracts, derived from the LIVE workbook metadata inspected 2026-11-20 (not from link gids).

A tab whose normalised header row differs from its contract is NOT imported ("schema drift -> paused import
with alert, not best-effort column guessing", spec 04 §6). An admin approves a new header hash explicitly.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field

WORKBOOK_IDS = {
    "A": "1J9vDQK3lQzZLP2tx2TkoHnQQQSFEA3-qRmXtoU4TX9Y",
    "B": "1wJKkovlp4oFGo8aj3ayRlAH-oXZ4O-RGDK8LZme9EMc",
    "C": "18E1p_6yiJTwbY1S8krczCr6qIFFlo3y3ZcJojZO1rrs",
    "D": "1CXP-gBXaG1TGIbIVHrkQr6aJC8Azx6Tm2sCY8cUkvTg",
}
WORKBOOK_NAMES = {
    "A": "Financial Sector Master List",
    "B": "Codest Outreach Base",
    "C": "Global lead database",
    "D": "Tier 1 research",
}
SOURCE_SYSTEM = "google_sheets"

_LIST_HEADERS = ["Company", "Country", "Segment", "Website", "Employees"]


@dataclass(frozen=True)
class SheetContract:
    workbook: str
    title: str
    kind: str
    headers: tuple[str, ...]
    company: str                      # header holding the company name
    identity: tuple[str, ...]         # headers forming the composite row identity (no stable row IDs exist)
    country: str | None = None
    website: str | None = None
    segment: str | None = None
    employees: str | None = None
    creates_orgs: bool = False        # may this tab introduce a canonical organisation?
    person: str | None = None         # header with a person's name (contact tabs)
    hyperlink_cols: tuple[str, ...] = field(default_factory=tuple)
    order: int = 0                    # processing order: org-creating tabs first
    layout: str = "v1"                # workbook layout this tab belongs to (a workbook is imported with one layout)
    identity_fallback: tuple[str, ...] = field(default_factory=tuple)   # used when the first identity column is blank

    @property
    def header_hash(self) -> str:
        return header_hash(list(self.headers))


def header_hash(headers: list[str]) -> str:
    return hashlib.sha256("\x1f".join(headers).encode()).hexdigest()


def _c(*a, **k) -> SheetContract:
    return SheetContract(*a, **k)


CONTRACTS: list[SheetContract] = [
    # ------------------------------------------------------------------ Workbook A
    _c("A", "MASTER ACCOUNTS", "master_account", tuple([
        "Company", "Country", "Segment", "Website", "Employees", "Signal Priority", "Buying Signal Score",
        "Signal Type", "Verified Buying Signal", "Signal Date", "Primary Source URL", "Secondary Source URL",
        "Evidence Confidence", "Project / Initiative", "Potential Engineering Need", "Outsourcing Relevance",
        "The Codest Service Fit", "Target Buyer Role", "Named Decision-Maker", "Decision-Maker Profile",
        "Procurement / Vendor Route", "Recommended Outreach Angle", "Opportunity Timing", "Last Researched",
        "Research Status", "Research Notes"]),
       company="Company", identity=("Company", "Country"), country="Country", website="Website",
       segment="Segment", employees="Employees", creates_orgs=True, order=10),
    *[
        _c("A", t, "company_list", tuple(_LIST_HEADERS), company="Company", identity=("Company", "Country"),
           country="Country", website="Website", segment="Segment", employees="Employees", creates_orgs=True,
           order=20)
        for t in ("5000+ CORPORATIONS", "UK", "NORDICS", "DACH", "POLAND")
    ],
    _c("A", "BUYER CONTACTS", "buyer_contact", tuple([
        "Market", "Company (ICP master)", "Contact", "Current role", "Buyer lane", "Evidence URL", "Evidence type",
        "Research context", "Work email (unverified)", "Account employees", "LinkedIn Profile URL",
        "Buyer Priority (P1/P2/P3)", "Buying Committee Role", "Verification Confidence", "Secondary Evidence URL",
        "Date Last Verified", "Relevant Buying Signal", "Recommended Contact Angle", "Priority Score /20",
        "The Codest Buyer Persona", "Buying Committee / Authority Notes"]),
       company="Company (ICP master)", identity=("Company (ICP master)", "Contact"), person="Contact", order=40),
    _c("A", "BUYING SIGNAL LOG", "buying_signal_log", tuple([
        "Company", "Country", "Signal type", "Verified event", "Event date", "Source URL", "Source publication date",
        "Potential engineering relevance", "Evidence confidence", "Research date", "Account reference"]),
       company="Company", identity=("Company", "Event date", "Signal type", "Source URL"), country="Country", order=50),
    _c("A", "BUYER RESEARCH STATUS", "buyer_research_status", tuple([
        "Company (MASTER ACCOUNTS)", "Country", "Market", "Employees (master estimate)", "Signal Priority",
        "Signal Score", "Prior Contacts", "New Contacts", "Contacts Total", "Technology", "Procurement",
        "Engineering", "Transformation", "Research Status", "Coverage Gaps / ICP Notes", "Last Research Date",
        "Recommended Next Research", "Buying Signal (MASTER)"]),
       company="Company (MASTER ACCOUNTS)", identity=("Company (MASTER ACCOUNTS)", "Country"), country="Country",
       order=60),
    # ------------------------------------------------------------------ Workbook B
    _c("B", "Accounts", "outreach_account", tuple([
        "Tier", "Company", "Sector", "Market / HQ", "Employees (est.)", "ICP status", "Score (original scale)",
        "Buying / tech signal", "Signal date", "Source link", "The Codest fit", "Lead contact", "Contacts", "Website",
        "Source / qualification note", "Research score /100", "Detailed ICP fit",
        "External engineering supplier evidence", "Supplier evidence URL", "Research buyer", "Research buyer role",
        "Research buyer LinkedIn", "Suggested outreach opener", "Additional signals and sources",
        "Research qualification caveat", "Latest Buying Signal (2026 verified)", "Signal Category",
        "Verified Signal Date", "Signal Source URL", "Second Buying Signal", "Second Signal Source URL",
        "Third Buying Signal", "Third Signal Source URL", "Potential Engineering Need", "The Codest Opportunity",
        "Supplier / Procurement Route", "Buying Signal Score /100", "Buying Signal Priority (A-D)",
        "Best Buyer (matched)", "Best Buyer Role", "Best Buyer LinkedIn", "Second Buyer (matched)",
        "Personalised Outreach Angle (verified)", "Research Confidence", "Last Research Date",
        "Recommended Action", "Research Status", "Score Breakdown (25/20/15/20/10/10)"]),
       company="Company", identity=("Company", "Market / HQ"), country="Market / HQ", website="Website",
       segment="Sector", employees="Employees (est.)", creates_orgs=True,
       hyperlink_cols=("Source link",), order=30),
    _c("B", "Contacts", "outreach_contact", tuple([
        "Tier", "Company", "Sector", "Contact", "Current role (reported)", "Buyer lane", "LinkedIn", "Work email",
        "Market / HQ", "Buying / tech signal", "Signal date", "Evidence link", "Original source", "Note",
        "Buyer Priority", "Company Buying Signal (verified)", "Matched Signal Date", "Matched Signal Source URL",
        "Buyer Relevance", "Buyer Priority#2", "Suggested Outreach Angle (by role)", "Recommended The Codest Service",
        "Company Opportunity Score", "Signal Confidence", "Research Updated", "Email Source",
        "Email Verification Status", "Email Research Date"]),
       company="Company", identity=("Company", "Contact"), country="Market / HQ", person="Contact",
       hyperlink_cols=("LinkedIn", "Evidence link"), order=45),
    _c("B", "Contacts — Compact", "outreach_contact_compact", tuple([
        "Company", "Contact", "Role", "Buyer Lane", "LinkedIn", "Email", "Country", "Priority", "Buying Signal",
        "Signal Date", "Source"]),
       company="Company", identity=("Company", "Contact"), country="Country", person="Contact",
       hyperlink_cols=("LinkedIn",), order=46),
    _c("B", "New Account Research — Nov 20", "new_account_research", tuple([
        "Company", "Market / HQ", "Employee count (estimate)", "Named contacts", "ICP fit (0–2)",
        "Recent signal (0–2)", "Impact (0–2)", "Buyer access (0–2)", "Delivery fit (0–2)", "Score /10",
        "Research priority", "Signal date", "2026 buying/technology signal", "Evidence URL",
        "Supplier / vendor route", "The Codest service fit", "Research date", "Qualification caveat"]),
       company="Company", identity=("Company", "Market / HQ"), country="Market / HQ",
       employees="Employee count (estimate)", creates_orgs=True, order=35),
    _c("B", "Contact Research Queue", "contact_research_queue", tuple([
        "Company", "Country", "Industry", "Employee count (existing)", "Current contacts", "Gap to 3",
        "Buyer lane gaps (research snapshot)", "Existing signal score /100", "Existing tier",
        "Existing published signal", "Signal date (recorded)", "Existing source URL", "Review urgency",
        "Research notes (snapshot)"]),
       company="Company", identity=("Company", "Country"), country="Country", segment="Industry",
       employees="Employee count (existing)", creates_orgs=True, order=36),
    _c("B", "Priority Outreach", "priority_outreach", tuple([
        "Rank", "Company", "Sector", "Headquarters", "Employees (Exa)", "Opportunity score /100",
        "Evidence confidence", "Strongest buying signal", "Event date", "Primary source URL",
        "External engineering vendor evidence", "Why this matters for The Codest (inference)",
        "The Codest capability", "First decision-maker to approach", "Position / buyer role",
        "Verified LinkedIn profile", "Suggested first outreach sentence", "Recommended sequence / channel",
        "Qualification caveats"]),
       company="Company", identity=("Company", "Headquarters"), country="Headquarters", segment="Sector",
       employees="Employees (Exa)", creates_orgs=True, hyperlink_cols=("Verified LinkedIn profile",), order=37),
]


# Workbook A was rebuilt on 24-25 Nov 2026 as the "Leads Master List": one MASTER ACCOUNTS / MASTER CONTACTS /
# MASTER BUYING SIGNALS set joined by Account ID, with the old tabs kept as "ARCHIVE — ..." (never imported).
# The per-region and per-persona contact tabs are filtered views of MASTER CONTACTS, so they are not imported either.
CONTRACTS += [
    _c("A", "MASTER ACCOUNTS", "master_account_v2", tuple([
        "Account ID", "Company", "Region", "Country", "Industry", "Employees", "ICP Segment", "Website", "Account Priority",
        "Opportunity Score", "Strongest Buying Signal", "Signal Date", "Signal Strength", "Buying Stage", "Potential Opportunity",
        "The Codest Service Fit", "Procurement Route", "Contacts", "Signals", "Last Researched", "Next Action", "Research Status",
        "Headcount Evidence", "Eligibility", "Source Row", "Procurement Contacts", "Engineering Contacts", "Latest Linked Event",
        "Coverage Gap"]),
       company="Company", identity=("Account ID",), country="Country", website="Website", segment="Industry",
       employees="Employees", creates_orgs=True, order=10, layout="v2"),
    _c("A", "MASTER CONTACTS", "master_contact", tuple([
        "Contact ID", "Full Name", "Job Title", "Company", "Account ID", "Region", "Country (account)", "Industry",
        "Persona Category", "Seniority", "Buying Committee Role", "LinkedIn URL", "Work Email", "Email Verification Status",
        "Contact Priority", "Company Priority", "Relevant Buying Signal", "Suggested Outreach Angle", "Authority Notes",
        "Last Verified", "Verification Source", "Contact Research Status", "Eligibility", "Signal Strength", "Procurement Route",
        "Account Next Action"]),
       company="Company", identity=("Contact ID",), country="Country (account)", person="Full Name", order=40, layout="v2"),
    _c("A", "MASTER BUYING SIGNALS", "master_signal", tuple([
        "Signal ID", "Company", "Account ID", "Region", "Country", "Signal Category", "Verified Event", "Event Date",
        "Publication Date", "Source URL", "Secondary Source", "Signal Strength", "Evidence Confidence", "Commercial Implication",
        "Relevant Buyer Persona", "Recommended Action", "Existing Score", "Last Verified", "Status", "Evidence Type",
        "Service Fit", "Source Notes", "Original Source"]),
       company="Company", identity=("Signal ID",), country="Country", order=50, layout="v2"),
]

# Workbook C, THE CODEST / GLOBAL LEAD DATABASE (seen 1 Dec 2026): ACCOUNTS, LEADS and BUYING SIGNALS joined by the workbook's own
# Account ID. Its Account IDs are read only inside workbook C (they look like workbook A's, so they never go into list_account_id).
# START & COVERAGE, LEAD FINDER, ACCOUNT FINDER, ENRICHMENT QUEUE, TAXONOMY and MARKET COVERAGE are working tabs: reported, not imported.
# Added by 4 Dec 2026 (last columns): "Email domain" on ACCOUNTS; the Clay email workflow ("Send to Clay", "Clay status", "Sent to Clay at",
# "Email confidence") and "Pipedrive owner" on LEADS. The lead database is the master list (owner's decision of 4 Dec 2026).
# Added by 18 Dec 2026 (last column of LEADS): "Email verification (auto)", the sheet's own summary of the Clay check; read by
# lead_db.lead_email_status ("Clay: do not send" makes the address unusable; it fills an empty "Email status").
CONTRACTS += [
    _c("C", "ACCOUNTS", "lead_db_account", tuple([
        "Account ID", "Company", "Website / domain", "Country", "Region (auto)", "Sector", "Full research notes (archive)", "Employees",
        "Size band (auto)", "Parent / group", "Buying autonomy", "Account owner", "Priority", "Eligibility (auto)", "Headcount source",
        "Account source URL", "Last researched", "Next action", "Duplicate check (auto)", "Contacts (auto)", "Minimum employees (auto)",
        "Manual eligibility hold", "Research notes", "Email domain"]),
       company="Company", identity=("Account ID",), identity_fallback=("Company", "Country"), country="Country",
       website="Website / domain", segment="Sector", employees="Employees", creates_orgs=True, order=10),
    _c("C", "LEADS", "lead_db_contact", tuple([
        "Contact ID", "Account ID", "Company (auto)", "First name", "Last name", "Job title", "Persona", "Seniority", "Buying role",
        "Account region (auto)", "Account country (auto)", "Sector (auto)", "Contact country", "Primary responsibility region",
        "LinkedIn URL", "Work email", "Email status", "Business phone", "Source URL", "Last verified", "Research status",
        "Outreach permission", "Outreach status", "Campaign", "Owner", "Last contacted", "CRM person ID", "Account eligibility (auto)",
        "Duplicate / link check (auto)", "Readiness (auto)", "Research notes", "Send to Clay", "Clay status", "Sent to Clay at",
        "Email confidence", "Pipedrive owner", "Email verification (auto)"]),
       company="Company (auto)", identity=("Contact ID",), identity_fallback=("Account ID", "First name", "Last name", "Work email"),
       country="Account country (auto)", person="Last name", order=40),
    _c("C", "BUYING SIGNALS", "lead_db_signal", tuple([
        "Signal ID", "Account ID", "Company (auto)", "Region (auto)", "Sector (auto)", "Signal type", "Observed fact", "Publication date",
        "Source URL", "Confidence", "Hypothesis / potential need", "Relevant persona", "Next action", "Owner", "Last researched", "Status"]),
       company="Company (auto)", identity=("Signal ID",), identity_fallback=("Account ID", "Source URL", "Observed fact"), order=50),
]

# Workbook D, the Tier 1 research workbook (seen 1 Dec 2026). No IDs: rows are keyed by company (and country, source or contact).
# Source columns are often linked text ("Signal source"), so their cell links are read. "Email verification status" was added to the
# Tier 1 and Buying committee tabs on 1 Dec 2026 (last column).
CONTRACTS += [
    _c("D", "Tier 1 | Priority Accounts", "tier1_account", tuple([
        "Company", "Country", "Industry", "Employees", "Website", "Target decision maker", "LinkedIn profile", "Work email",
        "Recent buying signals", "Engineering evidence", "Potential needs (inferred)", "The Codest proposal", "Signal date",
        "Buying signal source", "Vendor / contract source", "Decision maker source", "30–90 day priority (1 Dec pass; provisional)",
        "Actionable next step (1 Dec pass)", "Email verification status"]),
       company="Company", identity=("Company", "Country"), country="Country", website="Website", segment="Industry",
       employees="Employees", creates_orgs=True, order=10,
       hyperlink_cols=("Website", "LinkedIn profile", "Buying signal source", "Vendor / contract source", "Decision maker source")),
    _c("D", "Research Archive", "tier1_archive", tuple([
        "Tier", "Company", "Website", "Country", "Industry", "Employees", "Headcount basis / date", "Company description",
        "Recent buying signals", "Signal date", "Engineering vendor evidence", "Potential engineering needs (inferred)", "The Codest service",
        "Target decision-maker", "Buying readiness", "Headcount source", "Signal source 1", "Signal source 2", "Vendor source",
        "Qualification notes"]),
       company="Company", identity=("Company", "Country"), country="Country", website="Website", segment="Industry",
       employees="Employees", creates_orgs=True, order=20,
       hyperlink_cols=("Website", "Headcount source", "Signal source 1", "Signal source 2", "Vendor source")),
    _c("D", "Buying committee", "tier1_committee", tuple([
        "Company", "Contact", "Current role", "LinkedIn", "Work email", "Signal alignment", "Likely buying role (inferred)",
        "Verification note", "Email verification status"]),
       company="Company", identity=("Company", "Contact"), person="Contact", order=40, hyperlink_cols=("LinkedIn",)),
    _c("D", "Deep buying signals", "tier1_deep_signal", tuple([
        "Company", "Decision maker", "Date / period", "Signal strength", "New verified evidence", "Source URL", "Commercial hypothesis",
        "Conversation starter", "Next step", "Caveat", "Research status"]),
       company="Company", identity=("Company", "Source URL", "New verified evidence"), order=50, hyperlink_cols=("Source URL",)),
]

# A workbook is read with the newest layout whose marker tabs are all present.
LAYOUT_MARKERS: dict[str, list[tuple[str, frozenset[str]]]] = {
    "A": [("v2", frozenset({"MASTER ACCOUNTS", "MASTER CONTACTS", "MASTER BUYING SIGNALS"}))],
}


def detect_layout(workbook: str, tab_titles: set[str] | list[str]) -> str:
    titles = set(tab_titles)
    for layout, markers in LAYOUT_MARKERS.get(workbook, []):
        if markers <= titles:
            return layout
    return "v1"


def contracts_for(workbook: str, layout: str = "v1") -> list[SheetContract]:
    return sorted([c for c in CONTRACTS if c.workbook == workbook and c.layout == layout], key=lambda c: c.order)
