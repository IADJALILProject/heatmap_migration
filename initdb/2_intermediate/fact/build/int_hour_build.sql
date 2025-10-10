{% set DB = dag_run.conf.get('db', params.db) if dag_run else params.db %}

INSERT INTO {{ DB }}.`intermediate_event_hour`
(
  date_sk, event_hour_utc,
  client_id, client_name,
  node_level, node_id, node_sk,
  asset_sk, container_sk, rack_sk, module_sk,
  battery_temperature, battery_soc, battery_current, duration_seconds,
  created_at
)
WITH
  last_seen AS (
    SELECT coalesce(max(created_at), toDateTime64('1970-01-01 00:00:00', 3, 'UTC')) AS since
    FROM {{ DB }}.`intermediate_event_hour`
  ),

  delta AS (
    SELECT
      s.id,
      s.hour,
      s.client_id,
      s.client_name,
      s.battery_temperature,
      s.battery_soc,
      s.battery_current,
      s.duration_sec,
      s.created_at
    FROM {{ DB }}.`staging_event_hour` AS s
    PREWHERE s.created_at > (SELECT since FROM last_seen)
  ),
  latest AS (
    SELECT
      client_id, id, hour,
      max(created_at) AS max_created_at
    FROM delta
    GROUP BY client_id, id, hour
  ),

  s AS (
    SELECT d.*
    FROM delta d
    INNER JOIN latest l
      ON l.client_id    = d.client_id
     AND l.id           = d.id
     AND l.hour         = d.hour
     AND l.max_created_at = d.created_at
  )

SELECT
  ddate.date_sk                   AS date_sk,
  s.hour                          AS event_hour_utc,

  n.client_id                     AS client_id,
  n.client_name                   AS client_name,

  n.level                         AS node_level,
  n.id                            AS node_id,
  n.node_sk                       AS node_sk,

  n.asset_sk,
  n.container_sk,
  n.rack_sk,
  n.module_sk,

  s.battery_temperature,
  s.battery_soc,
  s.battery_current,
  s.duration_sec                  AS duration_seconds,

  s.created_at
FROM s
JOIN {{ DB }}.`dim_date` AS ddate
  ON ddate.d = toDate(s.hour)
JOIN {{ DB }}.`dim_node` AS n
  ON n.id = s.id
 AND n.client_id = s.client_id;
