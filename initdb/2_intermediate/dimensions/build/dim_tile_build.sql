INSERT INTO dim_tile
SELECT DISTINCT
  sipHash64(p.preset_id, xb.bin_id, yb.bin_id) AS tile_id,
  p.preset_id,
  xb.bin_id AS x_bin_id,
  yb.bin_id AS y_bin_id
FROM dim_preset   AS p
JOIN dim_axes     AS sx ON sx.axis_id = p.x_axis_id 
JOIN dim_axes     AS sy ON sy.axis_id = p.y_axis_id 
JOIN dim_bin      AS xb ON xb.binset_id = sx.binset_id
JOIN dim_bin      AS yb ON yb.binset_id = sy.binset_id;
