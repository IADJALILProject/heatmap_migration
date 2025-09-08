CREATE TABLE poc_clickhouse_2.intermediate_event_hour
(
  date_sk            UInt32,
  event_hour_utc     DateTime64(3, 'UTC'),

  client_id          UInt64,
  client_name        LowCardinality(String),

  node_level         Enum8('client'=0,'asset'=1,'container'=2,'rack'=3,'module'=4),
  node_id            LowCardinality(String),
  node_sk            UInt64,

  asset_sk           UInt64 DEFAULT 0,
  container_sk       UInt64 DEFAULT 0,
  rack_sk            UInt64 DEFAULT 0,
  module_sk          UInt64 DEFAULT 0,

  battery_temperature Float32,
  battery_soc         Float32,
  battery_current     Float32,
  duration_seconds    UInt32
)
ENGINE = MergeTree
PARTITION BY toYYYYMM(event_hour_utc)
ORDER BY (client_id, asset_sk, node_sk, event_hour_utc)
SETTINGS index_granularity = 8192;
