"""Match findings to OUR accounts first: a finding whose company name is one of our listed accounts written another way.

Why: on 1 Dec 2026, of 675 company names on private findings left unmatched in 120 days, 48 names (82 findings) were our listed accounts
under another name form: "Lloyds" (Lloyds Banking Group), "Nationwide" (Nationwide Building Society), "Starling" (Starling Bank), "Danske Bank
Group" (Danske Bank), "Deutsche Bank Private Bank" (Deutsche Bank), "PayPal Holdings, Inc." (PayPal)... The resolver links only an exact
normalised name or alias, so these never became signals. This runs BEFORE any new company is created from a finding (``identity.discovery``)
and as a scheduler lane over the last 120 days (``account_match``), so the backfill is the lane's first runs.

How a name is compared (``key``): accents, case, punctuation and the bracketed part go; legal forms in our languages (AG, GmbH, plc, Ltd,
Inc, Aktiebolag, S.A., sp. z o.o., UAB, "& Co KG", "und Co KG"...) and group words (Group, Holding(s), Konzern, Gruppe, Grupa...) go. Then:

* ``exact``: the keys are equal (display name, legal name or any alias of the account);
* ``longer``: the finding's name is the account's name plus words, either descriptive words only (Bank, Private, Retail, a country...) or a
  tail after an account name of two words or more ("HYPO NOE Landesbank für Niederösterreich und Wien");
* ``shorter``: the finding's name is the account's name minus descriptive words ("Lloyds" for "Lloyds Banking", "Nationwide" for
  "Nationwide Building Society"); the shorter name must be 5 characters or more.

When it links by itself: exactly one listed account fits (several: the event's country picks one, else a review item for a person); a short
name that is a common word ("Planet", "Shine") needs the same country or the same website; a single-word account plus other words ("Planet
Pay") never links; a joint item ("NatWest and Sainsbury's") never links. Countries: an exact name links whatever the country (the account is
the group). A longer or shorter name links only when the finding's country (its market, a country word in its name, or a foreign legal form
such as UAB) is unknown or agrees with the account's, or the account is the group (an exact or longer match) and the country is one of our
main markets: "Revolut Bank UAB" (Lithuania) and "Revolut Bank New Zealand" are subsidiaries outside our markets and are left alone.

Linking sets the findings' company, adds the spelling as an alias (so the resolver links it by itself next time) and judges each finding again
exactly as if it had matched on arrival (``ingest.process.finish_event``: verification, signals, programme, opportunity card). A name with
several candidate accounts becomes an identity review (``identity_reviews``, ``features.kind = 'event_subject'``), the same queue the automatic
matcher (``identity.auto``) and people work through; a person's or the matcher's "link" decision links the findings (``link_review_events``).
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

from ..db import Conn, jb, q1, qa
from ..market import CORE
from ..sheets.parsers import normalize_name

VERSION = 1                     # raise when the rules change: every unmatched finding in the window is looked at again
WINDOW_DAYS = 120
MIN_SHORT = 5                   # a shorter name must have at least this many characters

LEGAL_TOKENS = {
    "plc", "ltd", "limited", "llc", "llp", "lp", "inc", "incorporated", "corp", "corporation", "co", "company", "gmbh", "mbh", "ag", "se", "sa",
    "nv", "bv", "ab", "as", "asa", "oy", "oyj", "abp", "spa", "sas", "sarl", "srl", "sl", "kg", "kgaa", "ug", "eg", "aor", "ev", "ohg", "publ",
    "aps", "pte", "bhd", "kk", "uab", "sia", "ou", "zrt", "kft", "nyrt", "sro", "doo", "dd", "ad", "ltda", "pty", "zoo", "aktiebolag",
    "aktiebolaget", "aktiengesellschaft", "aksjeselskap", "allmennaksjeselskap", "osakeyhtio", "julkinen", "spolka", "akcyjna", "sp",
    "kommanditgesellschaft", "gesellschaft", "beschrankter", "haftung", "mit",
}
GROUP_TOKENS = {"group", "groupe", "gruppe", "gruppen", "grupa", "grupo", "gruppo", "holding", "holdings", "konzern", "koncern", "koncernen",
                "konsern", "konsernet", "the", "und", "and", "&", "og", "och", "i"}
# descriptive words: the same company (or its group) said with a business line, a form of the bank, or a country
DESCRIPTIVE = {"bank", "banking", "banken", "bankgruppe", "private", "retail", "corporate", "commercial", "investment", "investments",
               "building", "society", "insurance", "insurer", "versicherung", "versicherungen", "assurance", "life", "leben", "financial",
               "finance", "finanz", "services", "service", "payments", "international", "europe", "european", "global", "digital", "direct",
               "wealth", "asset", "management", "markets", "capital", "uk", "new"}
# common words: a name that is only this word is not enough on its own
GENERIC = {"planet", "shine", "nova", "one", "first", "capital", "prime", "global", "united", "national", "general", "star", "bright", "smart",
           "digital", "direct", "simple", "central", "alpha", "apex", "atlas", "vision", "fusion", "future", "trust", "secure", "core", "pay",
           "money", "cash", "credit", "bank", "finance", "insurance", "union", "unity", "summit", "pioneer", "zen", "spark", "bloom", "lumen",
           "orbit", "pulse", "nexus", "edge", "wave", "rise", "north", "south", "east", "west", "metro", "city", "ocean", "rock", "green"}
COUNTRY_TOKENS = {"uk": "GB", "britain": "GB", "british": "GB", "deutschland": "DE", "germany": "DE", "osterreich": "AT", "austria": "AT",
                  "schweiz": "CH", "suisse": "CH", "switzerland": "CH", "sverige": "SE", "sweden": "SE", "norge": "NO", "norway": "NO",
                  "danmark": "DK", "denmark": "DK", "suomi": "FI", "finland": "FI", "polska": "PL", "poland": "PL", "ireland": "IE",
                  "france": "FR", "nederland": "NL", "netherlands": "NL", "espana": "ES", "spain": "ES", "italia": "IT", "italy": "IT",
                  "lietuva": "LT", "lithuania": "LT", "latvia": "LV", "estonia": "EE", "luxembourg": "LU", "belgium": "BE", "zealand": "NZ",
                  "australia": "AU", "usa": "US", "america": "US", "canada": "CA", "india": "IN", "singapore": "SG", "uae": "AE",
                  "brasil": "BR", "brazil": "BR", "mexico": "MX", "japan": "JP"}
# legal forms that only exist in one country (used for a longer or shorter name only; an exact name is the account whatever its form)
LEGAL_COUNTRY = {"uab": "LT", "sia": "LV", "ou": "EE", "zrt": "HU", "kft": "HU", "nyrt": "HU", "sro": "CZ", "sarl": "FR", "ltda": "BR",
                 "pty": "AU", "pte": "SG", "bhd": "MY", "kk": "JP", "aktiebolag": "SE", "aktiebolaget": "SE", "oyj": "FI", "abp": "FI",
                 "osakeyhtio": "FI", "asa": "NO", "aksjeselskap": "NO", "allmennaksjeselskap": "NO", "aps": "DK", "akcyjna": "PL",
                 "spolka": "PL", "zoo": "PL", "gmbh": "", "plc": ""}
_JOINT = re.compile(r"\s+(?:and|&)\s+(?!co\b|company\b)", re.I)


def _fold(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "").casefold()
    return "".join(ch for ch in s if not unicodedata.combining(ch)).replace("ł", "l").replace("ø", "o").replace("æ", "ae").replace("ß", "ss")


def _raw_tokens(name: str | None) -> list[str]:
    s = _fold(name or "")
    s = re.sub(r"[()\[\]]", " ", s)          # "Generali (Schweiz)" keeps its country: it is one of three Generali accounts
    s = re.sub(r"\b(\w)\.\s?(\w)\.(?:\s?(\w)\.)?", lambda m: "".join(x for x in m.groups() if x), s)      # S.A. -> sa, e.G. -> eg
    s = re.sub(r"[^\w\s&]", " ", s)
    return s.split()


def key(name: str | None) -> tuple[str, ...]:
    """The comparable form of a company name (see the module note)."""
    toks = [t for t in _raw_tokens(name) if t not in LEGAL_TOKENS and t not in GROUP_TOKENS and len(t) > 1]
    return tuple(toks)


def legal_country(name: str | None) -> str | None:
    for t in _raw_tokens(name):
        c = LEGAL_COUNTRY.get(t)
        if c:
            return c
    return None


def country_in_words(words: tuple[str, ...] | list[str]) -> str | None:
    found = {COUNTRY_TOKENS[w] for w in words if w in COUNTRY_TOKENS}
    return next(iter(found)) if len(found) == 1 else None


def is_joint(name: str | None) -> bool:
    """'NatWest and Sainsbury's': two parties named together. '& Co' and 'and Company' are part of one name."""
    parts = [p for p in _JOINT.split(name or "") if key(p)]
    return len(parts) >= 2


