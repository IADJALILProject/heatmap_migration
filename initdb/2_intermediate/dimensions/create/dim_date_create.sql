CREATE TABLE IF NOT EXISTS {{ dag_run.conf.get('db', params.db) if dag_run else params.db }}.`dim_date`
(
  date_sk   UInt32,    
  d         Date,
  y         UInt16,
  m         UInt8,
  da_in_m    UInt8,
  dow       UInt8,     
  wk        UInt8,
  is_we     UInt8
)
ENGINE = MergeTree
ORDER BY (date_sk);