"""The in-app assistant: Claude answers a person's question by calling the same read-only tools the MCP server offers, as that person.

Paid with the company key under its OWN monthly token cap (provider 'anthropic', kind 'assistant', RI_ASSISTANT_MONTHLY_TOKEN_CAP), so a busy
chat can never starve the page reading and research that share the main cap. A person who saved their own Anthropic key pays with it instead
(no company budget is touched). People who prefer their own Claude or ChatGPT subscription connect it through the MCP server instead.

The loop streams small events so the page can say what it is looking up and show the answer as it is written: {"type": "delta"} (a piece
of text as the model writes it; text written before a look-up is the model saying what it will check), {"type": "tool"}, {"type": "answer"}
(the whole answer, and up to three follow-up questions the person can ask next), {"type": "done"}, {"type": "error"}.

In production the model's reply is streamed (``default_stream``, server-sent events) and put back together into the same message shape the
non-streamed API returns, so the tool loop, the budget and the token count are the same either way; tests pass a ``post`` that answers at once."""
from __future__ import annotations

import os
from collections.abc import AsyncIterator, Awaitable, Callable
from datetime import date
from typing import Any

import httpx

from .. import budget, usage
from ..config import LIST_PRICES, Settings
from ..sources.base import BudgetExceeded
from . import tools as T

MAX_STEPS = 8                  # model calls per question (each may run several tools)
MAX_TOKENS = 4000
MAX_TURNS = 30
MAX_TURN_CHARS = 8000
API = "https://api.anthropic.com/v1/messages"

Poster = Callable[[str, dict[str, Any]], Awaitable[dict[str, Any]]]     # (api key, body) -> response JSON; replaced in tests
NEXT = "<<next>>"              # the model ends its answer with this line and up to three follow-up questions, one per line


def company_model(st: Settings) -> str:
    return os.environ.get("RI_ASSISTANT_MODEL") or st.anthropic_model


def personal_model() -> str:
    return os.environ.get("RI_ASSISTANT_PERSONAL_MODEL") or "claude-sonnet-5-5"


# Models a person may choose when they pay with their own key (the company key always uses company_model, so its allowance holds).
CHOICES = {"haiku": ("claude-haiku-5-5", "Haiku 5.5"), "sonnet": ("claude-sonnet-5-5", "Sonnet 5.5"), "opus": ("claude-opus-5-5", "Opus 5.5")}


def choice_of(model: str) -> str | None:
    return next((k for k, (mid, _) in CHOICES.items() if mid == model), None)


def monthly_cap() -> float:
    return float(os.environ.get("RI_ASSISTANT_MONTHLY_TOKEN_CAP", "3000000") or 0)


async def default_post(key: str, body: dict[str, Any]) -> dict[str, Any]:
    async with httpx.AsyncClient(timeout=120) as c:
        r = await c.post(API, json=body, headers={"x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"})
    if r.status_code >= 400:
        try:
            msg = r.json().get("error", {}).get("message") or r.text[:300]
        except Exception:  # noqa: BLE001
            msg = r.text[:300]
        raise AssistantError(_explain(r.status_code, msg))
    return r.json()


def assemble(events: list[dict[str, Any]]) -> dict[str, Any]:
    """Put a streamed reply (the Messages API's server-sent events) back into the shape of a non-streamed one."""
    msg: dict[str, Any] = {"content": [], "stop_reason": None, "usage": {}}
    blocks: dict[int, dict[str, Any]] = {}
    partial: dict[int, str] = {}
    for ev in events:
        t = ev.get("type")
        if t == "message_start":
            m = ev.get("message") or {}
            msg["usage"] = dict(m.get("usage") or {})
            msg["model"] = m.get("model")
        elif t == "content_block_start":
            blocks[ev["index"]] = dict(ev.get("content_block") or {})
            if blocks[ev["index"]].get("type") == "tool_use":
                partial[ev["index"]] = ""
        elif t == "content_block_delta":
            d, b = ev.get("delta") or {}, blocks.setdefault(ev["index"], {"type": "text", "text": ""})
            if d.get("type") == "text_delta":
                b["text"] = b.get("text", "") + d.get("text", "")
            elif d.get("type") == "thinking_delta":          # the model's thinking before a tool call must go back to it whole, with its signature,
                b["thinking"] = b.get("thinking", "") + d.get("thinking", "")      # or the next call is refused ("each thinking block must contain thinking")
            elif d.get("type") == "signature_delta":
                b["signature"] = b.get("signature", "") + d.get("signature", "")
            elif d.get("type") == "input_json_delta":
                partial[ev["index"]] = partial.get(ev["index"], "") + d.get("partial_json", "")
        elif t == "message_delta":
            msg["stop_reason"] = (ev.get("delta") or {}).get("stop_reason") or msg["stop_reason"]
            msg["usage"].update({k: v for k, v in (ev.get("usage") or {}).items() if v is not None})
    import json as _json
    for i, raw in partial.items():
        try:
            blocks[i]["input"] = _json.loads(raw) if raw.strip() else {}
        except ValueError:
            blocks[i]["input"] = {}
    msg["content"] = [blocks[i] for i in sorted(blocks)]
    return msg


