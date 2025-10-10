CREATE TABLE IF NOT EXISTS {{ dag_run.conf.get('db', params.db) if dag_run else params.db }}.`mart_heatmap_day`
(
  date_sk        UInt32 CODEC(T64, ZSTD(3)),
  client_id      UInt64 CODEC(T64, ZSTD(3)),
  node_sk        UInt64 CODEC(T64, ZSTD(3)),

  asset_sk       UInt64 DEFAULT 0 CODEC(T64, ZSTD(3)),
  container_sk   UInt64 DEFAULT 0 CODEC(T64, ZSTD(3)),
  rack_sk        UInt64 DEFAULT 0 CODEC(T64, ZSTD(3)),
  module_sk      UInt64 DEFAULT 0 CODEC(T64, ZSTD(3)),

  tile_id        UInt64 CODEC(T64, ZSTD(3)),
  time_spent_sec UInt64 CODEC(T64, ZSTD(3)),

  created_at     DateTime64(3, 'UTC') CODEC(T64, ZSTD(3)),

  INDEX idx_created_at created_at TYPE minmax GRANULARITY 1
)
ENGINE = MergeTree
PARTITION BY intDiv(date_sk, 100)
ORDER BY (client_id, asset_sk, node_sk, date_sk, tile_id, created_at)
SETTINGS index_granularity = 8192;
