import os, time
import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
import clickhouse_connect
from datetime import date

CH_HOST = os.getenv("CH_HOST", "localhost")
CH_PORT = int(os.getenv("CH_PORT", "8123"))
CH_USER = os.getenv("CH_USER", "app")
CH_PASS = os.getenv("CH_PASS", "app123")
CH_DB   = os.getenv("CH_DB",   "poc_clickhouse_2")

st.set_page_config(page_title="Heatmap Migration", layout="wide")


@st.cache_resource(show_spinner=False)
def get_client():
    return clickhouse_connect.get_client(
        host=CH_HOST, port=CH_PORT, username=CH_USER, password=CH_PASS, database=CH_DB
    )
client = get_client()

SQL_FETCH_CLIENTS = """
SELECT client_id, anyLast(client_name) AS client_name
FROM mart_charge_day
GROUP BY client_id
ORDER BY client_name
"""
SQL_FETCH_DATE_RANGE = """
SELECT min(date_utc) AS min_d, max(date_utc) AS max_d
FROM mart_charge_day
WHERE client_id = {client_id:UInt64}
"""
SQL_FETCH_LEVELS = """
SELECT DISTINCT toString(node_level) AS node_level
FROM mart_charge_day
WHERE client_id = {client_id:UInt64}
ORDER BY node_level
"""
SQL_FETCH_NODES = """
SELECT node_sk, anyLast(node_id) AS node_id
FROM mart_charge_day
WHERE client_id = {client_id:UInt64}
  AND node_level = CAST({lvl:String} AS Enum8('asset'=1,'container'=2,'rack'=3,'module'=4))
GROUP BY node_sk
ORDER BY node_id
"""
SQL_HEATMAP = """
WITH
  x AS (
    SELECT
      x_code,
      anyLast(x_label)      AS x_label,
      anyLast(x_lower_incl) AS x_lower_incl,
      anyLast(x_upper_excl) AS x_upper_excl
    FROM mart_charge_day
    WHERE preset_id = 'charge_preset'
    GROUP BY x_code
  ),
  y AS (
    SELECT
      y_code,
      anyLast(y_label)      AS y_label,
      anyLast(y_lower_incl) AS y_lower_incl,
      anyLast(y_upper_excl) AS y_upper_excl
    FROM mart_charge_day
    WHERE preset_id = 'charge_preset'
    GROUP BY y_code
  ),
  d AS (
    SELECT
      x_code, y_code,
      sum(time_spent_sec) AS sec
    FROM mart_charge_day
    WHERE preset_id = 'charge_preset'
      AND client_id   = {client_id:UInt64}
      AND node_level  = CAST({lvl:String} AS Enum8('asset'=1,'container'=2,'rack'=3,'module'=4))
      AND node_sk    IN {node_sks:Array(UInt64)}
      AND date_utc BETWEEN {start:Date} AND {end:Date}
    GROUP BY x_code, y_code
  ),
  t AS (
    SELECT sum(time_spent_sec) AS total_sec
    FROM mart_charge_day
    WHERE preset_id = 'charge_preset'
      AND client_id   = {client_id:UInt64}
      AND node_level  = CAST({lvl:String} AS Enum8('asset'=1,'container'=2,'rack'=3,'module'=4))
      AND node_sk    IN {node_sks:Array(UInt64)}
      AND date_utc BETWEEN {start:Date} AND {end:Date}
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

def heatmap_df(client_id: int, node_level: str, node_sks: list[int], start: date, end: date) -> pd.DataFrame:
    if not node_sks:
        node_sks = [-1]
    params = {
        'client_id': int(client_id),
        'lvl': node_level,
        'node_sks': [int(x) for x in node_sks],
        'start': start,
        'end': end
    }
    rows = client.query(SQL_HEATMAP, parameters=params).result_rows
    cols = ["x_code","y_code","x_label","y_label",
            "x_lower_incl","x_upper_excl","y_lower_incl","y_upper_excl",
            "time_spent_sec","pct"]
    return pd.DataFrame(rows, columns=cols)

def detect_step(lo: pd.Series, hi: pd.Series, fallback: float = 1.0) -> float:
    w = (hi - lo).round(6)
    return float(w.mode().iloc[0]) if not w.mode().empty else float(fallback)

def to_fixed_grid(df: pd.DataFrame, x_min=0.0, x_max=60.0, y_min=0.0, y_max=100.0):
    if df.empty:
        return np.zeros((0,0)), [], []
    sx = detect_step(df["x_lower_incl"], df["x_upper_excl"]) if "x_lower_incl" in df else 1.0
    sy = detect_step(df["y_lower_incl"], df["y_upper_excl"]) if "y_lower_incl" in df else 1.0
    sx = sx if sx > 0 else 1.0
    sy = sy if sy > 0 else 1.0

    nx = int(np.ceil((x_max - x_min) / sx))
    ny = int(np.ceil((y_max - y_min) / sy))
    x_lo = np.round(x_min + np.arange(nx) * sx, 6); x_hi = np.round(x_lo + sx, 6)
    y_lo = np.round(y_min + np.arange(ny) * sy, 6); y_hi = np.round(y_lo + sy, 6)

    label = lambda lo, hi, s: (f"[{lo:.2f};{hi:.2f}]" if s < 1 else f"[{int(lo)};{int(hi)}]")
    x_bins = [label(lo, hi, sx) for lo, hi in zip(x_lo, x_hi)]
    y_bins = [label(lo, hi, sy) for lo, hi in zip(y_lo, y_hi)]

    df = df.copy()
    df["x_bin"] = df.apply(lambda r: label(r["x_lower_incl"], r["x_upper_excl"], sx), axis=1)
    df["y_bin"] = df.apply(lambda r: label(r["y_lower_incl"], r["y_upper_excl"], sy), axis=1)

    mat = (df.pivot(index="y_bin", columns="x_bin", values="pct")
             .reindex(index=y_bins, columns=x_bins)
             .fillna(0.0)
             .values)
    return mat, x_bins, y_bins

def sampled_ticks(labels: list[str], k: int):
    if not labels:
        return [], []
    step = max(1, len(labels)//k)
    idx = list(range(0, len(labels), step))
    return idx, [labels[i] for i in idx]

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

t0 = time.perf_counter()
df = heatmap_df(client_id, level, sel_node_sks, start, end)
t1 = time.perf_counter()
query_ms = round((t1 - t0) * 1000.0, 2)

if df.empty:
    st.warning("Aucune donnée pour cette sélection.")
    st.stop()

max_pct = float(df["pct"].max()) if "pct" in df.columns else 0.0
k1, k2 = st.columns(2)
k1.metric("Durée d'exécution de la requête de la sélection (ms)", f"{query_ms:.2f}")
k2.metric("Maximum en pourcentage de la sélection", f"{max_pct:.2f}")

mat, x_bins, y_bins = to_fixed_grid(df, x_min=0.0, x_max=60.0, y_min=0.0, y_max=100.0)

cap = float(np.percentile(mat[mat > 0], 95)) if (mat > 0).any() else 1.0
z_show = mat.astype(float); z_show[mat == 0] = np.nan

mask_txt = ~np.isnan(z_show) & (z_show >= 1.0)
z_text = np.where(mask_txt, np.char.mod('%.1f', z_show), '')

x_tickvals, x_ticktext = sampled_ticks(x_bins, 16)
y_tickvals, y_ticktext = sampled_ticks(y_bins, 20)

fig = go.Figure(
    data=go.Heatmap(
        z=z_show,
        zmin=0, zmax=cap,
        x=list(range(len(x_bins))),
        y=list(range(len(y_bins))),
        colorscale=palette,
        xgap=1, ygap=1,
        colorbar=dict(title="time spent %", thickness=12),
        hovertemplate=("X: %{customdata[0]}<br>"
                       "Y: %{customdata[1]}<br>"
                       "%: %{z:.1f}<extra></extra>"),
        customdata=np.dstack([
            np.tile(np.array(x_bins), (len(y_bins), 1)),
            np.tile(np.array(y_bins).reshape(-1,1), (1, len(x_bins)))
        ]),
        text=z_text, texttemplate="%{text}", textfont=dict(size=9, color="black")
    )
)
fig.update_layout(
    template="plotly_white",
    paper_bgcolor="#f6f7fb", plot_bgcolor="#f6fbfa",
    title="Charge Conditions",
    margin=dict(l=60, r=20, t=60, b=60),
    height=700
)
fig.update_xaxes(tickmode='array', tickvals=x_tickvals, ticktext=x_ticktext, tickangle=40)
fig.update_yaxes(tickmode='array', tickvals=y_tickvals, ticktext=y_ticktext)

left, mid, right = st.columns([1, 6, 1])
with mid:
    st.plotly_chart(fig, use_container_width=True, config={"displaylogo": False})

with st.expander("DataMart Table"):
    st.code(SQL_FETCH_CLIENTS.strip(), language="sql")
    st.code(SQL_FETCH_DATE_RANGE.strip(), language="sql")
    st.code(SQL_FETCH_LEVELS.strip(), language="sql")
    st.code(SQL_FETCH_NODES.strip(), language="sql")
    st.code(SQL_HEATMAP.strip(), language="sql")
