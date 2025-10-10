INSERT INTO staging_event_hour
(
  id,
  hour,
  battery_temperature,
  battery_soc,
  battery_current,
  duration_sec,
  client_name
)
SELECT
  id,
  parseDateTimeBestEffortOrNull(hour)                                       AS hour,
  toFloat32OrNull(battery_temperature)                                      AS battery_temperature,
  greatest(0., least(1., toFloat32OrNull(battery_soc)))                     AS battery_soc,
  toFloat32OrNull(battery_current)                                          AS battery_current,
  toUInt32(3600)                                                            AS duration_sec,
  'djalil_test'                                                             AS client_name
FROM file(
  '/var/lib/clickhouse/user_files/2025_06_aggregated.csv',
  'CSVWithNames',
  'id String, hour String, battery_temperature String, battery_soc String, battery_current String'
);
