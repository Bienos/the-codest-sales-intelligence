"""People's own Claude or ChatGPT (MCP server + OAuth 2.1) and the in-app assistant. The model is a FAKE (no network); names are invented.

What must hold: discovery documents say what the MCP spec and the Claude/ChatGPT connector docs require; only known assistant hosts or the person's
own computer can receive a sign-in; PKCE S256, single-use codes and rotated refresh tokens; every tool reads AS the person (role and row scope)
and only reads; disconnecting ends access at once; the in-app assistant runs tools and stays inside its own token allowance."""
import base64
import hashlib
import json
import secrets
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient
from test_r4_crm_notify import mk_user

from ri import vault
from ri.api.app import create_app
from ri.api.auth import issue_internal, make_dev_token
from ri.config import Settings
from ri.db import Database, q1

SECRET = "s" * 40
BASE = "https://ri.example.test"
CLAUDE_CB = "https://claude.ai/api/mcp/auth_callback"


def settings(**kw):
    return Settings(env="development", auth_mode="dev", dev_auth_secret=SECRET, public_url=BASE, **kw)


@pytest.fixture()
def env(conn, db_url, monkeypatch):
    monkeypatch.delenv("RI_MCP_REDIRECT_HOSTS", raising=False)
    monkeypatch.setenv("RI_ASSISTANT_MONTHLY_TOKEN_CAP", "100000")
    users = {"ann": mk_user(conn, "ann@x", "bdm", 555), "bob": mk_user(conn, "bob@x", "bdm", 666), "mia": mk_user(conn, "mia@x", "marketing")}
    mine = conn.execute("INSERT INTO organizations(display_name, country_code, segment) VALUES ('Orchard Bank','GB','bank') RETURNING id").fetchone()["id"]
    bobs = conn.execute("INSERT INTO organizations(display_name, country_code, segment) VALUES ('Orchard Lending','GB','bank') RETURNING id").fetchone()["id"]
    conn.execute("INSERT INTO crm_organizations(crm_id, organization_id, owner_id, name, link_status) VALUES (1, %s, 555, 'Orchard Bank', 'linked'), "
                 "(2, %s, 666, 'Orchard Lending', 'linked')", (mine, bobs))
    conn.commit()
    db = Database(db_url, max_size=4)
    app = create_app(settings(vault_key=vault.new_key(), anthropic_api_key="sk-ant-company-000000000000"), db=db)
    hdr = lambda who: {"Authorization": f"Bearer {make_dev_token(SECRET, who + '@x')}"}  # noqa: E731
    yield {"c": TestClient(app), "app": app, "h": hdr, "u": users, "mine": str(mine), "bobs": str(bobs), "conn": conn}
    db.close()


def pkce():
    v = secrets.token_urlsafe(48)
    return v, base64.urlsafe_b64encode(hashlib.sha256(v.encode()).digest()).rstrip(b"=").decode()


def register(c, uris=(CLAUDE_CB,), **kw):
    return c.post("/oauth/register", json={"client_name": "Claude", "redirect_uris": list(uris), **kw})


def connect(env, who="ann", redirect=CLAUDE_CB):
    """The whole sign-in, as Claude does it: register, authorize, consent (as `who`), exchange the code."""
    c = env["c"]
    cid = register(c, [redirect]).json()["client_id"]
    verifier, challenge = pkce()
    q = {"response_type": "code", "client_id": cid, "redirect_uri": redirect, "code_challenge": challenge, "code_challenge_method": "S256",
         "state": "st-1", "scope": "ri.read", "resource": BASE + "/mcp"}
    r = c.get("/oauth/authorize", params=q, follow_redirects=False)
    assert r.status_code == 302 and r.headers["location"].startswith("/connect/authorize?")
    passed = {k: v[0] for k, v in parse_qs(urlsplit(r.headers["location"]).query).items()}
    assert passed["redirect_uri"] == redirect and passed["code_challenge"] == challenge
    a = c.post("/api/oauth/approve", headers=env["h"](who), json={**{k: passed[k] for k in ("client_id", "redirect_uri", "code_challenge", "state", "resource")}, "approve": True})
    assert a.status_code == 200, a.text
    back = urlsplit(a.json()["redirect"])
    got = parse_qs(back.query)
    assert f"{back.scheme}://{back.netloc}{back.path}" == redirect and got["state"] == ["st-1"] and got["iss"] == [BASE]
    t = c.post("/oauth/token", data={"grant_type": "authorization_code", "code": got["code"][0], "redirect_uri": redirect, "client_id": cid,
                                     "code_verifier": verifier, "resource": BASE + "/mcp"})
    assert t.status_code == 200, t.text
    return cid, t.json()


def rpc(env, token, method, params=None, mid=1):
    r = env["c"].post("/mcp", headers={"Authorization": f"Bearer {token}", "Accept": "application/json, text/event-stream"},
                      json={"jsonrpc": "2.0", "id": mid, "method": method, "params": params or {}})
    return r


def call(env, token, name, args=None):
    r = rpc(env, token, "tools/call", {"name": name, "arguments": args or {}})
    assert r.status_code == 200, r.text
    res = r.json()["result"]
    return res["content"][0]["text"], res["isError"]


