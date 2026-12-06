"""The Codest's ICP map in one place: five segments, their sectors, the size rule, the markets and the buying committee.

Source of truth: the internal ICP map (Dec 2026). Everything that asks "is this company one we sell to?" reads it from here: the target
rules (``target_market``), the Accounts and Buying signals filters, the discovery gate for new companies, the weekly market search and the
free people search.

Segments (key, number, priority):
  * ``fs``         01 Financial Services: fintech and financial institutions below the 5,000-employee bank threshold. Priority 1.
  * ``software``   03 Enterprise Software: SaaS, ERP and workflow, procurement and data platforms, 500+. Priority 2.
  * ``commerce``   02 Digital Commerce: e-commerce, marketplaces, retail technology, 500+. Priority 3.
  * ``specialist`` 04 Specialist Technology: niche and regulated technology, 500+. Priority 3, research only until a sector has a dated
    trigger and register-approved proof.
  * ``banks``      05 Strategic Bank Accounts: banks with 5,000+ employees. Strategic, long cycle. A bank whose headcount is not known
    stays in ``fs`` until it is.
Anything else is ``other`` (a known sector outside the ICP, or a seller: software houses, nearshore vendors, IT consultancies, integrators,
outsourcing and agencies are competitors, not buyers; product companies such as "Enterprise Software", "SaaS" or "Financial Software"
ARE buyers) or ``unclassified`` (no sector known yet).

Classification reads the company's stored segment (free text from the lead list, the workbooks or company facts), never a story's words.
The Python (``classify_segment``) and SQL (``icp_segment_sql``) versions share the same patterns, so a page and a query agree.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

# ------------------------------------------------------------------------------------------------ segments and the size rule
ICP_SEGMENTS = ("fs", "software", "commerce", "specialist", "banks")        # in priority order (banks: strategic lane)
NOT_ICP = ("other", "unclassified")
BANK_STAFF, ENTERPRISE_STAFF, SCALEUP_STAFF = 5000, 1000, 500


@dataclass(frozen=True)
class Segment:
    key: str
    number: str
    label: str
    priority: int                 # 1 first; the strategic bank lane is 0 (its own motion, never a near-term forecast)
    scope: str
    rule: str = ""


SEGMENTS: dict[str, Segment] = {s.key: s for s in (
    Segment("fs", "01", "Financial Services", 1, "Fintech and financial institutions below the 5,000-employee bank threshold."),
    Segment("commerce", "02", "Digital Commerce", 3, "E-commerce, marketplaces and retail technology, 500+ employees."),
    Segment("software", "03", "Enterprise Software", 2, "SaaS, ERP and workflow, procurement and data platforms, 500+ employees."),
    Segment("specialist", "04", "Specialist Technology", 3, "Domain-specific technology firms, 500+ employees.",
            "Research only, until a sector has a dated trigger and register-approved proof."),
    Segment("banks", "05", "Strategic Bank Accounts", 0, "Major banks with technology hubs, 5,000+ employees, established vendor process.",
            "Strategic: map the buying committee, earn a technical sponsor, build the supplier route. Never forecast as near-term revenue."),
)}

# ------------------------------------------------------------------------------------------------ markets
# Main markets: DACH, Nordics and the UK; Poland for banks (and AdTech/MarTech, whose sector lists it); the US is a backup pool only.
MARKET_COUNTRIES = {"uk": {"GB"}, "dach": {"DE", "AT", "CH"}, "nordics": {"SE", "NO", "DK", "FI", "IS"}, "poland": {"PL"}}
MAIN_MARKETS = ("uk", "dach", "nordics")


def market_of(country: str | None) -> str | None:
    c = (country or "").strip().upper()
    for key, members in MARKET_COUNTRIES.items():
        if c in members:
            return key
    return "us" if c == "US" else None


# ------------------------------------------------------------------------------------------------ sectors
@dataclass(frozen=True)
class Sector:
    key: str
    label: str
    segment: str
    fit: str                      # high, med, low
    hypothesis: bool = False      # the map marks it a hypothesis: no researched accounts or proof yet
    markets: tuple[str, ...] = MAIN_MARKETS
    persona: str = ""             # the first persona, in the map's words
    titles: tuple[str, ...] = ()  # the same persona as job titles a people search can use
    trigger: str = ""             # the main buying trigger
    in_map: bool = True           # False: not a named sector in the map, inferred from the segment's scope


_SECTORS: tuple[Sector, ...] = (
    # 01 Financial Services
    Sector("financial_software", "Financial Software", "fs", "high", markets=("uk", "dach"),
           persona="Head of Client Delivery / Implementation", titles=("Head of Client Delivery", "Head of Implementation", "Implementation Director", "VP Professional Services"),
           trigger="Signed client implementations"),
    Sector("embedded_finance", "Embedded Finance", "fs", "high", markets=("uk", "nordics"), persona="CTO / VP Engineering",
           titles=("CTO", "VP Engineering"), trigger="Funding with a stated AI roadmap; embedded payments products"),
    Sector("wealthtech", "WealthTech", "fs", "med", markets=("dach", "uk"), persona="VP Engineering", titles=("VP Engineering", "CTO"),
           trigger="New investing products and market entry"),
    Sector("merchant_payments", "Merchant & consumer payments", "fs", "high", markets=("uk", "nordics"), persona="CTO / Head of Platform Engineering",
           titles=("CTO", "Head of Platform Engineering"), trigger="Partnerships and scheme changes on checkout, onboarding or app flows"),
    Sector("payments", "Payments", "fs", "high", markets=("uk", "nordics"), persona="Platform or Payments Engineering Director",
           titles=("Payments Engineering Director", "Head of Payments Engineering", "Platform Engineering Director", "Head of Platform"),
           trigger="New rails and partner integrations"),
    Sector("lending", "Lending & Credit", "fs", "high", markets=("uk",), persona="Head of Engineering / Payments Product Lead",
           titles=("Head of Engineering", "Payments Product Lead", "CTO"), trigger="Repayment and card integrations"),
    Sector("insurance", "Insurers", "fs", "med", persona="CTO / VP Engineering", titles=("CTO", "CIO", "Head of Engineering"),
           trigger="Core and claims platform modernisation; regulatory deadlines", in_map=False),
    Sector("asset_management", "Asset management & capital markets", "fs", "med", persona="CTO / VP Engineering",
           titles=("CTO", "CIO", "Head of Engineering"), trigger="New products and platform modernisation", in_map=False),
    Sector("banking", "Banking (digital and challenger banks)", "fs", "high", markets=("uk", "dach", "poland"),
           persona="Director of AI Engineering / Head of Digital Engineering", titles=("Director of AI Engineering", "Head of Digital Engineering", "CTO", "VP Engineering"),
           trigger="AI workflows and new products"),
    Sector("fintech", "Fintech", "fs", "high", persona="CTO / VP Engineering", titles=("CTO", "VP Engineering"),
           trigger="Funding with a stated roadmap, new products, partner integrations", in_map=False),
    # 02 Digital Commerce
    Sector("marketplaces", "Marketplaces", "commerce", "med", True, persona="VP Engineering", titles=("VP Engineering", "CTO")),
    Sector("retailtech", "RetailTech", "commerce", "med", markets=("nordics",), persona="Head of Implementation Engineering",
           titles=("Head of Implementation Engineering", "Head of Implementation", "VP Engineering"), trigger="Large customer rollouts"),
    Sector("ecommerce", "E-commerce", "commerce", "med", True, persona="CTO / VP Engineering, with the Head of E-commerce",
           titles=("CTO", "VP Engineering", "Head of E-commerce"), trigger="Replatforming, peak-season readiness, new markets (to validate)"),
    # 04 Specialist Technology (checked before generic software: "B2B SaaS / HealthTech" is HealthTech)
    Sector("insurtech", "InsurTech", "specialist", "low", True, persona="CTO / VP Engineering", titles=("CTO", "VP Engineering")),
    Sector("regtech", "RegTech", "specialist", "med", True, markets=("uk", "dach"), persona="CTO / VP Engineering", titles=("CTO", "VP Engineering")),
    Sector("adtech_martech", "AdTech / MarTech", "specialist", "med", markets=("nordics", "dach", "poland"), persona="CTO / Director of Engineering",
           titles=("CTO", "Director of Engineering"), trigger="New CTO and AI product launch"),
    Sector("hrtech", "HRTech", "specialist", "med", markets=("dach",), persona="VP Engineering / Head of Integrations",
           titles=("VP Engineering", "Head of Integrations"), trigger="Acquisition integration"),
    Sector("healthtech", "HealthTech", "specialist", "low", True, persona="CTO / VP Engineering", titles=("CTO", "VP Engineering")),
    Sector("iot", "IoT", "specialist", "low", True, markets=("nordics", "dach"), persona="CTO / VP Engineering", titles=("CTO", "VP Engineering")),
    # 03 Enterprise Software
    Sector("procurementtech", "ProcurementTech", "software", "high", markets=("dach", "uk", "nordics"), persona="CTO / VP Engineering",
           titles=("CTO", "VP Engineering"), trigger="Spend-analytics and AI features, ERP integrations (to validate)"),
    Sector("erp_workflow", "ERP / Workflow Platforms", "software", "med", True, markets=("nordics", "dach"), persona="Head of Product Engineering",
           titles=("Head of Product Engineering", "VP Engineering"), trigger="Developer platform and integration updates"),
    Sector("data_analytics", "Data & Analytics", "software", "med", markets=("nordics",), persona="VP Engineering / Head of Data",
           titles=("VP Engineering", "Head of Data"), trigger="Data platform launches"),
    Sector("enterprise_saas", "Enterprise SaaS", "software", "med", persona="VP Engineering / Head of Integrations",
           titles=("VP Engineering", "Head of Integrations"), trigger="Acquisitions, large customer wins, a new CTO"),
    # 05 Strategic Bank Accounts (by country, once a bank is known to have 5,000+ staff)
    Sector("uk_banks", "UK Banks", "banks", "high", markets=("uk",), persona="Head of Banking or Payments Engineering",
           titles=("Head of Banking Engineering", "Head of Payments Engineering", "CTO"), trigger="Product, payments and risk workflows"),
    Sector("dach_banks", "DACH Banks", "banks", "high", markets=("dach",), persona="Programme director, with vendor management early",
           titles=("Programme Director", "Head of Vendor Management", "CTO"), trigger="Core-banking modernisation"),
    Sector("nordic_banks", "Nordic Banks", "banks", "med", True, markets=("nordics",), persona="Head of Engineering for a named programme",
           titles=("Head of Engineering", "Programme Director")),
    Sector("polish_banks", "Polish Banks", "banks", "med", True, markets=("poland",), persona="Head of Engineering or hub head",
           titles=("Head of Engineering", "Head of Technology Hub")),
    Sector("other_banks", "Other large banks", "banks", "low", markets=(), persona="Head of Engineering", titles=("Head of Engineering", "CTO"),
           in_map=False),
)
SECTORS: dict[str, Sector] = {s.key: s for s in _SECTORS}
BANK_SECTOR_BY_MARKET = {"uk": "uk_banks", "dach": "dach_banks", "nordics": "nordic_banks", "poland": "polish_banks"}

# ------------------------------------------------------------------------------------------------ the patterns (shared by Python and SQL)
# Each body is an alternation of words; it is wrapped in word boundaries (\b in Python, \y in Postgres). No "%" and no "'" (SQL literals).
SELLER = (r"software ?house\w*|software (development|engineering) (company|services|agency|partner)|custom software|nearshor\w*|offshor\w*|"
          r"outsourc\w*|it services?|it consult\w*|it outsourc\w*|consultanc\w*|consulting|consultants?|systems? integrat\w*|integrators?|"
          r"digital agenc\w*|(marketing|advertising|media|creative|web|design) agenc\w*|dev(elopment)? shops?|staff augmentation|body ?leasing|"
          r"it staffing|professional services firm|managed services provider|msp")
SELLER_NAME = r"^gft\y"          # GFT is an intermediary, never a client (Postgres form; Python uses _SELLER_NAME)
# order matters: the first that matches wins
_PATTERNS: tuple[tuple[str, str], ...] = (
    ("insurtech", r"insur ?tech\w*|insurance (software|technology|tech|platform|saas)"),
    ("regtech", r"reg ?tech\w*|regulatory (tech\w*|software|reporting software)|compliance (software|saas|tech\w*|platform)"),
    ("financial_software", r"financial (software|data|technology vendor|technology provider)|(banking|core[- ]banking|lending|treasury|trading|investment|wealth|payments?) "
                           r"(software|saas|technology vendor|technology provider|vendor)|core[- ]banking|banking[- ]as[- ]a[- ]service platform"),
    ("embedded_finance", r"embedded (finance|payments|banking)|banking[- ]as[- ]a[- ]service|baas|spend management|expense management|corporate cards?"),
    ("wealthtech", r"wealth ?tech\w*|wealth (&|and) investment( tech\w*)?|investment (tech\w*|platforms?|products?)|structured products|robo[- ]advis\w*|neo ?brokers?|online brokers?|brokerage|investing app\w*|trading (app|platform)\w*|crypto\w*|digital assets?"),
    ("merchant_payments", r"merchant (payments?|acquiring|services)|acquir(ing|ers?)|payment terminals?|card acceptance|soft ?pos"),
    ("payments", r"payments?|e-?money|emi|remittances?|money transfers?|cross[- ]border payments?|foreign exchange|fx|card issu\w*|psp|zahlungs\w*|p[lł]atno\w*"),
    ("lending", r"lending|lenders?|loans?|mortgages?|bnpl|buy now,? pay later|leasing|factoring|consumer finance|credit cards?|consumer credit|kredit\w*|kredyt\w*"),
    ("insurance", r"insurance|insurers?|reinsur\w*|versicherung\w*|versicherer|assurance|ubezpiecz\w*|f[oö]rs[aä]kring\w*|forsikring\w*|vakuutus\w*"),
    ("asset_management", r"asset management|asset managers?|investment management|fund management|wealth management|private equity|capital markets|"
                         r"securities|stock exchanges?|exchanges?|clearing|custody|pensions?|pension funds?"),
    ("banking", r"banks?|banking|neo ?banks?|challenger banks?|building societ\w*|credit unions?|sparkass\w*|volksbank\w*|raiffeisen\w*|banco|banque|"
                r"bank\w*|kreditinstitut\w*"),
    ("fintech", r"fin ?tech\w*|financial services|finance|financial institutions?|financial|finanzdienstleist\w*|usługi finansowe"),
    ("marketplaces", r"marketplaces?|classifieds"),
    ("retailtech", r"retail ?tech\w*|retail (software|saas|technology|platform|pos)|pos (software|saas|systems?)|point[- ]of[- ]sale|supply chain planning|merchandising software"),
    ("ecommerce", r"e-?commerce|ecom|online (retail\w*|shop\w*|stores?|fashion|grocery)|web ?shops?|d2c|dtc|direct[- ]to[- ]consumer|retail\w*|onlinehandel|"
                  r"internet retail\w*|omnichannel"),
    ("adtech_martech", r"ad ?tech|mar ?tech|advertising( technology)?|marketing (tech\w*|software|automation|platform|saas|cloud)|programmatic"),
    ("hrtech", r"hr ?tech|hr (software|saas|platform|tech\w*)|human resources (software|tech\w*)|payroll|recruit\w* (software|platform|tech\w*)|"
               r"workforce management|hcm|people (platform|software)"),
    ("healthtech", r"health ?tech|health (software|platform|it|technology|data)|med ?tech|digital health|e-?health|tele ?medicine|tele ?health|"
                   r"healthcare (software|technology|it|platform)"),
    ("iot", r"iot|internet of things|industrial (data|software|iot|ai)|connected (devices|vehicles?)|smart (home|devices?|meters?|buildings?)|telematics"),
    ("procurementtech", r"procurement ?tech|procure ?tech|procurement (software|platform|saas|technology)|spend analytics|source[- ]to[- ]pay|"
                        r"procure[- ]to[- ]pay|purchase[- ]to[- ]pay|e-?procurement"),
    ("erp_workflow", r"erp|enterprise resource planning|workflow( automation)?|accounting (software|platform|saas)|business management software|bpm|low[- ]code|no[- ]code"),
    ("data_analytics", r"data (&|and) analytics|data platforms?|analytics|business intelligence|bi|big data|data infrastructure|databases?|data management|"
                       r"data engineering|data warehous\w*"),
    ("enterprise_saas", r"enterprise software|saas|software|b2b software|cloud (software|platform)|cyber ?security|security software|dev ?tools|"
                        r"developer (tools|platform)|collaboration (software|platform)|internet|software platform|platforms? as a service|paas"),
)
_EMPTY = {"", "unknown", "unclassified", "n/a", "na", "none", "-", "other"}
# what a finding says the company is (events attrs.role_of_subject), when its segment is not known
ROLE_SEGMENT = {"bank": ("fs", "banking"), "fintech": ("fs", "fintech"), "insurer": ("fs", "insurance"), "payments": ("fs", "payments"),
                "lender": ("fs", "lending"), "ecommerce": ("commerce", "ecommerce"), "marketplace": ("commerce", "marketplaces"),
                "retail": ("commerce", "ecommerce"), "retailtech": ("commerce", "retailtech"), "software": ("software", "enterprise_saas"),
                "saas": ("software", "enterprise_saas"), "data": ("software", "data_analytics"), "adtech": ("specialist", "adtech_martech"),
                "martech": ("specialist", "adtech_martech"), "hrtech": ("specialist", "hrtech"), "healthtech": ("specialist", "healthtech"),
                "iot": ("specialist", "iot"), "regtech": ("specialist", "regtech"), "insurtech": ("specialist", "insurtech")}
ICP_ROLES = tuple(ROLE_SEGMENT)


def _py(body: str) -> re.Pattern[str]:
    return re.compile(rf"\b(?:{body})\b", re.I)


_SELLER = _py(SELLER)
_SELLER_NAME = re.compile(r"^gft\b", re.I)
_COMPILED = tuple((key, _py(body)) for key, body in _PATTERNS)


def bank_sector(country: str | None) -> str:
    return BANK_SECTOR_BY_MARKET.get(market_of(country) or "", "other_banks")


def classify_segment(text: str | None, *, employees: int | None = None, country: str | None = None, name: str | None = None,
                     role: str | None = None) -> tuple[str, str] | None:
    """(segment key, sector key) for a company's stored segment text, or None when nothing is known (no segment, no role).
    Sellers come back as ("other", "seller"), known sectors outside the ICP as ("other", "other"). A bank with 5,000+ staff is ``banks``
    (sector by country); a bank whose size is unknown or smaller is ``fs``. ``role`` (a finding's view) decides only without a segment."""
    t = re.sub(r"\s+", " ", (text or "")).strip()
    if name and _SELLER_NAME.search(name.strip()):
        return ("other", "seller")
    if t.casefold() in _EMPTY:
        hit = ROLE_SEGMENT.get((role or "").strip().lower())
        return hit if hit is None else _bank_size(hit, employees, country)
    if _SELLER.search(t):
        return ("other", "seller")
    for key, rx in _COMPILED:
        if rx.search(t):
            return _bank_size((SECTORS[key].segment, key), employees, country)
    return ("other", "other")


def _bank_size(hit: tuple[str, str], employees: int | None, country: str | None) -> tuple[str, str]:
    if hit[1] == "banking" and employees is not None and employees >= BANK_STAFF:
        return ("banks", bank_sector(country))
    return hit


def icp_segment(text: str | None, **kw: Any) -> str:
    """The segment key: fs, software, commerce, specialist, banks, other or unclassified."""
    hit = classify_segment(text, **kw)
    return hit[0] if hit else "unclassified"


def is_seller(text: str | None, name: str | None = None) -> bool:
    return classify_segment(text, name=name) == ("other", "seller")


# ------------------------------------------------------------------------------------------------ SQL
def _pg(body: str) -> str:
    return rf"\y(?:{body})\y"


def icp_segment_sql(segment: str, employees: str = "NULL", name: str = "NULL", role: str = "NULL") -> str:
    """SQL CASE over trusted column references (never user input): 'fs', 'software', 'commerce', 'specialist', 'banks', 'other' or
    'unclassified', by the same patterns and order as ``classify_segment``."""
    seg = f"btrim(coalesce({segment}, ''))"
    bank = f"CASE WHEN ({employees}) >= {BANK_STAFF} THEN 'banks' ELSE 'fs' END"
    roles = " ".join(f"WHEN '{r}' THEN '{s}'" for r, (s, _) in ROLE_SEGMENT.items() if r != "bank")
    empty = ", ".join(f"'{v}'" for v in sorted(_EMPTY))
    whens = [f"WHEN coalesce(({name})::text, '') ~* '{SELLER_NAME}' THEN 'other'",
             f"WHEN lower({seg}) IN ({empty}) THEN CASE ({role})::text WHEN 'bank' THEN {bank} {roles} ELSE 'unclassified' END",
             f"WHEN {seg} ~* '{_pg(SELLER)}' THEN 'other'"]
    for seg_key, body in _runs():
        then = bank if seg_key == "banking" else f"'{seg_key}'"
        whens.append(f"WHEN {seg} ~* '{_pg(body)}' THEN {then}")
    return "CASE " + " ".join(whens) + " ELSE 'other' END"


def _runs() -> list[tuple[str, str]]:
    """The patterns merged into one alternation per run of sectors with the same segment, in order (first match still wins, and Postgres
    keeps few enough compiled expressions in its cache). Banking stays on its own: its segment depends on the headcount."""
    out: list[tuple[str, list[str]]] = []
    for key, body in _PATTERNS:
        seg_key = "banking" if key == "banking" else SECTORS[key].segment
        if out and out[-1][0] == seg_key:
            out[-1][1].append(body)
        else:
            out.append((seg_key, [body]))
    return [(k, "|".join(bodies)) for k, bodies in out]


def org_icp_sql(alias: str = "o") -> str:
    """An organizations row's segment: the stored column ``organizations.icp_segment`` (migration 0087), generated by ``icp_segment_sql``
    over the row's segment, headcount and name when the row is written, so lists never run the patterns per row. Change a pattern here,
    and add a migration that re-creates the column with the new expression (tests/test_icp.py fails until the two agree)."""
    return f"{alias}.icp_segment"


def org_icp_inline_sql(alias: str = "o") -> str:
    """The same, worked out in the query (for a database without migration 0087, e.g. a read-only estimate before a deploy)."""
    return icp_segment_sql(f"{alias}.segment", f"{alias}.employees_estimate", f"{alias}.display_name")


ICP_LIST_SQL = ", ".join(f"'{k}'" for k in ICP_SEGMENTS)
FILTER_VALUES = ("icp", *ICP_SEGMENTS, "other", "unclassified")
FILTER_PATTERN = "^(|" + "|".join(FILTER_VALUES) + ")$"


def filter_sql(expr: str) -> str:
    """A filter on an ICP segment expression with three placeholders, all the chosen value: '' (everything), 'icp' (any of the five),
    or one segment key."""
    return f"(%s='' OR (%s='icp' AND ({expr}) IN ({ICP_LIST_SQL})) OR ({expr})=%s)"


def matches(segment: str | None, wanted: str) -> bool:
    """The same filter in Python, for lists filtered after the query."""
    if not wanted:
        return True
    if wanted == "icp":
        return segment in ICP_SEGMENTS
    return segment == wanted


def focus_segments(focus: str) -> tuple[str, ...] | None:
    """The older ``focus`` filter in ICP words: 'finance' is Financial Services and the strategic banks."""
    return {"finance": ("fs", "banks")}.get(focus)


# ------------------------------------------------------------------------------------------------ for a page
def market_fit(country: str | None, segment: str | None, sector: str | None = None) -> str:
    """core (a main market for this segment), backup (US), outside, or unknown. Poland is a main market for banks only (and for AdTech/MarTech,
    whose sector names it)."""
    m = market_of(country)
    if not (country or "").strip():
        return "unknown"
    if m in MAIN_MARKETS:
        return "core"
    if m == "poland":
        s = SECTORS.get(sector or "")
        return "core" if segment == "banks" or sector == "banking" or (s and "poland" in s.markets) else "outside"
    return "backup" if m == "us" else "outside"


def describe(segment_text: str | None, *, employees: int | None = None, country: str | None = None, name: str | None = None) -> dict[str, Any]:
    """The company's place in the ICP map, for the company page: segment, sector, fit, hypothesis, market, first persona and trigger."""
    hit = classify_segment(segment_text, employees=employees, country=country, name=name)
    if not hit:
        return {"segment": "unclassified", "sector": None}
    seg, sec = hit
    if seg not in SEGMENTS:
        return {"segment": seg, "sector": sec}
    s, sector = SEGMENTS[seg], SECTORS[sec]
    min_staff = BANK_STAFF if seg == "banks" else SCALEUP_STAFF
    return {"segment": seg, "segment_number": s.number, "segment_label": s.label, "priority": s.priority, "segment_rule": s.rule or None,
            "sector": sec, "sector_label": sector.label, "fit": sector.fit, "hypothesis": sector.hypothesis, "in_map": sector.in_map,
            "market": market_fit(country, seg, sec), "persona": sector.persona or None, "trigger": sector.trigger or None,
            "min_staff": min_staff, "below_size": employees is not None and employees < min_staff}


def persona_titles(segment_text: str | None, *, employees: int | None = None, country: str | None = None) -> list[str]:
    """The sector's first persona as job titles, then the segment's champions: for the free people search."""
    hit = classify_segment(segment_text, employees=employees, country=country)
    if not hit or hit[0] not in SEGMENTS:
        return []
    return list(dict.fromkeys([*SECTORS[hit[1]].titles, *CHAMPION_TITLES.get(hit[0], ())]))


# ------------------------------------------------------------------------------------------------ the buying committee
# C champion, E economic buyer, G gatekeeper, V validator (the map's letters), and I influencer: the engineers, architects and team leads who
# shape the choice without owning the problem or the budget. One classifier for the whole platform (committee_role below): the company
# page's lanes, the people lists' colour groups (api/profiles.committee_group) and the hypothesis roles (BUYER_ROLE_LETTER) all read it.
COMMITTEE = {"C": "Champion", "E": "Economic buyer", "G": "Gatekeeper", "V": "Validator", "I": "Influencer"}
LETTERS = tuple(COMMITTEE)
CHAMPION_TITLES: dict[str, tuple[str, ...]] = {
    "fs": ("CTO", "VP Engineering", "Head of Product", "Head of Data", "Head of AI"),
    "commerce": ("CTO", "VP Engineering", "Head of E-commerce", "Head of Digital"),
    "software": ("CTO", "VP Engineering", "Chief Product Officer", "Head of Integrations", "Head of Data"),
    "specialist": ("CTO", "VP Engineering", "Chief Product Officer"),
    "banks": ("Head of Engineering", "CTO", "CIO", "Programme Director"),
}
# who holds each part, per segment (the persona labels the map uses)
COMMITTEE_BY_SEGMENT: dict[str, dict[str, tuple[str, ...]]] = {
    "fs": {"C": ("CTO / VP Engineering", "CPO / Head of Product", "Head of Data / Head of AI"), "E": ("CFO / CEO",),
           "G": ("Finance and legal", "Procurement / IT vendor management"), "V": ("Security and payments compliance (PCI DSS)",)},
    "commerce": {"C": ("CTO / VP Engineering", "Head of E-commerce / Digital"), "E": ("CFO / CEO",), "G": ("Procurement / IT vendor management",),
                 "V": ("Security and payments compliance (PCI DSS)",)},
    "software": {"C": ("CTO / VP Engineering", "CPO / Head of Product", "Head of Integrations / Implementation", "Head of Data / Head of AI"),
                 "E": ("CFO / CEO",), "G": ("Procurement / IT vendor management",), "V": ("Security lead",)},
    "specialist": {"C": ("CTO / VP Engineering", "CPO / Head of Product"), "E": ("CFO / CEO",), "G": ("Finance and legal",), "V": ("Domain compliance owner",)},
    "banks": {"C": ("CTO / VP Engineering", "Head of Integrations / Implementation"), "E": ("CFO / CEO",), "G": ("Procurement / IT vendor management",),
              "V": ("Security lead", "Domain compliance owner")},
}
# Titles in English, German, Polish and the Nordic languages (docs/plans/playbooks-into-the-platform-2026-12-05.md, 9.5). Local words match as parts of
# words, so German compounds (Einkaufsleiter, Informationssicherheit) and Polish endings (dyrektora, zakupów) are caught.
_G = re.compile(r"procure|purchas|sourcing|supplier|vendor manag|vendor risk|category manag|contracts? (manager|management|lead)|legal|counsel|lawyer|"
                r"\b(head of|director of|vp) finance\b|finance (director|manager|controller)|controller|controlling|third[- ]party risk|\btprm\b|outsourcing|"
                r"einkauf|eink[aä]uf|beschaffung|lieferant|auslagerung|syndikus|justiziar|rechtsabteilung|jurist|"          # DE
                r"ink[oö]p|upphandl|innkj[oø]p|indk[oø]b|hankin|"                                                            # SV, NO, DA, FI
                r"zakup|kupiec|radca prawny|prawnik|dzia[łl] prawny", re.I)                                                   # PL
_V = re.compile(r"\bsecurity\b|cyber|\bciso\b|compliance|\brisk\b|\bpci\b|data protection|\bdpo\b|privacy|audit|governance|regulatory|clinical|medical device|"
                r"sicherheit|datenschutz|revision\b|risiko|"                                                                   # DE
                r"s[aä]kerhet|dataskydd|sikkerhet|personvern|sikkerhed|tietoturva|tietosuoja|riski|"                           # SV, NO, DA, FI
                r"bezpiecze[nń]stw|ochrony danych|\biod\b|zgodno[sś]ci|audyt|ryzyk", re.I)                                    # PL
_E = re.compile(r"\b(cfo|ceo|coo|chief (financial|executive|operating|commercial|revenue) officer|managing director|founder|co-founder|(?<!vice )(?<!vice-)president|"
                r"general manager|chair\w*|vorstand\w*|gesch[aä]ftsf[uü]hr\w*|prokurist\w*|inhaber\w*|vd|verkst[aä]llande\w*|daglig leder|"
                r"adm(inistrerende|\.)? direkt[oø]r|toimitusjohtaja|dyrektor generaln\w*|dyrektor finansow\w*)\b|prezes|cz[łl]on\w* zarz[aą]du|finanzvorstand", re.I)
# technical work: with a leadership word the person owns the problem (C), without one they shape the choice (I)
_TECH = re.compile(r"\b(cto|cio|cpo|cdo|cdto|chief (technology|information|product|digital|data|ai|architect)\w*|engineering|engineer\w*|technolog\w*|tech|"
                   r"product|platform|integration\w*|implementation|delivery|data|ai|ml|machine learning|architect\w*|e-?commerce|digital|development|software|"
                   r"it|programme|program|devops|cloud|infrastructure|qa|quality assurance|test\w*|mobile|frontend|backend|full[- ]?stack|scrum|agile)\b|"
                   r"entwickl|informatik|\bedv\b|digitali|technik|"                                                              # DE
                   r"utveckl|utvikl|udvikl|teknik|teknolog|tietohallinto|tietotekniikka|ohjelmisto|kehity|kehitt|"                # SV, NO, DA, FI
                   r"rozw[oó]j|rozwoju|oprogramowani|informatyk|cyfryzac|cyfrow|technologi|programist|in[zż]ynier|architekt|arkitekt|arkkitehti", re.I)
_TECH_HEAD = re.compile(r"\b(cto|cio|cpo|cdo|cdto|chief (technology|information|product|digital|data|ai|architect)\w*)\b", re.I)
_TEAM_LEAD = re.compile(r"\b(tech(nical)? lead|team ?lead\w*|lead (software |backend |frontend |data )?(engineer|developer|architect)|squad lead|chapter lead|"
                        r"teamleiter\w*|teamleder|teaml[eä]dare|tiiminvet[aä]j[aä]|kierownik zespo[łl]u|lider zespo[łl]u)\b", re.I)
_LEAD = re.compile(r"\b(chief|vp|vice[- ]president|svp|evp|head|director|directeur|direktor|dyrektor\w*|founder)\b|"
                   r"\b(engineering|development|software|it|technology|platform|data|delivery|infrastructure|qa|test|digital|e-?commerce|integration|"
                   r"implementation|devops|cloud|programme|program) (manager|lead)\b|\bmanager,? (of )?(engineering|software|development|it|technology|platform|data|delivery)\b|"
                   r"leiter|leder\b|chef|sjef|p[aä][aä]llikk[oö]|johtaja|kierownik", re.I)
_IC = re.compile(r"\b(engineer\w*|developer|programmer|architect|analyst|scrum master|agile coach|tester)\b|entwickler|utvecklare|utvikler|udvikler|"
                 r"kehitt[aä]j[aä]|programist|in[zż]ynier|analityk", re.I)
# a persona ("Engineering Leadership", "C-Level Technology") is read more narrowly than a title: "Payments & digital" is a business owner
_PERSONA_TECH = re.compile(r"engineer|technolog|technical|architect|develop|software|platform|delivery|\bit\b|data|\bai\b|cloud|devops|infrastructure|\bqa\b|test", re.I)
_TOP = re.compile(r"\b(chief|c[a-z]o|ciso|president|vice[- ]president|vp|svp|evp|board|executive director|vorstand\w*)\b", re.I)
TOP_SENIORITY = ("Executive", "C-level", "VP")
LEAD_SENIORITY = (*TOP_SENIORITY, "Director / Head", "Head / Director", "Manager", "Manager / Lead")
# what the lead list's research wrote in its committee-role column, read in the same order (gatekeepers and validators first)
_LISTED = (("G", re.compile(r"procure|gatekeep|purchas|legal|vendor", re.I)), ("V", re.compile(r"validat|security|risk|compliance", re.I)),
           ("E", re.compile(r"economic|budget|decision[- ]?maker|sign[- ]off", re.I)),
           ("C", re.compile(r"champion|sponsor|problem owner|programme owner|program owner", re.I)),
           ("I", re.compile(r"influenc|evaluator|end[- ]user", re.I)))
# the roles a hypothesis names (buyer_roles.role) on the same letters
BUYER_ROLE_LETTER = {"champion": "C", "problem_owner": "C", "programme_owner": "C", "technical_sponsor": "C", "economic_buyer": "E",
                     "procurement_owner": "G", "risk_security": "V", "technical_evaluator": "I", "prime_partner": None}


def listed_role(text: str | None) -> str | None:
    """The letter for what a lead list or a researcher wrote ("Economic buyer", "Technical sponsor candidate"), or None."""
    t = (text or "").strip()
    if not t:
        return None
    return next((letter for letter, rx in _LISTED if rx.search(t)), None)


def _from_title(t: str, seniority: str | None) -> str | None:
    for letter, rx in (("G", _G), ("V", _V), ("E", _E)):
        if rx.search(t):
            return letter
    if _TEAM_LEAD.search(t):
        return "I"
    if _TECH.search(t):
        return "C" if (_TECH_HEAD.search(t) or _LEAD.search(t) or seniority in TOP_SENIORITY) else "I"
    if _IC.search(t):
        return "I"
    return None


def committee_role(title: str | None, seniority: str | None = None, listed: str | None = None, persona: str | None = None) -> str | None:
    """C, E, G, V or I. What the lead list's research wrote wins over the title; then the title (gatekeepers and validators first: a
    security engineer validates, a procurement director gatekeeps; then the top of the company; then technical people, who own the problem
    when they lead (Head of Engineering, Leiter Softwareentwicklung) and shape the choice when they do not (engineers, architects, team leads));
    then the persona; then anyone else at the top is an economic buyer. A role set by hand on the person's page comes before all of this
    (see api/profiles.py)."""
    got = listed_role(listed)
    if got:
        return got
    t = (title or "").strip()
    if t:
        got = _from_title(t, seniority)
        if got:
            return got
    per = (persona or "").strip()
    if per:
        if _G.search(per):
            return "G"
        if _PERSONA_TECH.search(per):
            return "C" if (_LEAD.search(t) or seniority in LEAD_SENIORITY) else "I"
    if (t and _TOP.search(t)) or seniority in TOP_SENIORITY:
        return "E"
    return None


def committee_group(letter: str | None, title: str | None = None, seniority: str | None = None) -> str:
    """The colour group the people lists use (decision, technical, procurement, influencer), from the letter: so a person's lane and colour
    always agree. Someone at the top who owns the problem (a CTO) or validates (a CISO) also decides."""
    top = bool((title and _TOP.search(title)) or seniority in TOP_SENIORITY)
    if letter == "G":
        return "procurement"
    if letter == "E" or (letter in ("C", "V") and top):
        return "decision"
    if letter in ("C", "V"):
        return "technical"
    return "influencer"


