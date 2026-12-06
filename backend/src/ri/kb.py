"""Knowledge base: internal documents served only through short-lived signed links, never as public static files, plus keyword search
over their text. Two kinds: uploaded HTML pages (ICP map, sales field guide; an administrator loads them) and Markdown documents kept in
the repository's docs/ folder (experience library, sales kit), shipped with every release and rendered here."""
from __future__ import annotations

import hashlib
import html
import re
import time
from pathlib import Path
from typing import Any

import jwt

KB_DIR = Path(__file__).resolve().parents[2] / "kb"
DOCS_DIR = Path(__file__).resolve().parents[3] / "docs"
DOCS: dict[str, dict[str, Any]] = {
    "icp": {"title": "ICP and buying-persona map", "file": "icp.html", "blurb": "Who we target, the buying committee, and what to ask each role.",
            "source": "https://claude.ai/artifact/DBEktr9wwdNxnfnoWvRcQC"},
    "field-guide": {"title": "Sales field guide", "file": "field-guide.html", "blurb": "What we sell, the proof we may use, and what not to say.",
                    "source": "https://claude.ai/artifact/Baujgg6mde8V2eLJK9nMJ2"},
    # Markdown kept in the repository: always available, never uploaded (a change ships with the next release)
    "experience": {"title": "Experience library", "md": "experience-library.md", "source": None,
                   "blurb": "Every project we can point to: stack, industry, model, and how far each may be shared. Answers \"have we done X?\""},
    "cheat-sheet": {"title": "Call cheat sheet", "md": "sales-kit/call-cheat-sheet.md", "source": None,
                    "blurb": "What to say when a prospect asks \"have you done this before?\", and what never to say."},
    "proposal-snippets": {"title": "Proposal snippets", "md": "sales-kit/proposal-snippets.md", "source": None,
                          "blurb": "Ready wording for proposals and RFPs, once Marketing clears it."},
    "where-to-aim": {"title": "Where to aim", "md": "sales-kit/where-to-aim.md", "source": None,
                     "blurb": "The lanes where our proof is strongest, the signals to act on first, and the thin lanes."},
    "proof-asks": {"title": "Asks that unlock proof", "md": "sales-kit/asks-to-unlock-proof.md", "source": None,
                   "blurb": "What Marketing, Delivery and Recruitment can do to make more cases usable."},
}
LINK_TTL_S = 300
KB_CSP = ("default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline' https://fonts.googleapis.com; font-src https://fonts.gstatic.com; "
          "img-src data:; connect-src 'none'; form-action 'none'; base-uri 'none'; frame-ancestors 'self'; "
          "sandbox allow-scripts allow-popups allow-modals allow-downloads")     # opaque origin: the document can never read the app's tokens


def link_secret(settings) -> str:
    """Signing material for viewer links: a real secret when one is configured; the database address only as a last resort for old setups."""
    return settings.session_secret or settings.dev_auth_secret or settings.database_url


def _key(secret: str) -> str:
    return hashlib.sha256(("kb-link:" + secret).encode()).hexdigest()


def sign_link(database_url: str, doc_id: str, user_id: str, now: float | None = None) -> str:
    now = now or time.time()
    return jwt.encode({"doc": doc_id, "uid": user_id, "exp": int(now) + LINK_TTL_S}, _key(database_url), algorithm="HS256")


def verify_link(database_url: str, token: str, doc_id: str) -> bool:
    try:
        c = jwt.decode(token, _key(database_url), algorithms=["HS256"], options={"require": ["exp", "doc"]})
    except jwt.PyJWTError:
        return False
    return c.get("doc") == doc_id


def is_md(doc_id: str) -> bool:
    return "md" in DOCS.get(doc_id, {})


def _md_path(doc_id: str) -> Path:
    return DOCS_DIR / DOCS[doc_id]["md"]


