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
CH_DB   = os.getenv("CH_DB",   "neot")
TABLE  = f"{CH_DB}.mart_rest_day"  
st.set_page_config(page_title="Heatmap — Rest Conditions", layout="wide")
_CH_CLIENT = None

def ch():
    global _CH_CLIENT
    if _CH_CLIENT is None:
        _CH_CLIENT = clickhouse_connect.get_client(
            host=CH_HOST, port=CH_PORT, username=CH_USER, password=CH_PASS, database=CH_DB
        )
    return _CH_CLIENT

SQL_FETCH_CLIENTS = f"""
SELECT client_id, anyLast(client_name) AS client_name
FROM {TABLE}
GROUP BY client_id
ORDER BY client_name
"""

SQL_FETCH_LEVELS = f"""
SELECT DISTINCT toString(node_level) AS node_level
FROM {TABLE}
WHERE client_id = {{client_id:UInt64}}
  AND toString(node_level) IN ('asset','container','rack','module')
ORDER BY node_level
"""

SQL_FETCH_DATE_RANGE = f"""
SELECT min(date_utc) AS min_d, max(date_utc) AS max_d
FROM {TABLE}
WHERE client_id = {{client_id:UInt64}}
"""

SQL_FETCH_NODES = f"""
SELECT
  toUInt64(node_sk)  AS node_sk,
  anyLast(node_id)   AS node_id,
  toUInt64(asset_sk) AS asset_sk
FROM {TABLE}
WHERE client_id = {{client_id:UInt64}}
  AND toString(node_level) = {{lvl:String}}
GROUP BY node_sk, asset_sk
ORDER BY node_id
"""

SQL_HEATMAP_SINGLE_SCAN = f"""
WITH base AS (
  SELECT
    x_code, y_code,
    x_label, x_lower_incl, x_upper_excl,
    y_label, y_lower_incl, y_upper_excl,
    time_spent_sec
  FROM {TABLE}
  PREWHERE
    client_id = {{client_id:UInt64}}
    AND date_utc BETWEEN {{start:Date}} AND {{end:Date}}
    AND toString(node_level) = {{lvl:String}}
    AND __NODE_PRED__
),
agg AS (
  SELECT
    x_code, y_code,
    anyLast(x_label)      AS x_label,
    anyLast(x_lower_incl) AS x_lower_incl,
    anyLast(x_upper_excl) AS x_upper_excl,
    anyLast(y_label)      AS y_label,
    anyLast(y_lower_incl) AS y_lower_incl,
    anyLast(y_upper_excl) AS y_upper_excl,
    sum(time_spent_sec)   AS sec
  FROM base
  GROUP BY x_code, y_code
)
SELECT
  x_code, y_code,
  x_label, y_label,
  x_lower_incl, x_upper_excl,
  y_lower_incl, y_upper_excl,
  sec AS time_spent_sec,
  if(tot = 0, 0, 100.0 * sec / tot) AS pct
FROM (
  SELECT
    *, sum(sec) OVER () AS tot
  FROM agg
)
ORDER BY x_code, y_code
"""

def timed(fn, *args, **kwargs):
    t0 = time.perf_counter()
    out = fn(*args, **kwargs)
    return out, (time.perf_counter() - t0) * 1000.0  

def fetch_clients():
    return ch().query(SQL_FETCH_CLIENTS).result_rows

def fetch_date_range(client_id: int):
    r = ch().query(SQL_FETCH_DATE_RANGE, parameters={'client_id': int(client_id)}).first_row
    return (r[0], r[1])

def fetch_levels(client_id: int):
    rows = ch().query(SQL_FETCH_LEVELS, parameters={'client_id': int(client_id)}).result_rows
    order = ['asset','container','rack','module']
    lvls = [r[0] for r in rows]
    return [l for l in order if l in lvls]

def fetch_nodes(client_id: int, node_level: str):
    rows = ch().query(SQL_FETCH_NODES, parameters={'client_id': int(client_id), 'lvl': node_level}).result_rows
    return [{'node_sk': int(r[0]), 'node_id': r[1], 'asset_sk': int(r[2])} for r in rows]

def heatmap_df(client_id: int, node_level: str, node_sks: list[int], start: date, end: date) -> pd.DataFrame:
    params = {
        'client_id': int(client_id),
        'lvl': node_level,
        'start': start,
        'end': end,
    }
    if node_level in ("asset","container","rack","module") and node_sks:
        params['mods'] = [int(x) for x in node_sks]
        node_pred_sql = "node_sk IN {mods:Array(UInt64)}"
    else:
        node_pred_sql = "1"

    sql = SQL_HEATMAP_SINGLE_SCAN.replace("__NODE_PRED__", node_pred_sql)
    res = ch().query(sql, parameters=params)

    cols = ["x_code","y_code","x_label","y_label",
            "x_lower_incl","x_upper_excl","y_lower_incl","y_upper_excl",
            "time_spent_sec","pct"]
    return pd.DataFrame(res.result_rows, columns=cols)

def detect_step(lo: pd.Series, hi: pd.Series, fallback: float = 1.0) -> float:
    w = (hi - lo).round(6)
    return float(w.mode().iloc[0]) if not w.mode().empty else float(fallback)

def bounds_from_df(df: pd.DataFrame, x_fallback=(-20.0, 60.0), y_fallback=(0.0, 100.0)):
    try:
        x_min = float(np.floor(df["x_lower_incl"].min()))
        x_max = float(np.ceil(df["x_upper_excl"].max()))
        y_min = float(np.floor(df["y_lower_incl"].min()))
        y_max = float(np.ceil(df["y_upper_excl"].max()))
        if not np.isfinite([x_min, x_max, y_min, y_max]).all(): raise ValueError
        if x_min >= x_max or y_min >= y_max: raise ValueError
        return x_min, x_max, y_min, y_max
    except Exception:
        return x_fallback[0], x_fallback[1], y_fallback[0], y_fallback[1]

