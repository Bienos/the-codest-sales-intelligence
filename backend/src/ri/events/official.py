"""The official address of a supplier panel or call for suppliers, which SRC-02 and SRC-06 require (``authoritative_url``).

Why: both rules were active but could never fire from a supplier panel, because extraction never asked for the address and dropped it.
Now the reader is asked for the address the page states, and this module decides which address may stand:
  * the address the page states, when it is really in the page (its text or its links) and it is on the buyer's own site or an official
    site (``events.confirm.page_tier``);
  * otherwise the page's own address, when the page is on the buyer's own site or an official site, or comes from an official (S1) source;
  * otherwise none: a press article about a panel is not the panel's official address.
"""
from __future__ import annotations

from typing import Any
from urllib.parse import urljoin

from ..db import Conn, q1


def _domain(conn: Conn, org_id: str | None) -> str | None:
    if not org_id:
        return None
    r = q1(conn, "SELECT canonical_domain FROM organizations WHERE id=%s", (org_id,))
    return (r or {}).get("canonical_domain")


def _on_page(url: str, doc: dict[str, Any], text: str) -> bool:
    from .extract import anchor_in_text
    if anchor_in_text(url, text):
        return True
    base = doc.get("canonical_url") or ""
    meta = doc.get("raw_meta") or {}
    links = [*(meta.get("links") or []), *((meta.get("article") or {}).get("links") or [])]
    want = url.rstrip("/")
    return any(isinstance(x, str) and urljoin(base, x).rstrip("/") == want for x in links)


def panel_url(conn: Conn, doc: dict[str, Any], stated: Any, org_id: str | None, text: str) -> str | None:
    """The address that may stand as the panel's official address, or None. See the module note."""
    from .confirm import page_tier
    domain = _domain(conn, org_id)
    if isinstance(stated, str) and stated.startswith(("https://", "http://")) and len(stated) <= 500 and _on_page(stated, doc, text) \
            and page_tier(conn, stated, domain):
        return stated
    page = doc.get("canonical_url")
    if page and (doc.get("source_tier") == "S1" or page_tier(conn, page, domain)):
        return page
    return None
