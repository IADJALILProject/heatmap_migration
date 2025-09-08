## Introduction

This repository provides a simple and robust Proof of Concept (POC) for running ClickHouse locally via Docker Compose. The objective is to demonstrate a lightweight, reproducible setup to experiment with ClickHouse’s performance, SQL capabilities, and storage engine. The use case modeled here simulates a simplified analytics scenario for monitoring battery metrics (e.g. SOC and temperature) across several modules and racks over time.

This POC is ideal for data team who want to:

- Understand how to work with ClickHouse in isolation
- Create and query time-based, structured datasets
- Explore SQL-based analytics at scale, even locally
- Prototype an OLAP model with partitioning and sorting

## Getting Started

### 1. Prerequisites

Make sure the following are installed on your local system:

- Docker (>= 20.10)
- Docker Compose (>= 2.0)
- Git (optional, for cloning)

### 2. Clone the Repository

```bash
git clone https://dev.azure.com/poweruptech/Data%20engineering/_git/POC_Clikhouse
cd clickhouse-poc-simple
```

### 3. Start the Project

```bash
docker-compose up -d
```

This command will:

- Launch a ClickHouse server on ports 8123 (HTTP) and 9100 (Native)
- Execute the SQL scripts located in `initdb/`
- Automatically create:
  - A `poc` database
  - A main table `battery_metrics_simple`
  - A synthetic dataset
  - Optional views 

You can confirm it's running with:

```bash
docker-compose ps
```

## Directory Structure

```
clickhouse-poc-simple/
├── initdb/
│   ├── 01_schema.sql
│   ├── 02_seed.sql
│   ├── 03_views.sql
|
|── queries_demo.sql  
├── data/
├── logs/
├── .gitignore
├── docker-compose.yml
└── README.md
```

## Accessing ClickHouse

### 1. Native Client (Interactive)

```bash
docker exec -it ch-poc-simple clickhouse-client -u app --password app123 -d poc
```

### 2. Run SQL Script from Inside Container

```bash
docker exec -i ch-poc-simple clickhouse-client -u app --password app123 -d poc < queries_demo.sql
```

### 3. SQL Web UI

```text
http://localhost:8123/
```

## Build and Test

This POC does not include a software build step. However, you can test functionality via:

### Run Sanity Check

```sql
SELECT COUNT(*) FROM battery_metrics_simple;
```

### Full Reset of the Environment

```bash
docker-compose down -v
sudo rm -rf data logs
docker-compose up -d
```


## Schema Explanation

```sql
CREATE TABLE IF NOT EXISTS poc.battery_metrics_simple
(
    asset       LowCardinality(String),
    module_id   UInt8,
    year        UInt16,
    month       UInt8,
    day         UInt8,
    soc         UInt8,
    temperature Float32
)
ENGINE = MergeTree
PARTITION BY (year, month)
ORDER BY  (asset, module_id, year, month, day);
```

- `LowCardinality(String)`: Optimized for repeated strings like `Rack-A`, `Rack-B`
- `UInt8`, `UInt16`, `Float32`: Efficient column types for small numeric data
- `MergeTree`: Fast OLAP engine, supports sorting, partitioning, filtering
- `PARTITION BY`: Enables fast filtering by year/month
- `ORDER BY`: Defines sorting logic for storage optimization

## Sample Queries

```sql
SELECT COUNT(*) FROM battery_metrics_simple;

SELECT asset, module_id, temperature 
FROM battery_metrics_simple 
ORDER BY temperature DESC 
LIMIT 3;

SELECT asset, AVG(soc) AS avg_soc 
FROM battery_metrics_simple 
GROUP BY asset;

SELECT day, COUNT() 
FROM battery_metrics_simple 
GROUP BY day 
ORDER BY day;
```
## Import / Export CSV in ClickHouse

### Import a CSV file into a ClickHouse table

To insert data from a local CSV file (e.g., `export.csv`) into the `battery_metrics_simple` table:

```bash
    docker exec -i ch-poc-simple clickhouse-client \
  -u app --password app123 -d poc \
  --query="INSERT INTO battery_metrics_simple FORMAT CSV" < export.csv
  ```

```bash
    docker exec -i ch-poc-simple clickhouse-client \
  -u app --password app123 -d poc \
  --query="SELECT * FROM battery_metrics_simple FORMAT CSVWithNames" > output.csv
```
## Contribute

### How to Contribute

1. Fork this repository
2. Create a new branch: `git checkout -b feature/your-feature`
3. Commit your changes
4. Push your branch: `git push origin feature/your-feature`
5. Open a pull request

### Contribution Ideas

- Add materialized views
- Implement incremental ingestion logic
- Introduce more complex queries
- Add lightweight front-end for query testing
