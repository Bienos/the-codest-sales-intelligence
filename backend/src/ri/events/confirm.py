"""Confirm a press report on the company's own site or an official page, so programme and vendor rules can fire from it.

Why: PRG-*, SRC-04 and SRC-05 accept only first-party, official or vendor sources (S1 to S3), so a trade-press article (S4) or a page found
by web search never triggered them, although that is where most programme and vendor news first appears. These rules now also accept an
S4 event once the claim is found on a first-party or official page (``confirmed_source_tiers`` in rules/signal_rules.yaml; the engine
waits for ``confirmed_url``). Never on the press report alone.

How (job ``confirm_event``, queued by ``signals.persist`` when such a rule would fire but for the source tier; background lane):
  1. Pages already stored from the company's own site (its newsroom, feeds, careers pages) in the last ``STORED_DAYS`` are searched first:
     no request at all.
  2. Otherwise up to ``MAX_PAGES`` pages are fetched with the page check's own fetcher (``verify.fetch``: public addresses, robots.txt,
     size cap): the links the article gives to the company's site or an official site (kept by ``sources.article`` and the page check),
     then the company's newsroom pages (``account_endpoints``).
  3. A page confirms the claim when it is on the company's own domain or an official site, names the company, and names what the claim is
     about: one of its named systems, its programme name, or the vendor or integrator it names. A plain string check, no model.
The event then gets ``confirmed_url``, ``confirmed_tier`` (S1 official, S2 the company's own site), ``confirmed_term`` and
``confirmed_at``, and is judged again by the rules. A check that finds nothing is recorded (``confirm_checked``) and not repeated.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Any, Callable
from urllib.parse import urlparse

from ..db import Conn, jb, q1, qa

MAX_PAGES = 3
STORED_DAYS = 120
_OFFICIAL_SUFFIX = (".gov", ".gov.uk", ".gouv.fr", ".europa.eu", ".admin.ch", ".bund.de", ".gov.pl")


def _host(url: str | None) -> str:
    try:
        return (urlparse(url or "").hostname or "").lower().removeprefix("www.")
    except ValueError:
        return ""


def _under(host: str, domain: str | None) -> bool:
    d = (domain or "").lower().removeprefix("www.")
    return bool(d) and bool(host) and (host == d or host.endswith("." + d))


def page_tier(conn: Conn, url: str, org_domain: str | None) -> str | None:
    """S2 for the company's own site, S1 for an official site (a government suffix or an official source in the registry), else None."""
    host = _host(url)
    if _under(host, org_domain):
        return "S2"
    if host.endswith(_OFFICIAL_SUFFIX):
        return "S1"
    for r in qa(conn, "SELECT canonical_domain FROM sources WHERE source_tier='S1' AND canonical_domain IS NOT NULL AND collection_method <> 'internal'"):
        if _under(host, r["canonical_domain"]):
            return "S1"
    return None


def key_terms(ev: dict[str, Any], org_name: str | None) -> list[str]:
    """What the claim is about, as words a confirming page must contain: named systems, the programme's name, the other companies named."""
    a = ev["attrs"] or {}
    raw: list[str] = []
    systems = a.get("named_systems")
    raw += [str(x) for x in systems] if isinstance(systems, list) else []
    if a.get("programme_name"):
        raw.append(str(a["programme_name"]))
    raw += [str(o.get("name") or "") for o in (ev.get("other_entity_roles") or []) if isinstance(o, dict)]
    own = (org_name or "").casefold()
    out = []
    for t in raw:
        t = re.sub(r"\s+", " ", t).strip()
        if len(t) >= 4 and t.casefold() not in own and t.casefold() not in {x.casefold() for x in out}:
            out.append(t)
    return out[:8]


def _names(text: str, term: str) -> bool:
    return bool(re.search(rf"(?<![\w]){re.escape(term.casefold())}(?![\w])", text.casefold()))


def confirms(text: str, org_name: str, org_domain: str | None, terms: list[str]) -> str | None:
    """The term the page confirms, when the page names the company (its name without legal endings, or its domain) and one of the terms."""
    from ..sources.account_scan import _name_tokens
    low = (text or "").casefold()
    words = _name_tokens(org_name or "")
    named = (org_domain and org_domain.lower().removeprefix("www.") in low) or (words and all(_names(low, w) for w in words))
    if not named:
        return None
    return next((t for t in terms if _names(low, t)), None)


