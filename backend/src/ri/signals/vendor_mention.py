"""A job ad that says the team works with an outside engineering partner (rule SRC-10, 4 Dec 2026).

Why: most hiring signals say a company MAY need engineers. An ad that says "you will lead a mixed team of our developers and an external
partner" (Polish: "hybrydowy zespół wytwórczy ... zewnętrzny partner") or "experience managing an external development vendor" says the company
ALREADY pays for outside engineering. We do not have to sell the idea, only a second or better supplier, and the person being hired is the
one who will judge the current one.

How:
  * ``find(text)`` reads the ad's text in Polish, English or German and returns the one sentence that names an outside engineering partner,
    vendor, software house, outsourced or nearshore team, or None. Words that name the partner outright ("external development partner",
    "software house", "zewnętrzny dostawca") count on their own; general ones ("external partners", "third-party vendors") only in a sentence
    that is also about building software, so "communicate with external partners and clients" does not count. A sentence in which the
    advertiser presents itself as the outside party ("we are a software house", "as an external consultant", "for our clients") never counts.
  * The job readers keep that sentence on ``job_postings.vendor_mention`` (never the whole ad).
  * ``emit(conn, job_row_id)`` turns a stored ad with such a sentence into one ``job_mentions_external_vendor`` event (one per ad, ever),
    when the title is an engineering role or a role that manages delivery (product owner, delivery manager, scrum master, engineering
    manager, IT project manager...) and the employer is not a staffing firm, consultancy, software house or one of our competitors.
No AI is used and nothing is fetched here.
"""
from __future__ import annotations

import re
from datetime import UTC, datetime
from functools import lru_cache
from typing import Any

from ..db import Conn, q1
from ..events.classify import engineering_relevant
from ..events.store import add_claim, store_event

EVENT_TYPE = "job_mentions_external_vendor"
SEARCH_THEME = "vendor-job-ads"          # the weekly saved web search for such ads (rules/discovery_plans.yaml)
# Job boards the weekly search is limited to, by market: each allows its ad pages in robots.txt (checked 4 Dec 2026; cwjobs.co.uk and LinkedIn
# do not and are left out). An ad on these boards is written by the employer, so a page read from them counts as the company's own words (S2).
JOB_BOARDS: dict[str, tuple[str, ...]] = {
    "Poland": ("pracuj.pl", "theprotocol.it", "nofluffjobs.com", "bulldogjob.pl", "rocketjobs.pl", "justjoin.it"),
    "DACH": ("stepstone.de", "stepstone.at", "jobs.ch", "karriere.at"),
    "UK": ("reed.co.uk", "totaljobs.com"),
}
RULE_ID = "SRC-10"
QUOTE_CHARS = 300

_W = r"(?:[\w'’-]+\s+)"          # one word and its space, for "external {0,2 words} partner"

