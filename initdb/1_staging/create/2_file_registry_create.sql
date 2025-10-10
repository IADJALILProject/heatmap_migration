CREATE TABLE IF NOT EXISTS file_registry
(
    file_name String,
    container String,
    size UInt64,
    num_lines UInt64,
    client_name String,
    loaded_at DateTime DEFAULT now(),
    status Enum8('loaded'=1,'error'=2),
    message String
      )
ENGINE=MergeTree
ORDER BY (container,file_name);