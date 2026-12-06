"""The experience library and the sales kit (Markdown in docs/) are part of the knowledge base: listed, viewable through signed links,
rendered without scripts, searchable line by line, and never uploadable. The search tests use the real documents, so they also guard
against a client the documents must never name."""
import pytest
from fastapi.testclient import TestClient
from test_r4_crm_notify import mk_user

from ri import kb
from ri.api.app import create_app
from ri.api.auth import make_dev_token
from ri.config import Settings
from ri.db import Database

SECRET = "x" * 32
REPO_DOCS = ["experience", "cheat-sheet", "proposal-snippets", "where-to-aim", "proof-asks"]


def test_every_repo_document_exists_and_is_shipped_in_the_image():
    for d in REPO_DOCS:
        assert kb.is_md(d) and kb.available(d), d
    docker = (kb.DOCS_DIR.parent / "Dockerfile").read_text()
    assert "COPY docs/experience-library.md docs/" in docker and "COPY docs/sales-kit/ docs/sales-kit/" in docker


@pytest.mark.parametrize(("query", "doc", "must"), [
    (["java", "logistics"], "experience", "C-21"),
    (["rails", "marketplace"], "experience", "C-07"),
    (["hipaa"], "experience", "C-14"),
    (["lending"], "experience", "G-01"),
    (["insurance"], "where-to-aim", "No case"),
])
def test_search_answers_have_we_done_x_from_the_documents(query, doc, must):
    hits = kb.search(query, limit=8)
    assert any(h["doc"] == doc and must in h["text"] for h in hits), hits


def test_search_pieces_carry_their_section_and_table_columns():
    rows = [t for d, t in kb.chunks() if d == "experience" and "C-21" in t and "Client:" in t]
    assert rows and rows[0].startswith("The Codest experience library › 2. Index of cases: ID: C-21")


def test_documents_never_name_the_anonymised_clients():
    text = " ".join(t for _, t in kb.chunks()).casefold()
    for name in ["mufg", "mitsubishi", "allegro"]:
        assert name not in text, name
    for d in REPO_DOCS:
        page = kb.read_doc(d).casefold()
        assert "mufg" not in page and "allegro" not in page


def test_markdown_renders_safely():
    page = kb.render_md("T <x>", "# Head\n\nText <script>alert(1)</script> and [bad](javascript:alert(1)) and [ok](https://example.com).\n\n"
                                  "| a | b |\n|---|---|\n| **1** | `<i>` |\n\n- [x] done\n- [ ] open\n\n> quoted\n")
    assert "<script" not in page.lower() and "&lt;script&gt;" in page
    assert "javascript:" not in page and '<a href="https://example.com" target="_blank" rel="noopener noreferrer">ok</a>' in page
    assert "<th>a</th>" in page and "<td><strong>1</strong></td>" in page and "<code>&lt;i&gt;</code>" in page
    assert "☑ done" in page and "☐ open" in page and "<blockquote><p>quoted</p></blockquote>" in page
    assert "<title>T &lt;x&gt;</title>" in page


@pytest.fixture()
def api(conn, db_url):
    mk_user(conn, "admin@x", "admin")
    mk_user(conn, "bdm@x", "bdm", 555)
    conn.commit()
    db = Database(db_url, max_size=4)
    app = create_app(Settings(env="development", auth_mode="dev", dev_auth_secret=SECRET, approval_ttl_hours=72, database_url=db_url), db=db)
    hdr = lambda who: {"Authorization": f"Bearer {make_dev_token(SECRET, who + '@x')}"}  # noqa: E731
    yield TestClient(app), hdr
    db.close()


def test_repo_documents_are_listed_viewed_searched_and_not_uploadable(api):
    c, h = api
    items = {i["id"]: i for i in c.get("/api/kb", headers=h("bdm")).json()["items"]}
    for d in REPO_DOCS:
        assert items[d]["available"] and items[d]["built_in"] and items[d]["meta"] is None
    assert not items["icp"]["built_in"]
    link = c.post("/api/kb/experience/link", headers=h("bdm")).json()["url"]
    r = c.get(link)
    assert r.status_code == 200 and "<h1>The Codest experience library</h1>" in r.text and "<script" not in r.text.lower()
    assert "sandbox" in r.headers["Content-Security-Policy"]
    assert c.get("/kb/view/experience?t=garbage").status_code == 404
    groups = {g["key"]: g for g in c.get("/api/search?q=java logistics", headers=h("bdm")).json()["groups"]}
    assert any(i["link"] == "/knowledge/experience" and "C-21" in i["snippet"] for i in groups["kb"]["items"])
    page = "<!doctype html><html><body>x</body></html>"
    assert c.post("/api/admin/kb/experience", headers=h("admin"), files={"file": ("a.html", page)}).status_code == 400
