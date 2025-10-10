INSERT INTO {{ dag_run.conf.get('db', params.db) if dag_run else params.db }}.`dim_node`
SELECT DISTINCT
  s.client_name AS id,
  s.client_name AS node_id,
  CAST('client', 'Enum8(\'client\'=0,\'asset\'=1,\'container\'=2,\'rack\'=3,\'module\'=4)') AS level,
  s.client_name, s.client_id,
  '' AS asset_id, '' AS container_id, '' AS rack_id, '' AS module_id,
  s.client_id AS node_sk,
  NULL AS asset_sk, NULL AS container_sk, NULL AS rack_sk, NULL AS module_sk
FROM {{ dag_run.conf.get('db', params.db) if dag_run else params.db }}.`staging_event_hour` AS s

UNION ALL

SELECT DISTINCT
  a AS id,
  a AS node_id,
  CAST('asset', 'Enum8(\'client\'=0,\'asset\'=1,\'container\'=2,\'rack\'=3,\'module\'=4)') AS level,
  s.client_name, s.client_id,
  a AS asset_id, '' AS container_id, '' AS rack_id, '' AS module_id,
  cityHash64(s.client_id, a) AS node_sk,
  cityHash64(s.client_id, a) AS asset_sk,
  NULL AS container_sk, NULL AS rack_sk, NULL AS module_sk
FROM (
  SELECT DISTINCT splitByChar('_', id)[1] AS a, client_name, client_id
  FROM {{ dag_run.conf.get('db', params.db) if dag_run else params.db }}.`staging_event_hour`
) AS s

UNION ALL

SELECT DISTINCT
  concat(a,'_',c) AS id,
  concat(a,'_',c) AS node_id,
  CAST('container', 'Enum8(\'client\'=0,\'asset\'=1,\'container\'=2,\'rack\'=3,\'module\'=4)') AS level,
  s.client_name, s.client_id,
  a AS asset_id, c AS container_id, '' AS rack_id, '' AS module_id,
  cityHash64(s.client_id, a, c) AS node_sk,
  cityHash64(s.client_id, a) AS asset_sk,
  cityHash64(s.client_id, a, c) AS container_sk,
  NULL AS rack_sk, NULL AS module_sk
FROM (
  SELECT DISTINCT
    splitByChar('_', id)[1] AS a,
    splitByChar('_', id)[2] AS c,
    client_name, client_id
  FROM {{ dag_run.conf.get('db', params.db) if dag_run else params.db }}.`staging_event_hour`
  WHERE length(splitByChar('_', id)) >= 2
) AS s

UNION ALL

SELECT DISTINCT
  concat(a,'_',c,'_',r) AS id,
  concat(a,'_',c,'_',r) AS node_id,
  CAST('rack', 'Enum8(\'client\'=0,\'asset\'=1,\'container\'=2,\'rack\'=3,\'module\'=4)') AS level,
  s.client_name, s.client_id,
  a AS asset_id, c AS container_id, r AS rack_id, '' AS module_id,
  cityHash64(s.client_id, a, c, r) AS node_sk,
  cityHash64(s.client_id, a) AS asset_sk,
  cityHash64(s.client_id, a, c) AS container_sk,
  cityHash64(s.client_id, a, c, r) AS rack_sk,
  NULL AS module_sk
FROM (
  SELECT DISTINCT
    splitByChar('_', id)[1] AS a,
    splitByChar('_', id)[2] AS c,
    splitByChar('_', id)[3] AS r,
    client_name, client_id
  FROM {{ dag_run.conf.get('db', params.db) if dag_run else params.db }}.`staging_event_hour`
  WHERE length(splitByChar('_', id)) >= 3
) AS s

UNION ALL

SELECT DISTINCT
  concat(a,'_',c,'_',r,'_',m) AS id,
  concat(a,'_',c,'_',r,'_',m) AS node_id,
  CAST('module', 'Enum8(\'client\'=0,\'asset\'=1,\'container\'=2,\'rack\'=3,\'module\'=4)') AS level,
  s.client_name, s.client_id,
  a AS asset_id, c AS container_id, r AS rack_id, m AS module_id,
  cityHash64(s.client_id, a, c, r, m) AS node_sk,
  cityHash64(s.client_id, a) AS asset_sk,
  cityHash64(s.client_id, a, c) AS container_sk,
  cityHash64(s.client_id, a, c, r) AS rack_sk,
  cityHash64(s.client_id, a, c, r, m) AS module_sk
FROM (
  SELECT DISTINCT
    splitByChar('_', id)[1] AS a,
    splitByChar('_', id)[2] AS c,
    splitByChar('_', id)[3] AS r,
    splitByChar('_', id)[4] AS m,
    client_name, client_id
  FROM {{ dag_run.conf.get('db', params.db) if dag_run else params.db }}.`staging_event_hour`
  WHERE length(splitByChar('_', id)) >= 4
) AS s
