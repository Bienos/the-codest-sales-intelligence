"""Where a company is, from what a finding already holds. Pure functions: no database, no network.

A finding about a company that is not in our database has no account country, so its market used to stay "unknown" (900 of 1,055 private
findings in 120 days on 1 Dec 2026). What the finding holds usually says where the company is: a country in the extracted attributes, the
company's own web address (its country domain), a country or big city named in the company name or the summary, the source's single
country, or the language the page was written in. ``infer_country`` reads them in that order of trust. ``events.verify.tag_market`` uses it
when the account, the tender notice and the source give no country; the candidate path (``identity.discovery``) asks company facts (Exa)
for what is still unknown.
"""
from __future__ import annotations

import re

from .market import alpha2, tier_for

COUNTRY_WORDS: dict[str, str] = {
    # our main markets, in English and in their own languages, with the adjectives the summaries use
    "uk": "GB", "united kingdom": "GB", "britain": "GB", "great britain": "GB", "british": "GB", "england": "GB",
    "scotland": "GB", "scottish": "GB", "wales": "GB", "welsh": "GB", "northern ireland": "GB",
    "germany": "DE", "german": "DE", "deutschland": "DE",
    "austria": "AT", "austrian": "AT", "österreich": "AT", "osterreich": "AT",
    "switzerland": "CH", "swiss": "CH", "schweiz": "CH", "suisse": "CH", "svizzera": "CH",
    "sweden": "SE", "swedish": "SE", "sverige": "SE",
    "norway": "NO", "norwegian": "NO", "norge": "NO",
    "denmark": "DK", "danish": "DK", "danmark": "DK",
    "finland": "FI", "finnish": "FI", "suomi": "FI",
    "iceland": "IS", "icelandic": "IS",
    "poland": "PL", "polish": "PL", "polska": "PL",
    # the rest of Europe and the US
    "ireland": "IE", "irish": "IE", "france": "FR", "french": "FR", "netherlands": "NL", "dutch": "NL", "nederland": "NL",
    "belgium": "BE", "belgian": "BE", "luxembourg": "LU", "spain": "ES", "spanish": "ES", "españa": "ES", "portugal": "PT", "portuguese": "PT",
    "italy": "IT", "italian": "IT", "italia": "IT", "greece": "GR", "greek": "GR", "czech republic": "CZ", "czechia": "CZ", "czech": "CZ",
    "slovakia": "SK", "slovak": "SK", "hungary": "HU", "hungarian": "HU", "romania": "RO", "romanian": "RO", "bulgaria": "BG", "bulgarian": "BG",
    "croatia": "HR", "croatian": "HR", "slovenia": "SI", "slovenian": "SI", "serbia": "RS", "estonia": "EE", "estonian": "EE",
    "latvia": "LV", "latvian": "LV", "lithuania": "LT", "lithuanian": "LT", "lietuva": "LT", "cyprus": "CY", "malta": "MT", "maltese": "MT",
    "liechtenstein": "LI", "ukraine": "UA", "ukrainian": "UA", "turkey": "TR", "türkiye": "TR", "turkish": "TR",
    "united states": "US", "usa": "US", "american": "US",
    # elsewhere: known, so a company there is not taken for one of ours
    "canada": "CA", "canadian": "CA", "mexico": "MX", "brazil": "BR", "brazilian": "BR", "argentina": "AR", "chile": "CL", "colombia": "CO",
    "australia": "AU", "australian": "AU", "new south wales": "AU", "new zealand": "NZ", "india": "IN", "indian": "IN", "singapore": "SG", "hong kong": "HK",
    "china": "CN", "chinese": "CN", "japan": "JP", "japanese": "JP", "south korea": "KR", "korea": "KR", "indonesia": "ID", "malaysia": "MY",
    "philippines": "PH", "vietnam": "VN", "thailand": "TH", "pakistan": "PK", "nigeria": "NG", "nigerian": "NG", "kenya": "KE", "kenyan": "KE",
    "south africa": "ZA", "south african": "ZA", "egypt": "EG", "israel": "IL", "israeli": "IL", "uae": "AE", "united arab emirates": "AE",
    "saudi arabia": "SA", "saudi": "SA", "qatar": "QA", "bahrain": "BH",
}
CITY_WORDS: dict[str, str] = {
    "london": "GB", "manchester": "GB", "edinburgh": "GB", "glasgow": "GB", "birmingham": "GB", "leeds": "GB", "bristol": "GB", "cardiff": "GB",
    "belfast": "GB", "berlin": "DE", "frankfurt": "DE", "munich": "DE", "münchen": "DE", "hamburg": "DE", "cologne": "DE", "köln": "DE",
    "düsseldorf": "DE", "stuttgart": "DE", "vienna": "AT", "wien": "AT", "graz": "AT", "linz": "AT", "zurich": "CH", "zürich": "CH",
    "geneva": "CH", "genève": "CH", "basel": "CH", "lausanne": "CH", "stockholm": "SE", "gothenburg": "SE",
    "göteborg": "SE", "malmö": "SE", "oslo": "NO", "copenhagen": "DK", "københavn": "DK", "aarhus": "DK", "helsinki": "FI",
    "espoo": "FI", "tampere": "FI", "reykjavik": "IS", "reykjavík": "IS", "warsaw": "PL", "warszawa": "PL", "kraków": "PL", "krakow": "PL",
    "wrocław": "PL", "wroclaw": "PL", "gdańsk": "PL", "gdansk": "PL", "poznań": "PL", "poznan": "PL", "łódź": "PL", "katowice": "PL",
    "dublin": "IE", "paris": "FR", "amsterdam": "NL", "rotterdam": "NL", "brussels": "BE", "madrid": "ES", "barcelona": "ES", "lisbon": "PT",
    "milan": "IT", "rome": "IT", "prague": "CZ", "budapest": "HU", "bucharest": "RO", "vilnius": "LT", "riga": "LV",
    "tallinn": "EE", "athens": "GR", "new york": "US", "san francisco": "US", "toronto": "CA", "sydney": "AU", "mumbai": "IN",
    "bangalore": "IN", "bengaluru": "IN", "lagos": "NG", "nairobi": "KE", "tel aviv": "IL", "abu dhabi": "AE", "dubai": "AE", "riyadh": "SA",
}
# country-code top-level domains; generic ones (.com, .io, .eu, .tech) say nothing
TLD_COUNTRY = {"uk": "GB", "de": "DE", "at": "AT", "ch": "CH", "li": "LI", "se": "SE", "no": "NO", "dk": "DK", "fi": "FI", "is": "IS", "pl": "PL",
               "ie": "IE", "fr": "FR", "nl": "NL", "be": "BE", "lu": "LU", "es": "ES", "pt": "PT", "it": "IT", "gr": "GR", "cz": "CZ", "sk": "SK",
               "hu": "HU", "ro": "RO", "bg": "BG", "hr": "HR", "si": "SI", "rs": "RS", "ee": "EE", "lv": "LV", "lt": "LT", "cy": "CY", "mt": "MT",
               "ua": "UA", "tr": "TR", "au": "AU", "nz": "NZ", "in": "IN", "sg": "SG", "br": "BR", "ca": "CA", "jp": "JP", "za": "ZA", "ng": "NG",
               "ke": "KE", "ae": "AE", "il": "IL", "mx": "MX"}
