CREATE TABLE IF NOT EXISTS {{ dag_run.conf.get('db', params.db) if dag_run else params.db }}.`mart_discharge_day`
(
  date_sk        UInt32,
  date_utc       Date,
  client_id      UInt64,
  asset_sk       UInt64,
  client_name    LowCardinality(String),

  preset_id      Enum8('rest_preset'=1,'charge_preset'=2,'discharge_preset'=3),
  axis_x_id      LowCardinality(String),
  axis_y_id      LowCardinality(String),

  node_level     Enum8('client'=0,'asset'=1,'container'=2,'rack'=3,'module'=4),
  node_sk        UInt64,
  node_id        LowCardinality(String),
  asset_id       LowCardinality(String),

  tile_id        UInt64,
  x_code         UInt16,
  y_code         UInt16,
  x_lower_incl   Float32,
  x_upper_excl   Float32,
  y_lower_incl   Float32,
  y_upper_excl   Float32,
  x_label        String,
  y_label        String,

  time_spent_sec UInt64,                     
  created_at     DateTime64(3, 'UTC')          
)
ENGINE = MergeTree
PARTITION BY intDiv(date_sk, 100)              
ORDER BY (client_id, asset_sk, node_level, node_sk, date_sk, tile_id, created_at);
