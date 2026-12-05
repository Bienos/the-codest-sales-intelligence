"""Glue: run result -> events -> verification -> signals. Idempotent end to end (replay creates nothing new)."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Callable

from ..db import Conn, jb, q1
from ..events import prefilter
from ..events.extract import EventExtractor, process_document
from ..events.structured import emit_job_event, emit_officer_event, emit_procurement_events
from ..events.verify import verify_event
from ..signals.persist import evaluate_event, expire_on_job_closed
from ..jobs.queue import JobError
from ..sources.base import BudgetExceeded, ConnectorError
from .pipeline import RunResult


def finish_event(conn: Conn, event_id: str, *, recheck=None, now: datetime | None = None) -> dict[str, Any]:
    from ..initiatives.link import link_capacity_evidence, link_event
    from ..initiatives.routes import derive_routes
    status = verify_event(conn, event_id, recheck_notice=recheck, now=now)
    out = evaluate_event(conn, event_id, now=now)
    link = link_event(conn, event_id)
    cap = link_capacity_evidence(conn, event_id)
    out["initiative_id"] = link.initiative_id or cap.initiative_id
    if out["initiative_id"]:
        from ..opportunity.engine import refresh_hypotheses
        out["hypotheses"] = refresh_hypotheses(conn, out["initiative_id"], now=now)      # programme -> opportunity card, automatically
    if out["negatives"]:     # scoped negatives (route blocks) change route access for the account's initiatives
        for i in conn.execute("SELECT i.id FROM initiatives i JOIN events e ON e.subject_org_id=i.owner_org_id WHERE e.id=%s AND i.status='active'", (event_id,)).fetchall():
            derive_routes(conn, str(i["id"]))
    ev = q1(conn, "SELECT event_type FROM events WHERE id=%s", (event_id,))
    if ev and ev["event_type"] == "job_closed":
        out["jobs_signals_expired"] = expire_on_job_closed(conn, event_id)
    return {"verification": status, **out}


def process_run(conn: Conn, res: RunResult, *, extractor: EventExtractor | None = None, resolve_org: Callable[[str], str | None] | None = None,
                recheck: Callable[[str], dict[str, Any] | None] | None = None, now: datetime | None = None, replay: bool = False,
                fetch_article: Callable[[str], Any] | None = None) -> dict[str, Any]:
    """`fetch_article`: reads the page behind a feed item that passed the word check, so the model reads the article, not only the
    feed's summary (``sources.article``); at most ``article.MAX_PER_RUN`` a run. Without it every item is read as the feed gave it."""
    from ..sources import article
    now = now or datetime.now(timezone.utc)
    articles_read = 0
    summary: dict[str, Any] = {"events_created": 0, "signals": 0, "negatives": 0}
    for kind, rid, change in res.structured_changes:
        if kind == "procurement":
            eid = emit_procurement_events(conn, rid, change, replay=replay)
        elif kind == "officer":
            eid = emit_officer_event(conn, rid, replay=replay)
        else:
            eid = emit_job_event(conn, rid, change, now=now, replay=replay)
        if eid:
            summary["events_created"] += 1
            r = finish_event(conn, eid, recheck=recheck, now=now)
            summary["signals"] += len(r["signals"]); summary["negatives"] += len(r["negatives"])
        if kind == "job" and change != "closed":
            # the ad also says the team works with an outside engineering partner (rule SRC-10): its own event, once per ad
            from ..signals.vendor_mention import emit as emit_vendor_job
            vid = emit_vendor_job(conn, rid, now=now, replay=replay)
            if vid:
                summary["events_created"] += 1
                r = finish_event(conn, vid, recheck=recheck, now=now)
                summary["signals"] += len(r["signals"]); summary["negatives"] += len(r["negatives"])
    if extractor is None:
        # no model available right now (no key, or blocked): queue the new text so a later run reads it instead of losing it
        for doc_id in [*res.new_doc_ids, *res.changed_doc_ids]:
            conn.execute("UPDATE source_documents SET raw_meta = coalesce(raw_meta,'{}'::jsonb) || '{\"pending_extraction\": true}'::jsonb "
                         "WHERE id=%s AND content_text IS NOT NULL AND coalesce(raw_meta->>'structured','') = ''", (doc_id,))
    if extractor is not None:
        pending = [str(r["id"]) for r in conn.execute("SELECT id FROM source_documents WHERE raw_meta->>'pending_extraction'='true' AND content_text IS NOT NULL ORDER BY fetched_at LIMIT 50").fetchall()]
        todo = list(dict.fromkeys([*res.new_doc_ids, *res.changed_doc_ids, *pending]))
        to_read: list[dict[str, Any]] = []          # what passed the free checks, in order: read alone, or with others in one call
        index = None                                # our accounts' names, built once for this run when a generic feed item needs it
        for doc_id in todo:
            d = q1(conn, "SELECT d.raw_meta, d.title, d.canonical_url, d.source_id, coalesce(d.content_text, d.excerpt) AS body, s.source_family, s.collection_method "
                         "FROM source_documents d JOIN sources s USING (source_id) WHERE d.id=%s", (doc_id,))
            if not d or (d["raw_meta"] or {}).get("structured"):
                continue
            from ..events.triage import looks_relevant
            twin = q1(conn, "SELECT o.id FROM source_documents me JOIN source_documents o ON o.canonical_url=me.canonical_url AND o.source_id<>me.source_id "
                            "WHERE me.id=%s AND me.canonical_url IS NOT NULL AND EXISTS (SELECT 1 FROM event_documents ed WHERE ed.document_id=o.id) LIMIT 1", (doc_id,))
            if twin:
                # the same article from a sister feed, i.e. ANOTHER source (Finextra publishes five); a changed page of the same source is a new version and is read again. Link it to the findings already made, do not pay to read it again
                conn.execute("INSERT INTO event_documents(event_id, document_id) SELECT event_id, %s FROM event_documents WHERE document_id=%s ON CONFLICT DO NOTHING",
                             (doc_id, twin["id"]))
                conn.execute("UPDATE source_documents SET raw_meta = (raw_meta - 'pending_extraction') || '{\"triage\": \"same_article_as_another_source\"}'::jsonb WHERE id=%s", (doc_id,))
                summary["same_article"] = summary.get("same_article", 0) + 1
                continue
            if not looks_relevant(d["title"], d["body"]):
                # saves model budget: recorded as skipped (never silently dropped), text purged for licence-restricted sources by the normal retention rule
                conn.execute("UPDATE source_documents SET raw_meta = (raw_meta - 'pending_extraction') || '{\"triage\": \"skipped_not_relevant\"}'::jsonb WHERE id=%s", (doc_id,))
                summary["skipped_not_relevant"] = summary.get("skipped_not_relevant", 0) + 1
                continue
            if prefilter.is_generic(d["source_family"], d["collection_method"]):
                # a generic news or regulator feed: read only items that name one of our accounts (or a sector plus a signal word); free
                if index is None:
                    index = prefilter.AccountIndex.build(conn)
                why = prefilter.check(index, d["title"], d["body"])
                if not why:
                    conn.execute("UPDATE source_documents SET raw_meta = (raw_meta - 'pending_extraction') || jsonb_build_object('triage', %s::text, 'prefilter_v', %s::text) WHERE id=%s",
                                 (prefilter.SKIP, index.version(), doc_id))
                    summary[prefilter.SKIP] = summary.get(prefilter.SKIP, 0) + 1
                    continue
                key = "prefilter_account" if why.startswith("account:") else "prefilter_discovery"
                summary[key] = summary.get(key, 0) + 1
            if fetch_article is not None and articles_read < article.MAX_PER_RUN and article.wants_article(d["raw_meta"], d["canonical_url"]):
                articles_read += 1
                got = article.expand(conn, doc_id, fetch_article)          # the full article in place of the summary (the summary stays if it fails)
                summary[f"articles_{got}"] = summary.get(f"articles_{got}", 0) + 1
            to_read.append({"id": doc_id, "source_id": d["source_id"], "batchable": _batchable(conn, doc_id, d)})
        stop = _read_all(conn, to_read, extractor, summary, resolve_org=resolve_org, recheck=recheck, now=now, replay=replay)
        if stop is not None:
            # the model provider failed (out of credit, rate limit, outage): keep this and every remaining document queued and stop calling it for this run
            left = [x["id"] for x in to_read[stop:]]
            conn.execute("UPDATE source_documents SET raw_meta = coalesce(raw_meta,'{}'::jsonb) || '{\"pending_extraction\": true}'::jsonb "
                         "WHERE id = ANY(%s::uuid[]) AND content_text IS NOT NULL AND coalesce(raw_meta->>'triage','') = '' AND coalesce(raw_meta->>'structured','') = '' "
                         "AND NOT EXISTS (SELECT 1 FROM event_documents ed WHERE ed.document_id = source_documents.id)", (left,))
    return summary


