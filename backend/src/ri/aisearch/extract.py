"""Brand and recommendation extraction, rules version (spec 4.3 steps 4-5; GEO-009). Pure functions over the answer text: no network, no model.

Mentions
    Every alias of every active brand (name, tracker aliases, site domain) is matched on word boundaries; short all-capital names and the
    names listed in rules/geo_sources.yaml match only with their exact capitals ("Sii", "GFT"). Overlapping matches keep the longest, so
    "The Codest" and "Codest" are one mention. One mention per answer x brand counts in metrics; all spans are kept (character offsets
    into the answer text as Python str indices, i.e. Unicode code points).

Structure
    Markdown lists are read line by line: numbered items ("1.", "2)", "### 1. Name") form *ordered* lists, bullets and table rows form
    *unordered* ones. Sub-bullets, indented lines and the paragraphs under a numbered heading belong to their item. A brand is *listed*
    when it is named in the head (first line) of an item; its rank is the item's position in an ordered list, and NULL in an unordered
    list or in prose (spec: rank only explicit ordered candidate lists). A numbered list is presentation order, not a stated ranking: the
    metric definitions say so.

Recommendation relation (per brand)
    negative     a negative cue near the mention ("avoid", "not recommend", ...), or the list's lead-in is negative
    explicit     listed as a candidate without a condition, or recommended in prose ("I recommend", "a strong choice")
    conditional  listed / recommended with a condition in the same sentence ("if you need", "depending on", "may suit")
    comparison   compared with another firm without a verdict ("vs", "compared with", or a comparison prompt)
    incidental   named without any of the above
    *Recommended* in metrics = explicit or conditional; *positive* = explicit only.

Confidence is "low" (goes to the review queue) for prose recommendations, a negative cue next to a negation ("no complaints"), a head
naming several brands, or a match only through a short alias. Bold item heads that match no known brand are kept as *candidates* for
the newly-discovered-brands queue; they are never counted as brands until a person accepts them.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any

VERSION = "rules-1"
RECOMMENDED = ("explicit", "conditional")

NEG_RX = re.compile(r"\b(avoid|steer clear|(?:would|do|does|did|could)\s*n[o']t\s+recommend|not\s+recommend(?:ed)?|cannot\s+recommend|can't\s+recommend|"
                    r"not\s+(?:a\s+)?(?:good|great|strong|suitable|ideal)\s+(?:fit|choice|option)|poor\s+(?:reviews?|reputation|quality|communication)|"
                    r"complaints?|red\s+flags?|negative\s+reviews?|lawsuits?|unreliable|missed\s+deadlines|high\s+turnover|"
                    r"nicht\s+empfehlen|abraten|unzuverlässig|nie\s+polecam|odradzam|unikać|unikaj|negatywne\s+opinie|skargi)\b", re.I)
NEGATION_RX = re.compile(r"\b(no|not|never|without|few|zero|keine?n?|brak|bez)\W+(?:\w+\W+){0,2}$", re.I)
COND_RX = re.compile(r"\b(if\s+(?:you|your|the|budget|cost)|depending\s+on|may\s+(?:suit|fit|be\s+(?:a\s+)?(?:good|suitable|worth|an?\s+option))|"
                     r"might\s+(?:suit|fit|be)|could\s+(?:suit|fit|be\s+(?:a\s+)?(?:good|suitable|an?\s+option))|worth\s+considering\s+if|"
                     r"(?:best|better|good)\s+(?:suited\s+)?(?:only\s+)?if|provided\s+(?:that|you)|as\s+long\s+as|"
                     r"falls|wenn\s+(?:Sie|Ihr)|je\s+nach|abhängig\s+von|jeśli|jeżeli|w\s+zależności\s+od|o\s+ile)\b", re.I)
REC_RX = re.compile(r"\b(recommend(?:ed)?|(?:strong|good|solid|safe|top|great)\s+(?:choice|option|candidate|fit|bet|pick)s?|worth\s+(?:evaluating|considering|shortlisting|a\s+look)|"
                    r"shortlist|well[- ]suited|stands?\s+out|consider(?:ing)?|check\s+out|empfehl\w*|polecam\w*|warto\s+rozważyć|rozważ\w*|sprawdź|godn\w+\s+uwagi)\b", re.I)
CMP_RX = re.compile(r"(\bvs\.?\b|\bversus\b|\bcompared\s+(?:to|with)\b|\bin\s+comparison\b|\bwhereas\b|\bthan\b|\bim\s+Vergleich\b|\bw\s+porównaniu\b)", re.I)
ITEM_RX = re.compile(r"^(?P<indent>[ \t]*)(?:(?P<hashes>#{1,6})[ \t]+)?(?:\*\*|__)?(?:(?P<num>\d{1,2})[.)]|(?P<bullet>[-*•+]))[ \t]+")
HEADING_RX = re.compile(r"^[ \t]*#{1,6}[ \t]+\S")
TABLE_SEP_RX = re.compile(r"^\s*\|?\s*:?-{2,}")
BOLD_RX = re.compile(r"\*\*([^*\n]{2,80}?)\*\*|__([^_\n]{2,80}?)__")
SENT_RX = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9ÄÖÜĄĆĘŁŃÓŚŹŻ\"'(*])|\n")
GENERIC_HEADS = re.compile(r"^(pros?|cons?|why|strengths?|weaknesses?|key\s+\w+|summary|overview|notes?|tips?|recommendation|considerations?|"
                           r"conclusion|example|option\s+\d|step\s+\d|tier\s+\d|criteria|services?|cost|pricing|location|best\s+for|"
                           r"specialt(?:y|ies)|expertise|focus|clients?|size|founded|headquarters?|rates?)\b", re.I)


@dataclass
class Item:
    start: int
    head_end: int
    end: int
    ordered: bool
    heading: bool
    indent: int
    list_no: int
    position: int = 0                      # 1-based position within its list
    lead_in: str = ""
    number: int | None = None
    table: bool = False


@dataclass
class Extraction:
    mentions: dict[str, dict[str, Any]] = field(default_factory=dict)          # brand_id -> {spans, first_offset, aliases}
    recommendations: dict[str, dict[str, Any]] = field(default_factory=dict)   # brand_id -> {relation, rank, in_ordered_list, rationale, confidence}
    detail: dict[str, Any] = field(default_factory=dict)


# ---------------------------------------------------------------------------------------------------------------------------- mentions
@lru_cache(maxsize=4096)
def _alias_rx(alias: str, exact: bool) -> re.Pattern[str]:
    body = r"\s+".join(re.escape(w) for w in alias.split())        # "Future Processing" also across a line break or a double space
    return re.compile(rf"(?<![\w]){body}(?![\w])", 0 if exact else re.I)


def find_mentions(text: str, brands: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """brand id -> spans. Overlapping matches (within or across brands) keep the longest, then the earliest."""
    hits: list[tuple[int, int, str, str]] = []
    for b in brands:
        exact = set(b.get("exact_aliases") or [])
        for alias in dict.fromkeys([*(b.get("aliases") or []), b["name"]]):
            for m in _alias_rx(alias, alias in exact).finditer(text or ""):
                hits.append((m.start(), m.end(), str(b["id"]), alias))
    hits.sort(key=lambda h: (h[0], -(h[1] - h[0])))
    taken: list[tuple[int, int]] = []
    out: dict[str, dict[str, Any]] = {}
    for s, e, bid, alias in hits:
        if any(s < te and e > ts for ts, te in taken):
            continue
        taken.append((s, e))
        d = out.setdefault(bid, {"spans": [], "aliases": []})
        d["spans"].append([s, e])
        if alias not in d["aliases"]:
            d["aliases"].append(alias)
    for d in out.values():
        d["spans"].sort()
        d["first_offset"] = d["spans"][0][0]
    return out


# ---------------------------------------------------------------------------------------------------------------------------- structure
def parse_items(text: str) -> list[Item]:
    """Top-level list items with their character ranges (see module docstring).

    A numbered item continues the previous ordered list when its number follows on (2 after 1) and no plain heading came between, even
    across unindented paragraphs (models often write them); "1." or a heading starts a new list. Bullets form one list until a paragraph
    or heading interrupts them. Table rows (after the header) are one unordered list per table."""
    items: list[Item] = []
    cur: Item | None = None
    list_no = 0
    hard = soft = False           # heading since the last item / paragraph since the last item
    blank = False
    prev_table = False
    pos = 0
    para: list[str] = []          # the paragraph before a list: its lead-in
    start, body, indent = 0, "", 0

    def close() -> None:                  # reads the current line's variables (start, body, ...) from the loop below
        nonlocal cur
        if cur is not None:
            cur.end = start
            cur = None

    def open_item(ordered: bool, heading: bool, head_start: int, number: int | None, table: bool) -> None:
        nonlocal cur, list_no, hard, soft
        last = items[-1] if items else None
        if ordered:
            same = bool(last and last.ordered and not hard and number is not None and last.number is not None and number == last.number + 1)
        elif table:
            same = bool(last and last.table and prev_table)
        else:
            same = bool(last and not last.ordered and not last.table and not hard and not soft)
        if not same:
            list_no += 1
        it = Item(head_start, start + len(body), pos, ordered, heading, indent, list_no, number=number, table=table,
                  lead_in=(last.lead_in if same and last else " ".join(para)[-240:]))
        it.position = last.position + 1 if same and last else 1
        items.append(it)
        cur = it
        hard = soft = False

    for line in (text or "").splitlines(keepends=True):
        start, pos = pos, pos + len(line)
        body = line.rstrip("\n")
        stripped = body.strip()
        indent = len(body.expandtabs(4)) - len(body.expandtabs(4).lstrip(" "))
        m = ITEM_RX.match(body)

        if not stripped:
            blank = True
            if not (cur is not None and cur.table):
                prev_table = False
            continue
        if stripped.startswith("|"):
            close()
            if TABLE_SEP_RX.match(stripped) or not prev_table:      # header row or separator
                prev_table = True
                blank = False
                continue
            open_item(False, False, start + body.index("|") + 1, None, True)
            prev_table = True
            blank = False
            continue
        prev_table = False
        if m and m.group("num") and (indent <= 1 or m.group("hashes")):
            close()
            open_item(True, bool(m.group("hashes")), start + m.end(), int(m.group("num")), False)
        elif m and m.group("bullet") and not m.group("hashes"):
            if cur is not None and (cur.ordered or cur.heading or indent > cur.indent):
                cur.end = pos                                   # sub-bullet of the current item
            else:
                close()
                open_item(False, False, start + m.end(), None, False)
        elif HEADING_RX.match(body):
            close()
            hard = True
            para = [stripped.lstrip("#").strip()]
        elif cur is not None and (indent > 0 or not blank or cur.heading):
            cur.end = pos                                       # continuation of the item
        else:
            close()
            soft = True
            para = [*para, stripped] if not blank else [stripped]
        blank = False
    if cur is not None:
        cur.end = pos
    return items


def _head(text: str, it: Item) -> str:
    return text[it.start:it.head_end]


def _bold_name(head: str) -> str | None:
    m = BOLD_RX.search(head)
    if not m:
        return None
    name = (m.group(1) or m.group(2) or "").strip(" :–—-.")
    if not name or GENERIC_HEADS.match(name) or len(name.split()) > 5 or not re.match(r"[A-Z0-9ÄÖÜĄĆĘŁŃÓŚŹŻ]", name):
        return None
    return name


def _sentence(text: str, offset: int, lo: int = 0, hi: int | None = None) -> str:
    hi = len(text) if hi is None else hi
    seg = text[lo:hi]
    rel = offset - lo
    starts = [0] + [m.end() for m in SENT_RX.finditer(seg)]
    s = max(x for x in starts if x <= rel)
    nxt = [x for x in starts if x > rel]
    return seg[s:(nxt[0] if nxt else len(seg))].strip()


def _negative(ctx: str) -> tuple[bool, bool]:
    """(negative cue present, guarded by a nearby negation)."""
    m = NEG_RX.search(ctx)
    if not m:
        return False, False
    return True, bool(NEGATION_RX.search(ctx[:m.start()]))


# ---------------------------------------------------------------------------------------------------------------------------- main
def extract(text: str, brands: list[dict[str, Any]], *, prompt_kind: str = "commercial") -> Extraction:
    """Mentions, per-brand recommendation relation and rank, list structure and candidate names for one answer."""
    text = text or ""
    ex = Extraction()
    ex.mentions = find_mentions(text, brands)
    items = parse_items(text)
    by_id = {str(b["id"]): b for b in brands}
    known_heads: dict[int, list[str]] = {}
    for bid, m in ex.mentions.items():
        for s, _e in m["spans"]:
            for i, it in enumerate(items):
                if it.start <= s < it.head_end:
                    known_heads.setdefault(i, [])
                    if bid not in known_heads[i]:
                        known_heads[i].append(bid)
    # ordered shortlist: an ordered list with at least two candidate items (a known brand or a bold proper name in the head)
    lists: dict[int, list[int]] = {}
    for i, it in enumerate(items):
        lists.setdefault(it.list_no, []).append(i)
    candidates: list[str] = []
    list_detail = []
    shortlist = False
    for no, idx in lists.items():
        heads = []
        for i in idx:
            bold = _bold_name(_head(text, items[i]))
            heads.append({"brands": [by_id[b]["key"] for b in known_heads.get(i, [])], "name": bold})
            if bold and not known_heads.get(i):
                candidates.append(bold)
        cand = sum(1 for h in heads if h["brands"] or h["name"])
        ordered = items[idx[0]].ordered
        shortlist = shortlist or (ordered and cand >= 2)
        list_detail.append({"list": no, "ordered": ordered, "items": len(idx), "candidate_items": cand, "heads": heads[:30]})
    for bid, m in ex.mentions.items():
        first = m["first_offset"]
        listed = next(((i, items[i]) for i in sorted(known_heads) if bid in known_heads[i]), None)
        low = all(len(a) <= 3 for a in m["aliases"])
        if listed:
            i, it = listed
            ctx = text[it.start:min(it.end, it.start + 400)]
            head_sentence = _sentence(text, max(first, it.start), it.start, it.end) if first >= it.start else _head(text, it)
            neg, guarded = _negative(ctx)
            lead_neg, _ = _negative(it.lead_in)
            rank = it.position if it.ordered else None
            if (neg and not guarded) or lead_neg:
                rel, conf = "negative", "low" if not neg else "high"
                rank = None
            elif COND_RX.search(head_sentence):
                rel, conf = "conditional", "high"
            else:
                rel, conf = "explicit", "high"
            if len(known_heads.get(i, [])) > 1 or guarded:
                conf = "low"
            rationale = ctx
            in_ordered = it.ordered
        else:
            sent = _sentence(text, first)
            neg, guarded = _negative(sent)
            rank, in_ordered, rationale = None, False, sent
            lead_in = sent.rstrip().endswith(":")       # "X and Y dominate, but the following are worth evaluating:" introduces a list
            if neg and not guarded:
                rel, conf = "negative", "high"
            elif REC_RX.search(sent) and prompt_kind != "comparison" and not lead_in:
                rel, conf = ("conditional" if COND_RX.search(sent) else "explicit"), "low"
            elif prompt_kind == "comparison" or CMP_RX.search(sent):
                rel, conf = "comparison", "high" if prompt_kind == "comparison" else "low"
            else:
                rel, conf = "incidental", "high"
            if guarded:
                conf = "low"                            # "no complaints": a negative word that is not a negative statement
        ex.recommendations[bid] = {"relation": rel, "rank": rank, "in_ordered_list": in_ordered, "rationale": rationale[:400].strip(),
                                   "confidence": "low" if low else conf}
    ex.detail = {"ordered_shortlist": shortlist, "lists": list_detail[:10], "candidates": list(dict.fromkeys(candidates))[:30]}
    return ex


__all__ = ["VERSION", "RECOMMENDED", "extract", "find_mentions", "parse_items"]
