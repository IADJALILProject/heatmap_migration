import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
import clickhouse_connect
import os 
import time

from datetime import date

CH_HOST = os.getenv("CH_HOST", "localhost")
CH_PORT = int(os.getenv("CH_PORT", "8123"))
CH_USER = os.getenv("CH_USER", "app")
CH_PASS = os.getenv("CH_PASS", "app123")
CH_DB   = os.getenv("CH_DB",   "poc_clickhouse_2")
TABLE   = "poc_clickhouse_2.intermediate_event_hour"

st.set_page_config(page_title="Heatmap — intermediate_event_hour", layout="wide")

@st.cache_resource(show_spinner=False)
def ch():
    return clickhouse_connect.get_client(
        host=CH_HOST, port=CH_PORT, username=CH_USER, password=CH_PASS, database=CH_DB
    )


AXES = {
    "Température (°C)": dict(expr="battery_temperature", unit="°C",  lo=0.0,   hi=60.0,  step=2.0),
    "SOC (%)"          : dict(expr="battery_soc*100.0",  unit="%",   lo=0.0,   hi=100.0, step=5.0),
    "Courant (A)"      : dict(expr="battery_current",    unit="A",   lo=-150.0, hi=150.0, step=5.0),
}

SQL_FETCH_CLIENTS = f"""
  SELECT client_id, anyLast(client_name) AS client_name
  FROM {TABLE}
  GROUP BY client_id
  ORDER BY client_name
"""

SQL_FETCH_DATE_RANGE = f"""
  SELECT min(toDate(event_hour_utc)) AS min_d, max(toDate(event_hour_utc)) AS max_d
  FROM {TABLE}
  WHERE client_id = {{client_id:UInt64}}
"""

SQL_FETCH_LEVELS = f"""
  SELECT DISTINCT toString(node_level) AS node_level
  FROM {TABLE}
  WHERE client_id = {{client_id:UInt64}}
  ORDER BY node_level
"""

SQL_FETCH_NODES = f"""
  SELECT node_sk, anyLast(node_id) AS node_id
  FROM {TABLE}
  WHERE client_id = {{client_id:UInt64}}
    AND node_level = CAST({{lvl:String}} AS Enum8('client'=0,'asset'=1,'container'=2,'rack'=3,'module'=4))
  GROUP BY node_sk
  ORDER BY node_id
"""

@st.cache_data(ttl=300)
def fetch_clients():
    return ch().query(SQL_FETCH_CLIENTS).result_rows

@st.cache_data(ttl=300)
def fetch_date_range(client_id: int):
    r = ch().query(SQL_FETCH_DATE_RANGE, parameters={"client_id": int(client_id)}).first_row
    return (r[0], r[1])

@st.cache_data(ttl=300)
def fetch_levels(client_id: int):
    rows = ch().query(SQL_FETCH_LEVELS, parameters={"client_id": int(client_id)}).result_rows
    return [r[0] for r in rows]

@st.cache_data(ttl=300)
def fetch_nodes(client_id: int, node_level: str):
    rows = ch().query(SQL_FETCH_NODES, parameters={"client_id": int(client_id), "lvl": node_level}).result_rows
    return [{"node_sk": int(r[0]), "node_id": r[1]} for r in rows]