# ------------------------------------------------------------------ discovery
def test_discovery_documents_say_what_claude_and_chatgpt_need(env):
    c = env["c"]
    for path in ("/.well-known/oauth-protected-resource", "/.well-known/oauth-protected-resource/mcp"):
        prm = c.get(path).json()
        assert prm["resource"] == BASE + "/mcp" and prm["authorization_servers"] == [BASE] and prm["scopes_supported"] == ["ri.read"]
    asm = c.get("/.well-known/oauth-authorization-server").json()
    assert asm["issuer"] == BASE and asm["code_challenge_methods_supported"] == ["S256"]
    assert asm["registration_endpoint"] == BASE + "/oauth/register" and asm["token_endpoint"] == BASE + "/oauth/token"
    assert "none" in asm["token_endpoint_auth_methods_supported"] and set(asm["grant_types_supported"]) == {"authorization_code", "refresh_token"}


def test_mcp_without_a_token_answers_401_pointing_at_the_metadata(env):
    r = env["c"].post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
    assert r.status_code == 401
    w = r.headers["www-authenticate"]
    assert w.startswith("Bearer ") and f'resource_metadata="{BASE}/.well-known/oauth-protected-resource/mcp"' in w and 'scope="ri.read"' in w
    bad = env["c"].post("/mcp", headers={"Authorization": "Bearer rimcp_at_nope"}, json={"jsonrpc": "2.0", "id": 1, "method": "ping"})
    assert bad.status_code == 401 and 'error="invalid_token"' in bad.headers["www-authenticate"]
    # an app session token is not an MCP token (no token passthrough, no audience confusion)
    assert env["c"].post("/mcp", headers=env["h"]("ann"), json={"jsonrpc": "2.0", "id": 1, "method": "ping"}).status_code == 401
    assert env["c"].get("/mcp").status_code == 405


# ------------------------------------------------------------------ registration and authorization
def test_registration_only_accepts_assistant_hosts_and_the_persons_own_computer(env):
    c = env["c"]
    assert register(c, ["https://evil.example/cb"]).status_code == 400
    assert register(c, ["http://claude.ai/api/mcp/auth_callback"]).status_code == 400            # plain http only for loopback
    ok = register(c, ["https://chatgpt.com/connector_platform_oauth_redirect"])
    assert ok.status_code == 201 and ok.json()["client_id"].startswith("ri_") and "client_secret" not in ok.json()
    assert register(c, ["http://localhost/callback", "http://127.0.0.1/callback"]).status_code == 201
    confidential = register(c, [CLAUDE_CB], token_endpoint_auth_method="client_secret_post").json()
    assert confidential["client_secret"].startswith("ris_")


def test_authorize_refuses_unknown_clients_and_unregistered_return_addresses(env):
    c = env["c"]
    _, ch = pkce()
    assert c.get("/oauth/authorize", params={"client_id": "ri_nope", "redirect_uri": CLAUDE_CB}, follow_redirects=False).status_code == 400
    cid = register(c).json()["client_id"]
    r = c.get("/oauth/authorize", params={"response_type": "code", "client_id": cid, "redirect_uri": "https://claude.ai/other", "code_challenge": ch,
                                          "code_challenge_method": "S256"}, follow_redirects=False)
    assert r.status_code == 400                                      # never redirect to an address the client did not register
    r = c.get("/oauth/authorize", params={"response_type": "code", "client_id": cid, "redirect_uri": CLAUDE_CB, "state": "x"}, follow_redirects=False)
    assert r.status_code == 302 and "error=invalid_request" in r.headers["location"] and "state=x" in r.headers["location"]    # PKCE is required
    r = c.get("/oauth/authorize", params={"response_type": "code", "client_id": cid, "redirect_uri": CLAUDE_CB, "code_challenge": ch, "code_challenge_method": "S256",
                                          "resource": "https://other.example/mcp"}, follow_redirects=False)
    assert "error=invalid_target" in r.headers["location"]


def test_loopback_redirects_match_on_any_port_like_claude_code_needs(env):
    cid, tok = connect(env, redirect="http://localhost:53682/callback")
    assert tok["access_token"].startswith("rimcp_at_")
    c = env["c"]
    cid2 = register(c, ["http://127.0.0.1/callback"]).json()["client_id"]
    info = c.get("/api/oauth/request", params={"client_id": cid2, "redirect_uri": "http://127.0.0.1:61000/callback"}, headers=env["h"]("ann"))
    assert info.status_code == 200 and info.json()["redirect"]["loopback"] is True
    assert c.get("/api/oauth/request", params={"client_id": cid2, "redirect_uri": "http://127.0.0.1:61000/elsewhere"}, headers=env["h"]("ann")).status_code == 400


def test_the_consent_page_names_the_app_the_destination_and_the_person(env):
    c = env["c"]
    cid = register(c).json()["client_id"]
    assert c.get("/api/oauth/request", params={"client_id": cid, "redirect_uri": CLAUDE_CB}).status_code == 401        # signed in first
    info = c.get("/api/oauth/request", params={"client_id": cid, "redirect_uri": CLAUDE_CB}, headers=env["h"]("ann")).json()
    assert info["client_name"] == "Claude" and info["redirect"] == {"host": "claude.ai", "known_as": "Claude", "loopback": False}
    assert info["email"] == "ann@x" and info["server"] == BASE + "/mcp" and info["already_connected"] is False


def test_declining_sends_access_denied_back_and_issues_nothing(env):
    c = env["c"]
    cid = register(c).json()["client_id"]
    _, ch = pkce()
    r = c.post("/api/oauth/approve", headers=env["h"]("ann"), json={"client_id": cid, "redirect_uri": CLAUDE_CB, "code_challenge": ch, "state": "s", "approve": False})
    assert "error=access_denied" in r.json()["redirect"] and "state=s" in r.json()["redirect"]
    assert q1(env["conn"], "SELECT count(*) AS n FROM oauth_grants")["n"] == 0


