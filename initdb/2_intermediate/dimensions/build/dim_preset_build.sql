INSERT INTO {{ dag_run.conf.get('db', params.db) if dag_run else params.db }}.`dim_preset`
VALUES
('rest_preset',      'battery_temperature', 'battery_soc'),
('charge_preset',    'battery_temperature', 'battery_current_positive'),
('discharge_preset', 'battery_temperature', 'battery_current_negative');