def build_sql_2d(ax_x_expr: str, ax_y_expr: str) -> str:
    return f"""
WITH
  totals AS
  (
    SELECT sum(duration_seconds) AS total_sec
    FROM {TABLE}
    WHERE client_id   = {{client_id:UInt64}}
      AND node_level  = CAST({{lvl:String}} AS Enum8('client'=0,'asset'=1,'container'=2,'rack'=3,'module'=4))
      AND node_sk    IN {{node_sks:Array(UInt64)}}
      AND toDate(event_hour_utc) BETWEEN {{start:Date}} AND {{end:Date}}
      AND ({ax_x_expr}) >= {{x_lo:Float64}} AND ({ax_x_expr}) < {{x_hi:Float64}}
      AND ({ax_y_expr}) >= {{y_lo:Float64}} AND ({ax_y_expr}) < {{y_hi:Float64}}
  ),
  data AS
  (
    SELECT
      CAST(floor((({ax_x_expr}) - {{x_lo:Float64}}) / {{x_step:Float64}}) AS Int32) AS x_bin,
      CAST(floor((({ax_y_expr}) - {{y_lo:Float64}}) / {{y_step:Float64}}) AS Int32) AS y_bin,
      ({{x_lo:Float64}} + x_bin*{{x_step:Float64}})       AS x_lower_incl,
      ({{x_lo:Float64}} + (x_bin+1)*{{x_step:Float64}})   AS x_upper_excl,
      ({{y_lo:Float64}} + y_bin*{{y_step:Float64}})       AS y_lower_incl,
      ({{y_lo:Float64}} + (y_bin+1)*{{y_step:Float64}})   AS y_upper_excl,
      duration_seconds
    FROM {TABLE}
    WHERE client_id   = {{client_id:UInt64}}
      AND node_level  = CAST({{lvl:String}} AS Enum8('client'=0,'asset'=1,'container'=2,'rack'=3,'module'=4))
      AND node_sk    IN {{node_sks:Array(UInt64)}}
      AND toDate(event_hour_utc) BETWEEN {{start:Date}} AND {{end:Date}}
      AND ({ax_x_expr}) >= {{x_lo:Float64}} AND ({ax_x_expr}) < {{x_hi:Float64}}
      AND ({ax_y_expr}) >= {{y_lo:Float64}} AND ({ax_y_expr}) < {{y_hi:Float64}}
  )
SELECT
  x_bin, y_bin,
  any(x_lower_incl) AS x_lower_incl, any(x_upper_excl) AS x_upper_excl,
  any(y_lower_incl) AS y_lower_incl, any(y_upper_excl) AS y_upper_excl,
  sum(duration_seconds) AS time_spent_sec,
  if(t.total_sec=0, 0, 100.0 * sum(duration_seconds) / t.total_sec) AS pct
FROM data
CROSS JOIN totals AS t
GROUP BY x_bin, y_bin, t.total_sec
ORDER BY x_bin, y_bin
"""

