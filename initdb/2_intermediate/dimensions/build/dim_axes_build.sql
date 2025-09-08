INSERT INTO poc_clickhouse_2.dim_axes (binset_id, axis_id, strategy, step, min_val, max_val, version_label) VALUES
 ('battery_temperature','battery_temperature','uniform',0.5,   -20,  60, 'v1'),
 ('battery_soc',        'battery_soc',        'uniform',0.01,    0,   1, 'v1'),
 ('battery_current_positive','battery_current_positive','uniform',2,   0, 150, 'v1'),
 ('battery_current_negative','battery_current_negative','uniform',2, -150,   0, 'v1');