# ------------------------------------------------------------------ token endpoint
def test_pkce_is_checked_and_a_code_works_once(env):
    c = env["c"]
    cid = register(c).json()["client_id"]
    verifier, ch = pkce()
    a = c.post("/api/oauth/approve", headers=env["h"]("ann"), json={"client_id": cid, "redirect_uri": CLAUDE_CB, "code_challenge": ch, "approve": True})
    code = parse_qs(urlsplit(a.json()["redirect"]).query)["code"][0]
    wrong = c.post("/oauth/token", data={"grant_type": "authorization_code", "code": code, "client_id": cid, "code_verifier": "x" * 50, "redirect_uri": CLAUDE_CB})
    assert wrong.status_code == 400 and wrong.json()["error"] == "invalid_grant"
    again = c.post("/oauth/token", data={"grant_type": "authorization_code", "code": code, "client_id": cid, "code_verifier": verifier, "redirect_uri": CLAUDE_CB})
    assert again.status_code == 400                                   # spent by the failed attempt: codes are single use
    assert q1(env["conn"], "SELECT revoked_reason FROM oauth_grants")["revoked_reason"] == "code reused"
    assert c.post("/oauth/token", data={"grant_type": "client_credentials", "client_id": cid}).json()["error"] == "unsupported_grant_type"
    assert c.post("/oauth/token", data={"grant_type": "authorization_code", "client_id": "ri_nope"}).status_code == 401


def test_refresh_tokens_rotate_and_a_stolen_old_one_ends_the_connection(env, monkeypatch):
    from ri.api import oauth
    cid, tok = connect(env)
    c = env["c"]
    r1 = c.post("/oauth/token", data={"grant_type": "refresh_token", "refresh_token": tok["refresh_token"], "client_id": cid})
    assert r1.status_code == 200 and r1.json()["refresh_token"] != tok["refresh_token"]
    assert rpc(env, r1.json()["access_token"], "ping").status_code == 200
    # the old refresh token again, after the grace window: someone else has it, so everything from this approval stops working
    monkeypatch.setattr(oauth, "REFRESH_REUSE_GRACE", oauth.timedelta(seconds=-1))
    reuse = c.post("/oauth/token", data={"grant_type": "refresh_token", "refresh_token": tok["refresh_token"], "client_id": cid})
    assert reuse.status_code == 400 and reuse.json()["error"] == "invalid_grant"
    assert rpc(env, r1.json()["access_token"], "ping").status_code == 401
    assert c.post("/oauth/token", data={"grant_type": "refresh_token", "refresh_token": r1.json()["refresh_token"], "client_id": cid}).status_code == 400


def test_confidential_clients_must_present_their_secret(env):
    c = env["c"]
    reg = register(c, token_endpoint_auth_method="client_secret_basic").json()
    verifier, ch = pkce()
    a = c.post("/api/oauth/approve", headers=env["h"]("ann"), json={"client_id": reg["client_id"], "redirect_uri": CLAUDE_CB, "code_challenge": ch, "approve": True})
    code = parse_qs(urlsplit(a.json()["redirect"]).query)["code"][0]
    body = {"grant_type": "authorization_code", "code": code, "code_verifier": verifier, "redirect_uri": CLAUDE_CB}
    assert c.post("/oauth/token", data={**body, "client_id": reg["client_id"]}).status_code == 401
    basic = base64.b64encode(f"{reg['client_id']}:{reg['client_secret']}".encode()).decode()
    assert c.post("/oauth/token", data=body, headers={"Authorization": "Basic " + basic}).status_code == 200


