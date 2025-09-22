SELECT 'intermediate' AS table, dateDiff('minute', max(created_at), now()) AS wm_lag_min
FROM neot.intermediate_event_hour
UNION ALL
SELECT 'mart_heatmap_day', dateDiff('minute', max(created_at), now()) FROM neot.mart_heatmap_day
UNION ALL
SELECT 'mart_rest_day',    dateDiff('minute', max(created_at), now()) FROM neot.mart_rest_day;
