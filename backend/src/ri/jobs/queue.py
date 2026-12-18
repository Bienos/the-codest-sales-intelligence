"""Durable Postgres-backed job queue (spec 13 §4/§6/§7). No extra infrastructure: FOR UPDATE SKIP LOCKED.

Lifecycle: scheduled -> claimed -> (fetching|parsing|verifying|committing) -> completed
Failure:   retryable_failed (backoff) -> permanent_failed (+dead letter) | requires_approval | quarantined | cancelled
"""
from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from typing import Any

from ..db import Conn, canonical_json, jb, q1

LEASE_SECONDS = 300
RETRYABLE = {"rate_limited", "transient_network", "server_error", "timeout"}
PERMANENT = {"auth", "access_denied", "policy_block", "schema_drift", "not_found", "invalid_payload", "budget_exceeded", "tls_invalid", "code_error"}
# A bug in our own code (bad SQL, a wrong attribute, a missing key) fails the same way every time: fail once and show it, never retry it as a network blip.
_CODE_ERRORS: tuple[type[BaseException], ...] = (TypeError, AttributeError, NameError, KeyError, IndexError, AssertionError, ImportError, NotImplementedError)


def error_class_of(exc: BaseException) -> str:
    """The class a failure is filed under. Our own errors carry one; psycopg programming errors and Python bugs are ``code_error``
    (permanent); anything else unknown is treated as passing (``transient_network``)."""
    ec = getattr(exc, "error_class", None)
    if ec:
        return str(ec)
    try:
        import psycopg
        if isinstance(exc, psycopg.ProgrammingError):
            return "code_error"
    except ImportError:  # pragma: no cover
        pass
    return "code_error" if isinstance(exc, _CODE_ERRORS) else "transient_network"


RATE_LIMIT_GRACE = 3        # a 429 is the provider asking us to wait, not the work failing: it gets this many attempts beyond max_attempts
RATE_LIMIT_BACKOFF_MAX = 3600


class JobError(Exception):
    def __init__(self, msg: str, error_class: str = "transient_network", retry_after: float | None = None):
        super().__init__(msg)
        self.error_class = error_class
        self.retry_after = retry_after


class RequiresApproval(Exception):
    pass


def now() -> datetime:
    return datetime.now(timezone.utc)


def enqueue(conn: Conn, kind: str, payload: dict[str, Any], *, idempotency_key: str | None = None, run_after: datetime | None = None,
            max_attempts: int = 5, correlation_id: str | None = None, deadline_at: datetime | None = None) -> tuple[str, bool]:
    """Returns (job_id, created). Same idempotency key => same job (replay-safe)."""
    phash = hashlib.sha256(canonical_json(payload).encode()).hexdigest()
    key = idempotency_key or f"{kind}:{phash}"
    row = conn.execute(
        "INSERT INTO jobs(kind, payload, payload_hash, idempotency_key, run_after, max_attempts, correlation_id, deadline_at) "
        "VALUES (%s,%s,%s,%s,coalesce(%s, clock_timestamp()),%s,%s,%s) ON CONFLICT (idempotency_key) DO NOTHING RETURNING id",
        (kind, jb(payload), phash, key, run_after, max_attempts, correlation_id, deadline_at)).fetchone()
    if row:
        return str(row["id"]), True
    existing = q1(conn, "SELECT id FROM jobs WHERE idempotency_key=%s", (key,))
    return str(existing["id"]), False  # type: ignore[index]


def claim(conn: Conn, worker: str, kinds: list[str] | None = None, prefer: list[str] | None = None) -> dict[str, Any] | None:
    """Claim one due job; also reclaims jobs whose lease expired (crashed worker). ``prefer``: kinds taken before any other due job of
    ``kinds`` (the page-watch lane takes a person's "Check pages now" before the rotation's queue), oldest first within each group."""
    row = conn.execute(
        "UPDATE jobs SET status='claimed', claimed_by=%s, claimed_at=now(), attempts=attempts+1, updated_at=now(), "
        "lease_expires_at=now() + make_interval(secs => %s) WHERE id = ("
        "  SELECT id FROM jobs WHERE (kind = ANY(%s) OR %s::text[] IS NULL) AND ("
        "    (status IN ('scheduled','retryable_failed') AND run_after <= clock_timestamp()) OR "
        "    (status IN ('claimed','fetching','parsing','verifying','committing') AND lease_expires_at < clock_timestamp() AND attempts < max_attempts)) "
        "  ORDER BY (kind = ANY(%s::text[])) DESC, run_after, created_at FOR UPDATE SKIP LOCKED LIMIT 1) RETURNING id",
        (worker, LEASE_SECONDS, kinds, kinds, prefer or [])).fetchone()
    if row is None:
        expire_exhausted(conn)
    # The workers ask every few seconds and almost always find nothing: returning only the id keeps an empty answer to a few bytes (RETURNING *
    # describes all 21 columns every time: about 0.3 GB in ten days for nothing). The claimed job is read in full only when there is one.
    return q1(conn, "SELECT * FROM jobs WHERE id=%s", (row["id"],)) if row else None