# ------------------------------------------------------------------ the MCP server
def test_initialize_and_list_tools_follow_the_protocol(env):
    _, tok = connect(env)
    r = rpc(env, tok["access_token"], "initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "claude-ai", "version": "1"}})
    res = r.json()["result"]
    assert res["protocolVersion"] == "2025-06-18" and res["capabilities"]["tools"] == {"listChanged": False} and "ann@x" in res["instructions"]
    assert rpc(env, tok["access_token"], "initialize", {"protocolVersion": "1999-01-01"}).json()["result"]["protocolVersion"] == "2025-11-25"
    note = env["c"].post("/mcp", headers={"Authorization": f"Bearer {tok['access_token']}"}, json={"jsonrpc": "2.0", "method": "notifications/initialized"})
    assert note.status_code == 202
    tools = rpc(env, tok["access_token"], "tools/list").json()["result"]["tools"]
    names = {t["name"] for t in tools}
    assert {"search", "fetch", "today", "list_accounts", "get_account", "buying_signals", "list_endpoints", "api_get"} <= names
    assert all(t["annotations"]["readOnlyHint"] is True and t["inputSchema"]["type"] == "object" for t in tools)
    acc = next(t for t in tools if t["name"] == "list_accounts")
    assert {"q", "limit"} <= set(acc["inputSchema"]["properties"])          # parameters come from the route itself
    assert rpc(env, tok["access_token"], "nope/nope").json()["error"]["code"] == -32601


def test_tools_read_as_the_person_with_their_row_scope(env):
    _, ann = connect(env, "ann")
    text, err = call(env, ann["access_token"], "whoami")
    assert not err and json.loads(text)["email"] == "ann@x"
    text, err = call(env, ann["access_token"], "list_accounts", {"q": "orchard"})
    names = [a["display_name"] for a in json.loads(text)["items"]] if "items" in json.loads(text) else text
    assert "Orchard Bank" in str(names) and "Orchard Lending" not in str(names)          # Bob's account stays Bob's
    text, err = call(env, ann["access_token"], "get_account", {"account_id": env["bobs"]})
    assert err and "not found" in text
    text, err = call(env, ann["access_token"], "get_account", {"account_id": env["mine"], "include": ["people"]})
    assert not err and "Orchard Bank" in text and BASE + f"/accounts/{env['mine']}" in text
    text, err = call(env, ann["access_token"], "search", {"query": "orchard"})
    res = json.loads(text)["results"]
    assert any(r["id"] == f"account:{env['mine']}" and r["url"] == f"{BASE}/accounts/{env['mine']}" for r in res)
    assert not any(env["bobs"] in str(r["id"]) for r in res)
    text, err = call(env, ann["access_token"], "fetch", {"id": f"account:{env['mine']}"})
    assert not err and json.loads(text)["title"] == "Orchard Bank"


def test_a_role_without_account_access_gets_neither_the_tools_nor_the_data(env):
    _, mia = connect(env, "mia")
    names = {t["name"] for t in rpc(env, mia["access_token"], "tools/list").json()["result"]["tools"]}
    assert "list_accounts" not in names and "get_account" not in names and "competitors" in names
    text, err = call(env, mia["access_token"], "api_get", {"path": "/api/accounts"})
    assert err and "cannot read" in text
    text, err = call(env, mia["access_token"], "list_accounts")
    assert err and "unknown tool" in text


def test_api_get_reaches_only_listed_json_endpoints(env):
    _, ann = connect(env)
    tok = ann["access_token"]
    eps = json.loads(call(env, tok, "list_endpoints")[0])["endpoints"]
    paths = {e["path"] for e in eps}
    assert "/api/accounts/{oid}/tenders" in paths and "/api/leads.csv" not in paths and "/api/admin/users" not in paths and "/api/admin/costs" not in paths
    assert call(env, tok, "api_get", {"path": "/api/leads.csv"})[1] is True
    assert call(env, tok, "api_get", {"path": "/api/../healthz"})[1] is True
    assert call(env, tok, "api_get", {"path": "/api/me?x=1"})[1] is True
    text, err = call(env, tok, "api_get", {"path": f"/api/accounts/{env['mine']}/tenders"})
    assert not err


def test_the_internal_token_only_reads(env):
    app = env["app"]
    tok = issue_internal(app.state.internal_key, "ann@x", "test")
    assert env["c"].get("/api/me", headers={"Authorization": f"Bearer {tok}"}).status_code == 200
    assert env["c"].post("/api/auth/session", headers={"Authorization": f"Bearer {tok}"}, json={}).status_code == 403   # no swap for a real session
    forged = issue_internal(b"k" * 32, "ann@x", "test")
    assert env["c"].get("/api/me", headers={"Authorization": f"Bearer {forged}"}).status_code == 401


def test_disconnecting_in_the_app_ends_access_at_once(env):
    _, tok = connect(env)
    c = env["c"]
    apps = c.get("/api/me/ai-apps", headers=env["h"]("ann")).json()
    assert apps["mcp_url"] == BASE + "/mcp" and [a["name"] for a in apps["items"]] == ["Claude"] and apps["items"][0]["where"]["known_as"] == "Claude"
    assert c.get("/api/me/ai-apps", headers=env["h"]("bob")).json()["items"] == []
    gid = apps["items"][0]["id"]
    assert c.delete(f"/api/me/ai-apps/{gid}", headers=env["h"]("bob")).status_code == 404            # only your own
    assert c.delete(f"/api/me/ai-apps/{gid}", headers=env["h"]("ann")).status_code == 200
    assert rpc(env, tok["access_token"], "ping").status_code == 401
    assert c.get("/api/me/ai-apps", headers=env["h"]("ann")).json()["items"] == []


def test_a_deactivated_person_loses_access(env):
    _, tok = connect(env)
    env["conn"].execute("UPDATE users SET active=false WHERE email='ann@x'")
    env["conn"].commit()
    assert rpc(env, tok["access_token"], "ping").status_code == 401


def test_tool_calls_are_recorded_for_the_person(env):
    _, tok = connect(env)
    call(env, tok["access_token"], "whoami")
    ev = q1(env["conn"], "SELECT event, detail FROM product_events WHERE event='ai_tool_call'")
    assert ev["detail"]["via"] == "mcp:Claude" and ev["detail"]["tool"] == "whoami" and ev["detail"]["ok"] is True


# ------------------------------------------------------------------ the in-app assistant
class FakeModel:
    """First asks to search, then answers. Records every request body."""

    def __init__(self):
        self.bodies = []

    async def __call__(self, key, body):
        self.bodies.append((key, json.loads(json.dumps(body))))
        if len(self.bodies) == 1:
            return {"stop_reason": "tool_use", "usage": {"input_tokens": 900, "output_tokens": 40},
                    "content": [{"type": "text", "text": "Looking."}, {"type": "tool_use", "id": "tu_1", "name": "search", "input": {"query": "orchard"}}]}
        return {"stop_reason": "end_turn", "usage": {"input_tokens": 1500, "output_tokens": 80}, "content": [{"type": "text", "text": "You own **Orchard Bank**."}]}


def ask(env, who="ann", q="What do we know about Orchard?"):
    r = env["c"].post("/api/assistant/chat", headers=env["h"](who), json={"messages": [{"role": "user", "content": q}]})
    return r, [json.loads(line) for line in r.text.splitlines() if line.strip()]


def test_the_assistant_looks_things_up_as_the_person_and_answers(env):
    fake = FakeModel()
    env["app"].state.assistant_post = fake
    r, evs = ask(env)
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/x-ndjson")
    assert [e["type"] for e in evs] == ["conversation", "tool", "answer", "done"]      # first: the conversation the answer is kept in
    evs = evs[1:]
    assert evs[0]["name"] == "search" and evs[1]["text"] == "You own **Orchard Bank**." and evs[2]["personal_key"] is False
    key, second = fake.bodies[1]
    assert key == "sk-ant-company-000000000000"
    result = second["messages"][-1]["content"][0]
    assert result["type"] == "tool_result" and "Orchard Bank" in result["content"] and "Orchard Lending" not in result["content"]
    assert "ann@x" in second["system"][0]["text"]
    b = q1(env["conn"], "SELECT spent, reserved FROM provider_budgets WHERE provider='anthropic' AND kind='assistant'")
    assert float(b["spent"]) == 900 + 40 + 1500 + 80 and float(b["reserved"]) == 0
    assert q1(env["conn"], "SELECT count(*) AS n FROM provider_usage WHERE operation='assistant_chat'")["n"] == 2


def test_the_assistant_stops_at_its_own_allowance(env, monkeypatch):
    monkeypatch.setenv("RI_ASSISTANT_MONTHLY_TOKEN_CAP", "1000")
    env["app"].state.assistant_post = FakeModel()
    _, evs = ask(env)
    assert evs[-1]["type"] == "error" and "allowance" in evs[-1]["message"]
    st = env["c"].get("/api/assistant/status", headers=env["h"]("ann")).json()
    assert st["company"]["configured"] is True and st["source"] == "company"


def test_a_personal_key_is_sealed_used_instead_of_the_company_key_and_removable(env):
    c, app = env["c"], env["app"]

    async def accept(k):
        return None if k.endswith("good") else "Anthropic did not accept this key."
    app.state.assistant_check_key = accept
    assert c.put("/api/me/ai-key", headers=env["h"]("ann"), json={"api_key": "not-a-key-0000000000000"}).status_code == 400
    assert c.put("/api/me/ai-key", headers=env["h"]("ann"), json={"api_key": "sk-ant-api03-abcdefghijk-bad"}).status_code == 400
    ok = c.put("/api/me/ai-key", headers=env["h"]("ann"), json={"api_key": "sk-ant-api03-abcdefghijk-good"})
    assert ok.status_code == 200 and ok.json()["hint"] == "...good"
    raw = q1(env["conn"], "SELECT secret_enc FROM ai_personal_keys")["secret_enc"]
    assert b"sk-ant" not in bytes(raw)
    st = c.get("/api/assistant/status", headers=env["h"]("ann")).json()
    assert st["source"] == "personal" and st["personal_key"]["hint"] == "...good" and "sk-ant" not in json.dumps(st)
    fake = FakeModel()
    app.state.assistant_post = fake
    _, evs = ask(env)
    assert fake.bodies[0][0] == "sk-ant-api03-abcdefghijk-good" and evs[-1]["personal_key"] is True
    assert q1(env["conn"], "SELECT count(*) AS n FROM provider_budgets WHERE kind='assistant'")["n"] == 0      # the company allowance is untouched
    assert c.get("/api/assistant/status", headers=env["h"]("bob")).json()["source"] == "company"                 # Bob does not get Ann's key
    assert c.delete("/api/me/ai-key", headers=env["h"]("ann")).status_code == 200
    assert c.get("/api/assistant/status", headers=env["h"]("ann")).json()["source"] == "company"


def test_the_assistant_answers_even_when_it_keeps_asking_for_tools(env):
    class Greedy:
        n = 0

        async def __call__(self, key, body):
            Greedy.n += 1
            if body.get("tool_choice", {}).get("type") == "none":
                return {"stop_reason": "end_turn", "usage": {}, "content": [{"type": "text", "text": "Here is what I found."}]}
            return {"stop_reason": "tool_use", "usage": {}, "content": [{"type": "tool_use", "id": f"t{Greedy.n}", "name": "whoami", "input": {}}]}
    env["app"].state.assistant_post = Greedy()
    _, evs = ask(env)
    assert evs[-2] == {"type": "answer", "text": "Here is what I found.", "followups": []} and Greedy.n == 9


def test_conversations_are_kept_per_person_and_can_be_continued_renamed_pinned_and_deleted(env):
    """30 Nov 2026: the assistant page lists past conversations like a chat app."""
    c, h = env["c"], env["h"]
    env["app"].state.assistant_post = FakeModel()
    r, evs = ask(env, q="What do we know about Orchard and its suppliers this quarter, in short?")
    head = evs[0]
    assert head["type"] == "conversation" and head["created"] is True and head["title"].endswith("…") and len(head["title"]) <= 61
    cid = head["id"]
    one = c.get(f"/api/assistant/conversations/{cid}", headers=h("ann")).json()
    assert [m["role"] for m in one["messages"]] == ["user", "assistant"]
    assert one["messages"][1]["content"] == "You own **Orchard Bank**." and one["messages"][1]["steps"][0]["name"] == "search"
    # continuing it adds to the same conversation
    env["app"].state.assistant_post = FakeModel()
    r2 = c.post("/api/assistant/chat", headers=h("ann"), json={"conversation_id": cid, "messages": [
        {"role": "user", "content": "x"}, {"role": "assistant", "content": "y"}, {"role": "user", "content": "And Orchard Lending?"}]})
    assert json.loads(r2.text.splitlines()[0])["created"] is False
    assert len(c.get(f"/api/assistant/conversations/{cid}", headers=h("ann")).json()["messages"]) == 4
    # another person never sees, continues, renames or deletes it
    other = next(w for w in ("bob", "admin", "mgr") if w != "ann" and c.get("/api/me", headers=h(w)).status_code == 200)
    assert c.get("/api/assistant/conversations", headers=h(other)).json()["items"] == []
    assert c.get(f"/api/assistant/conversations/{cid}", headers=h(other)).status_code == 404
    assert c.post("/api/assistant/chat", headers=h(other), json={"conversation_id": cid, "messages": [{"role": "user", "content": "hi"}]}).status_code == 404
    assert c.patch(f"/api/assistant/conversations/{cid}", headers=h(other), json={"title": "mine"}).status_code == 404
    assert c.delete(f"/api/assistant/conversations/{cid}", headers=h(other)).status_code == 404
    # rename, pin, search, delete
    assert c.patch(f"/api/assistant/conversations/{cid}", headers=h("ann"), json={"title": "Orchard  suppliers", "pinned": True}).status_code == 200
    items = c.get("/api/assistant/conversations", headers=h("ann")).json()["items"]
    assert items[0]["id"] == cid and items[0]["title"] == "Orchard suppliers" and items[0]["pinned"] and items[0]["messages"] == 4
    assert c.get("/api/assistant/conversations?q=Lending", headers=h("ann")).json()["items"][0]["id"] == cid     # found by a message
    assert c.get("/api/assistant/conversations?q=nothing-like-this", headers=h("ann")).json()["items"] == []
    assert c.delete(f"/api/assistant/conversations/{cid}", headers=h("ann")).status_code == 200
    assert c.get(f"/api/assistant/conversations/{cid}", headers=h("ann")).status_code == 404


def test_the_conversation_an_older_page_kept_in_the_browser_is_imported_once(env):
    c, h = env["c"], env["h"]
    r = c.post("/api/assistant/conversations", headers=h("ann"), json={"messages": [
        {"role": "user", "content": "Which tenders fit us?"}, {"role": "assistant", "content": "Two do.", "steps": [{"name": "tenders", "title": "Tenders"}]}]})
    cid = r.json()["id"]
    one = c.get(f"/api/assistant/conversations/{cid}", headers=h("ann")).json()
    assert one["title"] == "Which tenders fit us?" and [m["content"] for m in one["messages"]] == ["Which tenders fit us?", "Two do."]


def test_nothing_is_stored_when_the_assistant_is_not_set_up(env, monkeypatch):
    from ri.assistant import chat as chat_mod
    monkeypatch.setattr(chat_mod, "monthly_cap", lambda: 0)
    r = env["c"].post("/api/assistant/chat", headers=env["h"]("ann"), json={"messages": [{"role": "user", "content": "hi"}]})
    assert r.status_code == 503
    assert env["c"].get("/api/assistant/conversations", headers=env["h"]("ann")).json()["items"] == []


# ------------------------------------------------------------------ 30 Nov 2026: a more conversational assistant
def test_a_streamed_reply_is_put_back_together_with_its_tool_call():
    from ri.assistant.chat import assemble, split_followups
    events = [
        {"type": "message_start", "message": {"model": "m", "usage": {"input_tokens": 1200, "output_tokens": 1}}},
        {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}},
        {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "Let me check "}},
        {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "your tenders."}},
        {"type": "content_block_start", "index": 1, "content_block": {"type": "tool_use", "id": "tu_9", "name": "search", "input": {}}},
        {"type": "content_block_delta", "index": 1, "delta": {"type": "input_json_delta", "partial_json": '{"query": "ten'}},
        {"type": "content_block_delta", "index": 1, "delta": {"type": "input_json_delta", "partial_json": 'ders"}'}},
        {"type": "message_delta", "delta": {"stop_reason": "tool_use"}, "usage": {"output_tokens": 55}},
        {"type": "message_stop"}]
    m = assemble(events)
    assert m["stop_reason"] == "tool_use" and m["usage"] == {"input_tokens": 1200, "output_tokens": 55}
    assert m["content"][0] == {"type": "text", "text": "Let me check your tenders."}
    assert m["content"][1]["name"] == "search" and m["content"][1]["input"] == {"query": "tenders"}
    body, qs = split_followups("Two tenders fit.\n\n<<next>>\n- Which closes first?\n- Who is the buyer at BGK?\n\n")
    assert body == "Two tenders fit." and qs == ["Which closes first?", "Who is the buyer at BGK?"]
    assert split_followups("No list here.") == ("No list here.", [])