@dataclass
class Account:
    id: str
    name: str
    country: str | None
    domain: str | None
    keys: set[tuple[str, ...]] = field(default_factory=set)


@dataclass
class Index:
    """Every listed account by its keys and by each proper first part of its keys (for the shorter-name match)."""
    accounts: dict[str, Account] = field(default_factory=dict)
    by_key: dict[tuple[str, ...], set[str]] = field(default_factory=dict)
    by_prefix: dict[tuple[str, ...], set[tuple[str, tuple[str, ...]]]] = field(default_factory=dict)

    def add(self, acc: Account, names: list[str]) -> None:
        self.accounts[acc.id] = acc
        for n in names:
            k = key(n)
            if not k:
                continue
            acc.keys.add(k)
            self.by_key.setdefault(k, set()).add(acc.id)
            for i in range(1, len(k)):
                self.by_prefix.setdefault(k[:i], set()).add((acc.id, k[i:]))


@dataclass
class Match:
    action: str                       # link | review | none
    org_id: str | None = None
    candidates: list[str] = field(default_factory=list)
    rule: str = ""                    # exact | longer | shorter
    reason: str = ""


def _generic(k: tuple[str, ...]) -> bool:
    return len(k) == 1 and k[0] in GENERIC


def match(name: str | None, idx: Index, *, country: str | None = None, domain: str | None = None) -> Match:
    """Which listed account (if any) this company name is. Pure: reads only the index."""
    k = key(name)
    if not k:
        return Match("none", reason="empty name")
    hits: dict[str, str] = {}                      # account id -> rule
    for oid in idx.by_key.get(k, ()):
        hits[oid] = "exact"
    extra_country = None
    if not hits:
        if is_joint(name):
            return Match("none", reason="two companies named together")
        for i in range(len(k) - 1, 0, -1):         # longer: the account's name plus words (the longest account name that fits)
            pre, extra = k[:i], k[i:]
            ids = idx.by_key.get(pre)
            if not ids:
                continue
            descriptive = all(w in DESCRIPTIVE or w in COUNTRY_TOKENS for w in extra)
            distinctive = len(pre) >= 2 and len(" ".join(pre)) >= 8 and not all(w in GENERIC or w in DESCRIPTIVE for w in pre)
            if _generic(pre) or not (descriptive or distinctive):
                return Match("none", reason=f"'{' '.join(pre)}' plus other words is not enough")
            extra_country = country_in_words(extra)
            for oid in ids:
                hits[oid] = "longer"
            break
        if not hits and len(" ".join(k)) >= MIN_SHORT:      # shorter: the account's name minus descriptive words
            for oid, rest in idx.by_prefix.get(k, ()):
                if all(w in DESCRIPTIVE or w in COUNTRY_TOKENS for w in rest):
                    hits[oid] = "shorter"
        if not hits:
            return Match("none", reason="no listed account")
    ev_country = country or extra_country
    rule = next(iter(hits.values()))
    if rule != "exact":
        ev_country = ev_country or legal_country(name)
    ids = sorted(hits)
    if len(ids) > 1:
        same = [i for i in ids if ev_country and idx.accounts[i].country == ev_country]
        if domain:
            same = same or [i for i in ids if idx.accounts[i].domain == domain]
        if len(same) == 1:
            return Match("link", same[0], ids, hits[same[0]], "several accounts; the country picks one")
        return Match("review", None, ids, rule, f"{len(ids)} listed accounts fit")
    oid = ids[0]
    acc = idx.accounts[oid]
    same_site = bool(domain and acc.domain and domain == acc.domain)
    same_country = bool(ev_country and acc.country and ev_country == acc.country)
    if rule == "shorter" and len(" ".join(k)) < MIN_SHORT:
        return Match("none", None, ids, rule, "name too short")
    if (_generic(k) or (rule == "longer" and _generic(key(acc.name)))) and not (same_site or same_country):
        return Match("none", None, ids, rule, "a common word needs the same country or website")
    if rule != "exact" and ev_country and acc.country and ev_country != acc.country and not same_site:
        if rule == "longer" and ev_country in CORE:
            return Match("link", oid, ids, rule, "the account is the group; the finding is in one of our markets")
        return Match("none", None, ids, rule, f"a company in {ev_country}, the account is in {acc.country}")
    return Match("link", oid, ids, rule, "one listed account fits")