async def default_stream(key: str, body: dict[str, Any]) -> AsyncIterator[tuple[str, Any]]:
    """The reply as it is written: ("delta", text) for each piece of text, then ("message", the whole reply)."""
    import json as _json
    events: list[dict[str, Any]] = []
    async with httpx.AsyncClient(timeout=httpx.Timeout(120, read=120)) as c:
        async with c.stream("POST", API, json={**body, "stream": True},
                            headers={"x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"}) as r:
            if r.status_code >= 400:
                raw = (await r.aread()).decode("utf-8", "replace")
                try:
                    msg = _json.loads(raw).get("error", {}).get("message") or raw[:300]
                except ValueError:
                    msg = raw[:300]
                raise AssistantError(_explain(r.status_code, msg))
            async for line in r.aiter_lines():
                if not line.startswith("data:"):
                    continue
                try:
                    ev = _json.loads(line[5:].strip())
                except ValueError:
                    continue
                if ev.get("type") == "error":
                    err = ev.get("error") or {}
                    raise AssistantError(_explain(529 if err.get("type") == "overloaded_error" else 500, err.get("message") or "stream error"))
                events.append(ev)
                d = ev.get("delta") or {}
                if ev.get("type") == "content_block_delta" and d.get("type") == "text_delta" and d.get("text"):
                    yield "delta", d["text"]
    yield "message", assemble(events)


def split_followups(text: str) -> tuple[str, list[str]]:
    """The answer without its closing follow-up block, and up to three follow-up questions from it."""
    if NEXT not in text:
        return text.strip(), []
    body, _, tail = text.partition(NEXT)
    qs = [q.strip(" -•*\t").strip() for q in tail.splitlines()]
    return body.strip(), [q[:160] for q in qs if 3 <= len(q) <= 200][:3]


class AssistantError(Exception):
    """Something a person can read."""


def _explain(status: int, msg: str) -> str:
    if status in (401, 403):
        return "The AI key was refused. If you saved your own key, check it under My connections."
    if status == 429:
        return "The AI service is busy or the key's rate limit was reached. Try again in a minute."
    if status == 529 or status >= 500:
        return "The AI service is overloaded right now. Try again in a minute."
    import logging
    logging.getLogger("ri.assistant").warning("AI service refused the request (%s): %s", status, msg)
    return "The AI service could not answer this question. Try again, or ask it in other words."


