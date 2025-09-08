import os
import time
import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
import clickhouse_connect
from datetime import date

# Configuration ClickHouse
CH_HOST = os.getenv("CH_HOST", "localhost")
CH_PORT = int(os.getenv("CH_PORT", "8123"))
CH_USER = os.getenv("CH_USER", "app")
CH_PASS = os.getenv("CH_PASS", "app123")
CH_DB   = os.getenv("CH_DB", "poc_clickhouse_2")

# Tables disponibles
TABLES = {
    "Charge": "mart_charge_day",
    "Discharge": "mart_discharge_day",
    "Rest": "mart_rest_day"
}

# Configuration Streamlit
st.set_page_config(page_title="Heatmap Migration", layout="wide")

# Connexion ClickHouse
@st.cache_resource(show_spinner=False)
def get_client():
    return clickhouse_connect.get_client(
        host=CH_HOST, port=CH_PORT, username=CH_USER, password=CH_PASS, database=CH_DB
    )
client = get_client()

# Sélection de la table dans la barre latérale
selected_table = st.sidebar.selectbox("Table finale", options=list(TABLES.keys()))
final_table = TABLES[selected_table]

# Requêtes SQL dynamiques
SQL_FETCH_CLIENTS = f"""
SELECT client_id, anyLast(client_name) AS client_name
FROM {final_table}
GROUP BY client_id
ORDER BY client_name
"""
SQL_FETCH_DATE_RANGE = f"""
SELECT min(date_utc) AS min_d, max(date_utc) AS max_d
FROM {final_table}
WHERE client_id = {{client_id:UInt64}}
"""
SQL_FETCH_LEVELS = f"""
SELECT DISTINCT toString(node_level) AS node_level
FROM {final_table}
WHERE client_id = {{client_id:UInt64}}
ORDER BY node_level
"""
SQL_FETCH_NODES = f"""
SELECT node_sk, anyLast(node_id) AS node_id
FROM {final_table}
WHERE client_id = {{client_id:UInt64}}
  AND node_level = CAST({{lvl:String}} AS Enum8('asset'=1,'container'=2,'rack'=3,'module'=4))
GROUP BY node_sk
ORDER BY node_id
"""
SQL_HEATMAP = f"""
WITH
  x AS (
    SELECT
      x_code,
      anyLast(x_label)      AS x_label,
      anyLast(x_lower_incl) AS x_lower_incl,
      anyLast(x_upper_excl) AS x_upper_excl
    FROM {final_table}
    WHERE preset_id = '{selected_table.lower()}_preset'
    GROUP BY x_code
  ),
  y AS (
    SELECT
      y_code,
      anyLast(y_label)      AS y_label,
      anyLast(y_lower_incl) AS y_lower_incl,
      anyLast(y_upper_excl) AS y_upper_excl
    FROM {final_table}
    WHERE preset_id = '{selected_table.lower()}_preset'
    GROUP BY y_code
  ),
  d AS (
    SELECT
      x_code, y_code,
      sum(time_spent_sec) AS sec
    FROM {final_table}
    WHERE preset_id = '{selected_table.lower()}_preset'
      AND client_id   = {{client_id:UInt64}}
      AND node_level  = CAST({{lvl:String}} AS Enum8('asset'=1,'container'=2,'rack'=3,'module'=4))
      AND node_sk    IN {{node_sks:Array(UInt64)}}
      AND date_utc BETWEEN {{start:Date}} AND {{end:Date}}
    GROUP BY x_code, y_code
  ),
  t AS (
    SELECT sum(time_spent_sec) AS total_sec
    FROM {final_table}
    WHERE preset_id = '{selected_table.lower()}_preset'
      AND client_id   = {{client_id:UInt64}}
      AND node_level  = CAST({{lvl:String}} AS Enum8('asset'=1,'container'=2,'rack'=3,'module'=4))
      AND node_sk    IN {{node_sks:Array(UInt64)}}
      AND date_utc BETWEEN {{start:Date}} AND {{end:Date}}
  )
SELECT
  dx.x_code, dy.y_code,
  dx.x_label, dy.y_label,
  dx.x_lower_incl, dx.x_upper_excl,
  dy.y_lower_incl, dy.y_upper_excl,
  coalesce(d.sec, 0) AS time_spent_sec,
  if(t.total_sec = 0, 0, 100.0 * coalesce(d.sec, 0) / t.total_sec) AS pct
FROM x AS dx
CROSS JOIN y AS dy
LEFT JOIN d
  ON d.x_code = dx.x_code AND d.y_code = dy.y_code
, t
ORDER BY dx.x_code, dy.y_code
"""

