from airflow import DAG
from airflow.utils.task_group import TaskGroup
from airflow.operators.bash import BashOperator
from airflow_clickhouse_plugin.operators.clickhouse import ClickHouseOperator
from datetime import datetime
from pathlib import Path

default_args = {"owner": "airflow", "start_date": datetime(2023, 1, 1)}
BASE_SQL = Path("/opt/airflow/initdb")

def group_sql(group_id: str, path: Path, dag: DAG) -> TaskGroup:
    with TaskGroup(group_id=group_id, dag=dag) as taskgroup:
        sql_files = sorted(path.rglob("*.sql"))
        for sql_path in sql_files:
            task_id = sql_path.stem.replace(".", "_")
            ClickHouseOperator(
                task_id=task_id,
                sql=sql_path.read_text(encoding="utf-8"),
                clickhouse_conn_id="clickhouse_default",
                dag=dag,
            )
    return taskgroup

with DAG(
    dag_id="build_from_csv_dag",
    default_args=default_args,
    schedule_interval=None,
    catchup=False,
    description="Construire les tables à partir d'un fichier CSV",
) as dag:
    ingest_csv = BashOperator(
        task_id="ingest_csv",
        bash_command="clickhouse-client --query='INSERT INTO staging_event_hour FORMAT CSVWithNames' < /var/lib/clickhouse/user_files/2025_06_aggregated.csv",
    )

    build_dimensions = group_sql("build_dimensions", BASE_SQL / "2_intermediate/dimensions/build", dag)
    build_fact = group_sql("build_fact", BASE_SQL / "2_intermediate/fact/build", dag)
    build_mart_fact = group_sql("build_mart", BASE_SQL / "3_mart/1_fact/build", dag)

    build_datamart = group_sql("build_datamart", BASE_SQL / "3_mart/2_datamart/build", dag)

    ingest_csv >> build_dimensions >> build_fact >> build_mart_fact >> build_datamart