def test_the_models_thinking_before_a_tool_call_goes_back_whole_with_its_signature():
    """A thinking block sent back empty is refused by the API ("each thinking block must contain thinking")."""
    from ri.assistant.chat import assemble
    events = [
        {"type": "content_block_start", "index": 0, "content_block": {"type": "thinking", "thinking": "", "signature": ""}},
        {"type": "content_block_delta", "index": 0, "delta": {"type": "thinking_delta", "thinking": "The biggest open "}},
        {"type": "content_block_delta", "index": 0, "delta": {"type": "thinking_delta", "thinking": "opportunity: look it up."}},
        {"type": "content_block_delta", "index": 0, "delta": {"type": "signature_delta", "signature": "EqQBCkYIARgC"}},
        {"type": "content_block_start", "index": 1, "content_block": {"type": "redacted_thinking", "data": "opaque"}},
        {"type": "content_block_start", "index": 2, "content_block": {"type": "tool_use", "id": "tu_1", "name": "search", "input": {}}},
        {"type": "content_block_delta", "index": 2, "delta": {"type": "input_json_delta", "partial_json": "{}"}},
        {"type": "message_delta", "delta": {"stop_reason": "tool_use"}}]
    m = assemble(events)
    assert m["content"][0] == {"type": "thinking", "thinking": "The biggest open opportunity: look it up.", "signature": "EqQBCkYIARgC"}
    assert m["content"][1] == {"type": "redacted_thinking", "data": "opaque"}
    assert m["content"][2]["type"] == "tool_use"