# Words that name an outside engineering supplier outright: enough on their own.
_EXPLICIT = [
    # Polish: "zewnętrzny dostawca", "zewnętrznym zespołem developerskim", "z zewnętrznym software house'em", "podwykonawcy", "outsourcing"
    ("pl", re.compile(r"\bzewn[eę]trzn\w*\s+" + _W + r"{0,2}(?:dostawc\w*|wykonawc\w*|zesp[oó][lł]\w*|software\s*house\w*|vendor\w*|"
                      r"firm\w*\s+(?:programistyczn|informatyczn|it\b|developersk|technologiczn)\w*|partner\w*\s+(?:technologiczn|it\b|developersk|wytw[oó]rcz)\w*)", re.I)),
    ("pl", re.compile(r"\b(?:dostawc\w*|wykonawc\w*|zesp[oó][lł]\w*|partner\w*)\s+zewn[eę]trzn\w*\s+(?:\w+\s+){0,2}(?:it\b|programistyczn\w*|developersk\w*|wytw[oó]rcz\w*|technologiczn\w*)", re.I)),
    # English: "external development partner", "outsourced team", "nearshore developers", "our software house", "IT vendors"
    ("en", re.compile(r"\bexternal\s+(?:software\s+)?(?:development|engineering|software|delivery|dev|(?-i:IT)|implementation)\s+"
                      r"(?:partners?|vendors?|suppliers?|teams?|agenc(?:y|ies)|providers?|contractors?|houses?|resources?|squads?)\b", re.I)),
    ("en", re.compile(r"\b(?:development|engineering|delivery|implementation|(?-i:IT))\s+(?:partners?|vendors?|suppliers?|agenc(?:y|ies)|subcontractors?)\b", re.I)),
    ("en", re.compile(r"\boutsourc\w+\s+(?:" + _W + r"{0,1})(?:teams?|developers?|development|engineering|engineers|partners?|vendors?|squads?|delivery)\b", re.I)),
    ("en", re.compile(r"\b(?:nearshore|offshore|near-shore|off-shore)\w*\s+(?:" + _W + r"{0,1})(?:teams?|developers?|development|engineering|engineers|partners?|vendors?|squads?|delivery|resources?)\b", re.I)),
    ("en", re.compile(r"\b(?:with|our|nasz\w*|wsp[oó][lł]prac\w*|z|zewn[eę]trzn\w*|external|partner\w*)\s+(?:[\w'’-]+\s+){0,2}software\s*house\w*", re.I)),
    # German: "externe Dienstleister", "externen Entwicklungspartnern", "Nearshore-Team", "Softwarehaus"
    ("de", re.compile(r"\bextern\w*\s+" + _W + r"{0,2}(?:Dienstleister\w*|Entwicklungspartner\w*|Softwarepartner\w*|IT-Partner\w*|Entwicklungsteams?|Entwickler\w*|"
                      r"Softwareh[aä]us\w*|Lieferant\w*|Agentur\w*|Implementierungspartner\w*)", re.I)),
    ("de", re.compile(r"\b(?:Entwicklungs|Software|IT-|Implementierungs|Technologie)(?:partner|dienstleister|lieferant)\w*", re.I)),
    ("de", re.compile(r"\b(?:Nearshore|Offshore)[\w-]*", re.I)),
]
# General words: count only in a sentence that is also about building software (see _DEV).
_GENERAL = [
    ("pl", re.compile(r"\b(?:zewn[eę]trzn\w*\s+" + _W + r"{0,1}partner\w*|partner\w*\s+zewn[eę]trzn\w*|dostawc\w*\s+zewn[eę]trzn\w*|outsourc\w*|podwykonawc\w*)", re.I)),
    ("en", re.compile(r"\b(?:external|third[- ]party)\s+" + _W + r"{0,1}(?:partners?|vendors?|suppliers?|agenc(?:y|ies)|contractors?|providers?|teams?)\b", re.I)),
    ("en", re.compile(r"\b(?:manag|coordinat|oversee|oversight|govern|steer)\w*\s+" + _W + r"{0,3}(?:vendors?|suppliers?|agenc(?:y|ies)|subcontractors?)\b", re.I)),
    ("en", re.compile(r"\boutsourc\w*", re.I)),
    ("de", re.compile(r"\b(?:extern\w*\s+" + _W + r"{0,1}(?:Partner\w*|Teams?|Anbieter\w*)|Outsourc\w*|Dienstleistersteuerung|Lieferantensteuerung)", re.I)),
]
# A sentence about building or delivering software: what general words need to count. Words that only say "IT", "product", "platform" or
# "application" are not enough ("work with marketing, sales, IT and external partners" is about business partners; checked on real ads, 5 Dec 2026).
_DEV = re.compile(r"\b(?:develop\w*|software|engineer\w*|programist\w*|programmer\w*|developer\w*|deweloper\w*|wytw[oó]rcz\w*|wdro[zż]\w*|implement\w*|"
                  r"delivery|sprint\w*|scrum|agile|backlog|kod\w*|code|coding|entwickl\w*|implementier\w*|softwareentwickl\w*|release\w*|testing|tester\w*|qa)\b", re.I)
