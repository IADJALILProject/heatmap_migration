WITH t AS (SELECT count() c FROM neot.mart_rest_day WHERE toDate(created_at)=today()),
     d7 AS (SELECT count() c FROM neot.mart_rest_day WHERE toDate(created_at)=addDays(today(),-7))
SELECT (SELECT c FROM t) / greatest((SELECT c FROM d7),1) AS ratio_vs_d7;
