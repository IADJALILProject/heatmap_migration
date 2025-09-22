SELECT sum(part_count) AS parts_waiting
FROM system.parts
WHERE active=1 AND database='neot'
  AND table IN ('mart_heatmap_day','mart_rest_day');