# ---------------------------------------------------------------------------------------------------------------------------------------
# Reading several short feed items in one AI call (1 Dec 2026). The reading instructions are about 1,700 tokens and a feed summary is often
# a few hundred: reading six summaries in one call sends the instructions once instead of six times. Each item keeps its own claims and
# quotes, and a quote must still appear word for word in THAT item's text (extract.process_document). A batch that fails, or an item the
# answer did not cover, is read again on its own.
BATCH_SIZE = 6                # at most this many items in one call
BATCH_MAX_CHARS = 2500        # an item longer than this (a full article) is read on its own


def _batchable(conn: Conn, doc_id: str, d: dict[str, Any]) -> bool:
    """A short feed item (a summary, or a short article) that is not a search snippet. An item with text that looks like instructions to the
    model is read alone, so it can never sway how the items next to it are read."""
    from ..events.extract import INJECTION
    row = q1(conn, "SELECT raw_meta, content_text FROM source_documents WHERE id=%s", (doc_id,)) or {}
    m, text = row.get("raw_meta") or {}, row.get("content_text") or ""
    feedish = d.get("collection_method") == "feed" or bool(m.get("feed_item"))
    return feedish and not m.get("discovery_only") and 0 < len(text) <= BATCH_MAX_CHARS and not INJECTION.search(text)


