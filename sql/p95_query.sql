SELECT quantile(0.95)(query_duration_ms) AS p95_ms
FROM system.query_log
WHERE type='QueryFinish'
  AND event_time >= now()-INTERVAL 1 DAY
  AND query ILIKE 'SELECT%FROM neot.mart_rest_day%';