# languages written in one country only; German is the DACH region (the country stays unknown, the tier is "core")
LANGUAGE_COUNTRY = {"pl": "PL", "sv": "SE", "no": "NO", "nb": "NO", "nn": "NO", "da": "DK", "fi": "FI", "is": "IS", "nl": "NL", "it": "IT",
                    "cs": "CZ", "sk": "SK", "hu": "HU", "ro": "RO", "bg": "BG", "hr": "HR", "sl": "SI", "et": "EE", "lv": "LV", "lt": "LT",
                    "el": "GR", "pt": "PT", "ja": "JP"}
CORE_LANGUAGES = {"de"}
ATTR_COUNTRY_KEYS = ("country", "country_code", "subject_country", "hq_country", "headquarters_country")
ATTR_DOMAIN_KEYS = ("subject_domain", "domain", "website", "company_website", "company_domain")
_BAD = {"XX", "ZZ", "EU"}


def _place_rx(words: dict[str, str]) -> re.Pattern[str]:
    alts = sorted(words, key=len, reverse=True)
    return re.compile(r"(?<![\w.])(" + "|".join(re.escape(w) for w in alts) + r")(?!\w)", re.I)


_COUNTRY_RX = _place_rx(COUNTRY_WORDS)
_CITY_RX = _place_rx(CITY_WORDS)


