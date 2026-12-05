"""The in-app assistant prepares a signal campaign in chat: it previews the list, and only after a yes saves a DRAFT (nothing is sent; a second
person still approves). Outside assistants (MCP) never get these tools, and the internal token opens only these two changes."""
import asyncio
import json

from test_r23_people_campaigns import market, settings  # noqa: F401  (pytest fixture)

from ri.access import principal_from_row
from ri.api.auth import INTERNAL_WRITES, issue_internal
from ri.assistant import tools as T
from ri.db import q1


def ctx(app, conn, email="bdm@x", via="in-app"):
    p = principal_from_row(q1(conn, "SELECT * FROM users WHERE email=%s", (email,)))
    return T.ToolContext(app, p, via, "https://ri.example.test")


def run(c, name, args):
    text, err = asyncio.run(T.call_tool(c, name, args))
    return (text if err else json.loads(text)), err


def test_the_in_app_assistant_previews_then_prepares_a_draft_only_after_a_yes(conn, market):  # noqa: F811
    app = market["app"]
    c = ctx(app, conn)
    before = q1(conn, "SELECT count(*) n FROM signal_campaigns")["n"]

    opts, err = run(c, "campaign_signals", {})
    assert not err and any(o["rule_id"] == "COM-01" for o in opts["items"])

    pv, err = run(c, "preview_campaign", {"rule_ids": ["COM-01", "PRG-06"], "per_account": 2})
    assert not err and pv["saved"] is False
    assert (pv["companies_matching"], pv["companies_with_someone_to_write_to"], pv["people_who_would_get_it"]) == (4, 3, 4)
    kestrel = next(x for x in pv["companies"] if x["company"] == "Kestrel Pay")
    assert "Series B" in kestrel["opening_line"] and kestrel["account"].startswith("https://ri.example.test/accounts/")
    assert "@" not in json.dumps(pv["companies"])                                  # names and titles only, never an address
    assert q1(conn, "SELECT count(*) n FROM signal_campaigns")["n"] == before          # a preview saves nothing

    text, err = run(c, "create_campaign", {"rule_ids": ["COM-01", "PRG-06"], "confirmed": False})
    assert err and "confirmed=true" in text
    assert q1(conn, "SELECT count(*) n FROM signal_campaigns")["n"] == before

    made, err = run(c, "create_campaign", {"rule_ids": ["COM-01", "PRG-06"], "per_account": 2, "confirmed": True, "name": "Funding and payments, Dec"})
    assert not err and made["created"] == "draft" and made["campaign"].endswith(f"/campaigns/{made['id']}")
    row = q1(conn, "SELECT name, status, created_by, rule_ids, pushed_at FROM signal_campaigns WHERE id=%s", (made["id"],))
    assert (row["name"], row["status"], row["created_by"], row["pushed_at"]) == ("Funding and payments, Dec", "draft", "bdm@x", None)
    assert sorted(row["rule_ids"]) == ["COM-01", "PRG-06"]
    assert q1(conn, "SELECT count(*) n FROM audit_events WHERE operation='signal_campaign_created' AND actor='bdm@x'")["n"] == 1

    listed, err = run(c, "list_campaigns", {})                                       # the read memory was cleared: the new draft shows
    assert not err and any(i["id"] == made["id"] for i in listed["items"])


def test_outside_assistants_never_get_the_campaign_tools(conn, market):  # noqa: F811
    app = market["app"]
    p = principal_from_row(q1(conn, "SELECT * FROM users WHERE email='bdm@x'"))
    mcp_names = {t.name for t in T.tools_for(app, p)}
    assert "preview_campaign" not in mcp_names and "create_campaign" not in mcp_names and "campaign_signals" in mcp_names
    assert all(t.spec()["annotations"]["readOnlyHint"] for t in T.tools_for(app, p))
    assert {"preview_campaign", "create_campaign"} <= {t.name for t in T.tools_for(app, p, "in-app")}

    outside = ctx(app, conn, via="mcp:Claude")
    text, err = run(outside, "create_campaign", {"rule_ids": ["COM-01"], "confirmed": True})
    assert err and "unknown tool" in text
    text, err = run(outside, "preview_campaign", {"rule_ids": ["COM-01"]})
    assert err


def test_a_role_that_cannot_draft_does_not_get_the_tools(conn, market):  # noqa: F811
    app = market["app"]
    conn.execute("INSERT INTO users(email, display_name, role) VALUES ('mia@x','Mia','marketing') ON CONFLICT DO NOTHING")
    conn.commit()
    p = principal_from_row(q1(conn, "SELECT * FROM users WHERE email='mia@x'"))
    if not p.can("draft.create"):
        assert "create_campaign" not in {t.name for t in T.tools_for(app, p, "in-app")}


def test_the_internal_token_opens_only_the_two_draft_changes(conn, market):  # noqa: F811
    app, c = market["app"], market["c"]
    reader = {"Authorization": f"Bearer {issue_internal(app.state.internal_key, 'bdm@x', 'mcp:Claude')}"}
    writer = {"Authorization": f"Bearer {issue_internal(app.state.internal_key, 'bdm@x', 'in-app', writes=True)}"}
    body = {"rule_ids": ["COM-01"]}
    assert c.post("/api/signal-campaigns/preview", json=body, headers=reader).status_code == 403      # a reading token stays reading
    assert c.post("/api/signal-campaigns", json=body, headers=reader).status_code == 403
    assert c.post("/api/signal-campaigns/preview", json=body, headers=writer).status_code == 200
    cid = c.post("/api/signal-campaigns", json=body, headers=writer).json()["id"]
    # every other change stays closed, even with a writing token: approval, sending, steps, sessions
    assert c.post(f"/api/signal-campaigns/{cid}/request-approval", headers=writer).status_code == 403
    assert c.put(f"/api/signal-campaigns/{cid}/steps", json={"steps": [{"day": 0, "subject": "x", "body": "y"}]}, headers=writer).status_code == 403
    assert c.post("/api/auth/session", json={}, headers=writer).status_code == 403
    assert INTERNAL_WRITES == {("POST", "/api/signal-campaigns/preview"), ("POST", "/api/signal-campaigns")}
