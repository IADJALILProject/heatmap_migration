from airflow import DAG
from airflow.utils.task_group import TaskGroup
from airflow.operators.bash import BashOperator
from airflow_clickhouse_plugin.operators.clickhouse import ClickHouseOperator
from datetime import datetime
from pathlib import Path
import os
import logging

default_args = {"owner": "airflow", "start_date": datetime(2023, 1, 1)}
BASE_SQL = Path("/opt/airflow/initdb")

def group_sql(group_id: str, path: Path, dag: DAG) -> TaskGroup:
    with TaskGroup(group_id=group_id, dag=dag) as taskgroup:
        if not path.exists():
            raise FileNotFoundError(f"Le chemin {path} n'existe pas.")

        sql_files = []
        if path.is_dir():
            sql_files = sorted(path.rglob("*.sql"))
            logging.info(f"{len(sql_files)} fichiers SQL trouvés dans le dossier {path}")
        elif path.is_file() and path.suffix == ".sql":
            sql_files = [path]
            logging.info(f"Fichier SQL unique détecté : {path}")
        else:
            raise ValueError(f"Le chemin {path} n'est ni un fichier .sql ni un dossier contenant des fichiers .sql")

        for sql_path in sql_files:
            task_id = (
                sql_path.relative_to(path.parent if path.is_file() else path)
                .as_posix().replace("/", "_").replace(".", "_")
            )
            ClickHouseOperator(
                task_id=task_id,
                sql=sql_path.read_text(encoding="utf-8"),
                clickhouse_conn_id="clickhouse_default",
                dag=dag,
            )
    return taskgroup

with DAG(
    dag_id="initdb_clickhouse_dag",
    default_args=default_args,
    schedule_interval=None,
    catchup=False,
    description="Initialisation du projet ClickHouse Heatmap",
) as dag:

    ingest = BashOperator(
        task_id="ingest",
        bash_command="python -u /opt/airflow/workdir/ingestion.py",
    )

    with TaskGroup("create_tables_task") as create_tables_task:
        dimensions_create = group_sql("dimensions_create", BASE_SQL / "2_intermediate/dimensions/create", dag)
        fact_create = group_sql("fact_create", BASE_SQL / "2_intermediate/fact/create", dag)
        mart_create = group_sql("mart_create", BASE_SQL / "3_mart/1_fact/1_create", dag)
        datamart_create = group_sql("datamart_create", BASE_SQL / "3_mart/2_datamart/create", dag)

    with TaskGroup("build_dimensions_task") as build_dimensions_task:
        dim_node = group_sql("dim_node", BASE_SQL / "2_intermediate/dimensions/build/dim_node_build.sql", dag)
        dim_date = group_sql("dim_date", BASE_SQL / "2_intermediate/dimensions/build/dim_date_build.sql", dag)
        dim_axes = group_sql("dim_axes", BASE_SQL / "2_intermediate/dimensions/build/dim_axes_build.sql", dag)
        dim_preset = group_sql("dim_preset", BASE_SQL / "2_intermediate/dimensions/build/dim_preset_build.sql", dag)
        dim_bin = group_sql("dim_bin", BASE_SQL / "2_intermediate/dimensions/build/dim_bin_build.sql", dag)
        dim_tile = group_sql("dim_tile", BASE_SQL / "2_intermediate/dimensions/build/dim_tile_build.sql", dag)
        dim_node >> dim_date >> dim_axes >> dim_preset >> dim_bin >> dim_tile

    with TaskGroup("build_fact_task") as build_fact_task:
        fact_event_hour = group_sql("fact_event_hour", BASE_SQL / "2_intermediate/fact/build/int_hour_build.sql", dag)
        mart_heatmap_day = group_sql("mart_heatmap_day", BASE_SQL / "3_mart/1_fact/2_build/mart_heatmap_day_build.sql", dag)
        fact_event_hour >> mart_heatmap_day

    with TaskGroup("build_datamart_task") as build_datamart_task:
        mart_charge_day = group_sql("mart_charge_day", BASE_SQL / "3_mart/2_datamart/build/mart_charge_day_build.sql", dag)
        mart_discharge_day = group_sql("mart_discharge_day", BASE_SQL / "3_mart/2_datamart/build/mart_discharge_day_build.sql", dag)
        mart_rest_day = group_sql("mart_rest_day", BASE_SQL / "3_mart/2_datamart/build/mart_rest_day_build.sql", dag)
        mart_heatmap_day >> [mart_charge_day, mart_discharge_day, mart_rest_day]

    ingest >> create_tables_task >> build_dimensions_task >> build_fact_task >> build_datamart_task