CREATE TABLE IF NOT EXISTS {{ dag_run.conf.get('db', params.db) if dag_run else params.db }}.`dim_node`
(
  id        LowCardinality(String),
  node_id   LowCardinality(String),

  level     Enum8('client'=0,'asset'=1,'container'=2,'rack'=3,'module'=4),

  client_name LowCardinality(String) ,
  client_id   UInt64                 ,

  asset_id      LowCardinality(String) DEFAULT '',
  container_id  LowCardinality(String) DEFAULT '',
  rack_id       LowCardinality(String) DEFAULT '',
  module_id     LowCardinality(String) DEFAULT '',

  node_sk     UInt64,

  asset_sk      UInt64 DEFAULT 0,
  container_sk  UInt64 DEFAULT 0,
  rack_sk       UInt64 DEFAULT 0,
  module_sk     UInt64 DEFAULT 0,

  PROJECTION by_level
  (
    SELECT
      id, node_id, level, client_name, client_id,
      asset_id, container_id, rack_id, module_id,
      node_sk, asset_sk, container_sk, rack_sk, module_sk
    ORDER BY (client_id, level, id)
  ),

  PROJECTION by_ancestors
  (
    SELECT
      id, node_id, level, client_name, client_id,
      asset_id, container_id, rack_id, module_id,
      node_sk, asset_sk, container_sk, rack_sk, module_sk
    ORDER BY (client_id, asset_sk, container_sk, rack_sk, module_sk, level, id)
  )
)
ENGINE = MergeTree
ORDER BY (client_id, asset_sk, level, id)
SETTINGS index_granularity = 8192;


