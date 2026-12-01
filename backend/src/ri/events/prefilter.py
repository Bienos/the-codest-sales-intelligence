"""Free name check before the AI reads an item from a generic news or regulator feed.

Why (1 Dec 2026, production, 30 days): about 40 generic feeds ("attention-*" press, "regulator-*") cost about 1,000 AI reads for about 35
verified signals, while a company's own newsroom, job boards and tenders brought most of the rest. So an item from a GENERIC feed (source family
``attention`` or ``regulatory``) goes to the AI only when its title or summary

* names one of our accounts: its display name, legal name, an alias (``organization_aliases``) or the name without its legal ending
  ("Kestrel Bank plc" -> "Kestrel Bank"), on whole words; a one-word name must be written with a capital letter and must not be a common word
  (``rules/prefilter.yaml``, ``common_words``); or
* for new-company discovery, names a sector we sell to AND a kind of news that becomes a signal (funding, a new technology leader, a vendor
  chosen, a programme or migration launched, a licence, an acquisition; ``sectors`` and ``signal_patterns``).

Everything else is stored as seen (``raw_meta.triage = 'skipped_no_account'``) and costs nothing. A company's own newsroom, careers pages,
vendors, tenders, job boards, registries and page checks are never filtered here. The older word check (``triage.looks_relevant``) still runs
first. The index of names is built once per run (``AccountIndex.build``) and kept in memory for that run only.
"""
from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from ..db import Conn, qa

PATH = Path(__file__).resolve().parents[3] / "rules" / "prefilter.yaml"
GENERIC_FAMILIES = ("attention", "regulatory")
SKIP = "skipped_no_account"
MAX_WORDS = 6                 # the longest name looked for, in words
SUMMARY_CHARS = 700           # how much of the summary is read (the same as the word check)

# Legal endings left out to make a name's short form. Matched as whole trailing words after normalising ("S.A." -> "s a").
_LEGAL_TAILS = [t.split() for t in (
    "sp z o o", "spolka z ograniczona odpowiedzialnoscia", "spolka akcyjna", "s a", "a s", "s p a", "s r l", "b v", "n v", "a g", "s e", "s c a",
    "ltd", "limited", "plc", "gmbh", "ag", "se", "sa", "nv", "bv", "ab", "publ", "asa", "as", "oy", "oyj", "spa", "srl", "inc", "llc", "llp", "lp",
    "corp", "corporation", "co", "company", "kg", "kgaa", "ug", "ltda", "pty", "sarl", "sas", "eg", "e g", "eu", "uk",
    "group", "groep", "gruppe", "grupa", "gruppen", "koncern", "holding", "holdings", "the")]
_LEAD = {"the"}
_LETTERS = str.maketrans({"ł": "l", "Ł": "L", "ø": "o", "Ø": "O", "æ": "ae", "Æ": "AE", "ß": "ss", "đ": "d", "Đ": "D", "ı": "i"})


@lru_cache(maxsize=1)
def _rules() -> dict[str, Any]:
    return yaml.safe_load(PATH.read_text(encoding="utf-8")) or {}


@lru_cache(maxsize=1)
def _discovery_rx() -> tuple[re.Pattern, re.Pattern]:
    cfg = _rules()

    def build(words: list[str]) -> re.Pattern:
        return re.compile(r"\b(?:" + "|".join(f"(?:{w})" for w in words) + r")\b", re.I)
    return build(cfg["sectors"]), build(cfg["signal_patterns"])


@lru_cache(maxsize=1)
def common_words() -> frozenset[str]:
    return frozenset(norm(w) for w in _rules().get("common_words") or [])


def rules_version() -> str:
    return hashlib.sha256(PATH.read_bytes()).hexdigest()[:10]


def norm(text: str | None) -> str:
    """Lower case, accents off, every run of other characters one space: "Société Générale S.A." -> "societe generale s a"."""
    t = unicodedata.normalize("NFKD", str(text or "")).translate(_LETTERS)
    t = "".join(c for c in t if not unicodedata.combining(c)).casefold().replace("&", " and ")
    return " ".join(re.findall(r"[a-z0-9]+", t))


def short_forms(name: str | None) -> list[str]:
    """The name and its forms without legal endings, each normalised: "Kestrel Bank Group plc" -> ["kestrel bank group plc", "kestrel bank"]."""
    words = norm(name).split()
    out = [" ".join(words)] if words else []
    while words and words[0] in _LEAD:
        words = words[1:]
    changed = True
    while changed and words:
        changed = False
        for tail in _LEGAL_TAILS:
            if len(words) > len(tail) and words[-len(tail):] == tail:
                words = words[:-len(tail)]
                changed = True
                break
    if words:
        out.append(" ".join(words))
    return list(dict.fromkeys(out))


def usable(key: str) -> bool:
    """A name worth looking for: at least three letters, not a lone common word, not longer than MAX_WORDS words."""
    words = key.split()
    if not words or len(words) > MAX_WORDS or len(key.replace(" ", "")) < 3:
        return False
    if len(words) == 1 and (key in common_words() or key.isdigit()):
        return False
    return not all(w in common_words() for w in words)