# ------------------------------------------------------------------------------------------------ database
def listed_accounts_sql(alias: str = "o") -> str:
    """Our listed accounts: on the master list or the lead list, or a candidate that was qualified; never a public body."""
    return (f"(({alias}.in_master_list OR {alias}.list_eligibility IS NOT NULL OR EXISTS (SELECT 1 FROM new_company_candidates nc "
            f"WHERE nc.organization_id={alias}.id AND nc.status='qualified')) AND {alias}.entity_type <> 'public_body')")


def build_index(conn: Conn) -> Index:
    idx = Index()
    rows = qa(conn, f"""SELECT o.id::text AS id, o.display_name, o.legal_name, o.country_code, o.canonical_domain,
                               coalesce((SELECT array_agg(a.alias) FROM organization_aliases a WHERE a.organization_id=o.id), '{{}}') AS aliases
                        FROM organizations o WHERE {listed_accounts_sql()}""")      # noqa: S608
    for r in rows:
        acc = Account(r["id"], r["display_name"], (r["country_code"] or "").upper() or None, r["canonical_domain"])
        idx.add(acc, [n for n in [r["display_name"], r["legal_name"], *(r["aliases"] or [])] if n])
    return idx


def link_events(conn: Conn, org_id: str, names: list[str], *, now: datetime | None = None, since: datetime | None = None,
                via: str = "account_match") -> int:
    """Links every unmatched finding with one of these company names to the account, adds the spellings as aliases, and judges each finding
    again as if it had matched on arrival. Returns how many findings were linked."""
    from ..ingest.process import finish_event
    now = now or datetime.now(timezone.utc)
    for n in names:
        nn = normalize_name(n)
        if nn:
            conn.execute("INSERT INTO organization_aliases(organization_id, alias, alias_norm, source_ref) VALUES (%s,%s,%s,%s) ON CONFLICT DO NOTHING",
                         (org_id, n, nn, via))
    rows = conn.execute("UPDATE events SET subject_org_id=%s WHERE subject_org_id IS NULL AND subject_name_raw = ANY(%s) "
                        "AND (%s::timestamptz IS NULL OR coalesce(event_at, pub_at, first_observed_at) > %s) "
                        "RETURNING id, attrs->>'notice_id' AS notice_id", (org_id, names, since, since)).fetchall()
    linked = 0
    for r in rows:
        if r["notice_id"]:
            conn.execute("UPDATE procurement_notices SET buyer_org_id=%s WHERE notice_id=%s AND buyer_org_id IS NULL", (org_id, r["notice_id"]))
        try:
            with conn.transaction():                     # one bad finding never stops the others
                finish_event(conn, str(r["id"]), now=now)
            linked += 1
        except Exception as exc:  # noqa: BLE001
            conn.execute("UPDATE events SET attrs = attrs || %s::jsonb WHERE id=%s", (jb({"relink_error": f"{type(exc).__name__}: {exc}"[:200]}), r["id"]))
    return linked


