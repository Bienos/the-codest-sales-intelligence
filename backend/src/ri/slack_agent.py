"""The Slack agent: a person messages the bot in Slack and the app's assistant answers as that person, read-only.

* Who: the Slack account's email (Slack ``users.info``) must belong to an active app user. The assistant then runs with that user's role and
  account visibility, exactly like the in-app chat and the MCP server, and with the read-only tool set only (via "slack": no drafts).
* Where: direct messages only. An @mention in a channel gets a short pointer to a direct message, because an answer can name accounts and
  deals and a channel may be wide.
* Cost: the same allowance and budget as the in-app assistant (RI_ASSISTANT_MONTHLY_TOKEN_CAP on the company key, or the person's own key).
  A person may ask SLACK_QUESTIONS_PER_HOUR questions an hour and one at a time.
* Memory: a direct chat is one assistant conversation (visible in the app too) until it has been quiet for CONVERSATION_IDLE_HOURS; a Slack
  thread is its own conversation.
* Opt-in: it answers only when RI_SLACK_AGENT_ENABLED is true and SLACK_SIGNING_SECRET and SLACK_BOT_TOKEN are set (api/slack_events.py)."""
from __future__ import annotations

import hashlib
import hmac
import logging
import re
import time
from typing import Any

import httpx

from .access import Principal, principal_from_row
from .assistant import chat
from .assistant import tools as T
from .db import jb, q1, qa

log = logging.getLogger("ri.slack_agent")

API = "https://slack.com/api/"
TRANSPORT: httpx.AsyncBaseTransport | None = None        # tests put a fake Slack here
MAX_AGE_S = 300                                           # an event signed longer ago than this is a replay
CHUNK = 3500                                              # Slack shows long messages badly; answers are cut at paragraphs near this size
SLACK_QUESTIONS_PER_HOUR = 30
CONVERSATION_IDLE_HOURS = 4
MAX_QUESTION_CHARS = 4000
_busy: set[str] = set()                                   # people with a question being answered (one at a time)

NOT_SET_UP = "The assistant is not set up yet. An administrator adds the company AI key, or you can save your own Anthropic key in the app under My connections."


