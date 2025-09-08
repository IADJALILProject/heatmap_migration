from airflow import DAG
from airflow.utils.task_group import TaskGroup
from airflow_clickhouse_plugin.operators.clickhouse import ClickHouseOperator
from airflow.operators.bash import BashOperator
from datetime import datetime
from pathlib import Path
import logging

default_args = {"owner": "airflow", "start_date": datetime(2023, 1, 1)}
BASE_SQL = Path("/opt/airflow/initdb")

def group_sql(group_id: str, path: Path, dag: DAG) -> TaskGroup:
    with TaskGroup(group_id=group_id, dag=dag) as taskgroup:
        if not path.exists():
            raise FileNotFoundError(f"Le chemin {path} n'existe pas.")
        sql_files = sorted(path.rglob("*.sql"))
        logging.info(f"{len(sql_files)} fichiers SQL trouvés dans {path}")
        for sql_path in sql_files:
            task_id = sql_path.stem.replace(".", "_")
            logging.info(f"Exécution du fichier SQL : {sql_path}")
            ClickHouseOperator(
                task_id=task_id,
                sql=sql_path.read_text(encoding="utf-8"),
                clickhouse_conn_id="clickhouse_default",
                dag=dag,
            )
    return taskgroup

with DAG(
    dag_id="create_tables_dag",
    default_args=default_args,
    schedule_interval=None,
    catchup=False,
    description="Créer toutes les tables dans ClickHouse",
) as dag:
    # Vérification que ClickHouse est prêt
    check_clickhouse_ready = BashOperator(
        task_id="check_clickhouse_ready",
        bash_command="until clickhouse-client -h clickhouse -u app --password app123 --query='SELECT 1'; do sleep 5; done",
    )

    # Tâche pour créer la base de données
    create_database = ClickHouseOperator(
        task_id="create_database",
        sql="CREATE DATABASE IF NOT EXISTS poc_clickhouse_2;",
        clickhouse_conn_id="clickhouse_default",
    )

    staging_create = group_sql("staging_create", BASE_SQL / "1_staging/create", dag)
    dimensions_create = group_sql("dimensions_create", BASE_SQL / "2_intermediate/dimensions/create", dag)
    fact_create = group_sql("fact_create", BASE_SQL / "2_intermediate/fact/create", dag)
    mart_create = group_sql("mart_create", BASE_SQL / "3_mart/1_fact/1_create", dag)
    datamart_create = group_sql("datamart_create", BASE_SQL / "3_mart/2_datamart/create", dag)

    # Dépendances
    check_clickhouse_ready >> create_database >> staging_create >> dimensions_create >> fact_create >> mart_create >> datamart_create