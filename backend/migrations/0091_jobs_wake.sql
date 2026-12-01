-- Wake the worker when there is work, instead of the worker asking the database every few seconds.
--
-- Supabase bills every byte the database sends back. The two worker lanes asked "is there a job?" about every 3 s (people's button presses)
-- and every 5 to 30 s (background work): about 30,000 round trips a day that almost always found nothing. With this trigger, a job that is
-- ready to run sends a NOTIFY on the channel `ri_jobs` (the payload is the job's kind) when its transaction commits; the worker LISTENs and
-- claims straight away. The worker still checks now and then on its own (jobs that wait for a later run_after, leases that ran out, a lost
-- connection), and falls back to the old quick polling by itself if notifications do not arrive (see ri.jobs.wake).
--
-- A function and a trigger only: no table is rewritten. Safe to re-run. Reversible by dropping the trigger and the function.

CREATE OR REPLACE FUNCTION jobs_wake() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.status IN ('scheduled', 'retryable_failed') AND NEW.run_after <= clock_timestamp() + interval '2 seconds' THEN
    PERFORM pg_notify('ri_jobs', NEW.kind);
  END IF;
  RETURN NULL;
END $$;

DROP TRIGGER IF EXISTS jobs_wake ON jobs;
CREATE TRIGGER jobs_wake AFTER INSERT OR UPDATE OF status, run_after ON jobs FOR EACH ROW EXECUTE FUNCTION jobs_wake();
