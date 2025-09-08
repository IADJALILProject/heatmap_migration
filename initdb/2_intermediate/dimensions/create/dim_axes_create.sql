CREATE TABLE poc_clickhouse_2.dim_axes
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