def to_fixed_grid(df: pd.DataFrame, x_min=0.0, x_max=60.0, y_min=0.0, y_max=100.0):
    if df.empty:
        return np.zeros((0,0)), [], [], 1.0, 1.0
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
    return mat, x_bins, y_bins, sx, sy

def sampled_ticks(labels: list[str], k: int):
    if not labels:
        return [], []
    step = max(1, len(labels)//k)
    idx = list(range(0, len(labels), step))
    return idx, [labels[i] for i in idx]


st.title("Heatmap — Rest Conditions")

clients = fetch_clients()
if not clients:
    st.stop()

client_names = [c[1] for c in clients]
client_ids   = [c[0] for c in clients]
ci = st.sidebar.selectbox("Client", options=range(len(clients)), format_func=lambda i: client_names[i])
client_id = int(client_ids[ci])

dmin, dmax = fetch_date_range(client_id)
levels = fetch_levels(client_id)
if not levels:
    st.stop()

default_idx = min(3, max(0, len(levels)-1))
start, end = st.sidebar.date_input("Période", (dmin, dmax), min_value=dmin, max_value=dmax, format="YYYY-MM-DD")
level = st.sidebar.selectbox("Niveau", levels, index=default_idx)

nodes = fetch_nodes(client_id, level)
node_opts = [f"{n['node_id']} (sk={n['node_sk']})" for n in nodes]
default_sel = [node_opts[0]] if node_opts else []
sel_nodes = st.sidebar.multiselect("Nœuds", node_opts, default=default_sel)
sel_node_sks = [int(x.split("sk=")[-1].rstrip(")")) for x in sel_nodes]

if level == "asset" and len(sel_node_sks) > 1:
    sel_node_sks = sel_node_sks[:1]
elif level in ("container","rack","module") and sel_node_sks:
    df_nodes = pd.DataFrame(nodes)
    if not df_nodes.empty:
        asset_by_sk = {int(r["node_sk"]): int(r["asset_sk"]) for _, r in df_nodes.iterrows()}
        chosen_assets = [asset_by_sk.get(sk) for sk in sel_node_sks]
        chosen_assets = [a for a in chosen_assets if a is not None]
        if len(set(chosen_assets)) > 1:
            keep_asset = chosen_assets[0]
            sel_node_sks = [sk for sk in sel_node_sks if asset_by_sk.get(sk) == keep_asset]

palette = st.sidebar.selectbox("Palette", ["Cividis","Inferno","Magma","Plasma","Viridis","Turbo"], index=0)

st.sidebar.markdown("### Sélection")
colA, colB = st.sidebar.columns(2)
colA.metric("Nœuds", f"{len(sel_node_sks)}")
colB.metric("Jours", f"{(end - start).days + 1}")

(df, e2e_ms) = timed(heatmap_df, client_id, level, sel_node_sks, start, end)
if df.empty:
    st.warning("Aucune donnée pour cette sélection.")
    st.stop()
st.markdown(f"**Réponse requêtage :** {e2e_ms:.2f} ms (~{e2e_ms/1000.0:.3f} s)")

x_min, x_max, y_min, y_max = bounds_from_df(df, x_fallback=(-20.0, 60.0), y_fallback=(0.0, 100.0))
mat, x_bins, y_bins, sx, sy = to_fixed_grid(df, x_min=x_min, x_max=x_max, y_min=y_min, y_max=y_max)

max_pct = float(df["pct"].max()) if "pct" in df.columns else 0.0
label_bin = (lambda lo, hi, s: (f"[{lo:.2f};{hi:.2f}]" if s < 1 else f"[{int(lo)};{int(hi)}]"))
row_max = df.loc[df["pct"].idxmax()]
x_bin_max = label_bin(row_max["x_lower_incl"], row_max["x_upper_excl"], sx)
y_bin_max = label_bin(row_max["y_lower_incl"], row_max["y_upper_excl"], sy)
xi = x_bins.index(x_bin_max) if x_bin_max in x_bins else None
yi = y_bins.index(y_bin_max) if y_bin_max in y_bins else None
help_txt = (f"Tuile maximale : {max_pct:.2f} % | "
            f"X {x_bin_max} | Y {y_bin_max}")
st.metric("Cellule la plus fréquente", f"{max_pct:.2f} %", help=help_txt)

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
if xi is not None and yi is not None:
    fig.add_shape(
        type="rect",
        x0=xi-0.5, x1=xi+0.5, y0=yi-0.5, y1=yi+0.5,
        line=dict(color="green", width=3),
        fillcolor="rgba(0,0,0,0)",
        layer="above"
    )

fig.update_layout(
    template="plotly_white",
    paper_bgcolor="#f6f7fb", plot_bgcolor="#f6fbfa",
    title=f"Rest Conditions — {level}",
    margin=dict(l=60, r=20, t=60, b=60),
    height=700
)
fig.update_xaxes(tickmode='array', tickvals=x_tickvals, ticktext=x_ticktext, tickangle=40)
fig.update_yaxes(tickmode='array', tickvals=y_tickvals, ticktext=y_ticktext)

st.plotly_chart(fig, use_container_width=True, config={"displaylogo": False})

csv_bytes = pd.DataFrame(mat, index=y_bins, columns=x_bins).to_csv(index=True).encode()
st.download_button("Export CSV", data=csv_bytes, file_name="rest_heatmap_grid.csv", mime="text/csv")

with st.expander("Requête SQL"):
    st.code(SQL_HEATMAP_SINGLE_SCAN.replace("__NODE_PRED__", "[node_pred]").strip(), language="sql")