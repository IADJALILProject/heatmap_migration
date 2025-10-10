import os, fnmatch, logging, time
from pathlib import Path
from dotenv import load_dotenv, find_dotenv
from azure.storage.blob import ContainerClient
import clickhouse_connect

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
for _n in ("azure", "azure.core", "azure.storage"):
    logging.getLogger(_n).setLevel(logging.WARNING)

load_dotenv(find_dotenv(usecwd=True))

def inside_docker() -> bool:
    return Path("/.dockerenv").exists()

def resolve_host(h: str) -> str:
    if h in ("localhost", "127.0.0.1") and inside_docker():
        return os.getenv("CLICKHOUSE_DOCKER_HOST", "clickhouse")
    return h

CH_HOST = resolve_host(os.getenv("CLICKHOUSE_HOST", "localhost"))
CH_PORT = int(os.getenv("CLICKHOUSE_PORT", "8123"))
CH_USER = os.getenv("CLICKHOUSE_USER", "app")
CH_PASS = os.getenv("CLICKHOUSE_PASSWORD", "app123")

AZ_CONN = os.getenv("AZURE_CONNECTION_STRING")

CH_DB   = os.getenv("CLICKHOUSE_DATABASE")
AZ_CONT = os.getenv("AZURE_CONTAINER")
BLOB_PAT = os.getenv("AZURE_BLOB_PATTERN")
CLIENT_NAME = os.getenv("CLIENT_NAME")

_missing = [k for k, v in {
    "CLICKHOUSE_DATABASE": CH_DB,
    "AZURE_CONTAINER": AZ_CONT,
    "AZURE_BLOB_PATTERN": BLOB_PAT,
    "CLIENT_NAME": CLIENT_NAME,
    "AZURE_CONNECTION_STRING": AZ_CONN,
}.items() if not v]
if _missing:
    raise RuntimeError(f"Missing required envs: {', '.join(_missing)} (set by DAG env/Variables)")

FILE_FORMAT = os.getenv("FILE_FORMAT", "CSVWithNames")
CSV_DELIM   = os.getenv("CSV_DELIM", ",")

TARGET_TABLE_STAGING  = os.getenv("TARGET_TABLE_STAGING", "staging_event_hour")
TARGET_TABLE_REGISTRY = os.getenv("TARGET_TABLE_REGISTRY", "file_registry")

def ch_default():
    logging.info("Connecting ClickHouse host=%s port=%s db=%s (docker=%s)",
                 CH_HOST, CH_PORT, CH_DB, inside_docker())
    return clickhouse_connect.get_client(
        host=CH_HOST, port=CH_PORT, username=CH_USER, password=CH_PASS
    )

def ensure_database(client):
    client.command(f"CREATE DATABASE IF NOT EXISTS `{CH_DB}`")

def ensure_staging_table(client):
    client.command(
        f"""
        CREATE TABLE IF NOT EXISTS `{CH_DB}`.`{TARGET_TABLE_STAGING}` (
          -- méta ingestion
          created_at   DateTime64(3, 'UTC') DEFAULT now64(3),
          src_file     String,
          src_line_no  UInt32,

          -- payload
          id                   String,
          hour                 DateTime64(3, 'UTC'),
          battery_temperature  Nullable(Float32),
          battery_soc          Nullable(Float32),
          battery_current      Nullable(Float32),
          duration_sec         UInt32 DEFAULT 3600,

          client_name          LowCardinality(String),

          client_id            UInt64 MATERIALIZED cityHash64(client_name),

          INDEX idx_created_at created_at TYPE minmax GRANULARITY 1
        )
        ENGINE = MergeTree
        PARTITION BY toYYYYMM(hour)
        ORDER BY (client_id, id, hour, src_file, src_line_no)
        SETTINGS index_granularity = 8192
        """
    )

def ensure_registry_table(client):
    client.command(
      f"""
      CREATE TABLE IF NOT EXISTS `{CH_DB}`.`{TARGET_TABLE_REGISTRY}` (
        file_name   String,
        container   String,
        size        UInt64,
        num_lines   UInt64,
        client_name String,
        loaded_at   DateTime DEFAULT now(),
        status      Enum8('loaded'=1,'error'=2),
        message     String
      )
      ENGINE=MergeTree
      ORDER BY (container,file_name)
      """
    )

def registry_is_loaded(client, container, name):
    r = client.query(
      f"SELECT count() FROM `{CH_DB}`.`{TARGET_TABLE_REGISTRY}` "
      "WHERE container=%(c)s AND file_name=%(f)s AND status='loaded'",
      parameters={"c": container, "f": name}
    )
    return bool(r.result_rows and r.result_rows[0][0] > 0)