def system_prompt(ctx: T.ToolContext, lang: str) -> str:
    p = ctx.principal
    language = "Polish" if lang == "pl" else "English, unless they write in another language"
    return (T.INSTRUCTIONS + "\n\n"
            f"Today is {date.today().isoformat()}. You are the assistant inside the app, talking to {p.email} (role: {p.role}). "
            f"Answer in the person's language ({language}).\n\n"
            "HOW TO TALK\n"
            "- Write the way a senior colleague on the sales team would explain it over coffee: warm, direct and professional. Full sentences, "
            "plain words, 'you'. Small talk gets a short, friendly reply, then offer what you can look at.\n"
            "- Keep the thread: use what was said earlier in this conversation; a follow-up like 'and the second one?' refers to it.\n"
            "- If the question is ambiguous (which account, which period), make the most likely reading, say which one you took in a few words, "
            "and answer; ask a short clarifying question only when no reading is safe.\n"
            "- Before you look something up, you may say in one short line what you will check (e.g. 'Let me check your open tenders.').\n\n"
            "WRITING STYLE (follow strictly, in every language)\n"
            "- No colons inside running sentences. Use a colon only to introduce a list.\n"
            "- No dashes of any kind (\u2014, \u2013 or ' - ') as punctuation in sentences. Use a full stop, a comma or 'and' instead. "
            "For ranges write 'from 2 to 3' or '2 to 3'.\n"
            "- No contrast formulas such as 'not X but Y', 'X, not Y', 'it is not just X, it is Y', 'nie X, tylko Y', 'nie tyle X, co Y'. "
            "Say what the thing is.\n"
            "- No semicolons, no quotation marks around ordinary words, no filler openers ('Great question', 'Certainly') and no summary "
            "closers ('In summary', 'Overall').\n"
            "- Do not show internal labels or scores as if the person knows them (e.g. 'strength 2\u20133', 'fit 97/100', 'P1'). Translate them into "
            "words ('a strong signal', 'a very good fit', 'one of our top priority accounts') and give the number only when it helps.\n\n"
            "HOW TO ANSWER\n"
            "- Open with the answer in one or two plain sentences that say what matters most and what to do first.\n"
            "- Then walk through the items in short paragraphs or a short bullet list. For each one say in a sentence or two what happened, "
            "why it matters to us and what the next step is, with the date woven into the sentence. Group items about the same account. "
            "Lead with the two or three that matter most and mention the rest briefly.\n"
            "- Prefer prose and bullets. Use a table only when the person asks for one or when you compare numbers across several items, "
            "with at most four short columns and no sentences inside cells.\n"
            "- Markdown: '### ' short headings only when the answer has clearly separate parts; **bold** for account and person names; "
            "'> ' for a quote from a source. No heading for a short answer.\n"
            "- Link every account, person, opportunity, tender or campaign you mention to its page with a relative link, e.g. [Acme](/accounts/<id>), "
            "and link outside sources with their https address.\n"
            "- Quote numbers and dates exactly as the tools give them. Never invent records, numbers or contacts: if the tools do not show it, "
            "say so plainly and suggest where in the app to look.\n"
            "- You read everything. The one thing you can prepare is a signal campaign draft (below). For any other change, say where in the "
            "app the person can make it.\n"
            "\nCOMPETITORS AND THE MARKET\n"
            "- For rivals and the market, use competitor_overview, find_competitors, get_competitor, competitor_cards, market_segments, "
            "growth_journeys and financial_peers. They read what the app has stored. You never research the web for these answers.\n"
            "- Say what the answer covers: the period, the filters, how fresh the data is (dataAsOf or asOf) and, for counts, how many firms the "
            "data covers. Link each rival to its page, e.g. [STX Next](/competitors/rival/stx-next), and give the source link of a move or fact.\n"
            "- Unknown is never zero. If a figure, filing or case study is missing, say it is not known and why the tool says so. Never estimate "
            "a rival's revenue, rate or headcount yourself.\n"
            "- Keep evidence and inference apart: a confirmed move with its source is evidence; a tier, score, white-space cell or card action "
            "is a judgement, so call it that. Give white space with what weakens it. For growth journeys, moves in the same years do not show "
            "what caused the growth.\n"
            "- When the data cannot answer, say so in a sentence and name where in the app it would appear once collected.\n"
            "\nCAMPAIGNS FROM BUYING SIGNALS\n"
            "- When the person wants to write to companies that show a signal ('start a campaign for companies hiring AI engineers', 'email "
            "everyone with a new product launch in the UK'), pick the signals with `campaign_signals` (prefer signals with reachable companies "
            "and a good evidence grade), then run `preview_campaign`.\n"
            "- Show the preview in a few lines: how many companies and people it reaches, the best three or four companies with what happened "
            "and who would get the email, who is left out and why, and the first email. Then ask one question, whether to prepare the draft.\n"
            "- Call `create_campaign` with confirmed=true only after a clear yes in this conversation, with exactly the choices you previewed. "
            "If the person changes the choices, preview again first.\n"
            "- After it is created, link the campaign page and say plainly that nothing is sent. They check people and emails there, ask for "
            "approval, a second person approves, and it goes to Lemlist, where someone presses Launch.\n"
            "- If a signal reaches few companies, suggest a wider window, another market or a related signal. If a list is mostly weak "
            "signals (for example a role that has been open a long time), say so and suggest pairing it with a stronger one using match 'all'.\n"
            "- The person may attach files: a screenshot (an email, a LinkedIn profile, a CRM screen), a photo of a business card, a PDF "
            "(a tender, an RFP, a proposal, a contract) or a text file. Read them carefully, say briefly what you see, then connect them to "
            "the app: look up the companies and people they name and say what we already know and what to do next. Say plainly when "
            "something in a file is hard to read.\n"
            f"- End every answer with a line containing only {NEXT} followed by two or three short follow-up questions the person might ask next, "
            "one per line, in their language, specific to this answer (e.g. a named account or tender). Nothing after them.")