def places_named(text: str | None) -> set[str]:
    """Countries named in a text (by a country name, its adjective or one of its big cities), as ISO codes."""
    t = text or ""
    found = {COUNTRY_WORDS[m.group(1).lower()] for m in _COUNTRY_RX.finditer(t) if m.group(1).lower() in COUNTRY_WORDS}
    found |= {CITY_WORDS[m.group(1).lower()] for m in _CITY_RX.finditer(t) if m.group(1).lower() in CITY_WORDS}
    return found


def domain_country(domain: str | None) -> str | None:
    """The country of a web address's country domain (bank.co.uk -> GB, firma.pl -> PL); None for .com, .io, .eu and the like."""
    d = (domain or "").strip().lower()
    if not d:
        return None
    d = re.sub(r"^[a-z]+://", "", d).split("/")[0].split(":")[0].rstrip(".")
    if "." not in d:
        return None
    return TLD_COUNTRY.get(d.rsplit(".", 1)[-1])


def _attr_country(v: object) -> str | None:
    if not isinstance(v, str) or not v.strip():
        return None
    s = v.strip()
    c = alpha2(s) if len(s) in (2, 3) else COUNTRY_WORDS.get(s.lower())
    if c == "UK":
        c = "GB"
    return c if c and c.isalpha() and c not in _BAD else None


def infer_country(*, attrs: dict | None = None, domains: list | tuple = (), summary: str | None = None, subject_name: str | None = None,
                  source_countries: list | tuple = (), language: str | None = None) -> tuple[str | None, str | None, str]:
    """(country, tier, basis): where a finding's company is. Trust order: a country in the extracted attributes, the company's own web address
    (country domain), exactly one country or city named in the company name or else in the summary, the source's single country, the page's
    language. A German page gives the DACH ("core") tier without a country. ``(None, None, "")`` when nothing says."""
    a = attrs or {}
    for k in ATTR_COUNTRY_KEYS:
        c = _attr_country(a.get(k))
        if c:
            return c, tier_for(c), f"attrs.{k}"
    for d in [*(a.get(k) for k in ATTR_DOMAIN_KEYS), *domains]:
        c = domain_country(d) if isinstance(d, str) else None
        if c:
            return c, tier_for(c), "domain"
    for basis, text in (("name", subject_name), ("summary", summary)):
        named = places_named(text)
        if len(named) == 1:
            c = next(iter(named))
            return c, tier_for(c), basis
        if len(named) > 1:
            break                                      # several countries named: the text does not say which one is the company's
    cs = {alpha2(str(c)) for c in source_countries if c and len(str(c)) <= 3 and alpha2(str(c))}
    if len(cs) == 1:
        c = next(iter(cs))
        return c, tier_for(c), "source"
    lang = (language or a.get("language") or "")
    lang = lang.strip().lower()[:2] if isinstance(lang, str) else ""
    if lang in LANGUAGE_COUNTRY:
        c = LANGUAGE_COUNTRY[lang]
        return c, tier_for(c), "language"
    if lang in CORE_LANGUAGES:
        return None, "core", "language"
    return None, None, ""