def test_a_refusal_from_the_ai_service_reads_plainly():
    from ri.assistant.chat import _explain
    assert _explain(400, "messages.1.content.0.thinking: each thinking block must contain thinking") == \
        "The AI service could not answer this question. Try again, or ask it in other words."


def test_in_production_the_answer_streams_as_it_is_written_and_the_follow_ups_are_kept(env, monkeypatch):
    from ri.assistant import chat as chat_mod
    calls = []

    async def fake_stream(key, body):
        calls.append(body)
        if len(calls) == 1:
            yield "delta", "Let me look that up."
            yield "message", {"stop_reason": "tool_use", "usage": {"input_tokens": 900, "output_tokens": 30},
                              "content": [{"type": "text", "text": "Let me look that up."},
                                          {"type": "tool_use", "id": "tu_1", "name": "search", "input": {"query": "orchard"}}]}
            return
        for piece in ("You own ", "**Orchard Bank**.\n\n", "<<next>>\nWhat changed there lately?\nWho is my contact?"):
            yield "delta", piece
        yield "message", {"stop_reason": "end_turn", "usage": {"input_tokens": 1500, "output_tokens": 60},
                          "content": [{"type": "text", "text": "You own **Orchard Bank**.\n\n<<next>>\nWhat changed there lately?\nWho is my contact?"}]}
    monkeypatch.setattr(chat_mod, "default_stream", fake_stream)
    env["app"].state.assistant_post = None
    r, evs = ask(env)
    kinds = [e["type"] for e in evs]
    assert kinds[:3] == ["conversation", "delta", "tool"] and kinds.count("delta") == 4 and kinds[-2:] == ["answer", "done"]
    ans = evs[-2]
    assert ans["text"] == "You own **Orchard Bank**." and ans["followups"] == ["What changed there lately?", "Who is my contact?"]
    assert "<<next>>" in calls[0]["system"][0]["text"] and "colleague" in calls[0]["system"][0]["text"]
    one = env["c"].get(f"/api/assistant/conversations/{evs[0]['id']}", headers=env["h"]("ann")).json()
    assert one["messages"][-1]["content"] == "You own **Orchard Bank**." and one["messages"][-1]["followups"] == ans["followups"]


