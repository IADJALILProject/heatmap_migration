INSERT INTO {{ dag_run.conf.get('db', params.db) if dag_run else params.db }}.`dim_bin`
WITH spec AS
(
  SELECT
    binset_id,
    toDecimal64(min_val, 6) AS minv,
    toDecimal64(max_val, 6) AS maxv,
    toDecimal64(step,    6) AS stepv,
    toUInt32((maxv - minv) / stepv) AS n_bins
  FROM {{ dag_run.conf.get('db', params.db) if dag_run else params.db }}.`dim_axes`
  WHERE strategy = 'uniform'
    AND version_label = 'v1'
),
bins AS
(
  SELECT
    binset_id,
    number                       AS n,
    (minv + stepv * number)      AS lower_dec,
    (minv + stepv * (number+1))  AS upper_dec
  FROM spec
  ARRAY JOIN range(n_bins) AS number
)
SELECT
  sipHash64(
    binset_id,
    toInt64(round(CAST(lower_dec AS Float64) * 1000000)),
    toInt64(round(CAST(upper_dec AS Float64) * 1000000))
  )                                  AS bin_id,
  binset_id                          AS binset_id,
  toUInt16(n)                        AS bin_order,
  toFloat32(lower_dec)               AS lower_incl,
  toFloat32(upper_dec)               AS upper_excl,
  concat(
    '[',
    toString(round(CAST(lower_dec AS Float64), 6)), ';',
    toString(round(CAST(upper_dec AS Float64), 6)),
    ')'
  )                                  AS label
FROM bins
ORDER BY binset_id, bin_order;
