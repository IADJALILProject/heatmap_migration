CREATE TABLE dim_bin
(
  bin_id     UInt64,                      
  binset_id  LowCardinality(String),      
  bin_order  UInt16,                        
  lower_incl Float32,                       
  upper_excl Float32,                     
  label      String                          
)
ENGINE = MergeTree
ORDER BY (binset_id, bin_order);            