def expire_exhausted(conn: Conn) -> int:
    """Dead-letter jobs whose worker vanished (lease expired) after they had already used all their attempts. ``claim`` takes an expired
    lease back only while attempts are left: before this, a job that killed its worker (a 147 MB sitemap file ran the worker out of
    memory on 5 Dec 2026) was claimed again every 5 minutes without end, and every claim killed the worker again. Returns how many."""
    msg = "worker lost while running (lease expired) and the job had no attempts left; likely the worker ran out of memory"
    rows = conn.execute(
        "WITH dead AS (UPDATE jobs SET status='permanent_failed', last_error=%s, last_error_class='timeout', lease_expires_at=NULL, updated_at=now() "
        "WHERE status IN ('claimed','fetching','parsing','verifying','committing') AND lease_expires_at < clock_timestamp() AND attempts >= max_attempts "
        "RETURNING id, kind, payload) "
        "INSERT INTO dead_letters(job_id, kind, payload, error_class, error) SELECT id, kind, payload, 'timeout', %s FROM dead RETURNING job_id",
        (msg, msg)).fetchall()
    return len(rows)


def set_stage(conn: Conn, job_id: str, stage: str) -> None:
    conn.execute("UPDATE jobs SET status=%s, updated_at=now(), lease_expires_at=now() + make_interval(secs => %s) WHERE id=%s",
                 (stage, LEASE_SECONDS, job_id))


class LeaseLost(BaseException):
    """This worker no longer owns the job (its lease expired and another worker reclaimed it, or it was dead-lettered): stop before writing
    more. A BaseException on purpose: collectors catch ``Exception`` per firm and record it as that firm's failure, and must not do that
    here (every firm left in the batch would be marked failed and backed off while the new owner works on them). ``run_one`` catches it and
    writes nothing to the job row, which belongs to the new owner."""

    error_class = "timeout"

    def __init__(self, msg: str = "lease lost: the job was reclaimed by another worker"):
        super().__init__(msg)


_ACTIVE = "('claimed','fetching','parsing','verifying','committing')"


def renew_lease(conn: Conn, job: dict[str, Any], every_s: float = 60.0) -> None:
    """Extend a long job's lease while it works (call between units of work, outside any open transaction: it commits). Fenced on
    ``claimed_by``: when the lease was lost and another worker claimed the job, raises LeaseLost so this one stops instead of writing twice.
    Cheap to call often: it touches the row at most once every ``every_s`` seconds."""
    import time
    last = job.get("_lease_renewed_at") or 0.0
    if time.monotonic() - last < every_s:
        return
    row = conn.execute("UPDATE jobs SET lease_expires_at=now() + make_interval(secs => %s), updated_at=now() WHERE id=%s AND claimed_by=%s "
                       f"AND status IN {_ACTIVE} RETURNING id",
                       (LEASE_SECONDS, job["id"], job.get("claimed_by"))).fetchone()
    if row is None:                 # another worker owns the job: whatever this one wrote since its last commit is dropped, not committed
        conn.rollback()
        raise LeaseLost()
    conn.commit()
    job["_lease_renewed_at"] = time.monotonic()


def complete(conn: Conn, job_id: str, result: dict[str, Any] | None = None, *, claimed_by: str | None = None) -> None:
    """Mark done. With ``claimed_by`` (run_one passes it) the write is fenced: when another worker owns the job now, raises LeaseLost (inside
    a wrapping transaction this also rolls back the handler's own writes)."""
    if claimed_by is None:
        conn.execute("UPDATE jobs SET status='completed', result=%s, updated_at=now(), lease_expires_at=NULL WHERE id=%s",
                     (jb(result or {}), job_id))
        return
    row = conn.execute(f"UPDATE jobs SET status='completed', result=%s, updated_at=now(), lease_expires_at=NULL WHERE id=%s AND claimed_by=%s "
                       f"AND status IN {_ACTIVE} RETURNING id", (jb(result or {}), job_id, claimed_by)).fetchone()     # noqa: S608 - fixed list
    if row is None:
        raise LeaseLost()


