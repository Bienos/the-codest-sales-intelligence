"""Items on a company's own pages, and what is new since the last look.

A careers page, a newsroom, a blog or an investor page is a list: job adverts, press releases, posts, reports. Storing the whole page as one
document (what the page check did before 1 Dec 2026) says only "something changed" and makes the AI read the whole page again. This module
reads the list instead:

* ``extract_items`` turns a page into items: (address, title, date when the page shows one). Careers pages keep links that look like one
  job advert (a role word in the title, or an advert-shaped address); the other pages keep links into the section (deeper than the section
  page, a real headline of three words or more). Navigation, pagination, tag and share links are left out.
* ``fingerprint`` is the stable key of an item: its normalised address (no tracking parameters, no fragment, no www, no trailing slash)
  plus its normalised title. Reordering a page changes nothing; a new advert or post is a new fingerprint.
* ``diff`` compares a page's items with the endpoint's last-seen set (``endpoint_items``). The first look takes the baseline: items are
  recorded and only the ones dated within ``FIRST_SCAN_DAYS`` count as new, so a first look never floods the signals.

No fetching here: ``sources.account_scan`` reads the page (robots.txt honoured, the safe client) and passes the HTML in.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from typing import Any
from urllib.parse import parse_qsl, urlencode, urljoin, urlparse, urlunparse

FIRST_SCAN_DAYS = 30           # on an endpoint's first check, only items dated within this many days count as new
MAX_ITEMS = 120                # items kept from one page
MAX_HTML = 2_000_000
CLOSE_AFTER_MISSES = 2         # a careers-page advert missing from this many successful checks in a row is closed

PAGE_KINDS = ("careers", "newsroom", "blog", "investor")

# ---------------------------------------------------------------------------------------------------------------- normalising
_TRACKING = re.compile(r"^(utm_\w+|fbclid|gclid|mc_cid|mc_eid|ref|ref_src|source|src|trk|_hs\w+|hsCtaTracking|igshid|si)$", re.I)


def _parses(url: str) -> bool:
    """A malformed link ("http://[broken") makes urlparse raise ValueError; it is skipped instead of failing the page."""
    try:
        urlparse(url)
        return True
    except ValueError:
        return False


def norm_url(url: str) -> str:
    """Lower-case scheme and host, no www., no fragment, no tracking parameters (the rest sorted), no trailing slash."""
    u = urlparse((url or "").strip())
    host = (u.hostname or "").lower().removeprefix("www.")
    if u.port and u.port not in (80, 443):
        host = f"{host}:{u.port}"
    query = urlencode(sorted((k, v) for k, v in parse_qsl(u.query, keep_blank_values=True) if not _TRACKING.match(k)))
    path = re.sub(r"/{2,}", "/", u.path or "/").rstrip("/") or "/"
    return urlunparse(("https" if u.scheme in ("http", "https", "") else u.scheme.lower(), host, path, "", query, ""))


def norm_title(title: str | None) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s&+#./-]", " ", (title or "").lower())).strip(" .-/")


def fingerprint(url: str, title: str | None) -> str:
    return hashlib.sha256(f"{norm_url(url)}|{norm_title(title)}".encode()).hexdigest()[:40]


# ---------------------------------------------------------------------------------------------------------------- dates
_MONTHS = {m: i for i, names in enumerate([
    ("jan", "january", "januar", "jänner", "stycznia", "styczeń", "tammikuu", "januari"),
    ("feb", "february", "februar", "lutego", "luty", "helmikuu", "februari"),
    ("mar", "march", "märz", "maerz", "marca", "marzec", "maaliskuu", "mars"),
    ("apr", "april", "kwietnia", "kwiecień", "huhtikuu"),
    ("may", "mai", "maja", "maj", "toukokuu"),
    ("jun", "june", "juni", "czerwca", "czerwiec", "kesäkuu"),
    ("jul", "july", "juli", "lipca", "lipiec", "heinäkuu"),
    ("aug", "august", "sierpnia", "sierpień", "elokuu", "augusti"),
    ("sep", "sept", "september", "września", "wrzesień", "syyskuu"),
    ("oct", "october", "oktober", "października", "październik", "lokakuu", "okt"),
    ("nov", "november", "listopada", "listopad", "marraskuu"),
    ("dec", "december", "dezember", "grudnia", "grudzień", "joulukuu", "dez"),
], start=1) for m in names}
_MONTH_RX = "|".join(sorted((re.escape(m) for m in _MONTHS), key=len, reverse=True))
_ISO = re.compile(r"\b(20\d\d)-(\d\d)-(\d\d)")
_DMY = re.compile(r"\b(\d{1,2})[./](\d{1,2})[./](20\d\d)\b")
_D_MON_Y = re.compile(rf"\b(\d{{1,2}})\.?\s+({_MONTH_RX})\.?,?\s+(20\d\d)\b", re.I)
_MON_D_Y = re.compile(rf"\b({_MONTH_RX})\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?,?\s+(20\d\d)\b", re.I)


def parse_date(text: str | None) -> datetime | None:
    """The first date in a short text: 2026-11-20, 20.11.2026, 20/11/2026 (day first), 20 November 2026, Nov 20, 2026 (English, German,
    Polish and Nordic month names). None when there is none or it is not a real day."""
    t = (text or "")[:400]
    for rx, order in ((_ISO, "ymd"), (_D_MON_Y, "dmy"), (_MON_D_Y, "mdy"), (_DMY, "dmy")):
        m = rx.search(t)
        if not m:
            continue
        a, b, c = m.groups()
        try:
            if order == "ymd":
                y, mo, d = int(a), int(b), int(c)
            elif order == "dmy":
                d, y = int(a), int(c)
                mo = int(b) if b.isdigit() else _MONTHS[b.lower()]
            else:
                mo, d, y = _MONTHS[a.lower()], int(b), int(c)
            return datetime(y, mo, d, tzinfo=timezone.utc)
        except (ValueError, KeyError):
            continue
    return None


# ---------------------------------------------------------------------------------------------------------------- reading a page
_BLOCKS = {"article", "li", "tr", "div", "section"}
_HEADINGS = {"h1", "h2", "h3", "h4", "h5", "h6"}
_SKIP = {"script", "style", "noscript", "svg", "template"}
_CHROME = {"nav", "header", "footer"}


@dataclass
class _Link:
    href: str
    text: str
    block: int                 # index of the innermost block element around the link (-1: none)
    in_chrome: bool


class _Parser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.links: list[_Link] = []
        self.blocks: list[dict[str, Any]] = []        # per block: heading text, date, number of links
        self._stack: list[tuple[str, int]] = []       # (tag, block index or -1)
        self._skip = 0
        self._chrome = 0
        self._a: dict[str, Any] | None = None
        self._h: list[str] | None = None

    def _block(self) -> int:
        for _, b in reversed(self._stack):
            if b >= 0:
                return b
        return -1

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in _SKIP:
            self._skip += 1
            return
        if tag in _CHROME:
            self._chrome += 1
        if tag in ("br", "img", "meta", "link", "input", "hr", "source", "wbr"):
            if tag == "img" and self._a is not None and a.get("alt"):
                self._a["alt"] = a.get("alt")
            return
        b = -1
        if tag in _BLOCKS:
            self.blocks.append({"heading": None, "date": None, "links": 0, "text": [], "parent": self._block()})
            b = len(self.blocks) - 1
        self._stack.append((tag, b))
        if tag == "time":
            cur = self._block()
            if cur >= 0 and self.blocks[cur]["date"] is None:
                self.blocks[cur]["date"] = parse_date(a.get("datetime") or "")
        if tag == "a" and a.get("href") and _parses(a["href"]):
            self._a = {"href": a["href"], "text": [], "block": self._block(), "chrome": self._chrome > 0, "title": a.get("title") or a.get("aria-label")}
        if tag in _HEADINGS:
            self._h = []

    def handle_endtag(self, tag):
        if tag in _SKIP:
            self._skip = max(0, self._skip - 1)
            return
        if tag in _CHROME:
            self._chrome = max(0, self._chrome - 1)
        if tag == "a" and self._a is not None:
            text = " ".join(self._a["text"]).strip() or (self._a.get("title") or "") or (self._a.get("alt") or "")
            self.links.append(_Link(self._a["href"], re.sub(r"\s+", " ", text).strip(), self._a["block"], self._a["chrome"]))
            if self._a["block"] >= 0:
                self.blocks[self._a["block"]]["links"] += 1
            self._a = None
        if tag in _HEADINGS and self._h is not None:
            cur = self._block()
            text = re.sub(r"\s+", " ", " ".join(self._h)).strip()
            if cur >= 0 and text and not self.blocks[cur]["heading"]:
                self.blocks[cur]["heading"] = text
            self._h = None
        for i in range(len(self._stack) - 1, -1, -1):            # close up to the matching tag (HTML in the wild is not always well-formed)
            if self._stack[i][0] == tag:
                for _, b in reversed(self._stack[i:]):           # a closed block's links count in the block around it too
                    parent = self.blocks[b]["parent"] if b >= 0 else -1
                    if parent >= 0:
                        pb, cb = self.blocks[parent], self.blocks[b]
                        pb["links"] += cb["links"]
                        if not cb["links"]:                              # a card's date or headline often sits in a small block of its own
                            pb["date"] = pb["date"] or cb["date"]        # (a block with links is an item itself: its date stays its own)
                            pb["heading"] = pb["heading"] or cb["heading"]
                del self._stack[i:]
                break

    def handle_data(self, data):
        if self._skip or not data.strip():
            return
        if self._a is not None:
            self._a["text"].append(data.strip())
        if self._h is not None:
            self._h.append(data.strip())
        cur = self._block()
        if cur >= 0:
            blk = self.blocks[cur]
            if blk["date"] is None and len(blk["text"]) < 12:
                blk["text"].append(data.strip())
                blk["date"] = parse_date(data)


def _card(p: _Parser, b: int) -> tuple[str | None, datetime | None]:
    """(headline, date) of the card a link sits in: its own block, then up to two blocks around it, while the block holds at most four
    links (a long list's container is not one item's card, so the first item's date never spreads to the others)."""
    heading, when = None, None
    for _ in range(3):
        if b < 0 or p.blocks[b]["links"] > 4:
            break
        heading = heading or p.blocks[b]["heading"]
        when = when or p.blocks[b]["date"]
        b = p.blocks[b]["parent"]
    return heading, when


# words that make a link navigation, not an item
_NAV = re.compile(r"^(home|about( us)?|contact( us)?|apply( now)?|read more|learn more|more|mehr|weiterlesen|czytaj (dalej|więcej)|więcej|see (all|more)|view (all|more|job|details|position|role)|"
                  r"show (all|more)|all (jobs|news|posts|vacancies|positions|articles)|next|previous|back|older|newer|\d+|»|«|›|‹|search|login|log in|sign in|sign up|subscribe|"
                  r"privacy( policy)?|cookies?( settings| policy)?|imprint|impressum|terms.*|legal|sitemap|careers?|jobs|news|press|blog|investors?|newsroom|media|"
                  r"benefits|our (culture|values|team|story|people)|life at .*|students?|graduates?|internships?|working (here|at .*)|why .*|faq|share|tweet|linkedin|facebook|x|instagram|youtube)$", re.I)
_SHARE_HOSTS = re.compile(r"(^|\.)(facebook|twitter|x|linkedin|instagram|youtube|xing|pinterest|t|wa|whatsapp|tiktok|reddit|mailto)\.(com|me|co)$", re.I)
_PAGINATION = re.compile(r"(/page/\d+|[?&](page|p|offset|start)=\d+|/(tag|tags|category|categories|author|topic|topics|search|archive|filter)(/|$))", re.I)
_ROLE = re.compile(r"\b(engineer\w*|developer\w*|devops|sre|architect\w*|analyst\w*|scientist\w*|manager\w*|lead|head of|director\w*|officer\w*|specialist\w*|"
                   r"consultant\w*|designer\w*|administrator\w*|coordinator\w*|assistant\w*|advisor\w*|adviser\w*|owner|tester\w*|qa|intern\w*|associate\w*|"
                   r"accountant\w*|controller\w*|counsel|lawyer|recruiter\w*|programmer\w*|technician\w*|representative\w*|executive\w*|partner|expert\w*|"
                   r"entwickler\w*|berater\w*|referent\w*|sachbearbeiter\w*|leiter\w*|mitarbeiter\w*|informatiker\w*|werkstudent\w*|praktikant\w*|"
                   r"kierownik\w*|specjalist\w*|programist\w*|starszy|młodszy|analityk\w*|inżynier\w*|konsultant\w*|"
                   r"utvecklare|utvikler|kehittäjä|asiantuntija|ingenjör|ingeniør|(m|w|f|d)/(w|m|f|d)(/(d|x))?)\b", re.I)
_JOB_ADDR = re.compile(r"/(jobs?|careers?|career|vacanc(y|ies)|positions?|openings?|opportunit(y|ies)|stellen(angebote?)?|stelle|jobangebote?|job-offers?|"
                       r"offers?|o|ogloszenia|oferty?(-pracy)?|praca|lediga-jobb|ledige-stillinger|avoimet-tyopaikat|requisitions?|roles?|apply)/[^/?#]{2,}", re.I)
_JOB_ID = re.compile(r"(\d{3,}|[0-9a-f]{8}-[0-9a-f]{4}|[?&](id|jobid|job_id|gh_jid|req|requisition)=)", re.I)


def _same_site(host: str, domain: str) -> bool:
    h, d = host.lower().removeprefix("www."), domain.lower().removeprefix("www.")
    return bool(d) and (h == d or h.endswith("." + d))


def _segments(path: str) -> list[str]:
    return [s for s in path.split("/") if s and not re.fullmatch(r"[a-z]{2}(-[a-z]{2})?", s, re.I)]


def extract_items(html: str, page_url: str, kind: str, domain: str) -> list[dict[str, Any]]:
    """[{url, title, published_at, fp}] for one page of kind careers, newsroom, blog or investor. Empty when the page shows no list we can
    read (a page drawn by JavaScript): the caller then falls back to watching the page as a whole."""
    p = _Parser()
    try:
        p.feed((html or "")[:MAX_HTML])
        p.close()
    except Exception:  # noqa: BLE001 - malformed HTML: whatever was parsed so far still counts
        pass
    page = urlparse(page_url)
    page_host = (page.hostname or "").lower()
    page_segs = _segments(page.path)
    page_norm = norm_url(page_url)
    found: dict[str, dict[str, Any]] = {}
    for ln in p.links:
        href = ln.href.strip()
        if not href or href.startswith(("#", "javascript:", "mailto:", "tel:", "data:")):
            continue
        url = urljoin(page_url, href).split("#")[0]
        u = urlparse(url)
        if u.scheme not in ("http", "https") or not u.hostname:
            continue
        host = u.hostname.lower()
        if _SHARE_HOSTS.search(host) or _PAGINATION.search(url):
            continue
        nu = norm_url(url)
        if nu == page_norm:
            continue
        heading, card_date = _card(p, ln.block)
        text = ln.text
        if (not text or _NAV.match(text) or len(text) < 4) and heading:
            text = heading                                            # "Read more" under a headline: the headline is the title
        text = re.sub(r"\s+", " ", text or "").strip()
        if not text or _NAV.match(text) or len(text) > 200:
            continue
        segs = _segments(u.path)
        own = _same_site(host, domain) or host == page_host
        if kind == "careers":
            from .account_scan import board_at
            if board_at(url):
                continue                                              # an advert on a job board we read through its own interface
            if ln.in_chrome:
                continue
            words = len(text.split())
            if not (2 <= words <= 16 or (words == 1 and _ROLE.search(text))):
                continue
            job_like = bool(_ROLE.search(text)) or (bool(_JOB_ADDR.search(u.path + ("?" + u.query if u.query else ""))) and bool(_JOB_ID.search(url)))
            if not job_like or not (own or _JOB_ADDR.search(u.path)):
                continue
        else:
            if not own or ln.in_chrome:
                continue
            if len(text) < 15 or len(text.split()) < 3:
                continue                                              # a headline, not a menu entry
            deeper = len(segs) > len(page_segs) and segs[:len(page_segs)] == page_segs if page_segs else len(segs) >= 2
            if not deeper and not (kind == "investor" and u.path.lower().endswith(".pdf")):
                continue
        when = card_date
        if when is None and kind != "careers":
            m = re.search(r"/(20\d\d)/(\d\d)(?:/(\d\d))?/", u.path)   # /2026/11/20/slug
            if m:
                try:
                    when = datetime(int(m.group(1)), int(m.group(2)), int(m.group(3) or 1), tzinfo=timezone.utc)
                except ValueError:
                    when = None
        prev = found.get(nu)
        if prev is None or (len(text) > len(prev["title"]) and not _NAV.match(text)):
            found[nu] = {"url": url, "title": text[:200], "published_at": when or (prev or {}).get("published_at")}
        elif when and not prev.get("published_at"):
            prev["published_at"] = when
        if len(found) >= MAX_ITEMS:
            break
    out = []
    for it in found.values():
        it["fp"] = fingerprint(it["url"], it["title"])
        out.append(it)
    return out


# ---------------------------------------------------------------------------------------------------------------- what is new
def is_first_scan(ep: dict[str, Any]) -> bool:
    """A page endpoint (careers, newsroom, blog, investor) has no item baseline until its first item-by-item check. A feed or a job board
    read before this module existed already has its items stored (documents, job adverts): its first check was its first successful read."""
    if ep.get("baseline_at"):
        return False
    if ep.get("kind") in ("feed", "job_board"):
        return ep.get("last_success_at") is None
    return True


def counts_as_new(first_scan: bool, published_at: datetime | None, now: datetime) -> bool:
    """On an endpoint's first check only an item dated within FIRST_SCAN_DAYS is new (undated items are the baseline); later, every
    item not seen before is new."""
    if not first_scan:
        return True
    return published_at is not None and now - published_at <= timedelta(days=FIRST_SCAN_DAYS) and published_at <= now + timedelta(days=1)


def diff(conn, endpoint: dict[str, Any], items: list[dict[str, Any]], now: datetime) -> dict[str, Any]:
    """Record a page's items against the endpoint's last-seen set. Returns {"new": [items that are new], "gone": [rows missed CLOSE_AFTER_MISSES
    times in a row, for the caller to close], "first_scan": bool}. Items already known get last_seen_at; a reordered page changes nothing."""
    from ..db import qa
    eid = endpoint["id"]
    first = is_first_scan(endpoint)
    known = {r["fp"]: r for r in qa(conn, "SELECT fp, missed, job_posting_id FROM endpoint_items WHERE endpoint_id=%s", (eid,))}
    seen = {it["fp"] for it in items}
    new: list[dict[str, Any]] = []
    for it in items:
        if it["fp"] in known:
            conn.execute("UPDATE endpoint_items SET last_seen_at=%s, missed=0, published_at=coalesce(published_at, %s) WHERE endpoint_id=%s AND fp=%s",
                         (now, it.get("published_at"), eid, it["fp"]))
            continue
        fresh = counts_as_new(first, it.get("published_at"), now)
        conn.execute("INSERT INTO endpoint_items(endpoint_id, fp, url, title, published_at, first_seen_at, last_seen_at, baseline) VALUES (%s,%s,%s,%s,%s,%s,%s,%s) "
                     "ON CONFLICT (endpoint_id, fp) DO NOTHING",
                     (eid, it["fp"], (it.get("url") or "")[:2000], (it.get("title") or "")[:300], it.get("published_at"), now, now, not fresh))
        if fresh:
            new.append(it)
    gone: list[dict[str, Any]] = []
    missing = [fp for fp in known if fp not in seen]
    if missing and items:          # an empty read proves nothing about what is gone
        for r in qa(conn, "UPDATE endpoint_items SET missed = missed + 1 WHERE endpoint_id=%s AND fp = ANY(%s) RETURNING fp, missed, job_posting_id",
                    (eid, missing)):
            if r["missed"] >= CLOSE_AFTER_MISSES:
                gone.append(dict(r))
    conn.execute("UPDATE account_endpoints SET baseline_at=coalesce(baseline_at, %s), last_new_item_at=CASE WHEN %s THEN %s ELSE last_new_item_at END WHERE id=%s",
                 (now, bool(new), now, eid))
    return {"new": new, "gone": gone, "first_scan": first}


def record_seen(conn, endpoint: dict[str, Any], fp: str, *, url: str | None, title: str | None, published_at: datetime | None, now: datetime,
                new: bool, document_id: str | None = None, job_posting_id: str | None = None) -> None:
    """One item from a feed or a job board (whose own reader already says what is new): kept in the last-seen set, so the account page
    can list the newest items of every kind in one place."""
    conn.execute("INSERT INTO endpoint_items(endpoint_id, fp, url, title, published_at, first_seen_at, last_seen_at, baseline, document_id, job_posting_id) "
                 "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (endpoint_id, fp) DO UPDATE SET last_seen_at=EXCLUDED.last_seen_at, missed=0, "
                 "document_id=coalesce(endpoint_items.document_id, EXCLUDED.document_id), job_posting_id=coalesce(endpoint_items.job_posting_id, EXCLUDED.job_posting_id)",
                 (endpoint["id"], fp, (url or "")[:2000], (title or "")[:300], published_at, now, now, not new, document_id, job_posting_id))
    if new:
        conn.execute("UPDATE account_endpoints SET last_new_item_at=%s WHERE id=%s", (now, endpoint["id"]))


# ---------------------------------------------------------------------------------------------------------------- the account page
RECENT_DAYS = 30
ROLE_KINDS = ("careers", "job_board")


def watched_pages(conn, org_id: str, now: datetime | None = None) -> dict[str, Any]:
    """The company page's "Watched pages": every endpoint with its last check and last new item, the newest items found (not the
    baseline) in the last RECENT_DAYS, and how many new roles and posts appeared in the last 7 days."""
    from ..db import qa
    now = now or datetime.now(timezone.utc)
    week = now - timedelta(days=7)
    items = qa(conn, """
        SELECT e.id::text AS id, e.kind, e.url, e.provider, e.board, e.found_at, e.last_scanned_at, e.last_success_at, e.last_status, e.last_detail,
               e.docs_seen, e.last_new_item_at, e.fail_streak,
               (SELECT count(*) FROM endpoint_items i WHERE i.endpoint_id = e.id AND NOT i.baseline AND i.first_seen_at > %(week)s) AS new_7d
        FROM account_endpoints e WHERE e.organization_id=%(oid)s
        ORDER BY CASE e.kind WHEN 'careers' THEN 0 WHEN 'job_board' THEN 1 WHEN 'newsroom' THEN 2 WHEN 'blog' THEN 3 WHEN 'investor' THEN 4
                 WHEN 'feed' THEN 5 ELSE 6 END, e.url""", {"oid": org_id, "week": week})
    recent = qa(conn, """
        SELECT e.kind, i.title, i.url, i.published_at, i.first_seen_at
        FROM endpoint_items i JOIN account_endpoints e ON e.id = i.endpoint_id
        WHERE e.organization_id=%s AND NOT i.baseline AND i.first_seen_at > %s
        ORDER BY i.first_seen_at DESC, i.published_at DESC NULLS LAST LIMIT 12""", (org_id, now - timedelta(days=RECENT_DAYS)))
    roles = sum(int(r["new_7d"]) for r in items if r["kind"] in ROLE_KINDS)
    posts = sum(int(r["new_7d"]) for r in items if r["kind"] not in ROLE_KINDS and r["kind"] != "procurement")
    return {"items": items, "recent": recent, "summary": {"roles_7d": roles, "posts_7d": posts, "pages": len(items)}}
