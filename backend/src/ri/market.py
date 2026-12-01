"""Where an event matters and for whom.

Main markets (UK, DACH, Nordics, Poland) come first. The rest of Europe and the US are a secondary view, not hidden.
Public-sector buyers (ministries, councils, agencies, hospitals, universities) are kept in their own lane: your audiences are scale-ups, enterprises and banks.
"""
from __future__ import annotations

import re

CORE = {"GB", "DE", "AT", "CH", "SE", "NO", "DK", "FI", "IS", "PL"}
EUROPE = {"AL", "AD", "AM", "BE", "BA", "BG", "BY", "CY", "CZ", "EE", "ES", "FR", "GE", "GR", "HR", "HU", "IE", "IT", "LI", "LT", "LU", "LV", "MC", "MD", "ME", "MK", "MT",
          "NL", "PT", "RO", "RS", "SI", "SK", "SM", "TR", "UA", "XK", "VA"}
SECONDARY = EUROPE | {"US"}

ALPHA3 = {"GBR": "GB", "DEU": "DE", "AUT": "AT", "CHE": "CH", "SWE": "SE", "NOR": "NO", "DNK": "DK", "FIN": "FI", "ISL": "IS", "POL": "PL", "USA": "US",
          "ALB": "AL", "AND": "AD", "ARM": "AM", "BEL": "BE", "BIH": "BA", "BGR": "BG", "BLR": "BY", "CYP": "CY", "CZE": "CZ", "EST": "EE", "ESP": "ES", "FRA": "FR", "GEO": "GE",
          "GRC": "GR", "HRV": "HR", "HUN": "HU", "IRL": "IE", "ITA": "IT", "LIE": "LI", "LTU": "LT", "LUX": "LU", "LVA": "LV", "MCO": "MC", "MDA": "MD", "MNE": "ME", "MKD": "MK",
          "MLT": "MT", "NLD": "NL", "PRT": "PT", "ROU": "RO", "SRB": "RS", "SVN": "SI", "SVK": "SK", "SMR": "SM", "TUR": "TR", "UKR": "UA", "UNK": "XK"}


def alpha2(code: str | None) -> str | None:
    c = (code or "").strip().upper()
    if len(c) == 2:
        return c
    return ALPHA3.get(c)


def tier_for(country: str | None) -> str:
    c = alpha2(country)
    if not c:
        return "unknown"
    if c in CORE:
        return "core"
    if c in SECONDARY:
        return "secondary"
    return "other"


# ministries, councils, agencies, hospitals, universities, police and similar, in the languages of the markets above
_STRONG = re.compile(
    r"\b(ministry|ministerium|ministerie|ministerstwo|ministère|ministerio|home office|cabinet office|council|municipal\w*|municipality|borough|city of|"
    r"gemeinde|stadt|landkreis|landratsamt|kommune\w*|kommun|länsstyrelse\w*|gmina|powiat|urząd\w*|starostwo|miasto|województwo|"
    r"nhs|hospital|krankenhaus|klinik\w*|sjukhus|szpital\w*|university|universität|universitet\w*|uniwersytet|politechnika|"
    r"police|polizei|polis\w*|policja|fire (and rescue )?service|bundesamt|bundesagentur|government|regierung|regering|rząd|parliament|embassy|armed forces|bundeswehr|"
    r"transport for|network rail|crown commercial|national (health|archives|library)|federal (office|ministry|agency)|shared (business )?services|"
    r"fundusz|fonds|stiftung|foundation|endowment|kuratorium|studierendenwerk|studentenwerk|vergabestelle|landesamt|olg|gericht|court|staatsanwalt|\w*onkolog\w*|\w*klinikum|\w*sykehus\w*|"
    r"kantonal\w*|cantonal|service cantonal|kaupunki|kaupungin|rahasto|fjársýsla|ríkis\w*|hyvinvointialue|sairaanhoito|kela|\w*kassan|\w*kollegiet|statsforvalter\w*|stats\w*|skatte\w*|"
    r"instytut|institut|institute|politechnika|akademia|academy|muzeum|museum|biblioteka|library|inspektorat|zarząd|zakład|urząd|służba|straż|pogotowie|"
    r"resortu|resort|aör|anstalt des öffentlichen rechts|körperschaft|bundesanstalt|landratsamt|hochschule|forschungs\w*|\w*staatsforsten|wohnhäuser|sozial\w*|"
    r"\w*myndighet\w*|\w*tilsyn\w*|stad|inköpscentral\w*|inkjøp\w*|jobcent\w*|fraunhofer|max[- ]planck|helmholtz|leibniz|senaatti|bafin|finansinspektionen|finanssivalvonta|"
    r"uczelni\w*|zesp[oó]ł szk[oó]ł|szkoł\w*|opieki zdrowotnej|zakład\w* opieki|s[aą]d okr[eę]gowy|s[aą]d rejonowy|s[aą]d apelacyjny|komend\w*|ministrstvo|ministarstvo|ministeri\w*|"
    r"ubezpiecze[nń] społecznych|ubezpieczenia społecznego|regulator\w*|supervisory|central bank|bundesbank|riksbank|nationalbank|narodowy bank|nadzoru|financial conduct authority|prudential regulation)\b", re.I)