# General words in a sentence about connecting systems or answering to authorities: the vendor is a counterpart, not a supplier of engineering
# ("integrations between the gateway and external vendors", "decisions with external vendors, regulators").
_NOT_SUPPLY = re.compile(r"\b(?:integrat\w*|integracj\w*|interfac\w*|gateway\w*|regulat\w*|audit\w*|audyt\w*|compliance|schnittstell\w*|beh[oö]rd\w*)", re.I)
# The company is taking the work back from its suppliers: real, but the opposite of a need for one. Kept on the ad, never a buying signal.
_INSOURCE = re.compile(r"\b(?:in-?house|insourc\w*|internaliz\w*|internalis\w*|przej[eę]\w*\s+(?:\w+\s+){0,4}od\s|przeniesieni\w*\s+(?:\w+\s+){0,4}do\s+(?:firmy|nas|organizacji)|"
                       r"(?:take|taking|took|bring\w*|brought|move|moving|migrat\w*)\s+(?:\w+\s+){0,4}(?:in-?house|back\s+in|from\s+(?:\w+\s+){0,2}(?:vendors?|suppliers?|partners?|external))|"
                       r"[uü]bernahme\s+(?:\w+\s+){0,4}von\s+(?:extern|Dienstleist)\w*)", re.I)

# The advertiser presents itself as the outside party, or the role is for someone else's project: not the buyer's own words.
_SELF = re.compile(r"\b(?:we\s+are\s+(?:an?\s+)?(?:[\w-]+\s+){0,3}(?:software\s+house|consultanc\w*|outsourc\w*|it\s+services|staffing|technology\s+partner|vendor)|"
                   r"as\s+an?\s+external|(?:work\w*|collaborat\w*|partner\w*)\s+(?:closely\s+)?with\s+(?:our\s+)?clients\b|our\s+clients?\b|for\s+(?:a|our)\s+client\b|on\s+behalf\s+of\b|"
                   r"jeste[sś]my\s+(?:[\w-]+\s+){0,3}(?:software\s*house\w*|firm\w*\s+(?:outsourc|konsult|doradcz)\w*|partner\w*|dostawc\w*)|"
                   r"jako\s+zewn[eę]trzn\w*|dla\s+(?:naszych\s+|naszego\s+)?klient\w*|naszych\s+klient\w*|naszego\s+klienta|u\s+klienta\b|"
                   r"wir\s+sind\s+(?:[\w-]+\s+){0,3}(?:Dienstleister|Beratung\w*|Softwareh[aä]us\w*|Partner)|als\s+extern\w*|"
                   r"f[uü]r\s+unsere[nr]?\s+(?:Kunden|Mandanten)|unser(?:em|en)?\s+Kunden?\b|beim\s+Kunden)", re.I)
# The whole ad is written by a supplier about itself or for a client: every sentence is about someone else's need.
_SUPPLIER_AD = re.compile(r"\b(?:(?:to|is|jest)\s+(?:an?\s+)?(?:[\w-]+\s+){0,3}software\s*house|we\s+are\s+(?:an?\s+)?(?:[\w-]+\s+){0,3}(?:software\s+house|consultanc\w*|outsourc\w*|it\s+services\s+(?:company|provider)|staffing)|"
                          r"for\s+(?:a|our)\s+client\b|on\s+behalf\s+of\s+(?:a|our)\s+client|our\s+client\s+(?:is|has|seeks)\b|"
                          r"jeste[sś]my\s+(?:[\w-]+\s+){0,3}(?:software\s*house\w*|firm\w*\s+(?:outsourc|konsult|doradcz)\w*)|dla\s+naszego\s+klienta|nasz\s+klient\b|"
                          r"wir\s+sind\s+(?:[\w-]+\s+){0,3}(?:Softwareh[aä]us\w*|Beratung\w*|IT-Dienstleister)|unser\s+Kunde\b|f[uü]r\s+unseren\s+Kunden)", re.I)
# The sentence asks about the CANDIDATE's past (where they worked before), not about the employer's suppliers.
_PAST = re.compile(r"\b(?:do[sś]wiadczeni\w*|experience|background)\s+(?:\w+\s+){0,4}(?:w|in|at|from)\s+(?:\w+\s+){0,4}(?:software\s*house|consult\w*|agenc\w*|outsourc\w*)", re.I)
_SPLIT = re.compile(r"(?<=[.!?;])\s+|\s*[\n\r•·▪●◦]+\s*|\s+[-–]\s+(?=[A-ZĄĆĘŁŃÓŚŹŻÄÖÜ])")

