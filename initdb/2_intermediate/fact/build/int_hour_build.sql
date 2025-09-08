INSERT INTO intermediate_event_hour
(
  date_sk, event_hour_utc,
  client_id, client_name,
  node_level, node_id, node_sk,
  asset_sk, container_sk, rack_sk, module_sk,
  battery_temperature, battery_soc, battery_current, duration_seconds
)
SELECT
  d.date_sk,
  s.hour,
  n.client_id,
  n.client_name,
  n.level,
  n.id,
  n.node_sk,
  n.asset_sk, n.container_sk, n.rack_sk, n.module_sk,
  s.battery_temperature,
  s.battery_soc,
  s.battery_current,
  s.duration_sec
FROM staging_event_hour AS s
JOIN dim_date  AS d ON d.d = toDate(s.hour)
JOIN dim_node  AS n ON n.id = s.id AND n.client_id = s.client_id;