def registry_mark(client, container, name, size, num_lines, client_name, status, msg=""):
    client.command(
      f"INSERT INTO `{CH_DB}`.`{TARGET_TABLE_REGISTRY}` "
      "(file_name,container,size,num_lines,client_name,status,message) "
      "VALUES (%(f)s,%(c)s,%(s)s,%(nl)s,%(cn)s,%(st)s,%(m)s)",
      parameters={
        "f": name, "c": container, "s": int(size or 0), "nl": int(num_lines or 0),
        "cn": client_name, "st": status, "m": (msg or "")[:500]
      }
    )

def split_prefix(pattern):
    for i, ch_ in enumerate(pattern):
        if ch_ in "*?[":
            j = pattern[:i].rfind("/")
            return pattern[:j+1] if j >= 0 else ""
    if pattern.endswith("/"):
        return pattern
    k = pattern.rfind("/")
    return pattern[:k+1] if k >= 0 else ""

def list_blobs():
    cont = ContainerClient.from_connection_string(AZ_CONN, container_name=AZ_CONT)
    prefix = split_prefix(BLOB_PAT)
    for b in cont.list_blobs(name_starts_with=prefix):
        if not b.name.endswith("/") and fnmatch.fnmatch(b.name, BLOB_PAT):
            yield b

def count_blob_lines(blob_name):
    cont = ContainerClient.from_connection_string(AZ_CONN, container_name=AZ_CONT)
    blob_client = cont.get_blob_client(blob_name)
    stream = blob_client.download_blob().readall()
    return len(stream.decode("utf-8").splitlines())

def table_func_clause():
    base = "FROM azureBlobStorage(%(conn)s,%(cont)s,%(blob)s,%(fmt)s)"
    return base if CSV_DELIM == "," else base + f" SETTINGS format_csv_delimiter='{CSV_DELIM}'"

def build_insert_sql():
    insert_cols = (
      "(src_file, src_line_no, id, hour, "
      " battery_temperature, battery_soc, battery_current, duration_sec, client_name)"
    )
    select_clause = (
      "SELECT "
      "%(blob)s AS src_file, "
      "toUInt32(rowNumberInAllBlocks()+1) AS src_line_no, "
      "id, "
      "toDateTime64(parseDateTimeBestEffortOrNull(toString(hour)),3,'UTC') AS hour, "
      "toFloat32OrNull(toString(battery_temperature)) AS battery_temperature, "
      "greatest(0.,least(1.,toFloat32OrNull(toString(battery_soc)))) AS battery_soc, "
      "toFloat32OrNull(toString(battery_current)) AS battery_current, "
      "toUInt32(3600) AS duration_sec, "
      f"'{CLIENT_NAME}' AS client_name "
    )
    return f"INSERT INTO `{CH_DB}`.`{TARGET_TABLE_STAGING}` {insert_cols} {select_clause} " + table_func_clause()

def ingest_blob(client, blob_name):
    client.command(
        build_insert_sql(),
        parameters={"conn": AZ_CONN, "cont": AZ_CONT, "blob": blob_name, "fmt": FILE_FORMAT},
    )

def main():
    start_time = time.time()

    client = ch_default()
    ensure_database(client)
    ensure_staging_table(client)
    ensure_registry_table(client)

    loaded = skipped = errors = 0
    for b in list_blobs():
        name, size = b.name, int(getattr(b, "size", 0) or 0)
        try:
            if registry_is_loaded(client, AZ_CONT, name):
                logging.info("SKIP already loaded: %s", name)
                skipped += 1
                continue
            logging.info("LOAD %s", name)
            num_lines = count_blob_lines(name)
            ingest_blob(client, name)
            registry_mark(client, AZ_CONT, name, size, num_lines, CLIENT_NAME, "loaded", "ok")
            loaded += 1
        except Exception as e:
            msg = str(e)
            logging.error("ERR %s: %s", name, msg)
            try:
                registry_mark(client, AZ_CONT, name, size, 0, CLIENT_NAME, "error", msg)
            except Exception:
                pass
            errors += 1

    duration = time.time() - start_time
    logging.info("loaded=%d skipped=%d errors=%d duration=%.2f seconds", loaded, skipped, errors, duration)
    return 0 if errors == 0 else 1

if __name__ == "__main__":
    raise SystemExit(main())
