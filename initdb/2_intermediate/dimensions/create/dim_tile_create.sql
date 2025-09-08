CREATE TABLE dim_tile
(
  tile_id   UInt64,  
  preset_id Enum8('rest_preset'=1,'charge_preset'=2,'discharge_preset'=3),
  x_bin_id  UInt64,
  y_bin_id  UInt64
)
ENGINE = MergeTree
ORDER BY (preset_id, x_bin_id, y_bin_id);  