def candidate_urls(conn: Conn, event_id: str, org_id: str, org_domain: str | None) -> list[str]:
    """Pages to read: the article's links to the company's site or an official site, then the company's newsroom pages."""
    out: list[str] = []
    for r in qa(conn, "SELECT d.raw_meta FROM event_documents ed JOIN source_documents d ON d.id=ed.document_id WHERE ed.event_id=%s", (event_id,)):
        meta = r["raw_meta"] or {}
        links = list((meta.get("article") or {}).get("links") or []) + list(meta.get("links") or [])
        for u in links:
            if isinstance(u, str) and u.startswith(("http://", "https://")) and (_under(_host(u), org_domain) or page_tier(conn, u, None) == "S1"):
                out.append(u)
    out += [r["url"] for r in qa(conn, "SELECT url FROM account_endpoints WHERE organization_id=%s AND kind='newsroom' ORDER BY last_success_at DESC NULLS LAST, url LIMIT 2", (org_id,))]
    return list(dict.fromkeys(out))


def _stored_match(conn: Conn, org_name: str, org_domain: str | None, terms: list[str], now: datetime) -> tuple[str, str] | None:
    """A page already stored from the company's own site that confirms a term: (its address, the term)."""
    if not org_domain:
        return None
    d = org_domain.lower().removeprefix("www.")
    for r in qa(conn, "SELECT canonical_url, title, coalesce(content_text, excerpt) AS body FROM source_documents WHERE canonical_url IS NOT NULL "
                      "AND (canonical_url ILIKE %s OR canonical_url ILIKE %s) AND fetched_at > %s ORDER BY fetched_at DESC LIMIT 200",
                (f"%://{d}/%", f"%.{d}/%", now - timedelta(days=STORED_DAYS))):
        if not _under(_host(r["canonical_url"]), d):
            continue
        term = confirms(f"{r['title'] or ''} {r['body'] or ''}", org_name, org_domain, terms)
        if term:
            return r["canonical_url"], term
    return None


def confirm_event(conn: Conn, event_id: str, *, fetch: Callable[[str], Any] | None, now: datetime | None = None) -> dict[str, Any]:
    """Look for the claim on a first-party or official page; on success record where and judge the event again. See the module note."""
    from ..signals.persist import evaluate_event
    now = now or datetime.now(timezone.utc)
    ev = q1(conn, "SELECT e.*, o.display_name, o.canonical_domain FROM events e JOIN organizations o ON o.id=e.subject_org_id WHERE e.id=%s", (event_id,))
    if not ev:
        return {"status": "not_found"}
    attrs = dict(ev["attrs"] or {})
    if attrs.get("confirmed_url"):
        return {"status": "already_confirmed"}
    terms = key_terms(ev, ev["display_name"])
    found: tuple[str, str, str] | None = None
    tried = 0
    if terms:
        hit = _stored_match(conn, ev["display_name"], ev["canonical_domain"], terms, now)
        if hit:
            found = (hit[0], "S2", hit[1])
        elif fetch is not None:
            for url in candidate_urls(conn, event_id, str(ev["subject_org_id"]), ev["canonical_domain"])[:MAX_PAGES]:
                tried += 1
                try:
                    page = fetch(url)
                except Exception:  # noqa: BLE001 - a page that cannot be read confirms nothing; the next one is tried
                    continue
                tier = page_tier(conn, page.url, ev["canonical_domain"])
                term = confirms(f"{page.title or ''} {page.text}", ev["display_name"], ev["canonical_domain"], terms) if tier else None
                if term:
                    found = (page.url, tier, term)
                    break
    if not found:
        attrs["confirm_checked"] = {"at": now.isoformat(), "pages": tried, "terms": terms, "result": "not_confirmed" if terms else "nothing_to_look_for"}
        conn.execute("UPDATE events SET attrs=%s WHERE id=%s", (jb(attrs), event_id))
        return {"status": "not_confirmed", "pages": tried}
    url, tier, term = found
    attrs.update(confirmed_url=url, confirmed_tier=tier, confirmed_term=term, confirmed_at=now.isoformat())
    conn.execute("UPDATE events SET attrs=%s WHERE id=%s", (jb(attrs), event_id))
    from ..audit import audit
    audit(conn, actor="system:confirm-event", operation="event_confirmed_first_party", record_type="event", record_id=event_id,
          detail={"url": url, "tier": tier, "term": term})
    out = evaluate_event(conn, event_id, now)
    return {"status": "confirmed", "url": url, "tier": tier, "term": term, "signals": len(out["signals"]), "pages": tried}