@dataclass
class AccountIndex:
    """Normalised account names -> organisation ids, by number of words. ``mentions`` reads a text once, word by word."""
    names: dict[str, set[str]] = field(default_factory=dict)
    lengths: tuple[int, ...] = ()

    @classmethod
    def from_names(cls, rows: list[tuple[str, str]]) -> "AccountIndex":
        names: dict[str, set[str]] = {}
        for org_id, name in rows:
            for key in short_forms(name):
                if usable(key):
                    names.setdefault(key, set()).add(str(org_id))
        return cls(names, tuple(sorted({len(k.split()) for k in names}, reverse=True)))

    @classmethod
    def build(cls, conn: Conn) -> "AccountIndex":
        """Our accounts: every company the Accounts page lists (target accounts, those being filled in, the rest of the lead list and the
        workbooks) and every starred company, with their legal names and aliases. One query per run."""
        from ..target_market import account_workspace_sql
        rows = qa(conn, f"""
            WITH acc AS (SELECT o.id FROM organizations o WHERE {account_workspace_sql('o')}
                         UNION SELECT organization_id FROM watchlist)
            SELECT o.id, o.display_name AS name FROM organizations o JOIN acc USING (id)
            UNION ALL SELECT o.id, o.legal_name FROM organizations o JOIN acc USING (id) WHERE o.legal_name IS NOT NULL
            UNION ALL SELECT a.organization_id, a.alias FROM organization_aliases a JOIN acc ON acc.id=a.organization_id""")   # noqa: S608 - fixed SQL
        return cls.from_names([(str(r["id"]), r["name"]) for r in rows if r["name"]])

    def version(self) -> str:
        """Changes when an account's name is added or removed: items skipped under an older index are checked once more (``recheck``)."""
        return hashlib.sha256("\n".join(sorted(self.names)).encode()).hexdigest()[:10] + "-" + rules_version()

    def mentions(self, text: str | None) -> str | None:
        """The first account name the text mentions on whole words, else None. A one-word name counts only when written with a capital."""
        if not self.names or not text:
            return None
        raw = re.findall(r"\S+", unicodedata.normalize("NFKC", text))
        toks: list[tuple[str, bool]] = []
        for w in raw:                    # keep, for every normalised word, whether the original word began with a capital or a digit
            for part in norm(w).split():
                toks.append((part, bool(w[:1]) and (w[:1].isupper() or w[:1].isdigit())))
        words = [t for t, _ in toks]
        for i in range(len(words)):
            for n in self.lengths:
                if i + n > len(words):
                    continue
                key = " ".join(words[i:i + n])
                if key in self.names and (n > 1 or toks[i][1]):
                    return key
        return None


def discovery_hit(text: str | None) -> bool:
    """A sector we sell to and a kind of news that becomes a signal, both in the text: a possible new company worth one read."""
    s, v = _discovery_rx()
    t = text or ""
    return bool(s.search(t) and v.search(t))


def is_generic(source_family: str | None, collection_method: str | None = None) -> bool:
    """A generic news or regulator feed: the only sources this check applies to."""
    return (source_family or "") in GENERIC_FAMILIES and (collection_method or "") not in ("internal", "search", "official_api")


def check(index: AccountIndex, title: str | None, body: str | None) -> str | None:
    """Why the AI should read this item: 'account:<name>' or 'discovery'; None means skip it at no cost."""
    blob = f"{title or ''}\n{(body or '')[:SUMMARY_CHARS]}"
    hit = index.mentions(blob)
    if hit:
        return f"account:{hit}"
    return "discovery" if discovery_hit(blob) else None


def recheck(conn: Conn, index: AccountIndex | None = None, *, limit: int = 500, days: int = 21) -> int:
    """Items skipped by this check under an older index (new accounts since) or older rules are checked once more; the ones that now pass
    are queued for the AI. Returns how many were queued."""
    if not conn.execute("SELECT 1 FROM source_documents WHERE raw_meta->>'triage'=%s AND content_text IS NOT NULL "
                        "AND fetched_at > now() - make_interval(days => %s) LIMIT 1", (SKIP, days)).fetchone():
        return 0
    index = index or AccountIndex.build(conn)
    v = index.version()
    n = 0
    for r in conn.execute("SELECT id, title, coalesce(content_text, excerpt) AS body FROM source_documents WHERE raw_meta->>'triage'=%s "
                          "AND coalesce(raw_meta->>'prefilter_v','') <> %s AND content_text IS NOT NULL AND fetched_at > now() - make_interval(days => %s) LIMIT %s",
                          (SKIP, v, days, limit)).fetchall():
        if check(index, r["title"], r["body"]):
            conn.execute("UPDATE source_documents SET raw_meta = (raw_meta - 'triage' - 'prefilter_v') || '{\"pending_extraction\": true}'::jsonb WHERE id=%s", (r["id"],))
            n += 1
        else:
            conn.execute("UPDATE source_documents SET raw_meta = raw_meta || jsonb_build_object('prefilter_v', %s::text) WHERE id=%s", (v, r["id"]))
    return n