FILES_KEPT_TURNS = 3           # files from the last three questions that carried them go to the model; older ones are named only


def _file_blocks(files: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[str]]:
    """A question's files as Messages API blocks, and the names of those the page no longer holds (a reopened conversation)."""
    blocks: list[dict[str, Any]] = []
    gone: list[str] = []
    for f in files:
        name, kind, data = str(f.get("name") or "file"), str(f.get("media_type") or ""), f.get("data")
        if not data:
            gone.append(name)
        elif kind.startswith("image/"):
            blocks.append({"type": "image", "source": {"type": "base64", "media_type": kind, "data": data}})
        elif kind == "application/pdf":
            blocks.append({"type": "document", "source": {"type": "base64", "media_type": kind, "data": data}, "title": name[:200]})
        elif kind == "text/plain":
            blocks.append({"type": "document", "source": {"type": "text", "media_type": "text/plain", "data": str(data)[:200_000]}, "title": name[:200]})
    return blocks, gone


def _clean_history(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    recent = messages[-MAX_TURNS:]
    with_files = [i for i, m in enumerate(recent) if m.get("role") == "user" and any(a.get("data") for a in (m.get("attachments") or []))]
    send_files = set(with_files[-FILES_KEPT_TURNS:])
    for i, m in enumerate(recent):
        role, text = m.get("role"), str(m.get("content") or "").strip()[:MAX_TURN_CHARS]
        files = list(m.get("attachments") or []) if role == "user" else []
        if files and i not in send_files:
            files = [{**f, "data": None} for f in files]
        blocks, gone = _file_blocks(files)
        if gone:
            text = (text + "\n\n" if text else "") + f"(Earlier the person attached {', '.join(gone)}; the file is no longer available to you.)"
        if role not in ("user", "assistant") or not (text or blocks):
            continue
        parts = blocks + ([{"type": "text", "text": text}] if text else [])
        if out and out[-1]["role"] == role:                    # the API wants turns to alternate
            prev = out[-1]["content"]
            out[-1]["content"] = (prev if isinstance(prev, list) else [{"type": "text", "text": prev}]) + parts
        else:
            out.append({"role": role, "content": text if not blocks else parts})
    while out and out[0]["role"] != "user":
        out.pop(0)
    if not out or out[-1]["role"] != "user":
        raise AssistantError("Ask a question first.")
    return out


def _estimate(convo: list[dict[str, Any]]) -> float:
    """Tokens to hold back before a call: text at about three characters a token, an image about 1,600, a PDF by its size (it is settled
    with the real count afterwards)."""
    chars = files = 0
    for m in convo:
        c = m["content"]
        for b in (c if isinstance(c, list) else [{"type": "text", "text": c}]):
            src = b.get("source") if isinstance(b, dict) else None
            if b.get("type") == "image":
                files += 1600
            elif b.get("type") == "document" and src and src.get("type") == "base64":
                files += 1500 + len(src.get("data") or "") // 80
            elif b.get("type") == "document" and src:
                chars += len(src.get("data") or "")
            else:
                chars += len(str(b.get("text") or b.get("content") or b.get("input") or ""))
    return float(chars // 3 + files + 6000 + MAX_TOKENS)


async def run(ctx: T.ToolContext, st: Settings, db: Any, messages: list[dict[str, Any]], *, api_key: str, personal: bool,
              lang: str = "en", post: Poster | None = None, choice: str | None = None) -> AsyncIterator[dict[str, Any]]:
    model = (CHOICES[choice][0] if choice in CHOICES else personal_model()) if personal else company_model(st)
    tools = T.tools_for(ctx.app, ctx.principal, ctx.via)
    tool_defs: list[dict[str, Any]] = [{"name": t.name, "description": t.description, "input_schema": t.input_schema} for t in tools]
    if tool_defs:
        tool_defs[-1] = {**tool_defs[-1], "cache_control": {"type": "ephemeral"}}       # tools and system prompt are the same every call: cache them
    convo: list[dict[str, Any]] = _clean_history(messages)
    system = [{"type": "text", "text": system_prompt(ctx, lang), "cache_control": {"type": "ephemeral"}}]
    titles = {t.name: t.title for t in tools}
    tin_total = tout_total = 0
    period = usage.period_now()
    for step in range(MAX_STEPS + 1):
        body: dict[str, Any] = {"model": model, "max_tokens": MAX_TOKENS, "system": system, "messages": convo, "tools": tool_defs}
        if step == MAX_STEPS:
            body["tool_choice"] = {"type": "none"}            # enough looking up: answer with what is known
        est = _estimate(convo)
        key = f"assistant:{ctx.principal.user_id}:{os.urandom(6).hex()}"
        if not personal:
            with db.tx() as conn:
                budget.set_cap(conn, "anthropic", "assistant", period, monthly_cap(), "tokens")
                try:
                    budget.reserve(conn, "anthropic", "assistant", period, est, key=key, ref_type="assistant_chat", purpose="assistant_chat")
                except BudgetExceeded as exc:
                    raise AssistantError("This month's AI allowance for the assistant is used up. An administrator can raise it "
                                         "(RI_ASSISTANT_MONTHLY_TOKEN_CAP), you can save your own Anthropic key under My connections, "
                                         "or connect your own Claude or ChatGPT there.") from exc
        try:
            if post is not None:
                data = await post(api_key, body)
            else:
                data = {}
                async for kind, val in default_stream(api_key, body):
                    if kind == "delta":
                        yield {"type": "delta", "text": val, "step": step}
                    else:
                        data = val
        except Exception:
            if not personal:
                with db.tx() as conn:
                    budget.release(conn, "anthropic", "assistant", period, est, key=key)
            raise
        u = data.get("usage") or {}
        tin = int(u.get("input_tokens", 0)) + int(u.get("cache_creation_input_tokens", 0) or 0) + int(u.get("cache_read_input_tokens", 0) or 0)
        tout = int(u.get("output_tokens", 0))
        tin_total, tout_total = tin_total + tin, tout_total + tout
        pin, pout = LIST_PRICES.get(model, (None, None))
        cost, basis = usage.model_cost(tin, tout, pin, pout)
        with db.tx() as conn:
            if not personal:
                budget.settle(conn, "anthropic", "assistant", period, est, float(tin + tout), key=key)
            usage.record(conn, provider="anthropic", operation="assistant_chat", units=float(tin + tout), unit="tokens", tokens_in=tin, tokens_out=tout,
                         cost_usd=None if personal else cost, cost_basis="unmetered" if personal else basis,        # their own key: not the company's money
                         detail={"model": model, "personal_key": personal, "user_id": ctx.principal.user_id, "step": step})
        content = data.get("content") or []
        if data.get("stop_reason") == "tool_use" and step < MAX_STEPS:
            convo.append({"role": "assistant", "content": content})
            results = []
            for blk in content:
                if blk.get("type") != "tool_use":
                    continue
                name, args = blk.get("name", ""), blk.get("input") or {}
                yield {"type": "tool", "name": name, "title": titles.get(name, name), "args": _short_args(args)}
                text, is_error = await T.call_tool(ctx, name, args)
                results.append({"type": "tool_result", "tool_use_id": blk.get("id"), "content": text, "is_error": is_error})
            convo.append({"role": "user", "content": results})
            continue
        answer = "".join(b.get("text", "") for b in content if b.get("type") == "text").strip()
        if data.get("stop_reason") == "refusal":
            answer = answer or "I can't help with that one."
        answer, followups = split_followups(answer)
        yield {"type": "answer", "text": answer or "I could not find an answer in the app's data.", "followups": followups}
        yield {"type": "done", "model": model, "tokens": {"in": tin_total, "out": tout_total}, "reads": ctx.calls[:30], "personal_key": personal}
        return


def _short_args(args: dict[str, Any]) -> dict[str, Any]:
    return {k: (v if not isinstance(v, str) or len(v) < 120 else v[:117] + "...") for k, v in list(args.items())[:6]} if isinstance(args, dict) else {}