def stored(conn, doc_id: str) -> dict[str, Any] | None:
    """The uploaded copy in the database, if any (preferred: it never has to touch the code repository)."""
    if conn is None or doc_id not in DOCS or is_md(doc_id):
        return None
    r = conn.execute("SELECT sha256, size_bytes, uploaded_by, uploaded_at FROM kb_documents WHERE doc_id=%s", (doc_id,)).fetchone()
    return dict(r) if r else None


def available(doc_id: str, conn=None) -> bool:
    if doc_id not in DOCS:
        return False
    if is_md(doc_id):
        return _md_path(doc_id).is_file()
    return bool(stored(conn, doc_id)) or (KB_DIR / DOCS[doc_id]["file"]).is_file()


def read_doc(doc_id: str, conn=None) -> str:
    if is_md(doc_id):
        return render_md(DOCS[doc_id]["title"], _md_path(doc_id).read_text(encoding="utf-8"))
    if conn is not None:
        r = conn.execute("SELECT html FROM kb_documents WHERE doc_id=%s", (doc_id,)).fetchone()
        if r:
            return r["html"]
    return (KB_DIR / DOCS[doc_id]["file"]).read_text(encoding="utf-8")


_STR = re.compile(r"""(?:"((?:[^"\\\n]|\\.){30,})"|'((?:[^'\\\n]|\\.){30,})')""")


_CACHE: dict[str, list[tuple[str, str]]] = {}