def open_review(conn: Conn, name: str, m: Match, *, country: str | None, event_ids: list[str]) -> str | None:
    """One open review per company name: the identity review queue that people and the automatic matcher work through."""
    nk = normalize_name(name)
    if q1(conn, "SELECT 1 FROM identity_reviews WHERE status='open' AND features->>'kind'='event_subject' AND features->>'name_norm'=%s", (nk,)):
        return None
    row = conn.execute("INSERT INTO identity_reviews(raw_company_name, candidate_org_ids, reason, features) VALUES (%s,%s::uuid[],'ambiguous_match',%s) RETURNING id",
                       (name, m.candidates, jb({"kind": "event_subject", "name_norm": nk, "country": country, "event_ids": event_ids[:50],
                                                "rule": m.rule, "why": m.reason}))).fetchone()
    return str(row["id"]) if row else None


def link_review_events(conn: Conn, review: dict[str, Any], org_id: str) -> int:
    """A link decision on a finding's company name (a person's or the automatic matcher's): link those findings."""
    feats = review.get("features") or {}
    if feats.get("kind") != "event_subject":
        return 0
    return link_events(conn, org_id, [review["raw_company_name"]], via="identity_review")


def match_one(conn: Conn, idx: Index, name: str, *, country: str | None = None, domain: str | None = None, now: datetime | None = None,
              since: datetime | None = None) -> tuple[Match, int]:
    """Matches one company name and acts on it: links its findings, or opens a review. Returns the match and the findings linked."""
    m = match(name, idx, country=country, domain=domain)
    if m.action == "link" and m.org_id:
        return m, link_events(conn, m.org_id, [name], now=now, since=since)
    if m.action == "review":
        ids = [str(r["id"]) for r in qa(conn, "SELECT id FROM events WHERE subject_org_id IS NULL AND subject_name_raw=%s LIMIT 50", (name,))]
        open_review(conn, name, m, country=country, event_ids=ids)
    return m, 0