_WEAK = re.compile(r"\b(department (of|for)|county|bezirk|region(en)?|college|school|schule|agency|agentur|amt|verwaltung|administration|authority|defence|defense|army|navy|centrum|centre|center|"
                   r"public (health|transport|body)|sveriges|statens|státní|bund)\b", re.I)
# financial buyers are never public-sector noise even when the word "state" or "national" appears in the name
_FIN = re.compile(r"\b(bank|banco|banque|sparkasse|volksbank|raiffeisen|insur\w*|versicherung\w*|assicura\w*|pension\w*|payments?|payment|fintech|kredit\w*|credit|finans\w*|finance|"
                  r"capital|asset management|wealth|trading|exchange|clearing|settlement|swift|mortgage|lender|lending)\b", re.I)


def is_public_body(name: str | None) -> bool:
    n = (name or "").strip()
    if not n:
        return False
    if _STRONG.search(n):
        return True
    if _FIN.search(n):
        return False
    return bool(_WEAK.search(n))


def lane_for(name: str | None, entity_type: str | None = None, event_type: str | None = None, from_tender: bool = False) -> str:
    """A published tender is public procurement whoever the buyer is (state-owned companies included), so it always sits in the public lane."""
    if from_tender or (event_type or "").startswith("procurement"):
        return "public"
    return "public" if (entity_type == "public_body" or is_public_body(name)) else "private"


REGIONS = [("uk", "UK", {"GB"}), ("dach", "DACH", {"DE", "AT", "CH"}), ("nordics", "Nordics", {"SE", "NO", "DK", "FI", "IS"}), ("poland", "Poland", {"PL"}),
           ("europe", "Rest of Europe", EUROPE), ("us", "US", {"US"})]


def region_for(country: str | None) -> str:
    """Region key used by the Leads database: uk, dach, nordics, poland, europe, us, other or unknown."""
    c = alpha2(country)
    if not c:
        return "unknown"
    for key, _, members in REGIONS:
        if c in members:
            return key
    return "other"


# Classify by the buyer's stored segment, never by the presence of words like
# "banking" in a story about a vendor. Missing classifications remain visible.
def sector_sql(segment: str, reported_role: str = "NULL") -> str:
    """SQL expression over trusted column references, not user input: 'finance' (the ICP map's Financial Services and Strategic Bank
    Accounts), 'other' (every other sector, ICP or not, and sellers) or 'unclassified'. Kept for the older ``focus=finance|other`` filters;
    ``ri.icp.icp_segment_sql`` gives the segment itself."""
    from .icp import icp_segment_sql
    icp = icp_segment_sql(segment, role=reported_role)
    return f"CASE ({icp}) WHEN 'fs' THEN 'finance' WHEN 'banks' THEN 'finance' WHEN 'unclassified' THEN 'unclassified' ELSE 'other' END"


