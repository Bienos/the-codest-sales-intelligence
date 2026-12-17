"""The Slack agent. Slack and the model are FAKES (no network); names are invented. What must hold: only signed events count; only a person whose
Slack email is an active app user is answered, as that person and read-only; channels get a pointer to a direct message, not an answer;
each event is handled once; a chat keeps its conversation; the assistant's allowance applies; Slack text cannot ping or link by accident."""
import asyncio
import dataclasses
import hashlib
import hmac
import json
import time

import httpx
import pytest
from fastapi.testclient import TestClient
from test_r71_ai_connections import FakeModel, env  # noqa: F401  (the assistant fixtures: users ann and bob own different banks)

from ri import slack_agent as sa
from ri.api import slack_events
from ri.db import q1, qa

SECRET = "slack-signing-secret-for-tests"


class FakeSlack(httpx.AsyncBaseTransport):
    """Records every Slack call; users.info knows a few people by id."""
    PEOPLE = {"U_ANN": "ann@x", "U_NOBODY": "stranger@elsewhere.test", "U_MIA": "mia@x"}

    def __init__(self):
        self.calls: list[tuple[str, dict]] = []

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        method, body = request.url.path.rsplit("/", 1)[1], json.loads(request.content)
        self.calls.append((method, body))
        if method == "users.info":
            return httpx.Response(200, json={"ok": True, "user": {"profile": {"email": self.PEOPLE.get(body["user"], "")}}})
        return httpx.Response(200, json={"ok": True, "ts": f"17000000{len(self.calls)}.000100"})

    def texts(self, method="chat.postMessage"):
        return [b["text"] for m, b in self.calls if m == method]


@pytest.fixture()
def slack(monkeypatch):
    fake = FakeSlack()
    monkeypatch.setattr(sa, "TRANSPORT", fake)
    sa._busy.clear()
    return fake


def run(env, ev):   # noqa: F811
    return asyncio.run(sa.handle_event(env["app"], ev, sa.SlackApi("slack-bot-token-for-tests")))


def dm(text, user="U_ANN", **kw):
    return {"type": "message", "channel_type": "im", "channel": "D1", "user": user, "ts": "1700000001.000100", "text": text, **kw}


def test_signature_must_match_and_be_fresh():
    body, ts = b'{"a":1}', str(int(time.time()))
    good = "v0=" + hmac.new(SECRET.encode(), b"v0:" + ts.encode() + b":" + body, hashlib.sha256).hexdigest()
    assert sa.verify_signature(SECRET, ts, body, good)
    assert not sa.verify_signature(SECRET, ts, body + b" ", good)                     # body changed
    assert not sa.verify_signature("other", ts, body, good)
    old = str(int(time.time()) - 3600)
    assert not sa.verify_signature(SECRET, old, body, "v0=" + hmac.new(SECRET.encode(), b"v0:" + old.encode() + b":" + body, hashlib.sha256).hexdigest())
    assert not sa.verify_signature(SECRET, "soon", body, good) and not sa.verify_signature(SECRET, ts, body, "")


def test_a_direct_message_is_answered_as_the_person_and_read_only(env, slack):   # noqa: F811
    fake = FakeModel()
    env["app"].state.assistant_post = fake
    assert run(env, dm("What do we know about Orchard?")) == "answered"
    assert slack.texts()[0] == "_Looking into it…_"
    final = slack.texts("chat.update")[0]
    assert "You own *Orchard Bank*." in final and "Read-only" in final
    _, second = fake.bodies[1]
    result = second["messages"][-1]["content"][0]["content"]
    assert "Orchard Bank" in result and "Orchard Lending" not in result                  # ann's accounts only
    assert "create_campaign" not in json.dumps(fake.bodies[0][1]["tools"])               # no draft-making tools through Slack
    assert q1(env["conn"], "SELECT count(*) AS n FROM product_events WHERE event='slack_question'")["n"] == 1


def test_an_unknown_email_or_a_channel_mention_is_not_answered(env, slack):   # noqa: F811
    env["app"].state.assistant_post = FakeModel()
    assert run(env, dm("hello", user="U_NOBODY")) == "unknown_user"
    assert "could not match your Slack email" in slack.texts()[-1]
    ev = {"type": "app_mention", "channel": "C9", "user": "U_ANN", "ts": "1700000002.000100", "text": "<@UBOT> what is happening at Orchard?"}
    assert run(env, ev) == "pointed_to_dm"
    assert "direct message" in slack.texts()[-1] and slack.calls[-1][1]["thread_ts"] == "1700000002.000100"
    assert not env["app"].state.assistant_post.bodies                                      # the model was never called