def build_sql_3d(ax_x_expr: str, ax_y_expr: str, ax_z_expr: str) -> str:
    return f"""
WITH
  totals AS
  (
    SELECT sum(duration_seconds) AS total_sec
    FROM {TABLE}
    WHERE client_id   = {{client_id:UInt64}}
      AND node_level  = CAST({{lvl:String}} AS Enum8('client'=0,'asset'=1,'container'=2,'rack'=3,'module'=4))
      AND node_sk    IN {{node_sks:Array(UInt64)}}
      AND toDate(event_hour_utc) BETWEEN {{start:Date}} AND {{end:Date}}
      AND ({ax_x_expr}) >= {{x_lo:Float64}} AND ({ax_x_expr}) < {{x_hi:Float64}}
      AND ({ax_y_expr}) >= {{y_lo:Float64}} AND ({ax_y_expr}) < {{y_hi:Float64}}
      AND ({ax_z_expr}) >= {{z_lo:Float64}} AND ({ax_z_expr}) < {{z_hi:Float64}}
  ),
  data AS
  (
    SELECT
      CAST(floor((({ax_x_expr}) - {{x_lo:Float64}}) / {{x_step:Float64}}) AS Int32) AS x_bin,
      CAST(floor((({ax_y_expr}) - {{y_lo:Float64}}) / {{y_step:Float64}}) AS Int32) AS y_bin,
      CAST(floor((({ax_z_expr}) - {{z_lo:Float64}}) / {{z_step:Float64}}) AS Int32) AS z_bin,
      ({{x_lo:Float64}} + x_bin*{{x_step:Float64}})       AS x_lower_incl,
      ({{x_lo:Float64}} + (x_bin+1)*{{x_step:Float64}})   AS x_upper_excl,
      ({{y_lo:Float64}} + y_bin*{{y_step:Float64}})       AS y_lower_incl,
      ({{y_lo:Float64}} + (y_bin+1)*{{y_step:Float64}})   AS y_upper_excl,
      ({{z_lo:Float64}} + z_bin*{{z_step:Float64}})       AS z_lower_incl,
      ({{z_lo:Float64}} + (z_bin+1)*{{z_step:Float64}})   AS z_upper_excl,
      duration_seconds
    FROM {TABLE}
    WHERE client_id   = {{client_id:UInt64}}
      AND node_level  = CAST({{lvl:String}} AS Enum8('client'=0,'asset'=1,'container'=2,'rack'=3,'module'=4))
      AND node_sk    IN {{node_sks:Array(UInt64)}}
      AND toDate(event_hour_utc) BETWEEN {{start:Date}} AND {{end:Date}}
      AND ({ax_x_expr}) >= {{x_lo:Float64}} AND ({ax_x_expr}) < {{x_hi:Float64}}
      AND ({ax_y_expr}) >= {{y_lo:Float64}} AND ({ax_y_expr}) < {{y_hi:Float64}}
      AND ({ax_z_expr}) >= {{z_lo:Float64}} AND ({ax_z_expr}) < {{z_hi:Float64}}
  )
SELECT
  x_bin, y_bin, z_bin,
  any(x_lower_incl) AS x_lower_incl, any(x_upper_excl) AS x_upper_excl,
  any(y_lower_incl) AS y_lower_incl, any(y_upper_excl) AS y_upper_excl,
  any(z_lower_incl) AS z_lower_incl, any(z_upper_excl) AS z_upper_excl,
  sum(duration_seconds) AS time_spent_sec,
  if(t.total_sec=0, 0, 100.0 * sum(duration_seconds) / t.total_sec) AS pct
FROM data
CROSS JOIN totals AS t
GROUP BY x_bin, y_bin, z_bin, t.total_sec
ORDER BY x_bin, y_bin, z_bin
"""
def sampled_ticks(labels: list[str], k: int):
    if not labels:
        return [], []
    step = max(1, len(labels)//k)
    idx = list(range(0, len(labels), step))
    return idx, [labels[i] for i in idx]

def fmt_label(lo, hi, unit, step):
    return f"[{lo:.2f};{hi:.2f}] {unit}" if step < 1 else f"[{int(lo)};{int(hi)}] {unit}"

st.title("Heatmap Exploration")

clients = fetch_clients()
if not clients:
    st.error("Aucun client dans intermediate_event_hour.")
    st.stop()

client_names = [r[1] for r in clients]
client_ids   = [r[0] for r in clients]
ci = st.sidebar.selectbox("Client", options=range(len(clients)), format_func=lambda i: client_names[i])
client_id = int(client_ids[ci])

dmin, dmax = fetch_date_range(client_id)
levels = fetch_levels(client_id)

start, end = st.sidebar.date_input("Période", (dmin, dmax), min_value=dmin, max_value=dmax, format="YYYY-MM-DD")
level = st.sidebar.selectbox("Niveau", levels, index=min(1, len(levels)-1))

nodes = fetch_nodes(client_id, level)
if not nodes:
    st.warning("Aucun nœud pour ce niveau.")
    st.stop()
node_opts = [f"{n['node_id']} (sk={n['node_sk']})" for n in nodes]
sel_nodes = st.sidebar.multiselect("Nœuds", node_opts, default=node_opts[: min(20, len(node_opts))])
sel_node_sks = [int(x.split("sk=")[-1].rstrip(")")) for x in sel_nodes]

st.sidebar.markdown("---")
mode = st.sidebar.radio("Mode", ["2D", "3D"], horizontal=True)

ax_x_key = st.sidebar.selectbox("Axe X", list(AXES.keys()), index=0)
ax_y_key = st.sidebar.selectbox("Axe Y", list(AXES.keys()), index=1 if len(AXES)>1 else 0)
ax_z_key = None
if mode == "3D":
    z_choices = [k for k in AXES.keys() if k not in [ax_x_key, ax_y_key]]
    if not z_choices:
        z_choices = list(AXES.keys())
    ax_z_key = st.sidebar.selectbox("Axe Z", z_choices, index=0)

st.sidebar.markdown("---")
st.sidebar.subheader("Grille")
use_fixed_x = st.sidebar.checkbox("Grille fixe X", value=True)
use_fixed_y = st.sidebar.checkbox("Grille fixe Y", value=True)
use_fixed_z = False
if mode == "3D":
    use_fixed_z = st.sidebar.checkbox("Grille fixe Z", value=True)

def axis_inputs(axis_key, fixed, prefix):
    meta = AXES[axis_key]
    if fixed:
        lo = st.sidebar.number_input(f"{prefix} min ({meta['unit']})", value=float(meta["lo"]), disabled=True)
        hi = st.sidebar.number_input(f"{prefix} max ({meta['unit']})", value=float(meta["hi"]), disabled=True)
        step = st.sidebar.number_input(f"{prefix} pas ({meta['unit']})", value=float(meta["step"]), min_value=0.0001, disabled=True)
        # Valeurs forcées
        lo, hi, step = meta["lo"], meta["hi"], meta["step"]
    else:
        lo = st.sidebar.number_input(f"{prefix} min ({meta['unit']})", value=float(meta["lo"]))
        hi = st.sidebar.number_input(f"{prefix} max ({meta['unit']})", value=float(meta["hi"]))
        step = st.sidebar.number_input(f"{prefix} pas ({meta['unit']})", value=float(meta["step"]), min_value=0.0001)
    return float(lo), float(hi), float(step), meta["unit"]

x_lo, x_hi, x_step, unit_x = axis_inputs(ax_x_key, use_fixed_x, "X")
y_lo, y_hi, y_step, unit_y = axis_inputs(ax_y_key, use_fixed_y, "Y")
z_lo = z_hi = z_step = unit_z = None
if mode == "3D":
    z_lo, z_hi, z_step, unit_z = axis_inputs(ax_z_key, use_fixed_z, "Z")

palette = st.sidebar.selectbox("Palette", ["Cividis","Inferno","Magma","Plasma","Viridis","Turbo"], index=0)

st.sidebar.markdown("### Sélection")
cA, cB = st.sidebar.columns(2)
cA.metric("Nœuds", f"{len(sel_node_sks)}")
nb_jours = (end - start).days + 1
cB.metric("Jours", f"{nb_jours}")


t0 = time.perf_counter()
if mode == "2D":
    ax_x_expr = AXES[ax_x_key]["expr"]
    ax_y_expr = AXES[ax_y_key]["expr"]
    sql = build_sql_2d(ax_x_expr, ax_y_expr)
    params = {
        "client_id": int(client_id),
        "lvl": level,
        "node_sks": [int(x) for x in sel_node_sks],
        "start": start, "end": end,
        "x_lo": x_lo, "x_hi": x_hi, "x_step": x_step,
        "y_lo": y_lo, "y_hi": y_hi, "y_step": y_step,
    }
    rows = ch().query(sql, parameters=params).result_rows
    cols = ["x_bin","y_bin","x_lower_incl","x_upper_excl","y_lower_incl","y_upper_excl","time_spent_sec","pct"]
    df = pd.DataFrame(rows, columns=cols)
else:
    ax_x_expr = AXES[ax_x_key]["expr"]
    ax_y_expr = AXES[ax_y_key]["expr"]
    ax_z_expr = AXES[ax_z_key]["expr"]
    sql = build_sql_3d(ax_x_expr, ax_y_expr, ax_z_expr)
    params = {
        "client_id": int(client_id),
        "lvl": level,
        "node_sks": [int(x) for x in sel_node_sks],
        "start": start, "end": end,
        "x_lo": x_lo, "x_hi": x_hi, "x_step": x_step,
        "y_lo": y_lo, "y_hi": y_hi, "y_step": y_step,
        "z_lo": z_lo, "z_hi": z_hi, "z_step": z_step,
    }
    rows = ch().query(sql, parameters=params).result_rows
    cols = ["x_bin","y_bin","z_bin","x_lower_incl","x_upper_excl","y_lower_incl","y_upper_excl",
            "z_lower_incl","z_upper_excl","time_spent_sec","pct"]
    df = pd.DataFrame(rows, columns=cols)
t1 = time.perf_counter()
query_ms = round((t1 - t0) * 1000.0, 2)

if df.empty:
    st.warning("Aucune donnée")
    st.stop()

max_pct = float(df["pct"].max()) if "pct" in df.columns else 0.0
m1, m2 = st.columns(2)
m1.metric("Durée d'exécution de la requête de la sélection (ms)", f"{query_ms:.2f}")
m2.metric("Maximum en pourcentage de la sélection", f"{max_pct:.2f}")

if mode == "2D":
    df["x_label"] = df.apply(lambda r: fmt_label(r["x_lower_incl"], r["x_upper_excl"], unit_x, x_step), axis=1)
    df["y_label"] = df.apply(lambda r: fmt_label(r["y_lower_incl"], r["y_upper_excl"], unit_y, y_step), axis=1)

    x_labels = sorted(df["x_label"].unique(), key=lambda s: float(s.split(';')[0].split('[')[1]))
    y_labels = sorted(df["y_label"].unique(), key=lambda s: float(s.split(';')[0].split('[')[1]))

    mat = (df.pivot(index="y_label", columns="x_label", values="pct")
             .reindex(index=y_labels, columns=x_labels)
             .fillna(0.0)
             .values)

    cap = float(np.percentile(mat[mat > 0], 95)) if (mat > 0).any() else 1.0
    z_show = mat.astype(float); z_show[mat == 0] = np.nan

    mask_txt = ~np.isnan(z_show) & (z_show >= 1.0)
    z_text = np.where(mask_txt, np.char.mod('%.1f', z_show), '')

    x_tickvals, x_ticktext = sampled_ticks(x_labels, 16)
    y_tickvals, y_ticktext = sampled_ticks(y_labels, 20)

    fig = go.Figure(
        data=go.Heatmap(
            z=z_show,
            zmin=0, zmax=cap,
            x=list(range(len(x_labels))),
            y=list(range(len(y_labels))),
            colorscale=palette,
            xgap=1, ygap=1,
            colorbar=dict(title="time spent %", thickness=12),
            hovertemplate=("X: %{customdata[0]}<br>"
                           "Y: %{customdata[1]}<br>"
                           "%: %{z:.1f}<extra></extra>"),
            customdata=np.dstack([
                np.tile(np.array(x_labels), (len(y_labels), 1)),
                np.tile(np.array(y_labels).reshape(-1,1), (1, len(x_labels)))
            ]),
            text=z_text, texttemplate="%{text}", textfont=dict(size=9, color="black")
        )
    )
    fig.update_layout(
        template="plotly_white",
        paper_bgcolor="#f6f7fb", plot_bgcolor="#f6fbfa",
        title="Heatmap Migration",
        margin=dict(l=60, r=20, t=60, b=60),
        height=700
    )
    fig.update_xaxes(tickmode='array', tickvals=x_tickvals, ticktext=x_ticktext, tickangle=40)
    fig.update_yaxes(tickmode='array', tickvals=y_tickvals, ticktext=y_ticktext)

else:
    cx = (df["x_lower_incl"] + df["x_upper_excl"]) / 2.0
    cy = (df["y_lower_incl"] + df["y_upper_excl"]) / 2.0
    cz = (df["z_lower_incl"] + df["z_upper_excl"]) / 2.0

    show = df.copy()
    show["cx"], show["cy"], show["cz"] = cx, cy, cz
    show = show[show["pct"] > 0]

    if show.empty:
        st.info("Bin Management")
        st.stop()

    cap = float(np.percentile(show["pct"], 95)) if (show["pct"] > 0).any() else 1.0
    marker_size = 6 
    fig = go.Figure(
        data=go.Scatter3d(
            x=show["cx"], y=show["cy"], z=show["cz"],
            mode="markers",
            marker=dict(
                size=marker_size,
                color=show["pct"],
                cmin=0, cmax=cap,
                colorscale=palette,
                colorbar=dict(title="time spent %")
            ),
            hovertemplate=(f"{ax_x_key}: "+"%{x:.2f}"+f" {unit_x}<br>"
                           f"{ax_y_key}: "+"%{y:.2f}"+f" {unit_y}<br>"
                           f"{ax_z_key}: "+"%{z:.2f}"+f" {unit_z}<br>"
                           "%: %{marker.color:.2f}<extra></extra>")
        )
    )
    fig.update_layout(
        template="plotly_white",
        scene=dict(
            xaxis_title=f"{ax_x_key}",
            yaxis_title=f"{ax_y_key}",
            zaxis_title=f"{ax_z_key}",
        ),
        paper_bgcolor="#f6f7fb", plot_bgcolor="#f6fbfa",
        title="Heatmap Migration",
        margin=dict(l=0, r=0, t=60, b=0),
        height=750
    )

left, mid, right = st.columns([1, 6, 1])
with mid:
    st.plotly_chart(fig, use_container_width=True, config={"displaylogo": False})