def fail(conn: Conn, job: dict[str, Any], exc: Exception) -> str:
    """Classify, back off (honouring Retry-After), or dead-letter. Returns resulting status.

    A 429 (rate_limited) waits as long as the provider asked (Retry-After), else a growing pause, and gets ``RATE_LIMIT_GRACE`` attempts
    more than the job's own limit: 21 jobs in a week were dead-lettered as "429 rate limited" after two or three quick tries."""
    ec = error_class_of(exc)
    msg = f"{type(exc).__name__}: {exc}"[:2000]
    limit = job["max_attempts"] + (RATE_LIMIT_GRACE if ec == "rate_limited" else 0)
    if isinstance(exc, RequiresApproval):
        status, delay = "requires_approval", None
    elif ec == "provider_billing":
        status, delay = "retryable_failed", 3600          # out of provider credit: never dead-letter the work, try again hourly until someone tops up
    elif ec == "rate_limited" and job["attempts"] < limit:
        base = getattr(exc, "retry_after", None)
        status, delay = "retryable_failed", max(float(base or 0), min(2 ** job["attempts"] * 60, RATE_LIMIT_BACKOFF_MAX))     # never sooner than asked
    elif ec in PERMANENT or job["attempts"] >= limit:
        status, delay = "permanent_failed", None
    else:
        base = getattr(exc, "retry_after", None)
        delay = base if base else min(2 ** job["attempts"] * 30, 3600)
        status = "retryable_failed"
    fence = f" AND claimed_by=%s AND status IN {_ACTIVE}" if job.get("claimed_by") else ""       # a job run_one claimed: only its owner records the failure
    row = conn.execute(
        "UPDATE jobs SET status=%s, last_error=%s, last_error_class=%s, updated_at=now(), lease_expires_at=NULL, "
        "run_after = CASE WHEN %s::float8 IS NULL THEN run_after ELSE clock_timestamp() + make_interval(secs => %s::float8) END WHERE id=%s" + fence
        + " RETURNING id", (status, msg, ec, delay, delay, job["id"], *([job["claimed_by"]] if fence else []))).fetchone()
    if row is None:
        return "lease_lost"
    if status == "permanent_failed":
        conn.execute("INSERT INTO dead_letters(job_id, kind, payload, error_class, error) VALUES (%s,%s,%s,%s,%s)",
                     (job["id"], job["kind"], jb(job["payload"]), ec, msg))
    return status


def quarantine(conn: Conn, job: dict[str, Any], reason: str) -> None:
    conn.execute("UPDATE jobs SET status='quarantined', last_error=%s, last_error_class='invalid_payload', updated_at=now() WHERE id=%s",
                 (reason, job["id"]))
    conn.execute("INSERT INTO dead_letters(job_id, kind, payload, error_class, error) VALUES (%s,%s,%s,'quarantined',%s)",
                 (job["id"], job["kind"], jb(job["payload"]), reason))


def replay_dead_letter(conn: Conn, dead_letter_id: str, actor: str) -> str:
    """Recovery procedure (RB runbook): re-enqueue under a fresh idempotency key, mark letter replayed."""
    dl = q1(conn, "SELECT * FROM dead_letters WHERE id=%s AND replayed_at IS NULL", (dead_letter_id,))
    if not dl:
        raise ValueError("dead letter not found or already replayed")
    job_id, _ = enqueue(conn, dl["kind"], dl["payload"], idempotency_key=f"replay:{dead_letter_id}")
    conn.execute("UPDATE dead_letters SET replayed_at=now() WHERE id=%s", (dead_letter_id,))
    from ..audit import audit
    audit(conn, actor=actor, operation="dlq_replay", record_type="dead_letter", record_id=dead_letter_id, detail={"job_id": job_id})
    return job_id


def run_one(conn: Conn, worker: str, handlers: dict[str, Any], kinds: list[str] | None = None, prefer: list[str] | None = None) -> str | None:
    """Claim and execute one job. Each job runs in its own transaction; failures never poison the queue."""
    job = claim(conn, worker, kinds, prefer)
    conn.commit()
    if not job:
        return None
    handler = handlers.get(job["kind"])
    if handler is None:
        quarantine(conn, job, f"no handler for kind {job['kind']}")
        conn.commit()
        return "quarantined"
    try:
        if getattr(handler, "own_transactions", False):     # long importers commit per unit of work (resumable); no wrapping transaction
            result = handler(conn, job)
            complete(conn, str(job["id"]), result if isinstance(result, dict) else {}, claimed_by=job.get("claimed_by"))
        else:
            with conn.transaction():
                result = handler(conn, job)
                complete(conn, str(job["id"]), result if isinstance(result, dict) else {}, claimed_by=job.get("claimed_by"))
        conn.commit()
        return "completed"
    except LeaseLost:
        conn.rollback()            # the job row belongs to whoever took it over (or to the dead-letter queue): write nothing to it
        return "lease_lost"
    except Exception as exc:  # noqa: BLE001
        conn.rollback()
        status = fail(conn, job, exc)
        conn.commit()
        return status