def test_a_chat_keeps_its_conversation_until_it_goes_quiet(env, slack):   # noqa: F811
    env["app"].state.assistant_post = FakeModel()
    run(env, dm("What do we know about Orchard?"))
    env["app"].state.assistant_post = FakeModel()
    run(env, dm("And the second one?", ts="1700000050.000100"))
    convos = qa(env["conn"], "SELECT * FROM slack_conversations")
    assert len(convos) == 1
    msgs = qa(env["conn"], "SELECT role FROM assistant_messages WHERE conversation_id=%s ORDER BY id", (convos[0]["conversation_id"],))
    assert [m["role"] for m in msgs] == ["user", "assistant", "user", "assistant"]
    sent = env["app"].state.assistant_post.bodies[0][1]["messages"]
    assert sent[0]["content"] == "What do we know about Orchard?" and sent[-1]["content"] == "And the second one?"
    env["conn"].execute("UPDATE slack_conversations SET updated_at = now() - interval '5 hours'")
    env["conn"].commit()
    env["app"].state.assistant_post = FakeModel()
    run(env, dm("A fresh start"))
    assert env["app"].state.assistant_post.bodies[0][1]["messages"] == [{"role": "user", "content": "A fresh start"}]


def test_the_assistant_allowance_and_hourly_limit_apply(env, slack, monkeypatch):   # noqa: F811
    env["app"].state.assistant_post = FakeModel()
    monkeypatch.setenv("RI_ASSISTANT_MONTHLY_TOKEN_CAP", "1000")
    assert run(env, dm("What do we know about Orchard?")) == "refused"
    assert "allowance" in slack.texts("chat.update")[-1]
    monkeypatch.setenv("RI_ASSISTANT_MONTHLY_TOKEN_CAP", "100000")
    env["conn"].execute("INSERT INTO product_events(user_id, event) SELECT u.id, 'slack_question' FROM users u, generate_series(1, %s) WHERE u.email='ann@x'", (sa.SLACK_QUESTIONS_PER_HOUR,))
    env["conn"].commit()
    assert run(env, dm("one more")) == "refused" and "last hour" in slack.texts("chat.update")[-1]


def test_slack_text_cannot_ping_or_make_odd_links():
    out = sa.to_mrkdwn("**Orchard** <!channel> & [page](/accounts/1) [bad](javascript:x)\n- one\n### Head", "https://ri.example")
    assert "<!channel>" not in out and "&lt;!channel&gt; &amp;" in out
    assert "<https://ri.example/accounts/1|page>" in out and "javascript" not in out
    assert out.startswith("*Orchard*") and "• one" in out and "*Head*" in out
    assert sa.clean_question("<@UBOT> look at <https://a.test/x|this> &amp; that") == "look at this (https://a.test/x) & that"
    assert all(len(c) <= sa.CHUNK for c in sa.chunks("word " * 3000))


def test_the_endpoint_checks_the_signature_answers_the_challenge_and_handles_each_event_once(env, monkeypatch):   # noqa: F811
    app = env["app"]
    app.state.settings = dataclasses.replace(app.state.settings, slack_signing_secret=SECRET, slack_bot_token="slack-bot-token-for-tests")
    c, seen = TestClient(app), []

    async def fake_handle(a, ev, slack=None):
        seen.append(ev)
    monkeypatch.setattr(sa, "handle_event", fake_handle)

    def post(payload, sign=True):
        raw, ts = json.dumps(payload).encode(), str(int(time.time()))
        sig = "v0=" + hmac.new(SECRET.encode(), b"v0:" + ts.encode() + b":" + raw, hashlib.sha256).hexdigest() if sign else "v0=bad"
        return c.post("/webhooks/slack/events", content=raw, headers={"x-slack-request-timestamp": ts, "x-slack-signature": sig, "content-type": "application/json"})

    assert post({"type": "url_verification", "challenge": "abc"}, sign=False).status_code == 401
    assert post({"type": "url_verification", "challenge": "abc"}).json() == {"challenge": "abc"}
    event = {"type": "event_callback", "event_id": "Ev1", "event": dm("hi")}
    monkeypatch.delenv("RI_SLACK_AGENT_ENABLED", raising=False)
    assert post(event).status_code == 200 and not seen                                     # off until switched on
    monkeypatch.setenv("RI_SLACK_AGENT_ENABLED", "true")
    assert post({**event, "event": dm("hi", bot_id="B1")}).status_code == 200              # a bot's own message: ignored
    assert post({**event, "event_id": "Ev2", "event": dm("hi", subtype="message_changed")}).status_code == 200
    assert post(event).status_code == 200 and post(event).status_code == 200               # Slack retries the same event id
    assert len(seen) == 1
    assert slack_events.wanted(dm("x")) and not slack_events.wanted({"type": "message", "channel_type": "channel", "user": "U1"})