# Roles that manage delivery: the person most likely to work with (and judge) the outside partner. Engineering titles count too.
DELIVERY_ROLE = re.compile(
    r"\b(?:product\s+owner|product\s+manager|product\s+lead|delivery\s+(?:manager|lead|director|head)|head\s+of\s+(?:delivery|it|technology|digital|development|"
    r"engineering|product|software)|scrum\s+master|agile\s+coach|engineering\s+manager|(?:it|technical|software|digital|technology)\s+(?:project|programme|program|delivery)\s+manager|"
    r"project\s+manager\s+it|it\s+project\s+manager|vendor\s+manager|(?:it|technology|digital)\s+(?:director|manager|lead)|release\s+manager|team\s+lead\w*|tech\s+lead|"
    r"w[lł]a[sś]ciciel\s+produktu|kierownik\s+(?:projekt\w*|zespo[lł]\w*|dzia[lł]u\s+it|it)|dyrektor\s+(?:it|ds\.?\s*it|technologii|ds\.?\s*technologii)|"
    r"projektleiter\w*|produktmanager\w*|produktverantwortlich\w*|teamleiter\w*|it-leiter\w*|leiter\s+it)\b", re.I)
# Employers that sell people or projects to others: their ads describe a client's need, not their own.
AGENCY_EMPLOYER = re.compile(r"\b(?:software\s*house|outsourc\w*|staffing|recruit\w*|rekrutac\w*|headhunt\w*|consult\w*|konsult\w*|beratung\w*|personal\w*vermittlung|"
                             r"zeitarbeit|bemanning|hays|randstad|adecco|manpower|experis|michael\s+page|robert\s+half|sii\b|sollers|britenet|accenture|capgemini|"
                             r"cognizant|infosys|wipro|tcs|tata\s+consultancy|hcl|cgi|sogeti|atos|globallogic|epam|luxoft|endava|ness|softserve|n-ix|intellias|"
                             r"antal|act\s+digital|bluesoft|remodevs|netguru|stx\s*next|10clouds|polcode|future\s+processing|itransition|sunscrapers|miquido|spyrosoft|the\s+codest)\b", re.I)


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in _SPLIT.split(text or "") if s and s.strip()]


