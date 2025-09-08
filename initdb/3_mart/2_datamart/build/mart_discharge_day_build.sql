INSERT INTO mart_discharge_day
(
  date_sk, date_utc,
  client_id, asset_sk, client_name,
  preset_id, axis_x_id, axis_y_id,
  node_level, node_sk, node_id, asset_id,
  tile_id, x_code, y_code,
  x_lower_incl, x_upper_excl, y_lower_incl, y_upper_excl,
  x_label, y_label,
  time_spent_sec
)
WITH
  dd AS (
    SELECT date_sk, d AS date_utc
    FROM dim_date
  ),

  clients AS (
    SELECT DISTINCT client_id, client_name
    FROM dim_node
    WHERE level = 'client'
  ),

  codes AS (
    SELECT
      dt.tile_id                         AS tile_id,
      xb.bin_order                       AS x_code,
      yb.bin_order                       AS y_code,
      xb.lower_incl                      AS x_lower_incl,
      xb.upper_excl                      AS x_upper_excl,
      yb.lower_incl                      AS y_lower_incl,
      yb.upper_excl                      AS y_upper_excl,
      xb.label                           AS x_label,
      yb.label                           AS y_label
    FROM dim_tile AS dt
    INNER JOIN dim_bin AS xb ON xb.bin_id = dt.x_bin_id
    INNER JOIN dim_bin AS yb ON yb.bin_id = dt.y_bin_id
    WHERE dt.preset_id = 'discharge_preset'
  ),

  agg_module AS (
    SELECT
      g.date_sk                           AS date_sk,
      g.client_id                         AS client_id,
      g.asset_sk                          AS asset_sk,
      a.id                                AS asset_id,
      CAST('module','Enum8(''client''=0,''asset''=1,''container''=2,''rack''=3,''module''=4)') AS node_level,
      m.node_sk                           AS node_sk,
      m.id                                AS node_id,
      g.tile_id                           AS tile_id,
      sum(toUInt64(g.time_spent_sec))     AS time_spent_sec
    FROM mart_heatmap_day AS g
    INNER JOIN dim_tile AS dt
      ON dt.tile_id = g.tile_id AND dt.preset_id = 'discharge_preset'
    INNER JOIN dim_node AS m
      ON m.node_sk = g.module_sk AND m.level = 'module' AND m.client_id = g.client_id
    LEFT JOIN dim_node AS a
      ON a.node_sk = g.asset_sk AND a.level = 'asset' AND a.client_id = g.client_id
    WHERE g.module_sk != 0
    GROUP BY
      g.date_sk, g.client_id, g.asset_sk, a.id, m.node_sk, m.id, g.tile_id
  ),

  agg_rack AS (
    SELECT
      g.date_sk                           AS date_sk,
      g.client_id                         AS client_id,
      g.asset_sk                          AS asset_sk,
      a.id                                AS asset_id,
      CAST('rack','Enum8(''client''=0,''asset''=1,''container''=2,''rack''=3,''module''=4)') AS node_level,
      r.node_sk                           AS node_sk,
      r.id                                AS node_id,
      g.tile_id                           AS tile_id,
      sum(toUInt64(g.time_spent_sec))     AS time_spent_sec
    FROM mart_heatmap_day AS g
    INNER JOIN dim_tile AS dt
      ON dt.tile_id = g.tile_id AND dt.preset_id = 'discharge_preset'
    INNER JOIN dim_node AS r
      ON r.node_sk = g.rack_sk AND r.level = 'rack' AND r.client_id = g.client_id
    LEFT JOIN dim_node AS a
      ON a.node_sk = g.asset_sk AND a.level = 'asset' AND a.client_id = g.client_id
    WHERE g.rack_sk != 0
    GROUP BY
      g.date_sk, g.client_id, g.asset_sk, a.id, r.node_sk, r.id, g.tile_id
  ),

  agg_container AS (
    SELECT
      g.date_sk                           AS date_sk,
      g.client_id                         AS client_id,
      g.asset_sk                          AS asset_sk,
      a.id                                AS asset_id,
      CAST('container','Enum8(''client''=0,''asset''=1,''container''=2,''rack''=3,''module''=4)') AS node_level,
      c.node_sk                           AS node_sk,
      c.id                                AS node_id,
      g.tile_id                           AS tile_id,
      sum(toUInt64(g.time_spent_sec))     AS time_spent_sec
    FROM mart_heatmap_day AS g
    INNER JOIN dim_tile AS dt
      ON dt.tile_id = g.tile_id AND dt.preset_id = 'discharge_preset'
    INNER JOIN dim_node AS c
      ON c.node_sk = g.container_sk AND c.level = 'container' AND c.client_id = g.client_id
    LEFT JOIN dim_node AS a
      ON a.node_sk = g.asset_sk AND a.level = 'asset' AND a.client_id = g.client_id
    WHERE g.container_sk != 0
    GROUP BY
      g.date_sk, g.client_id, g.asset_sk, a.id, c.node_sk, c.id, g.tile_id
  ),

  agg_asset AS (
    SELECT
      g.date_sk                           AS date_sk,
      g.client_id                         AS client_id,
      g.asset_sk                          AS asset_sk,
      a.id                                AS asset_id,
      CAST('asset','Enum8(''client''=0,''asset''=1,''container''=2,''rack''=3,''module''=4)') AS node_level,
      a.node_sk                           AS node_sk,
      a.id                                AS node_id,
      g.tile_id                           AS tile_id,
      sum(toUInt64(g.time_spent_sec))     AS time_spent_sec
    FROM mart_heatmap_day AS g
    INNER JOIN dim_tile AS dt
      ON dt.tile_id = g.tile_id AND dt.preset_id = 'discharge_preset'
    INNER JOIN dim_node AS a
      ON a.node_sk = g.asset_sk AND a.level = 'asset' AND a.client_id = g.client_id
    WHERE g.asset_sk != 0
    GROUP BY
      g.date_sk, g.client_id, g.asset_sk, a.id, a.node_sk, g.tile_id
  ),

  unioned AS (
    SELECT date_sk, client_id, asset_sk, asset_id, node_level, node_sk, node_id, tile_id, time_spent_sec FROM agg_module
    UNION ALL
    SELECT date_sk, client_id, asset_sk, asset_id, node_level, node_sk, node_id, tile_id, time_spent_sec FROM agg_rack
    UNION ALL
    SELECT date_sk, client_id, asset_sk, asset_id, node_level, node_sk, node_id, tile_id, time_spent_sec FROM agg_container
    UNION ALL
    SELECT date_sk, client_id, asset_sk, asset_id, node_level, node_sk, node_id, tile_id, time_spent_sec FROM agg_asset
  ),

  with_codes AS (
    SELECT
      u.date_sk            AS date_sk,
      u.client_id          AS client_id,
      u.asset_sk           AS asset_sk,
      u.asset_id           AS asset_id,
      u.node_level         AS node_level,
      u.node_sk            AS node_sk,
      u.node_id            AS node_id,
      u.tile_id            AS tile_id,
      c.x_code             AS x_code,
      c.y_code             AS y_code,
      c.x_lower_incl       AS x_lower_incl,
      c.x_upper_excl       AS x_upper_excl,
      c.y_lower_incl       AS y_lower_incl,
      c.y_upper_excl       AS y_upper_excl,
      c.x_label            AS x_label,
      c.y_label            AS y_label,
      u.time_spent_sec     AS time_spent_sec
    FROM unioned AS u
    INNER JOIN codes   AS c ON c.tile_id = u.tile_id
  )

SELECT
  wc.date_sk,
  dd.date_utc,
  wc.client_id,
  wc.asset_sk,
  c.client_name,
  CAST('discharge_preset','Enum8(''rest_preset''=1,''charge_preset''=2,''discharge_preset''=3)') AS preset_id,
  'battery_temperature'       AS axis_x_id,
  'battery_current_negative'  AS axis_y_id,
  wc.node_level, wc.node_sk, wc.node_id,
  wc.asset_id,
  wc.tile_id, wc.x_code, wc.y_code,
  wc.x_lower_incl, wc.x_upper_excl, wc.y_lower_incl, wc.y_upper_excl,
  wc.x_label, wc.y_label,
  wc.time_spent_sec
FROM with_codes AS wc
INNER JOIN dd      ON dd.date_sk   = wc.date_sk
INNER JOIN clients AS c ON c.client_id = wc.client_id;