def _split(did: str, raw: str) -> list[tuple[str, str]]:
    """(doc_id, text) pieces: visible text plus the long string literals the pages render from (their content lives in script data)."""
    out: list[tuple[str, str]] = []
    seen: set[str] = set()
    body = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", raw)
    pieces = [re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", body))).strip()]
    for sc in re.findall(r"(?is)<script\b[^>]*>(.*?)</script>", raw):
        for m in _STR.finditer(sc):
            lit = m.group(1) or m.group(2)
            t = lit.encode().decode("unicode_escape", errors="ignore") if "\\" in lit else lit
            if re.search(r"[A-Za-z]{3,} [A-Za-z]{3,}", t) and not t.startswith(("M", "<", "http")):
                pieces.append(t)
    for t in pieces:
        for sent in re.split(r"(?<=[.!?])\s+", t):
            sn = sent.strip()
            if len(sn) >= 25 and sn not in seen:
                seen.add(sn)
                out.append((did, sn[:400]))
    return out


def chunks(conn=None) -> tuple[tuple[str, str], ...]:
    out: list[tuple[str, str]] = []
    for did in DOCS:
        if not available(did, conn):
            continue
        meta = stored(conn, did)
        path = _md_path(did) if is_md(did) else KB_DIR / DOCS[did]["file"]
        key = f"{did}:{meta['sha256']}" if meta else f"{did}:file:{path.stat().st_mtime_ns}"
        if key not in _CACHE:
            _CACHE.clear() if len(_CACHE) > 3 * len(DOCS) else None
            _CACHE[key] = _split_md(did, path.read_text(encoding="utf-8")) if is_md(did) else _split(did, read_doc(did, conn))
        out.extend(_CACHE[key])
    return tuple(out)


def search(tokens: list[str], limit: int = 8, conn=None) -> list[dict[str, Any]]:
    toks = [t.casefold() for t in tokens if t]
    if not toks:
        return []
    hits = []
    for did, text in chunks(conn):
        low = text.casefold()
        if all(t in low for t in toks):
            hits.append((sum(low.count(t) for t in toks) + (2 if low.startswith(toks[0]) else 0), did, text))
    hits.sort(key=lambda h: -h[0])
    return [{"doc": d, "doc_title": DOCS[d]["title"], "text": t} for _, d, t in hits[:limit]]


# ---------------------------------------------------------------- Markdown documents: search pieces and a safe HTML rendering
_LINK = re.compile(r"\[([^\]]+)\]\(([^)\s]+)\)")


def _plain(t: str) -> str:
    """Markdown inline syntax removed, for search text."""
    t = _LINK.sub(r"\1", t)
    t = re.sub(r"[*_`]+", "", t)
    return re.sub(r"\s+", " ", t).strip()


def _cells(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def _is_rule(line: str) -> bool:
    return bool(re.fullmatch(r"\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?", line.strip()))


def _split_md(did: str, raw: str) -> list[tuple[str, str]]:
    """One piece per paragraph, bullet, quote or table row, each led by its section heading, so a query such as "Java logistics" lands
    on the row that has both words, and the reader sees where it came from. Table rows carry their column names."""
    out: list[tuple[str, str]] = []
    heads: list[tuple[int, str]] = []
    header: list[str] = []
    para: list[str] = []

    def add(text: str) -> None:
        text = _plain(text)
        if len(text) < 12:
            return
        where = " › ".join(h for _, h in heads[-2:])
        out.append((did, (f"{where}: {text}" if where else text)[:600]))

    def flush() -> None:
        if para:
            add(" ".join(para))
            para.clear()

    lines = raw.splitlines()
    for i, line in enumerate(lines):
        st = line.strip()
        m = re.match(r"(#{1,6})\s+(.*)", st)
        if m:
            flush()
            lvl = len(m.group(1))
            while heads and heads[-1][0] >= lvl:
                heads.pop()
            heads.append((lvl, _plain(m.group(2))))
            header = []
            continue
        if st.startswith("|"):
            flush()
            if _is_rule(st):
                continue
            cells = _cells(st)
            if i + 1 < len(lines) and _is_rule(lines[i + 1]):
                header = [_plain(c) for c in cells]
                continue
            add(" · ".join(f"{h}: {c}" if h and c else c for h, c in zip(header + [""] * len(cells), cells, strict=False) if c))
            continue
        if not st or re.fullmatch(r"-{3,}|\*{3,}", st):
            flush()
            continue
        b = re.match(r"(?:[-*+]|\d+[.)])\s+(?:\[[ xX]\]\s+)?(.*)", st)
        if b:
            flush()
            add(b.group(1))
            continue
        para.append(st.lstrip("> "))
    flush()
    return out


def _inline(t: str) -> str:
    """Escape first, then a small, closed set of inline marks. Only http(s) and mailto links become links; anything else stays text."""
    codes: list[str] = []
    t = re.sub(r"`([^`]+)`", lambda m: codes.append(m.group(1)) or f"\x00{len(codes) - 1}\x00", t)
    t = html.escape(t, quote=True)

    def link(m: re.Match) -> str:
        label, href = m.group(1), html.unescape(m.group(2))
        if re.match(r"(?i)^(https?://|mailto:)", href):
            return f'<a href="{html.escape(href, quote=True)}" target="_blank" rel="noopener noreferrer">{label}</a>'
        return f"<b>{label}</b>"
    t = _LINK.sub(link, t)
    t = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", t)
    t = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"<em>\1</em>", t)
    t = re.sub(r"(?<![\w_])_(?!\s)(.+?)(?<!\s)_(?![\w_])", r"<em>\1</em>", t)
    return re.sub(r"\x00(\d+)\x00", lambda m: f"<code>{html.escape(codes[int(m.group(1))])}</code>", t)


_MD_CSS = """body{font:15px/1.55 system-ui,-apple-system,'Segoe UI',Roboto,sans-serif;color:#1d232b;max-width:1100px;margin:0 auto;padding:24px 28px 60px}
h1{font-size:26px;margin:.2em 0 .6em}h2{font-size:20px;margin:1.4em 0 .5em}h3{font-size:17px;margin:1.3em 0 .4em}
h4,h5,h6{font-size:15px;margin:1.1em 0 .3em}p,ul,ol,blockquote{margin:.5em 0}li{margin:.2em 0}li.task{list-style:none;margin-left:-1.2em}
table{border-collapse:collapse;margin:.8em 0;font-size:13.5px;display:block;overflow-x:auto}th,td{border:1px solid #dde1e6;padding:6px 9px;text-align:left;vertical-align:top}
th{background:#f3f5f7}tr:nth-child(even) td{background:#fafbfc}code{background:#f0f2f4;padding:1px 4px;border-radius:3px;font-size:.92em}
blockquote{border-left:3px solid #c9d1da;padding:.2em 1em;color:#3b4550;background:#f8f9fa}hr{border:0;border-top:1px solid #e4e7eb;margin:1.5em 0}a{color:#1d5fbf}
@media (prefers-color-scheme:dark){body{background:#15191e;color:#e3e7eb}th{background:#222a32}td{border-color:#323b45}th{border-color:#323b45}
tr:nth-child(even) td{background:#1a1f25}code{background:#262d35}blockquote{background:#1c2228;color:#c3cbd3;border-color:#3d4955}hr{border-color:#2c343d}a{color:#7fb0ff}}"""


def render_md(title: str, raw: str) -> str:
    """A complete, script-free HTML page for the sandboxed viewer. Covers what the docs use: headings, paragraphs, lists (with task boxes),
    tables, block quotes, rules and inline marks. Raw HTML in the source is shown as text, never run."""
    out: list[str] = []
    lines = raw.splitlines()
    i = 0
    para: list[str] = []
    list_tag = ""

    def flush() -> None:
        nonlocal list_tag
        if para:
            out.append("<p>" + _inline(" ".join(para)) + "</p>")
            para.clear()
        if list_tag:
            out.append(f"</{list_tag}>")
            list_tag = ""

    while i < len(lines):
        st = lines[i].strip()
        m = re.match(r"(#{1,6})\s+(.*)", st)
        if m:
            flush()
            n = len(m.group(1))
            out.append(f"<h{n}>{_inline(m.group(2))}</h{n}>")
        elif st.startswith("|") and i + 1 < len(lines) and _is_rule(lines[i + 1]):
            flush()
            out.append("<table><thead><tr>" + "".join(f"<th>{_inline(c)}</th>" for c in _cells(st)) + "</tr></thead><tbody>")
            i += 2
            while i < len(lines) and lines[i].strip().startswith("|"):
                out.append("<tr>" + "".join(f"<td>{_inline(c)}</td>" for c in _cells(lines[i])) + "</tr>")
                i += 1
            out.append("</tbody></table>")
            continue
        elif re.fullmatch(r"-{3,}|\*{3,}", st):
            flush()
            out.append("<hr>")
        elif not st:
            flush()
        elif st.startswith(">"):
            flush()
            q = []
            while i < len(lines) and lines[i].strip().startswith(">"):
                q.append(lines[i].strip().lstrip(">").strip())
                i += 1
            out.append("<blockquote><p>" + _inline(" ".join(q)) + "</p></blockquote>")
            continue
        else:
            b = re.match(r"([-*+]|\d+[.)])\s+(.*)", st)
            if b:
                if para:
                    out.append("<p>" + _inline(" ".join(para)) + "</p>")
                    para.clear()
                tag = "ol" if b.group(1)[0].isdigit() else "ul"
                if list_tag != tag:
                    if list_tag:
                        out.append(f"</{list_tag}>")
                    out.append(f"<{tag}>")
                    list_tag = tag
                body = b.group(2)
                t = re.match(r"\[([ xX])\]\s+(.*)", body)
                if t:
                    box = "☑" if t.group(1).lower() == "x" else "☐"
                    out.append(f'<li class="task">{box} {_inline(t.group(2))}</li>')
                else:
                    out.append(f"<li>{_inline(body)}</li>")
            elif list_tag and lines[i].startswith(("  ", "\t")):
                out[-1] = out[-1][:-5] + " " + _inline(st) + "</li>"
            else:
                if list_tag:
                    out.append(f"</{list_tag}>")
                    list_tag = ""
                para.append(st)
        i += 1
    flush()
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f"<title>{html.escape(title)}</title><style>{_MD_CSS}</style></head><body>{''.join(out)}</body></html>")
