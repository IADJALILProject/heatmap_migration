FROM apache/airflow:2.8.1

# Installer les dépendances Python
RUN pip install --no-cache-dir \
    "airflow-clickhouse-plugin==1.2.0" \
    "clickhouse-driver>=0.2.9" \
    "azure-storage-blob>=12.17.0" \
    "clickhouse-connect>=0.8.18" \
    "python-dotenv>=1.0.1"

USER root
RUN apt-get update && apt-get install -y clickhouse-client

USER airflow