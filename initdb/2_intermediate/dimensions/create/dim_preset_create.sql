CREATE TABLE poc_clickhouse_2.dim_preset
(
  preset_id  Enum8('rest_preset'=1,'charge_preset'=2,'discharge_preset'=3),
  x_axis_id  LowCardinality(String),
  y_axis_id  LowCardinality(String)
)
ENGINE = MergeTree
ORDER BY (preset_id);
