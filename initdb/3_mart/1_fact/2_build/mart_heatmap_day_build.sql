INSERT INTO mart_heatmap_day
(
  date_sk, client_id, node_sk,asset_sk,
    container_sk,
    rack_sk,
    module_sk,
  tile_id, time_spent_sec
)
WITH base AS
(
  SELECT
    f.date_sk,
    f.client_id,
    f.node_sk,
        f.asset_sk,
    f.container_sk,
    f.rack_sk,
    f.module_sk,
    xb.bin_id                AS x_bin_id,
    f.battery_soc,
    f.battery_current,
    f.duration_seconds
  FROM intermediate_event_hour AS f
  JOIN dim_axes AS sx
    ON sx.axis_id = 'battery_temperature' AND sx.version_label = 'v1'
  JOIN dim_bin AS xb
    ON xb.binset_id = sx.binset_id
   AND f.battery_temperature >= xb.lower_incl
   AND f.battery_temperature <  xb.upper_excl
),
rest AS
(
  SELECT
    b.date_sk,
    b.client_id,
    b.node_sk,
    any(b.asset_sk)     AS asset_sk,
    any(b.container_sk) AS container_sk,
    any(b.rack_sk)      AS rack_sk,
    any(b.module_sk)    AS module_sk,
    dt.tile_id,
    sum(b.duration_seconds) AS time_spent_sec
  FROM base b
  JOIN dim_axes sy ON sy.axis_id='battery_soc' AND sy.version_label='v1'
  JOIN dim_bin  yb ON yb.binset_id = sy.binset_id
   AND b.battery_soc >= yb.lower_incl AND b.battery_soc < yb.upper_excl
  JOIN dim_tile dt ON dt.preset_id='rest_preset'
   AND dt.x_bin_id=b.x_bin_id AND dt.y_bin_id=yb.bin_id
  GROUP BY b.date_sk, b.client_id, b.node_sk, dt.tile_id
),
chg AS
(
  SELECT
    b.date_sk,
    b.client_id,
    b.node_sk,
    any(b.asset_sk)     AS asset_sk,
    any(b.container_sk) AS container_sk,
    any(b.rack_sk)      AS rack_sk,
    any(b.module_sk)    AS module_sk,
    dt.tile_id,
    sum(b.duration_seconds) AS time_spent_sec
  FROM base b
  JOIN dim_axes sy ON sy.axis_id='battery_current_positive' AND sy.version_label='v1'
  JOIN dim_bin  yb ON yb.binset_id = sy.binset_id
   AND greatest(b.battery_current,0) >= yb.lower_incl
   AND greatest(b.battery_current,0) <  yb.upper_excl
  JOIN dim_tile dt ON dt.preset_id='charge_preset'
   AND dt.x_bin_id=b.x_bin_id AND dt.y_bin_id=yb.bin_id
  WHERE b.battery_current > 0
  GROUP BY b.date_sk, b.client_id, b.node_sk, dt.tile_id
),
dch AS
(
  SELECT
    b.date_sk,
    b.client_id,
    b.node_sk,
    any(b.asset_sk)     AS asset_sk,
    any(b.container_sk) AS container_sk,
    any(b.rack_sk)      AS rack_sk,
    any(b.module_sk)    AS module_sk,
    dt.tile_id,
    sum(b.duration_seconds) AS time_spent_sec
  FROM base b
  JOIN dim_axes sy ON sy.axis_id='battery_current_negative' AND sy.version_label='v1'
  JOIN dim_bin  yb ON yb.binset_id = sy.binset_id
   AND least(b.battery_current,0) >= yb.lower_incl
   AND least(b.battery_current,0) <  yb.upper_excl
  JOIN dim_tile dt ON dt.preset_id='discharge_preset'
   AND dt.x_bin_id=b.x_bin_id AND dt.y_bin_id=yb.bin_id
  WHERE b.battery_current < 0
  GROUP BY b.date_sk, b.client_id, b.node_sk, dt.tile_id
)
SELECT * FROM rest
UNION ALL
SELECT * FROM chg
UNION ALL
SELECT * FROM dch;