def _quote(sentence: str, m: re.Match[str]) -> str:
    if len(sentence) <= QUOTE_CHARS:
        return sentence
    start = max(0, min(m.start() - QUOTE_CHARS // 3, len(sentence) - QUOTE_CHARS))
    return sentence[start:start + QUOTE_CHARS].strip()


def find(text: str | None) -> dict[str, Any] | None:
    """The sentence that names an outside engineering supplier: {phrase, quote, lang, strength}. ``strength`` is "explicit" when the words
    name the supplier outright, "context" when general words sit in a sentence about building software, and "insourcing" when the sentence
    takes the work back from the suppliers (an ad that does so anywhere is reported that way). None when there is none."""
    if not text or _SUPPLIER_AD.search(text):
        return None
    explicit: dict[str, Any] | None = None
    context: dict[str, Any] | None = None
    for s in _sentences(text):
        if _SELF.search(s) or _PAST.search(s):
            continue
        insource = bool(_INSOURCE.search(s))
        for lang, rx in _EXPLICIT:
            m = rx.search(s)
            if m:
                hit = {"phrase": m.group(0).strip(), "quote": _quote(s, m), "lang": lang, "strength": "insourcing" if insource else "explicit"}
                if insource:
                    return hit
                explicit = explicit or hit
                break
        else:
            if _DEV.search(s) and (insource or not _NOT_SUPPLY.search(s)):
                for lang, rx in _GENERAL:
                    m = rx.search(s)
                    if m:
                        hit = {"phrase": m.group(0).strip(), "quote": _quote(s, m), "lang": lang, "strength": "insourcing" if insource else "context"}
                        if insource:
                            return hit
                        context = context or hit
                        break
    return explicit or context


def buying(hit: dict[str, Any] | None) -> bool:
    """A mention that says they buy outside engineering now (not one that takes the work back in-house)."""
    return bool(hit) and hit.get("strength") != "insourcing"  # type: ignore[union-attr]


def relevant_title(title: str | None) -> bool:
    """An engineering title (the same rule as every job event) or a title that manages delivery."""
    t = title or ""
    return engineering_relevant(t) or bool(DELIVERY_ROLE.search(t))


@lru_cache(maxsize=1)
def _competitor_names() -> tuple[str, ...]:
    import json

    from ..competitors import SEED_PATH
    try:
        seed = json.loads(SEED_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ()
    names: set[str] = set()
    for c in seed.get("competitors") or []:
        for n in [c.get("name"), *(c.get("aliases") or [])]:
            n = re.sub(r"\s+", " ", str(n or "")).strip().casefold()
            if len(n) >= 4:
                names.add(n)
    return tuple(sorted(names))


def supplier_employer(name: str | None) -> bool:
    """A staffing firm, consultancy, software house or a competitor of ours: their ads are about their clients' needs."""
    n = re.sub(r"\s+", " ", name or "").strip()
    if not n:
        return False
    if AGENCY_EMPLOYER.search(n):
        return True
    low = n.casefold()
    return any(low == c or low.startswith(c + " ") for c in _competitor_names())


def _when(v: Any) -> datetime | None:
    if v is None:
        return None
    return v if v.tzinfo else v.replace(tzinfo=UTC)


def emit(conn: Conn, job_row_id: str, *, now: datetime | None = None, replay: bool = False) -> str | None:
    """One ``job_mentions_external_vendor`` event for a stored, open ad whose text names an outside engineering supplier. Returns the new
    event's id, or None (nothing to say, or the ad already has its event)."""
    j = q1(conn, "SELECT * FROM job_postings WHERE id=%s", (job_row_id,))
    if not j or j["open_status"] != "open" or not buying(j.get("vendor_mention")):
        return None
    if not relevant_title(j["title"]) or supplier_employer(j["employer_name"]):
        return None
    now = now or datetime.now(UTC)
    vm = j["vendor_mention"]
    name = j["employer_name"] or j["board"]
    posted = _when(j["posted_at"])
    age = (now - posted).days if posted else None
    reason = ("Their own job ad says the team works with an outside engineering partner, so they already buy outsourced engineering. "
              "The person they hire will manage that partner: a good moment to offer a second or better supplier.")
    attrs = {"provider": j["provider"], "board": j["board"], "job_id": j["job_id"], "title": j["title"], "team": j["team"], "location": j["location"],
             "employment_type": j["employment_type"], "tech_keywords": list(j["tech_keywords"] or []), "posting_age_days": age, "job_url": j["url"],
             "open_status": "open", "source_tier": "S2", "agency_eligibility": "unknown",
             "vendor_phrase": vm.get("phrase"), "vendor_quote": vm.get("quote"), "vendor_lang": vm.get("lang"), "vendor_strength": vm.get("strength"),
             "delivery_role": not engineering_relevant(j["title"] or ""),
             # its own fit reason and Polish summary, so the AI fit job never spends on it (as with hard-to-fill roles)
             "fit": {"level": "strong", "service": "team_extension", "basis": "vendor_job_ad", "reason": reason},
             "summary_pl": f"{name}: ogłoszenie „{j['title']}” mówi o współpracy z zewnętrznym dostawcą lub partnerem wytwórczym.",
             "summary_pl_checked": True}
    claim = add_claim(conn, subject=name, predicate="works_with_external_engineering_supplier",
                      obj={"title": j["title"], "url": j["url"], "phrase": vm.get("phrase")}, doc_id=None, anchor=(vm.get("quote") or j["title"])[:600])
    eid, created = store_event(conn, event_type=EVENT_TYPE, subject_name=j["employer_name"],
                               subject_org_id=str(j["organization_id"]) if j["organization_id"] else None,
                               summary=f"{name}: {j['title']}. The ad says the team works with an outside engineering partner: “{vm.get('phrase')}”.",
                               attrs=attrs, key_parts=(j["provider"], j["board"], j["job_id"], EVENT_TYPE),
                               event_at=posted or _when(j["first_seen_at"]), pub_at=posted, claim_ids=[claim], document_ids=[],
                               origin_group=f"official:{j['provider']}:{j['board']}:{j['job_id']}", replay=replay)
    return eid if created else None
