CREATE TABLE IF NOT EXISTS {{ dag_run.conf.get('db', params.db) if dag_run else params.db }}.`dim_axes`
(
  binset_id     LowCardinality(String),     
  axis_id       LowCardinality(String),
  strategy      LowCardinality(String),
  step          Float32,
  min_val       Float32,
  max_val       Float32,
  version_label LowCardinality(String)
)
ENGINE = MergeTree
ORDER BY (binset_id);

