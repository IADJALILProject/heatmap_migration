## Introduction

Ce projet fournit une Proof of Concept (POC) avancée pour construire un pipeline batch OLAP multi-clients avec :

- ClickHouse : moteur de base de données analytique hautes performances
- Apache Airflow : orchestrateur de workflows
- Azure Blob Storage : stockage des fichiers sources CSV

L’objectif est de démontrer une architecture reproductible, extensible et performante pour :
- L’ingestion de données multi-clients
- La construction de dimensions et faits intermédiaires
- La génération de heatmaps journalières (charge, décharge, repos)
- Le support d’analyses hiérarchiques (client → asset → container → rack → module)

## Architecture

### DAG 1 – `clickhouse_create_tables_1`
- Crée une base par client dans ClickHouse
- Exécute les scripts SQL de création :
  - Dimensions (`dim_date`, `dim_node`, `dim_axes`, `dim_bin`, `dim_tile`, etc.)
  - Tables intermédiaires (`intermediate_event_hour`)
  - Marts (`mart_heatmap_day`, `mart_charge_day`, `mart_discharge_day`, `mart_rest_day`)

### DAG 2 – `clickhouse_heatmap_pipeline_1`
- Ingestion des fichiers CSV depuis Azure → `staging_event_hour`
- Construction progressive :
  - Dimensions : date, node, axes, presets, bins, tiles
  - Faits intermédiaires : `intermediate_event_hour`, `mart_heatmap_day`
  - Marts finaux : `mart_charge_day`, `mart_discharge_day`, `mart_rest_day`

Les scripts SQL utilisent Jinja templating pour injecter dynamiquement le nom de la base (`db`) passée lors du déclenchement du DAG.

### Script Python – `ingestion.py`
- Connexion Azure Blob → ClickHouse (`staging_event_hour`)
- Table `file_registry` pour tracer l’ingestion :
  - `loaded` (succès), `error` (échec)
  - Empêche les recharges de doublons
- Support multi-clients via variables d’environnement passées par Airflow

## Organisation du projet

clickhouse-heatmap/
├── airflow/ # Dockerfile Airflow + requirements
├── dags/ # DAGs Airflow
│ ├── 1_dag.py # Création DB + tables
│ └── 2_dag.py # Ingestion + pipeline complet
├── initdb/ # Scripts SQL paramétrés (Jinja)
│ ├── 2_intermediate/...
│ └── 3_mart/...
├── ingestion.py # Script d’ingestion Azure → ClickHouse
├── docker-compose.yml # Stack complète (ClickHouse, Airflow, Postgres)
├── .env # Variables locales dev
└── README.md # Documentation

markdown
Copier le code

## Déploiement

### Prérequis
- Docker >= 20.10  
- Docker Compose >= 2.0  
- Airflow 2.8+ (inclus via Dockerfile)  

### Démarrage des services
```bash
docker compose up -d --build
Services exposés :

Airflow UI : http://localhost:8080 (admin/admin)

ClickHouse HTTP : http://localhost:8123

Utilisation
Étape 1 – Créer la base + tables
Exécuter le DAG clickhouse_create_tables_1 depuis Airflow.
Paramètre obligatoire : db (nom de la base client).

Exemple JSON :

json
Copier le code
{
  "db": "neot"
}
Étape 2 – Lancer ingestion + pipeline
Déclencher le DAG clickhouse_heatmap_pipeline_1 avec :

json
Copier le code
{
  "db": "neot",
  "client": "neot",
  "az_cont": "neot-landing",
  "blob_pat": "heatmap_migration/e2/full_daily_aggregated/*.csv"
}
Cela va :

Charger les CSV → staging_event_hour

Remplir les dimensions (dim_date, dim_node, etc.)

Construire les marts (mart_heatmap_day, mart_charge_day, mart_discharge_day, mart_rest_day)

Variables
Variables Airflow (globales)
AZURE_CONNECTION_STRING : clé de connexion Azure Blob Storage

Paramètres de DAG (au déclenchement)
db → Base ClickHouse cible

client → Identifiant du client

az_cont → Conteneur Azure source

blob_pat → Pattern de fichiers à charger

Dépendances Python
Installées dans l’image Airflow :

sql
Copier le code
clickhouse-connect
azure-storage-blob
python-dotenv
Schéma d’architecture
markdown
Copier le code
       ┌─────────────┐
       │ Azure Blob  │
       └─────┬───────┘
             │
       ingestion.py
             │
   ┌───────────────────────────┐
   │ staging_event_hour        │
   └───────────┬───────────────┘
               │
   intermediate_event_hour
               │
       mart_heatmap_day
               │
   ┌───────────┴─────────────────────┐
   │ mart_charge_day / rest_day /     │
   │ mart_discharge_day               │
   └─────────────────────────────────┘
Troubleshooting
Tables absentes → exécuter d’abord clickhouse_create_tables_1

Connexion Azure échouée → vérifier AZURE_CONNECTION_STRING

Erreur "table not found" → la base n’existe pas, recréer avec DAG 1

Fichiers ignorés → déjà chargés (file_registry)

Points forts
Support multi-clients (1 DB / 1 conteneur par client)

Pipeline entièrement paramétrable via JSON lors du trigger

Évite les doublons grâce à file_registry
