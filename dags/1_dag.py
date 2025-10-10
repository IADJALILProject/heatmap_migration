from airflow import DAG
from airflow.utils.task_group import TaskGroup
from airflow.operators.empty import EmptyOperator
from airflow_clickhouse_plugin.operators.clickhouse import ClickHouseOperator
from datetime import datetime, timedelta
from pathlib import Path
import os, logging, re

DAG_ID   = "clickhouse_create_dag"
BASE_SQL = Path("/opt/airflow/initdb")
CH_DB = os.getenv("CH_DB", "neot")

def _natural(p):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", p.name)]

def group_sql(group_id: str, base: Path, dag: DAG) -> TaskGroup:
    with TaskGroup(group_id=group_id, dag=dag) as tg:
        if not base.exists():
            logging.warning("Missing %s", base); EmptyOperator(task_id=f"{group_id}__skip"); return tg
        files = [base] if base.is_file() else sorted(base.rglob("*.sql"), key=_natural)
        if not files:
            logging.warning("Empty %s", base); EmptyOperator(task_id=f"{group_id}__empty"); return tg
        for sql_path in files:
            rel = sql_path.relative_to(BASE_SQL).as_posix()
            ClickHouseOperator(
                task_id=rel.replace("/", "__").replace(".", "_"),
                sql=rel,
                clickhouse_conn_id="clickhouse_default",
                execution_timeout=timedelta(minutes=5),
            )
    return tg

with DAG(
    dag_id=DAG_ID,
    default_args={"owner":"airflow","start_date":datetime(2023,1,1)},
    schedule_interval=None, catchup=False, max_active_runs=1,
    template_searchpath=[str(BASE_SQL)],
    description="Create DB + tables ClickHouse",
    params={"db": CH_DB}, 
) as dag:

    create_database = ClickHouseOperator(
        task_id="create_database",
        sql=(
            "CREATE DATABASE IF NOT EXISTS "
            "{{ dag_run.conf.get('db', params.db) if dag_run else params.db }}"
        ),
        clickhouse_conn_id="clickhouse_bootstrap",
        execution_timeout=timedelta(minutes=3),
    )

    with TaskGroup("create_tables") as create_tables:
        
        staging_create  = group_sql("staging_create",  BASE_SQL / "1_staging/create",          dag)
        dimensions_create = group_sql("dimensions_create", BASE_SQL / "2_intermediate/dimensions/create", dag)
        fact_create       = group_sql("fact_create",       BASE_SQL / "2_intermediate/fact/create",        dag)
        mart_create       = group_sql("mart_create",       BASE_SQL / "3_mart/1_fact/1_create",            dag)
        datamart_create   = group_sql("datamart_create",   BASE_SQL / "3_mart/2_datamart/create",          dag)

    create_database >> dimensions_create >> fact_create >> mart_create >> datamart_create