_LEGAL_FORM = re.compile(r"((?<!\w)(ag|gmbh|kg|kgaa|ug|se|sa|s\.a\.|spa|s\.p\.a\.|srl|nv|bv|b\.v\.|ab|asa|as|a/s|aps|oy|oyj|plc|ltd|limited|llc|inc|corp|corporation|s\.r\.o\.|sp\. z o\.o\.)(?!\w)|spółka akcyjna|aktiengesellschaft|spółka z ograniczoną odpowiedzialnością)", re.I)
_NOT_A_BUYER = re.compile(r"\b(festival|summit|conference|congress|expo|forum|sandbox|taskforce|task force|project|scheme|programme|initiative|week|awards?|ambassadors?|regulator|supervisor|"
                          r"unnamed|veteran card|association|council|consortium|working group|standard|framework)\b|\(unnamed", re.I)
_TECH = re.compile(r"(?<!\w)(it|software|digital|tech\w*|data|daten|cloud|cyber|systems?|informatik\w*|informatyk\w*|edv|consulting|solutions|labs?|platform\w*|fintech|payments?)(?!\w)", re.I)
# sellers named as such (the ICP map's "don't pursue": software houses, nearshore vendors, IT consultancies; GFT is an intermediary)
_SELLER_NAME = re.compile(r"(^gft\b|\bsoftware ?house\b|\bnearshor\w*|\boffshor\w* (development|software)|\boutsourc\w*|\bit (services|consulting|consultancy)\b|"
                          r"\bconsultancy\b|\bconsulting (group|services)\b|\bsoftware development (company|services|agency)\b|\bdigital agency\b)", re.I)
_REGULATORS = {"bafin", "finma", "fca", "pra", "ecb", "eba", "eiopa", "esma", "bis", "sec", "finra", "bundesbank", "riksbank", "fsa"}


def candidate_ok(name: str | None, *, role: str | None = None, via_tender: bool = False, strict: bool = True) -> tuple[bool, str]:
    """Is this a company worth qualifying as a lead? Tender buyers must look like commercial companies; press subjects must be a company of the
    ICP map (``ri.icp``: a bank, fintech, insurer, software, commerce or specialist technology company). Public bodies, regulators, events
    and programmes are rejected with the reason, so the list stays about buyers; so are sellers that compete with us (software houses,
    nearshore vendors, IT consultancies, GFT)."""
    from .icp import ICP_ROLES
    n = (name or "").strip()
    if len(n) < 3:
        return False, "name too short"
    if is_public_body(n):
        return False, "public body (kept in the public-sector lane)"
    if n.lower() in _REGULATORS or _NOT_A_BUYER.search(n):
        return False, "not a company (regulator, event, programme or scheme)"
    if _SELLER_NAME.search(n):
        return False, "a software house, IT services firm or consultancy: a seller, not a buyer"
    if not strict:
        return True, ""
    if via_tender:
        if not (_LEGAL_FORM.search(n) or _FIN.search(n)):
            return False, "tender buyer without a company form"
        return (True, "") if (_FIN.search(n) or _TECH.search(n)) else (False, "no sign of finance or technology in the name")
    return (True, "") if role in ICP_ROLES else (False, f"role is {role or 'unknown'}, not a company of our ICP")


def tag_public_bodies(conn, limit: int = 500) -> int:
    """Organisations that were created by a tender feed or the web before the public-body words were known: mark them so they leave the private lists.
    Master-list accounts are the user's own and are never reclassified here."""
    from .db import qa
    n = 0
    for o in qa(conn, "SELECT id, display_name FROM organizations WHERE entity_type='company' AND NOT in_master_list ORDER BY created_at DESC LIMIT %s", (limit,)):
        if is_public_body(o["display_name"]):
            conn.execute("UPDATE organizations SET entity_type='public_body' WHERE id=%s", (o["id"],))
            n += 1
    return n