def _batches(items: list[dict[str, Any]], size: int) -> list[list[int]]:
    """Positions in `items`, grouped: batchable items of the same source in groups of up to `size` (in order), every other item alone."""
    out: list[list[int]] = []
    open_: dict[str, list[int]] = {}
    for i, it in enumerate(items):
        if not it["batchable"] or size < 2:
            out.append([i])
            continue
        g = open_.get(it["source_id"])
        if g is None or len(g) >= size:
            g = []
            open_[it["source_id"]] = g
            out.append(g)
        g.append(i)
    return out


def _can_batch(extractor: Any) -> bool:
    """A budgeted extractor says so (``batch_ok``); a bare one (tests) by offering ``extract_batch``."""
    flag = getattr(extractor, "batch_ok", None)
    return bool(flag) if flag is not None else hasattr(extractor, "extract_batch")


def _read_all(conn: Conn, items: list[dict[str, Any]], extractor: Any, summary: dict[str, Any], *, resolve_org, recheck, now, replay) -> int | None:
    """Read every item: groups of short items in one call when the extractor can, the rest alone. Returns the position from which the
    provider failed (everything from there stays queued), or None."""
    groups = _batches(items, BATCH_SIZE if _can_batch(extractor) else 1)
    for g in groups:
        raws: list[Any] = [None] * len(g)
        if len(g) > 1:
            try:
                raws = _ask_batch(conn, [items[i] for i in g], extractor)
                summary["batch_calls"] = summary.get("batch_calls", 0) + 1
                summary["batched_items"] = summary.get("batched_items", 0) + sum(1 for r in raws if r is not None)
            except BudgetExceeded:
                for i in g:
                    _defer(conn, items[i]["id"], summary)
                continue
            except ConnectorError as exc:
                summary["deferred_provider"] = exc.error_class
                return min(g)
            except Exception as exc:  # noqa: BLE001 - an unusable batch answer: read each item alone instead
                summary["batch_fallback"] = summary.get("batch_fallback", 0) + 1
                summary["batch_fallback_error"] = type(exc).__name__[:60]
                raws = [None] * len(g)
        for i, raw in zip(g, raws, strict=True):
            if _read_one(conn, items[i], extractor, summary, raw=raw, resolve_org=resolve_org, recheck=recheck, now=now, replay=replay) == "provider":
                return i
    return None


