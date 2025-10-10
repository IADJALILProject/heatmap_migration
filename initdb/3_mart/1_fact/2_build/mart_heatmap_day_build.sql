{% set DB = dag_run.conf.get('db', params.db) if dag_run else params.db %}

INSERT INTO {{ DB }}.`mart_heatmap_day`
(
  date_sk,
  client_id,
  node_sk,
  asset_sk,
  container_sk,
  rack_sk,
  module_sk,
  tile_id,
  time_spent_sec,
  created_at
)
WITH
-- 1) Dernière version déjà chargée en cible (ou epoch si table vide)
last_seen AS (
  SELECT coalesce(max(created_at), toDateTime64('1970-01-01 00:00:00', 3, 'UTC')) AS since
  FROM {{ DB }}.`mart_heatmap_day`
),

-- 2) Delta depuis l'intermédiaire (pushdown sur f.created_at)
delta AS
(
  SELECT
    f.date_sk,
    f.client_id,
    f.node_sk,
    f.asset_sk,
    f.container_sk,
    f.rack_sk,
    f.module_sk,
    f.battery_temperature,
    f.battery_soc,
    f.battery_current,
    f.duration_seconds,
    f.created_at
  FROM {{ DB }}.`intermediate_event_hour` AS f
  PREWHERE f.created_at > (SELECT since FROM last_seen)
),

-- 3) X binning pour T° batt (axe X commun)
base AS
(
  SELECT
    d.date_sk,
    d.client_id,
    d.node_sk,
    d.asset_sk,
    d.container_sk,
    d.rack_sk,
    d.module_sk,
    xb.bin_id               AS x_bin_id,
    d.battery_soc,
    d.battery_current,
    d.duration_seconds,
    d.created_at
  FROM delta d
  JOIN {{ DB }}.`dim_axes` AS sx
    ON sx.axis_id = 'battery_temperature' AND sx.version_label = 'v1'
  JOIN {{ DB }}.`dim_bin`  AS xb
    ON xb.binset_id = sx.binset_id
   AND d.battery_temperature >= xb.lower_incl
   AND d.battery_temperature <  xb.upper_excl
),

/* 4) REST : Y = SOC → tuiles rest_preset */
rest AS
(
  SELECT
    b.date_sk,
    b.client_id,
    b.node_sk,
    any(b.asset_sk)        AS asset_sk,
    any(b.container_sk)    AS container_sk,
    any(b.rack_sk)         AS rack_sk,
    any(b.module_sk)       AS module_sk,
    dt.tile_id,
    sum(b.duration_seconds) AS time_spent_sec,
    max(b.created_at)       AS created_at
  FROM base b
  JOIN {{ DB }}.`dim_axes` sy
    ON sy.axis_id = 'battery_soc' AND sy.version_label = 'v1'
  JOIN {{ DB }}.`dim_bin`  yb
    ON yb.binset_id = sy.binset_id
   AND b.battery_soc >= yb.lower_incl
   AND b.battery_soc <  yb.upper_excl
  JOIN {{ DB }}.`dim_tile` dt
    ON dt.preset_id = 'rest_preset'
   AND dt.x_bin_id = b.x_bin_id
   AND dt.y_bin_id = yb.bin_id
  GROUP BY b.date_sk, b.client_id, b.node_sk, dt.tile_id
),

/* 5) CHARGE : Y = I+ → tuiles charge_preset */
chg AS
(
  SELECT
    b.date_sk,
    b.client_id,
    b.node_sk,
    any(b.asset_sk)        AS asset_sk,
    any(b.container_sk)    AS container_sk,
    any(b.rack_sk)         AS rack_sk,
    any(b.module_sk)       AS module_sk,
    dt.tile_id,
    sum(b.duration_seconds) AS time_spent_sec,
    max(b.created_at)       AS created_at
  FROM base b
  JOIN {{ DB }}.`dim_axes` sy
    ON sy.axis_id = 'battery_current_positive' AND sy.version_label = 'v1'
  JOIN {{ DB }}.`dim_bin`  yb
    ON yb.binset_id = sy.binset_id
   AND greatest(b.battery_current, 0) >= yb.lower_incl
   AND greatest(b.battery_current, 0) <  yb.upper_excl
  JOIN {{ DB }}.`dim_tile` dt
    ON dt.preset_id = 'charge_preset'
   AND dt.x_bin_id = b.x_bin_id
   AND dt.y_bin_id = yb.bin_id
  WHERE b.battery_current > 0
  GROUP BY b.date_sk, b.client_id, b.node_sk, dt.tile_id
),

/* 6) DISCHARGE : Y = I- → tuiles discharge_preset */
dch AS
(
  SELECT
    b.date_sk,
    b.client_id,
    b.node_sk,
    any(b.asset_sk)        AS asset_sk,
    any(b.container_sk)    AS container_sk,
    any(b.rack_sk)         AS rack_sk,
    any(b.module_sk)       AS module_sk,
    dt.tile_id,
    sum(b.duration_seconds) AS time_spent_sec,
    max(b.created_at)       AS created_at
  FROM base b
  JOIN {{ DB }}.`dim_axes` sy
    ON sy.axis_id = 'battery_current_negative' AND sy.version_label = 'v1'
  JOIN {{ DB }}.`dim_bin`  yb
    ON yb.binset_id = sy.binset_id
   AND least(b.battery_current, 0) >= yb.lower_incl
   AND least(b.battery_current, 0) <  yb.upper_excl
  JOIN {{ DB }}.`dim_tile` dt
    ON dt.preset_id = 'discharge_preset'
   AND dt.x_bin_id = b.x_bin_id
   AND dt.y_bin_id = yb.bin_id
  WHERE b.battery_current < 0
  GROUP BY b.date_sk, b.client_id, b.node_sk, dt.tile_id
)

-- 7) Union final
SELECT * FROM rest
UNION ALL
SELECT * FROM chg
UNION ALL
SELECT * FROM dch;
