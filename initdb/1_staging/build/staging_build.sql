

INSERT INTO staging_event_hour
SELECT
  id,
  parseDateTimeBestEffortOrNull(hour),
  toFloat32OrNull(battery_temperature),
  greatest(0., least(1., toFloat32OrNull(battery_soc))),
  toFloat32OrNull(battery_current),
  toUInt32(3600),
  'djalil_test' AS client_name
FROM file(
  '/var/lib/clickhouse/user_files/2025_06_aggregated.csv',
  'CSVWithNames',
  'id String, hour String, battery_temperature String, battery_soc String, battery_current String'
);

