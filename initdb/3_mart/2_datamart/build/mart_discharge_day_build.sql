{% set DB = dag_run.conf.get('db', params.db) if dag_run else params.db %}

INSERT INTO {{ DB }}.`mart_discharge_day`
(
  date_sk, date_utc,
  client_id, asset_sk, client_name,
  preset_id, axis_x_id, axis_y_id,
  node_level, node_sk, node_id, asset_id,
  tile_id, x_code, y_code,
  x_lower_incl, x_upper_excl, y_lower_incl, y_upper_excl,
  x_label, y_label,
  time_spent_sec,
  created_at
)
WITH
  last_seen AS (
    SELECT coalesce(max(created_at), toDateTime64('1970-01-01 00:00:00', 3, 'UTC')) AS since
    FROM {{ DB }}.`mart_discharge_day`
  ),

  mh_delta AS (
    SELECT
      mh.date_sk,
      mh.client_id,
      mh.node_sk,
      mh.asset_sk,
      mh.container_sk,
      mh.rack_sk,
      mh.module_sk,
      mh.tile_id,
      mh.time_spent_sec,
      mh.created_at
    FROM {{ DB }}.`mart_heatmap_day` AS mh
    PREWHERE mh.created_at > (SELECT since FROM last_seen)
  ),

  mh_discharge AS (
    SELECT d.*
    FROM mh_delta d
    INNER JOIN {{ DB }}.`dim_tile` dt
      ON dt.tile_id = d.tile_id AND dt.preset_id = 'discharge_preset'
  ),

  agg_module AS (
    SELECT
      d.date_sk                                AS date_sk,
      d.client_id                              AS client_id,
      d.asset_sk                               AS asset_sk,
      a.id                                     AS asset_id,
      CAST('module','Enum8(''client''=0,''asset''=1,''container''=2,''rack''=3,''module''=4)') AS node_level,
      m.node_sk                                AS node_sk,
      m.id                                     AS node_id,
      d.tile_id                                AS tile_id,
      sum(toUInt64(d.time_spent_sec))          AS time_spent_sec,
      max(d.created_at)                        AS max_ca
    FROM mh_discharge d
    INNER JOIN {{ DB }}.`dim_node` AS m
      ON m.node_sk = d.module_sk AND m.level='module' AND m.client_id=d.client_id
    LEFT  JOIN {{ DB }}.`dim_node` AS a
      ON a.node_sk = d.asset_sk  AND a.level='asset'  AND a.client_id=d.client_id
    WHERE d.module_sk != 0
    GROUP BY d.date_sk, d.client_id, d.asset_sk, a.id, m.node_sk, m.id, d.tile_id
  ),

  agg_rack AS (
    SELECT
      d.date_sk                                AS date_sk,
      d.client_id                              AS client_id,
      d.asset_sk                               AS asset_sk,
      a.id                                     AS asset_id,
      CAST('rack','Enum8(''client''=0,''asset''=1,''container''=2,''rack''=3,''module''=4)') AS node_level,
      r.node_sk                                AS node_sk,
      r.id                                     AS node_id,
      d.tile_id                                AS tile_id,
      sum(toUInt64(d.time_spent_sec))          AS time_spent_sec,
      max(d.created_at)                        AS max_ca
    FROM mh_discharge d
    INNER JOIN {{ DB }}.`dim_node` AS r
      ON r.node_sk = d.rack_sk AND r.level='rack' AND r.client_id=d.client_id
    LEFT  JOIN {{ DB }}.`dim_node` AS a
      ON a.node_sk = d.asset_sk AND a.level='asset' AND a.client_id=d.client_id
    WHERE d.rack_sk != 0
    GROUP BY d.date_sk, d.client_id, d.asset_sk, a.id, r.node_sk, r.id, d.tile_id
  ),

  agg_container AS (
    SELECT
      d.date_sk                                AS date_sk,
      d.client_id                              AS client_id,
      d.asset_sk                               AS asset_sk,
      a.id                                     AS asset_id,
      CAST('container','Enum8(''client''=0,''asset''=1,''container''=2,''rack''=3,''module''=4)') AS node_level,
      c.node_sk                                AS node_sk,
      c.id                                     AS node_id,
      d.tile_id                                AS tile_id,
      sum(toUInt64(d.time_spent_sec))          AS time_spent_sec,
      max(d.created_at)                        AS max_ca
    FROM mh_discharge d
    INNER JOIN {{ DB }}.`dim_node` AS c
      ON c.node_sk = d.container_sk AND c.level='container' AND c.client_id=d.client_id
    LEFT  JOIN {{ DB }}.`dim_node` AS a
      ON a.node_sk = d.asset_sk AND a.level='asset' AND a.client_id=d.client_id
    WHERE d.container_sk != 0
    GROUP BY d.date_sk, d.client_id, d.asset_sk, a.id, c.node_sk, c.id, d.tile_id
  ),

  agg_asset AS (
    SELECT
      d.date_sk                                AS date_sk,
      d.client_id                              AS client_id,
      d.asset_sk                               AS asset_sk,
      a.id                                     AS asset_id,
      CAST('asset','Enum8(''client''=0,''asset''=1,''container''=2,''rack''=3,''module''=4)') AS node_level,
      a.node_sk                                AS node_sk,
      a.id                                     AS node_id,
      d.tile_id                                AS tile_id,
      sum(toUInt64(d.time_spent_sec))          AS time_spent_sec,
      max(d.created_at)                        AS max_ca
    FROM mh_discharge d
    INNER JOIN {{ DB }}.`dim_node` AS a
      ON a.node_sk = d.asset_sk AND a.level='asset' AND a.client_id=d.client_id
    WHERE d.asset_sk != 0
    GROUP BY d.date_sk, d.client_id, d.asset_sk, a.id, a.node_sk, d.tile_id
  ),

  unioned AS (
    SELECT date_sk, client_id, asset_sk, asset_id, node_level, node_sk, node_id, tile_id, time_spent_sec, max_ca FROM agg_module
    UNION ALL
    SELECT date_sk, client_id, asset_sk, asset_id, node_level, node_sk, node_id, tile_id, time_spent_sec, max_ca FROM agg_rack
    UNION ALL
    SELECT date_sk, client_id, asset_sk, asset_id, node_level, node_sk, node_id, tile_id, time_spent_sec, max_ca FROM agg_container
    UNION ALL
    SELECT date_sk, client_id, asset_sk, asset_id, node_level, node_sk, node_id, tile_id, time_spent_sec, max_ca FROM agg_asset
  ),

  codes AS (
    SELECT
      dt.tile_id,
      xb.bin_order  AS x_code,
      yb.bin_order  AS y_code,
      xb.lower_incl AS x_lower_incl,
      xb.upper_excl AS x_upper_excl,
      yb.lower_incl AS y_lower_incl,
      yb.upper_excl AS y_upper_excl,
      xb.label      AS x_label,
      yb.label      AS y_label
    FROM {{ DB }}.`dim_tile` AS dt
    INNER JOIN {{ DB }}.`dim_bin`  AS xb ON xb.bin_id = dt.x_bin_id
    INNER JOIN {{ DB }}.`dim_bin`  AS yb ON yb.bin_id = dt.y_bin_id
    WHERE dt.preset_id = 'discharge_preset'
  ),

  dd AS ( SELECT date_sk, d AS date_utc FROM {{ DB }}.`dim_date` ),
  clients AS ( SELECT DISTINCT client_id, client_name FROM {{ DB }}.`dim_node` WHERE level = 'client' )

SELECT
  u.date_sk,
  dd.date_utc,
  u.client_id,
  u.asset_sk,
  c.client_name,
  CAST('discharge_preset','Enum8(''rest_preset''=1,''charge_preset''=2,''discharge_preset''=3)') AS preset_id,
  'battery_temperature'      AS axis_x_id,
  'battery_current_negative' AS axis_y_id,
  u.node_level, u.node_sk, u.node_id,
  u.asset_id,
  u.tile_id, cd.x_code, cd.y_code,
  cd.x_lower_incl, cd.x_upper_excl, cd.y_lower_incl, cd.y_upper_excl,
  cd.x_label, cd.y_label,
  u.time_spent_sec,
  u.max_ca AS created_at
FROM unioned AS u
JOIN codes   AS cd ON cd.tile_id  = u.tile_id
JOIN dd             ON dd.date_sk = u.date_sk
JOIN clients AS c   ON c.client_id = u.client_id;
