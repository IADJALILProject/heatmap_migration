INSERT INTO {{ dag_run.conf.get('db', params.db) if dag_run else params.db }}.`dim_date`
WITH
  (SELECT toDate(min(hour)) FROM {{ dag_run.conf.get('db', params.db) if dag_run else params.db }}.`staging_event_hour`) AS dmin,
  (SELECT toDate(max(hour)) FROM {{ dag_run.conf.get('db', params.db) if dag_run else params.db }}.`staging_event_hour`) AS dmax,
  coalesce(dmin, toDate('1970-01-01')) AS start_d,
  coalesce(dmax, start_d) AS end_d,
  toUInt64(if(isNull(dmin) OR isNull(dmax), 0, dateDiff('day', start_d, end_d) + 1)) AS n_days
SELECT *
FROM
(
  SELECT
    toUInt32(toYYYYMMDD(d)) AS date_sk,
    d,
    toYear(d)       AS y,
    toMonth(d)      AS m,
    toDayOfMonth(d) AS d_in_m,
    toDayOfWeek(d)  AS dow,
    toISOWeek(d)    AS wk,
    if(toDayOfWeek(d) IN (6,7), 1, 0) AS is_we
  FROM
  (
    SELECT addDays(start_d, number) AS d
    FROM numbers(n_days)
  )
) g
WHERE g.date_sk NOT IN (
  SELECT date_sk FROM {{ dag_run.conf.get('db', params.db) if dag_run else params.db }}.`dim_date`
);
