"""29 Nov 2026: an answer cut off at the length limit is not a network failure. Production had 101 dead letters (tender summaries and fit
checks) classed transient_network for "the answer was cut off at the length limit": the queue retried them five times and the replay lane
replayed them for a week, each attempt paying for the same cut-off answer, while 2,900 open tenders waited for a summary. Now the error is
permanent for the queue, and a tender batch that is cut off is asked again in halves."""
import asyncio
import json

from test_r3_opportunity import env  # noqa: F401  (fixture)
from test_r27_tender_summaries import answer, notice, plenty_of_budget

from ri import tender_summary as ts
from ri.jobs import queue
from ri.jobs.modelcall import ModelAnswerError


class CutOffModel:
    """Cuts off any batch longer than `fits` notices; answers smaller ones in full."""

    def __init__(self, fits: int):
        self.fits, self.batches = fits, []

    async def __call__(self, system, user):
        items = json.loads(user)["items"]
        self.batches.append(len(items))
        if len(items) > self.fits:
            raise ModelAnswerError("the answer was cut off at the length limit (12000 tokens)")
        return json.dumps({"items": [answer(i) for i in items]}), 1000, 400, "fake-model"


def run(c):
    return asyncio.run(c)


def test_a_cut_off_batch_is_asked_again_in_halves_and_every_notice_gets_its_summary(conn, env):
    plenty_of_budget(conn)
    ids = [notice(conn, f"{i}-2026", f"Deutschland – IT – {i}", days=10 + i) for i in range(8)]
    conn.commit()
    model = CutOffModel(fits=2)
    out = ts.summarise(conn, model, run, batch=8)
    assert out["summarised"] == 8 and out["skipped"] == 0
    assert model.batches == [8, 4, 2, 2, 4, 2, 2]                 # halves, not eight calls of one
    assert conn.execute("select count(*) n from procurement_notices where summary is not null").fetchone()["n"] == len(ids)


def test_a_single_notice_that_is_still_cut_off_is_skipped_not_retried_forever(conn, env):
    plenty_of_budget(conn)
    nid = notice(conn, "1-2026", "Deutschland – IT – long", days=10)
    conn.commit()
    out = ts.summarise(conn, CutOffModel(fits=0), run, batch=8)
    assert out["skipped"] == 1
    row = conn.execute("select summary, summary_skipped from procurement_notices where id=%s", (nid,)).fetchone()
    assert row["summary"] is None and "cut off" in row["summary_skipped"]


def test_the_queue_dead_letters_an_unusable_answer_at_once_as_invalid_payload(conn):
    jid, _ = queue.enqueue(conn, "tender_summaries", {"x": 1}, max_attempts=5)
    job = queue.claim(conn, "w1")
    assert str(job["id"]) == jid and job["attempts"] == 1
    status = queue.fail(conn, job, ModelAnswerError("the answer was cut off at the length limit (4000 tokens)"))
    assert status == "permanent_failed"
    dl = conn.execute("select error_class from dead_letters where job_id=%s", (jid,)).fetchone()
    assert dl["error_class"] == "invalid_payload"                 # so the replay lane (transient errors only) leaves it alone
    assert isinstance(ModelAnswerError("x"), ValueError)          # callers that catch ValueError to split a batch keep working