def test_a_question_can_carry_a_screenshot_and_a_pdf_and_only_their_names_are_kept(env):
    """1 Dec 2026: the composer attaches screenshots, photos, PDFs and text files. They reach the model as image and document blocks;
    the stored message keeps only what was attached; a file the page no longer holds is named, not sent."""
    c, h = env["c"], env["h"]
    fake = FakeModel()
    env["app"].state.assistant_post = fake
    png = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
    files = [{"name": "card.png", "media_type": "image/png", "size": 70, "data": png},
             {"name": "tender.pdf", "media_type": "application/pdf", "size": 9, "data": "JVBERi0xLjQK"},
             {"name": "notes.txt", "media_type": "text/plain", "size": 5, "data": "hello"}]
    r = c.post("/api/assistant/chat", headers=h("ann"), json={"messages": [{"role": "user", "content": "Who is this?", "attachments": files}]})
    assert r.status_code == 200
    first = fake.bodies[0][1]["messages"][0]["content"]
    assert [b["type"] for b in first] == ["image", "document", "document", "text"] and first[-1]["text"] == "Who is this?"
    assert first[0]["source"]["data"] == png and first[1]["title"] == "tender.pdf" and first[2]["source"]["type"] == "text"
    cid = json.loads(r.text.splitlines()[0])["id"]
    kept = c.get(f"/api/assistant/conversations/{cid}", headers=h("ann")).json()["messages"][0]
    assert kept["attachments"] == [{"name": "card.png", "media_type": "image/png", "size": 70},
                                   {"name": "tender.pdf", "media_type": "application/pdf", "size": 9},
                                   {"name": "notes.txt", "media_type": "text/plain", "size": 5}]
    # reopened later: the page only knows the names, so the model is told a file was there
    fake2 = FakeModel()
    env["app"].state.assistant_post = fake2
    c.post("/api/assistant/chat", headers=h("ann"), json={"conversation_id": cid, "messages": [
        {"role": "user", "content": "Who is this?", "attachments": [{"name": "card.png", "media_type": "image/png", "size": 70}]},
        {"role": "assistant", "content": "Jane at Orchard."}, {"role": "user", "content": "And her company?"}]})
    old = fake2.bodies[0][1]["messages"][0]["content"]
    assert isinstance(old, str) and "card.png" in old and "no longer available" in old
    # only known file types are taken
    bad = c.post("/api/assistant/chat", headers=h("ann"), json={"messages": [{"role": "user", "content": "x",
                 "attachments": [{"name": "a.exe", "media_type": "application/x-msdownload", "data": "TVo="}]}]})
    assert bad.status_code == 422


