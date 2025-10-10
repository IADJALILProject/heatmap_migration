CREATE TABLE IF NOT EXISTS {{ dag_run.conf.get('db', params.db) if dag_run else params.db }}.`dim_preset`
(
  preset_id  Enum8('rest_preset'=1,'charge_preset'=2,'discharge_preset'=3),
  x_axis_id  LowCardinality(String),
  y_axis_id  LowCardinality(String)
)
ENGINE = MergeTree
ORDER BY (preset_id);