def verify_signature(secret: str, timestamp: str, body: bytes, signature: str, now: float | None = None) -> bool:
    """Slack's v0 request signing: HMAC-SHA256 of ``v0:<timestamp>:<body>``, and a timestamp no older than five minutes."""
    try:
        age = abs((now or time.time()) - int(timestamp))
    except (TypeError, ValueError):
        return False
    if age > MAX_AGE_S:
        return False
    good = "v0=" + hmac.new(secret.encode(), b"v0:" + timestamp.encode() + b":" + body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(good, signature or "")


class SlackApi:
    def __init__(self, token: str):
        self.token = token

    async def call(self, method: str, **payload: Any) -> dict[str, Any]:
        async with httpx.AsyncClient(timeout=15, transport=TRANSPORT) as c:
            r = await c.post(API + method, json=payload, headers={"Authorization": f"Bearer {self.token}"})
        data = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
        if not data.get("ok"):
            raise RuntimeError(f"slack {method}: {data.get('error') or r.status_code}")
        return data


# ------------------------------------------------------------------ text
def clean_question(text: str) -> str:
    """The question as typed: Slack's mentions and escapes removed."""
    t = re.sub(r"<@[A-Z0-9]+>", "", text or "")
    t = re.sub(r"<(https?://[^|>]+)\|([^>]+)>", r"\2 (\1)", t)
    t = re.sub(r"<(https?://[^>]+)>", r"\1", t)
    return t.replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&").strip()[:MAX_QUESTION_CHARS]


def to_mrkdwn(text: str, base: str) -> str:
    """The assistant's Markdown as Slack text: links (app pages made absolute), bold, headings and bullets. Slack's control characters are escaped first."""
    base = (base or "").rstrip("/")
    t = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    t = re.sub(r"(?m)^&gt; ", "> ", t)                      # a quoted line stays a quote

    def link(m: re.Match) -> str:
        label, url = m.group(1), m.group(2).replace("&amp;", "&")
        if url.startswith("/") and base:
            url = base + url
        return f"<{url}|{label}>" if url.startswith("https://") else label
    t = re.sub(r"\[([^\]\n]+)\]\(([^)\s]+)\)", link, t)
    t = re.sub(r"\*\*(.+?)\*\*", r"*\1*", t)
    t = re.sub(r"(?m)^#{1,6}\s+(.+?)\s*$", r"*\1*", t)
    t = re.sub(r"(?m)^(\s*)[-*]\s+", r"\1• ", t)
    return t.strip()


def chunks(text: str, size: int = CHUNK) -> list[str]:
    out: list[str] = []
    cur = ""
    for para in text.split("\n\n"):
        while len(para) > size:
            cut = para.rfind("\n", 0, size) if "\n" in para[:size] else para.rfind(" ", 0, size)
            cut = cut if cut > size // 2 else size
            if cur:
                out.append(cur)
                cur = ""
            out.append(para[:cut])
            para = para[cut:].lstrip()
        if cur and len(cur) + len(para) + 2 > size:
            out.append(cur)
            cur = ""
        cur = f"{cur}\n\n{para}" if cur else para
    if cur:
        out.append(cur)
    return out or [""]


# ------------------------------------------------------------------ who and where
def user_for_email(conn, email: str) -> Principal | None:
    row = q1(conn, "SELECT * FROM users WHERE active AND lower(email)=lower(%s)", (email or "",))
    return principal_from_row(row) if row else None


def conversation_for(conn, p: Principal, channel: str, thread_key: str, question: str) -> str:
    """The assistant conversation this Slack chat continues; a new one when there is none or it has been quiet too long."""
    from .api.assistant_api import title_from
    row = q1(conn, "SELECT conversation_id, user_id, (updated_at < now() - make_interval(hours => %s)) AS stale FROM slack_conversations WHERE channel=%s AND thread_key=%s",
             (CONVERSATION_IDLE_HOURS, channel, thread_key))
    if row and not row["stale"] and str(row["user_id"]) == p.user_id:
        conn.execute("UPDATE slack_conversations SET updated_at=now() WHERE channel=%s AND thread_key=%s", (channel, thread_key))
        return str(row["conversation_id"])
    cid = str(conn.execute("INSERT INTO assistant_conversations(user_id, title) VALUES (%s,%s) RETURNING id", (p.user_id, "Slack: " + title_from(question))).fetchone()["id"])
    conn.execute("INSERT INTO slack_conversations(channel, thread_key, conversation_id, user_id) VALUES (%s,%s,%s,%s) "
                 "ON CONFLICT (channel, thread_key) DO UPDATE SET conversation_id=EXCLUDED.conversation_id, user_id=EXCLUDED.user_id, updated_at=now()",
                 (channel, thread_key, cid, p.user_id))
    return cid


# ------------------------------------------------------------------ the answer
async def answer_question(app: Any, p: Principal, channel: str, thread_key: str, question: str) -> tuple[str, bool]:
    """Ask the assistant as `p` and return (the answer as Slack text, whether it worked). Never raises."""
    from .api.assistant_api import _save_message, personal_key
    st = app.state.settings
    db = app.state.db
    with db.tx() as conn:
        n = q1(conn, "SELECT count(*) AS n FROM product_events WHERE user_id=%s AND event='slack_question' AND at > now() - interval '1 hour'", (p.user_id,))
        if n and int(n["n"]) >= SLACK_QUESTIONS_PER_HOUR:
            return f"That is {SLACK_QUESTIONS_PER_HOUR} questions in the last hour. Give it a little while, or keep going in the app.", False
        mine = personal_key(conn, st, p)
        key = mine or st.anthropic_api_key
        if not key or (not mine and chat.monthly_cap() <= 0):
            return NOT_SET_UP, False
        cid = conversation_for(conn, p, channel, thread_key, question)
        history = qa(conn, "SELECT role, content FROM assistant_messages WHERE conversation_id=%s AND NOT error ORDER BY id", (cid,))
        _save_message(conn, cid, "user", question)
        conn.execute("INSERT INTO product_events(user_id, event, detail) VALUES (%s,'slack_question',%s)", (p.user_id, jb({"chars": len(question), "personal_key": bool(mine)})))
    messages = [{"role": m["role"], "content": m["content"]} for m in history] + [{"role": "user", "content": question}]
    ctx = T.ToolContext(app, p, "slack", st.public_url or "")
    post = getattr(app.state, "assistant_post", None)
    answer, steps, model = None, [], None
    try:
        async for ev in chat.run(ctx, st, db, messages, api_key=key, personal=bool(mine), post=post):
            if ev["type"] == "tool":
                steps.append({k: ev.get(k) for k in ("name", "title", "args")})
            elif ev["type"] == "answer":
                answer = ev["text"]
            elif ev["type"] == "done":
                model = ev.get("model")
    except chat.AssistantError as exc:
        with db.tx() as conn:
            _save_message(conn, cid, "assistant", str(exc), steps=steps, error=True)
        return str(exc), False
    except Exception:  # noqa: BLE001 - never leak internals into Slack
        log.exception("slack agent failed")
        with db.tx() as conn:
            _save_message(conn, cid, "assistant", "Something went wrong while answering.", steps=steps, error=True)
        return "Something went wrong while answering. Try again in a minute.", False
    answer = answer or "I could not find an answer in the app's data."
    with db.tx() as conn:
        _save_message(conn, cid, "assistant", answer, steps=steps, model=model)
    return to_mrkdwn(answer, st.public_url or "") + "\n\n_Read-only, from the Sales OS as you. Open the app to act on anything._", True


async def handle_event(app: Any, ev: dict[str, Any], slack: SlackApi | None = None) -> str:
    """One Slack event (already verified, de-duplicated and known to be a direct message or an @mention). Returns what was done, for the log and tests."""
    st = app.state.settings
    slack = slack or SlackApi(st.slack_bot_token or "")
    channel, user, ts = ev.get("channel"), ev.get("user"), ev.get("ts")
    if not (channel and user and ts):
        return "ignored"
    direct = ev.get("channel_type") == "im"
    thread_ts = ev.get("thread_ts")
    reply_in = thread_ts or (None if direct else ts)           # a direct chat answers flat unless the person used a thread
    try:
        if not direct:
            await slack.call("chat.postMessage", channel=channel, thread_ts=reply_in, text="Send me a direct message with that question. Answers can name accounts and deals, so I only give them in private.")
            return "pointed_to_dm"
        question = clean_question(ev.get("text") or "")
        if not question:
            return "ignored"
        if user in _busy:
            await slack.call("chat.postMessage", channel=channel, thread_ts=reply_in, text="One moment, I am still answering your last question.")
            return "busy"
        info = await slack.call("users.info", user=user)
        email = ((info.get("user") or {}).get("profile") or {}).get("email") or ""
        with app.state.db.tx() as conn:
            p = user_for_email(conn, email)
        if not p:
            await slack.call("chat.postMessage", channel=channel, thread_ts=reply_in,
                             text="I could not match your Slack email to an account in the Sales OS, so I cannot answer. Sign in to the app once with your work email, or ask an administrator.")
            return "unknown_user"
        _busy.add(user)
        try:
            first = await slack.call("chat.postMessage", channel=channel, thread_ts=reply_in, text="_Looking into it…_")
            text, ok = await answer_question(app, p, channel, thread_ts or "main", question)
            parts = chunks(text)
            try:
                await slack.call("chat.update", channel=channel, ts=first["ts"], text=parts[0])
            except RuntimeError:
                await slack.call("chat.postMessage", channel=channel, thread_ts=reply_in, text=parts[0])
            for extra in parts[1:]:
                await slack.call("chat.postMessage", channel=channel, thread_ts=reply_in, text=extra)
        finally:
            _busy.discard(user)
        return "answered" if ok else "refused"
    except Exception:  # noqa: BLE001 - a Slack problem must never take the app down
        log.exception("slack agent: could not handle an event")
        return "error"