def run(conn: Conn, *, limit: int = 400, now: datetime | None = None, idx: Index | None = None) -> dict[str, int]:
    """The lane: unmatched private findings of the last 120 days not yet looked at under this VERSION, one decision per company name.
    The first runs are the backfill; afterwards only new findings are looked at (cheap: one indexed query that finds nothing)."""
    now = now or datetime.now(timezone.utc)
    since = now - timedelta(days=WINDOW_DAYS)
    rows = qa(conn, "SELECT id, subject_name_raw AS name, market_country, attrs->>'subject_domain' AS domain FROM events "
                    "WHERE subject_org_id IS NULL AND lane='private' AND subject_name_raw IS NOT NULL AND length(subject_name_raw) > 2 "
                    "AND coalesce(event_at, pub_at, first_observed_at) > %s AND coalesce((attrs->>'account_match_v')::int, 0) < %s "
                    "ORDER BY first_observed_at DESC LIMIT %s", (since, VERSION, limit))
    out = {"names": 0, "linked": 0, "reviews": 0}
    if not rows:
        return out
    idx = idx or build_index(conn)
    by_name: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        by_name.setdefault(r["name"], []).append(r)
    for name, evs in by_name.items():
        countries = {e["market_country"] for e in evs if e["market_country"]}
        country = next(iter(countries)) if len(countries) == 1 else None
        domain = next((e["domain"] for e in evs if e["domain"]), None)
        m, n = match_one(conn, idx, name, country=country, domain=domain, now=now, since=since)
        out["names"] += 1
        out["linked"] += n
        out["reviews"] += int(m.action == "review")
        conn.execute("UPDATE events SET attrs = attrs || %s::jsonb WHERE id = ANY(%s::uuid[]) AND subject_org_id IS NULL",
                     (jb({"account_match_v": VERSION}), [str(e["id"]) for e in evs]))
    return out
