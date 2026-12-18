-- A 403 (access_denied) from a public source no longer stops it for good (ingest/pipeline.py DENIED_FAIL_AFTER): the source stays on its
-- schedule, degraded, until 7 refused runs in a row. This brings back the sources that the old rule had stopped after fewer refusals
-- (e-Zamówienia since 1 Dec 2026), and reads Poland's notices every 6 hours from the endpoint that answers the server (/notice).
-- Re-runnable. Rollback: UPDATE sources SET poll_interval_s=86400, endpoint_template='https://ezamowienia.gov.pl/mo-board/api/v1/Board/Search'
-- WHERE source_id='procurement-ezamowienia'; (the reactivation needs no rollback: a source still refused goes back to failed by the same rule).
UPDATE sources s SET status = 'degraded'
  FROM source_health h
 WHERE h.source_id = s.source_id AND s.status = 'failed' AND h.error_class = 'access_denied' AND h.consecutive_failures < 7;

UPDATE source_health SET state = 'degraded', updated_at = now()
 WHERE state = 'failed' AND error_class = 'access_denied' AND consecutive_failures < 7;

UPDATE sources SET poll_interval_s = 21600, endpoint_template = 'https://ezamowienia.gov.pl/mo-board/api/v1/notice'
 WHERE source_id = 'procurement-ezamowienia' AND (poll_interval_s <> 21600 OR endpoint_template IS DISTINCT FROM 'https://ezamowienia.gov.pl/mo-board/api/v1/notice');