# Fonctions pour récupérer les données
@st.cache_data(ttl=300)
def fetch_clients():
    return client.query(SQL_FETCH_CLIENTS).result_rows

@st.cache_data(ttl=300)
def fetch_date_range(client_id: int):
    r = client.query(SQL_FETCH_DATE_RANGE, parameters={'client_id': int(client_id)}).first_row
    return (r[0], r[1])

@st.cache_data(ttl=300)
def fetch_levels(client_id: int):
    rows = client.query(SQL_FETCH_LEVELS, parameters={'client_id': int(client_id)}).result_rows
    return [r[0] for r in rows]

@st.cache_data(ttl=300)
def fetch_nodes(client_id: int, node_level: str):
    rows = client.query(SQL_FETCH_NODES, parameters={'client_id': int(client_id), 'lvl': node_level}).result_rows
    return [{'node_sk': int(r[0]), 'node_id': r[1]} for r in rows]

# Interface utilisateur
st.title("Heatmap Migration")

clients = fetch_clients()
if not clients:
    st.error("Aucun client dans la table.")
    st.stop()

client_names = [c[1] for c in clients]
client_ids   = [c[0] for c in clients]
ci = st.sidebar.selectbox("Client", options=range(len(clients)), format_func=lambda i: client_names[i])
client_id = int(client_ids[ci])

dmin, dmax = fetch_date_range(client_id)
levels = fetch_levels(client_id)

start, end = st.sidebar.date_input("Période", (dmin, dmax), min_value=dmin, max_value=dmax, format="YYYY-MM-DD")
level = st.sidebar.selectbox("Niveau", levels, index=min(3, len(levels)-1))

nodes = fetch_nodes(client_id, level)
node_opts = [f"{n['node_id']} (sk={n['node_sk']})" for n in nodes]
sel_nodes = st.sidebar.multiselect("Nœuds", node_opts, default=node_opts)
sel_node_sks = [int(x.split("sk=")[-1].rstrip(")")) for x in sel_nodes]

palette = st.sidebar.selectbox("Palette", ["Cividis","Inferno","Magma","Plasma","Viridis","Turbo"], index=0)

st.sidebar.markdown("### Sélection")
colA, colB = st.sidebar.columns(2)
colA.metric("Nœuds", f"{len(sel_node_sks)}")
nb_jours = (end - start).days + 1
colB.metric("Jours", f"{nb_jours}")

# Exécution de la requête SQL pour la heatmap
t0 = time.perf_counter()
params = {
    'client_id': int(client_id),
    'lvl': level,
    'node_sks': [int(x) for x in sel_node_sks],
    'start': start,
    'end': end
}
rows = client.query(SQL_HEATMAP, parameters=params).result_rows
cols = ["x_code","y_code","x_label","y_label",
        "x_lower_incl","x_upper_excl","y_lower_incl","y_upper_excl",
        "time_spent_sec","pct"]
df = pd.DataFrame(rows, columns=cols)
t1 = time.perf_counter()
query_ms = round((t1 - t0) * 1000.0, 2)

if df.empty:
    st.warning("Aucune donnée pour cette sélection.")
    st.stop()

max_pct = float(df["pct"].max()) if "pct" in df.columns else 0.0
k1, k2 = st.columns(2)
k1.metric("Durée d'exécution de la requête (ms)", f"{query_ms:.2f}")
k2.metric("Maximum en pourcentage", f"{max_pct:.2f}")

# Construction de la heatmap
mat, x_bins, y_bins = df.pivot(index="y_label", columns="x_label", values="pct").fillna(0.0).values, df["x_label"].unique(), df["y_label"].unique()
fig = go.Figure(
    data=go.Heatmap(
        z=mat,
        x=x_bins,
        y=y_bins,
        colorscale=palette,
        colorbar=dict(title="time spent %", thickness=12)
    )
)
fig.update_layout(
    template="plotly_white",
    title=f"Heatmap — {selected_table}",
    height=700
)
st.plotly_chart(fig, use_container_width=True)