def test_people_with_their_own_key_choose_the_model_and_the_company_key_does_not(env):
    """1 Dec 2026: Haiku, Sonnet or Opus can be picked in the composer, only when the person pays with their own key."""
    c, h, app = env["c"], env["h"], env["app"]
    fake = FakeModel()
    app.state.assistant_post = fake
    st = c.get("/api/assistant/status", headers=h("ann")).json()
    assert [m["id"] for m in st["models"]] == ["haiku", "sonnet", "opus"] and st["model_choice"]["allowed"] is False
    c.post("/api/assistant/chat", headers=h("ann"), json={"model": "opus", "messages": [{"role": "user", "content": "hi"}]})
    company = fake.bodies[0][1]["model"]
    assert company != "claude-opus-5-5"                                    # the company key keeps its own model
    async def accept(key):
        return None
    app.state.assistant_check_key = accept
    assert c.put("/api/me/ai-key", headers=h("ann"), json={"api_key": "sk-ant-api03-annpersonal-good"}).status_code == 200
    st = c.get("/api/assistant/status", headers=h("ann")).json()
    assert st["model_choice"] == {"allowed": True, "default": "sonnet"}
    fake = FakeModel()
    app.state.assistant_post = fake
    c.post("/api/assistant/chat", headers=h("ann"), json={"model": "opus", "messages": [{"role": "user", "content": "hi"}]})
    assert fake.bodies[0][1]["model"] == "claude-opus-5-5" and fake.bodies[0][0] == "sk-ant-api03-annpersonal-good"
    assert c.post("/api/assistant/chat", headers=h("ann"), json={"model": "gpt", "messages": [{"role": "user", "content": "hi"}]}).status_code == 422


def test_a_spoken_question_becomes_text_in_the_language_it_was_spoken(env):
    """1 Dec 2026: the microphone records, ElevenLabs Scribe turns it into text and detects the language; the audio is not kept."""
    c, h, app = env["c"], env["h"], env["app"]
    audio = b"\x1aE\xdf\xa3" + b"0" * 2000
    assert c.get("/api/assistant/status", headers=h("ann")).json()["voice"] == "browser"
    assert c.post("/api/assistant/transcribe", headers={**h("ann"), "content-type": "audio/webm"}, content=audio).status_code == 503
    import dataclasses
    before = app.state.settings
    app.state.settings = dataclasses.replace(before, elevenlabs_api_key="el-test-key")
    seen = []
    async def fake(key, data, kind):
        seen.append((key, len(data), kind))
        return {"language_code": "pol", "language_probability": 0.97, "text": " Co wiemy o Orchard Bank? ",
                "words": [{"text": "Co", "start": 0, "end": 0.3}, {"text": "Bank?", "start": 1.2, "end": 2.4}]}
    app.state.voice_post = fake
    try:
        assert c.get("/api/assistant/status", headers=h("ann")).json()["voice"] == "server"
        r = c.post("/api/assistant/transcribe", headers={**h("ann"), "content-type": "audio/webm;codecs=opus"}, content=audio)
        assert r.status_code == 200 and r.json() == {"text": "Co wiemy o Orchard Bank?", "language": "pl"}
        assert seen == [("el-test-key", len(audio), "audio/webm")]
        u = q1(env["conn"], "SELECT units, unit, cost_basis, detail FROM provider_usage WHERE provider='elevenlabs'")
        assert float(u["units"]) == 2.4 and u["unit"] == "seconds" and u["detail"]["language"] == "pl"
        assert c.post("/api/assistant/transcribe", headers={**h("ann"), "content-type": "text/plain"}, content=audio).status_code == 415
        assert c.post("/api/assistant/transcribe", headers={**h("ann"), "content-type": "audio/webm"}, content=b"x").status_code == 400
        assert c.post("/api/assistant/transcribe", content=audio, headers={"content-type": "audio/webm"}).status_code == 401
    finally:
        app.state.settings = before


def test_live_dictation_gets_a_single_use_token_and_the_key_never_reaches_the_page(env):
    """1 Dec 2026: the page streams the microphone to ElevenLabs itself and shows the words as they are said; the server only hands out a
    single-use token and counts the seconds."""
    import dataclasses
    c, h, app = env["c"], env["h"], env["app"]
    assert c.post("/api/assistant/voice-token", headers=h("ann")).status_code == 503
    before = app.state.settings
    app.state.settings = dataclasses.replace(before, elevenlabs_api_key="el-secret-key")
    async def fake(key):
        assert key == "el-secret-key"
        return {"token": "sutkn_abc123"}
    app.state.voice_token_post = fake
    try:
        r = c.post("/api/assistant/voice-token", headers=h("ann"))
        assert r.status_code == 200 and r.json()["token"] == "sutkn_abc123" and r.json()["model"] == "scribe_v3_live"
        j = r.json()
        assert j["params"]["secondary_languages"] == ["pl", "en"] and j["params"]["commit_strategy"] == "turn_prediction"     # Polish and English, sentence-end commits
        assert j["fallback"]["model_id"] == "scribe_v2_realtime" and "secondary_languages" not in j["fallback"]
        assert "el-secret-key" not in r.text
        assert c.post("/api/assistant/voice-token").status_code == 401
        assert c.post("/api/assistant/voice-usage", headers=h("ann"), json={"seconds": 12.5, "first_ms": 420, "model": "scribe_v3_live"}).status_code == 200
        assert c.post("/api/assistant/voice-usage", headers=h("ann"), json={"seconds": 9999}).status_code == 422
        u = q1(env["conn"], "SELECT units, cost_basis, detail FROM provider_usage WHERE operation='assistant_live_voice'")
        assert float(u["units"]) == 12.5 and u["cost_basis"] == "estimated" and u["detail"]["first_ms"] == 420
    finally:
        app.state.settings = before
