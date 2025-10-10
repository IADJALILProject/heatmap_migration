from __future__ import annotations
from airflow import DAG
from airflow.utils.task_group import TaskGroup
from airflow.operators.bash import BashOperator
from airflow.operators.empty import EmptyOperator
from airflow_clickhouse_plugin.operators.clickhouse import ClickHouseOperator
from datetime import datetime, timedelta
from pathlib import Path
import logging, re

DAG_ID   = "clickhouse_build_dag"
BASE_SQL = Path("/opt/airflow/initdb")

DEFAULT_ARGS = {
    "owner": "airflow",
    "start_date": datetime(2023, 1, 1),
    "retries": 1,
    "retry_delay": timedelta(minutes=2),
}

def _natural_key(p: Path):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", p.name)]

def group_sql(group_id: str, base: Path, dag: DAG) -> TaskGroup:
    with TaskGroup(group_id=group_id, dag=dag) as tg:
        if not base.exists():
            logging.warning("Chemin manquant: %s (skip)", base)
            EmptyOperator(task_id=f"{group_id}__skip_missing"); return tg

        if base.is_file() and base.suffix == ".sql":
            files = [base]
        elif base.is_dir():
            files = sorted(base.rglob("*.sql"), key=_natural_key)
            if not files:
                logging.warning("Dossier vide: %s (skip)", base)
                EmptyOperator(task_id=f"{group_id}__skip_empty"); return tg
        else:
            logging.warning("Chemin invalide: %s (skip)", base)
            EmptyOperator(task_id=f"{group_id}__skip_invalid"); return tg

        prev = None
        for sql_path in files:
            rel = sql_path.relative_to(BASE_SQL).as_posix()
            task_id = rel.replace("/", "__").replace(".", "_")
            op = ClickHouseOperator(
                task_id=task_id,
                sql=rel,                                 
                clickhouse_conn_id="clickhouse_default", 
                execution_timeout=timedelta(minutes=10),
            )
            if prev:
                prev >> op
            prev = op
    return tg

with DAG(
    dag_id=DAG_ID,
    default_args=DEFAULT_ARGS,
    schedule_interval=None, catchup=False, max_active_runs=1,
    template_searchpath=[str(BASE_SQL)],
    description="Pipeline complet: ingestion → dimensions → fact → datamarts",
    params={
        "db": "default", 
        "client": None,
        "az_cont": None,
        "blob_pat": None,
    },
) as dag:

    ingest = BashOperator(
        task_id="ingest",
        bash_command="/usr/local/bin/python -u /opt/airflow/workdir/ingestion.py",
        env={
            "CLICKHOUSE_DATABASE": "{{ dag_run.conf.get('db', params.db) }}",
            "AZURE_CONNECTION_STRING": "{{ var.value.AZURE_CONNECTION_STRING }}",  
            "AZURE_CONTAINER": "{{ dag_run.conf.get('az_cont', params.az_cont) }}",
            "AZURE_BLOB_PATTERN": "{{ dag_run.conf.get('blob_pat', params.blob_pat) }}",
            "CLIENT_NAME": "{{ dag_run.conf.get('client', params.client or 'default_client') }}",
        },
    )

    with TaskGroup("build_dimensions") as build_dimensions:
        dim_node   = group_sql("dim_node",   BASE_SQL / "2_intermediate/dimensions/build/dim_node_build.sql",   dag)
        dim_date   = group_sql("dim_date",   BASE_SQL / "2_intermediate/dimensions/build/dim_date_build.sql",   dag)
        dim_axes   = group_sql("dim_axes",   BASE_SQL / "2_intermediate/dimensions/build/dim_axes_build.sql",   dag)
        dim_preset = group_sql("dim_preset", BASE_SQL / "2_intermediate/dimensions/build/dim_preset_build.sql", dag)
        dim_bin    = group_sql("dim_bin",    BASE_SQL / "2_intermediate/dimensions/build/dim_bin_build.sql",    dag)
        dim_tile   = group_sql("dim_tile",   BASE_SQL / "2_intermediate/dimensions/build/dim_tile_build.sql",   dag)
        dim_node >> dim_date >> dim_axes >> dim_preset >> dim_bin >> dim_tile

    with TaskGroup("build_fact") as build_fact:
        fact_event_hour  = group_sql("fact_event_hour",  BASE_SQL / "2_intermediate/fact/build/int_hour_build.sql",     dag)
        mart_heatmap_day = group_sql("mart_heatmap_day", BASE_SQL / "3_mart/1_fact/2_build/mart_heatmap_day_build.sql", dag)
        fact_event_hour >> mart_heatmap_day

    with TaskGroup("build_datamarts") as build_datamarts:
        mart_charge_day    = group_sql("mart_charge_day",    BASE_SQL / "3_mart/2_datamart/build/mart_charge_day_build.sql",    dag)
        mart_discharge_day = group_sql("mart_discharge_day", BASE_SQL / "3_mart/2_datamart/build/mart_discharge_day_build.sql", dag)
        mart_rest_day      = group_sql("mart_rest_day",      BASE_SQL / "3_mart/2_datamart/build/mart_rest_day_build.sql",      dag)

    ingest >> build_dimensions >> build_fact >> build_datamarts