def _ask_batch(conn: Conn, group: list[dict[str, Any]], extractor: Any) -> list[Any]:
    from ..events.extract import _run
    docs = [q1(conn, "SELECT id, title, content_text, published_at FROM source_documents WHERE id=%s", (x["id"],)) for x in group]
    if not all(docs):
        raise ValueError("a document disappeared before its batch was read")
    batch = [{"title": d["title"], "text": d["content_text"] or "", "published_at": d["published_at"].isoformat() if d["published_at"] else None} for d in docs]
    if hasattr(extractor, "ctx"):
        extractor.ctx = {"source_id": group[0]["source_id"]}
    ids = [x["id"] for x in group]
    out = _run(extractor.extract_batch(batch, document_ids=ids) if hasattr(extractor, "inner") else extractor.extract_batch(batch))
    if not isinstance(out, list) or len(out) != len(group):
        raise ValueError("the batch answer does not have one part per document")
    return out


def _defer(conn: Conn, doc_id: str, summary: dict[str, Any]) -> None:
    # cap reached: the document stays queued (text retained) and is retried when budget is available - never silently dropped
    conn.execute("UPDATE source_documents SET raw_meta = raw_meta || '{\"pending_extraction\": true}'::jsonb WHERE id=%s", (doc_id,))
    summary["deferred_budget"] = summary.get("deferred_budget", 0) + 1


def _read_one(conn: Conn, item: dict[str, Any], extractor: Any, summary: dict[str, Any], *, raw, resolve_org, recheck, now, replay) -> str | None:
    """One document: from its part of a batch answer when there is one (a part that fails the checks is read again alone), else read alone.
    Returns None when read, else 'budget', 'provider' or 'failed'."""
    doc_id = item["id"]
    attempts = [raw, None] if raw is not None else [None]
    out: dict[str, Any] | None = None
    for attempt in attempts:
        if hasattr(extractor, "ctx"):
            extractor.ctx = {"document_id": doc_id}
        try:
            with conn.transaction():
                out = process_document(conn, doc_id, extractor, resolve_org=resolve_org, replay=replay, raw=attempt)
                conn.execute("UPDATE source_documents SET raw_meta = raw_meta - 'pending_extraction' WHERE id=%s", (doc_id,))
            break
        except BudgetExceeded:
            _defer(conn, doc_id, summary)
            return "budget"
        except ConnectorError as exc:
            summary["deferred_provider"] = exc.error_class
            return "provider"
        except JobError as exc:       # one bad document must not abort the run: dead-letter it and carry on
            if attempt is not None:
                summary["batch_item_reread"] = summary.get("batch_item_reread", 0) + 1
                continue              # its part of the batch answer did not pass the checks: read it alone
            conn.execute("INSERT INTO dead_letters(kind, payload, error_class, error) VALUES ('extract_document',%s,%s,%s)", (jb({"document_id": doc_id}), exc.error_class, str(exc)[:500]))
            conn.execute("UPDATE source_documents SET raw_meta = raw_meta - 'pending_extraction' WHERE id=%s", (doc_id,))
            summary["extraction_failed"] = summary.get("extraction_failed", 0) + 1
            return "failed"
    if out is None:
        return "failed"
    for e in conn.execute("SELECT DISTINCT e.id FROM events e JOIN event_documents ed ON ed.event_id=e.id WHERE ed.document_id=%s", (doc_id,)).fetchall():
        r = finish_event(conn, str(e["id"]), recheck=recheck, now=now)
        summary["signals"] += len(r["signals"]); summary["negatives"] += len(r["negatives"])
    summary["events_created"] += out.get("events", 0)
    return None
