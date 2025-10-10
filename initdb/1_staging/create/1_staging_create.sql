CREATE TABLE IF NOT EXISTS staging_event_hour
(
  id                   String,
  hour                 DateTime64(3, 'UTC'),

  battery_temperature  Float32,
  battery_soc          Float32,
  battery_current      Float32,
  duration_sec         UInt32 DEFAULT 3600,

  client_name          LowCardinality(String) DEFAULT 'demo_client',
  client_id            UInt64 MATERIALIZED cityHash64(client_name),

  created_at           DateTime64(3, 'UTC') DEFAULT now64(3),


  INDEX idx_created_at created_at TYPE minmax GRANULARITY 1
)
ENGINE = MergeTree
PARTITION BY toYYYYMM(hour)
ORDER BY (client_id, id, hour);
