INSERT INTO {{ dag_run.conf.get('db', params.db) if dag_run else params.db }}.`dim_tile`
SELECT DISTINCT
  sipHash64(p.preset_id, xb.bin_id, yb.bin_id) AS tile_id,
  p.preset_id,
  xb.bin_id AS x_bin_id,
  yb.bin_id AS y_bin_id
FROM {{ dag_run.conf.get('db', params.db) if dag_run else params.db }}.`dim_preset` AS p
JOIN {{ dag_run.conf.get('db', params.db) if dag_run else params.db }}.`dim_axes`   AS sx ON sx.axis_id   = p.x_axis_id
JOIN {{ dag_run.conf.get('db', params.db) if dag_run else params.db }}.`dim_axes`   AS sy ON sy.axis_id   = p.y_axis_id
JOIN {{ dag_run.conf.get('db', params.db) if dag_run else params.db }}.`dim_bin`    AS xb ON xb.binset_id = sx.binset_id
JOIN {{ dag_run.conf.get('db', params.db) if dag_run else params.db }}.`dim_bin`    AS yb ON yb.binset_id = sy.binset_id;
