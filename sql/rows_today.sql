SELECT toDate(created_at) d, count() rows
FROM neot.mart_rest_day
WHERE toDate(created_at) = today()
GROUP BY d;
