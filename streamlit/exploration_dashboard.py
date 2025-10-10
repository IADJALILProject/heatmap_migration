import os, math, time
import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
import clickhouse_connect

CH_HOST = os.getenv("CH_HOST", "localhost")
CH_PORT = int(os.getenv("CH_PORT", "8123"))
CH_USER = os.getenv("CH_USER", "app")
CH_PASS = os.getenv("CH_PASS", "app123")
CH_DB   = os.getenv("CH_DB",   "neot") 

FACT_TABLE = f"{CH_DB}.intermediate_event_hour"
DIM_TABLE  = f"{CH_DB}.dim_node"

LVL_COL = {
    "asset":     "asset_sk",
    "container": "container_sk",
    "rack":      "rack_sk",
    "module":    "module_sk",
}


TXT = {
    "page_title": "Heatmap ClickHouse — Exploration",
    "sidebar_title": "Filtres d’analyse",
    "period": "Période d’étude",
    "level": "Niveau d’agrégation",
    "nodes": "Sélection des nœuds",
    "palette": "Palette de couleurs",
    "cap": "Échelle de couleurs (zmax, %)",
    "band": "Bande de température (°C)",
    "lock": "Fixer la graduation",
    "x_axis": "Axe X",
    "y_axis": "Axe Y",
    "x_step": "Pas X",
    "y_step": "Pas Y",
    "need_node": "Choisis au moins un nœud",
    "export_csv": "Export CSV",
    "no_data": "Aucune donnée pour cette sélection.",
    "resp": "Réponse requêtage"
}

_CH_CLIENT = None
def ch():
    global _CH_CLIENT
    if _CH_CLIENT is None:
        _CH_CLIENT = clickhouse_connect.get_client(
            host=CH_HOST, port=CH_PORT, username=CH_USER, password=CH_PASS, database=CH_DB
        )
    return _CH_CLIENT

def qdf(sql: str, params: dict | None = None) -> pd.DataFrame:
    res = ch().query(sql, parameters=params or {})
    return pd.DataFrame(res.result_rows, columns=res.column_names)

def timed(fn, *args, **kwargs):
    t0 = time.perf_counter()
    out = fn(*args, **kwargs)
    return out, (time.perf_counter() - t0) * 1000.0 

def build_edges(meta: dict, step: float | None = None):
    mn, mx, s = float(meta["min_val"]), float(meta["max_val"]), (step or float(meta["default_step"]))
    if mx < mn:
        mx, mn = mn, mx
    n = max(1, int(math.ceil((mx - mn) / s)))
    e = np.array([mn + i * s for i in range(n)], float)
    eu = e + s
    c = (e + eu) / 2.0
    return e, eu, c

def text_grid(xe, xeu, ye, yeu, z, ux, uy, dx=2, dy=2):
    return [
        [
            f"x : [{xe[xi]:.{dx}f}, {xeu[xi]:.{dx}f}] {ux}<br>"
            f"y : [{ye[yi]:.{dy}f}, {yeu[yi]:.{dy}f}] {uy}<br>"
            f"Part du temps : {z[yi, xi]:.2f} %"
            for xi in range(z.shape[1])
        ]
        for yi in range(z.shape[0])
    ]

def make_heatmap(xc, yc, z, x_label, y_label, colorscale, cap, band=None, text=None, highlight=None):
    hm = go.Heatmap(
        x=xc, y=yc, z=z, zmin=0, zmax=cap, colorscale=colorscale,
        colorbar=dict(title="Time Spent"),
        text=text, hovertemplate="%{text}<extra></extra>" if text is not None else None,
    )
    fig = go.Figure(hm)
    fig.update_layout(template="plotly_dark", margin=dict(l=70, r=40, t=10, b=40),
                      xaxis_title=x_label, yaxis_title=y_label)
    if band and len(yc):
        x0, x1 = band
        fig.add_shape(type="rect", x0=x0, x1=x1, y0=float(min(yc)), y1=float(max(yc)),
                      line=dict(color="green", width=2), fillcolor="rgba(0,0,0,0)")
    if highlight:
        x0, x1, y0, y1 = highlight
        fig.add_shape(type="rect", x0=x0, x1=x1, y0=y0, y1=y1,
                      line=dict(color="orange", width=3), fillcolor="rgba(0,0,0,0)")
    return fig

def apply_ticks(fig, x_axis_id, y_axis_id, lock: bool):
    if not lock: return
    fig.update_xaxes(tickmode="linear", dtick=5 if x_axis_id in ("BATTERY_TEMPERATURE","BATTERY_SOC") else 10)
    fig.update_yaxes(tickmode="linear", dtick=5 if y_axis_id in ("BATTERY_TEMPERATURE","BATTERY_SOC") else 10)

def grid_from_df(df, xe, xeu, ye, yeu, y_abs=False, y_pct=False):
    cols, rows = len(xe), len(ye)
    z = np.zeros((rows, cols))
    if not df.empty:
        for _, r in df.iterrows():
            xi, yi = int(r["x_code"]), int(r["y_code"])
            if 0 <= xi < cols and 0 <= yi < rows:
                z[yi, xi] = float(r["pct"]) if pd.notna(r["pct"]) else 0.0
    yed, yeud = ye.copy(), yeu.copy()
    if y_pct:
        yed *= 100.0; yeud *= 100.0
    if y_abs:
        yed = np.abs(yed)[::-1]; yeud = np.abs(yeud)[::-1]; z = z[::-1, :]
    xc, yc = (xe + xeu) / 2.0, (yed + yeud) / 2.0
    return xc, yc, z, yed, yeud

def max_cell(z, xe, xeu, yed, yeud, ux, uy):
    if z.size == 0: return None, None, None
    yi, xi = np.unravel_index(np.argmax(z), z.shape)
    pct = float(z[yi, xi])
    highlight = (float(xe[xi]), float(xeu[xi]), float(yed[yi]), float(yeud[yi]))
    label = (f"Tuile maximale : {pct:.2f} % | "
             f"x [{highlight[0]:.2f}, {highlight[1]:.2f}] {ux}, "
             f"y [{highlight[2]:.2f}, {highlight[3]:.2f}] {uy}")
    return label, highlight, pct


def date_bounds():
    sql = f"""
      SELECT toDate(min(event_hour_utc)) AS dmin,
             toDate(max(event_hour_utc)) AS dmax
      FROM {FACT_TABLE}
    """
    df = qdf(sql)
    return df.loc[0, "dmin"], df.loc[0, "dmax"]

def axes_meta():
    sql = f"""
      SELECT
        toFloat64(min(battery_temperature)) AS t_min,
        toFloat64(max(battery_temperature)) AS t_max,
        toFloat64(min(battery_soc)) AS soc_min,
        toFloat64(max(battery_soc)) AS soc_max,
        toFloat64(max(greatest(battery_current, 0))) AS cur_pos_max,
        toFloat64(min(least(battery_current, 0))) AS cur_neg_min
      FROM {FACT_TABLE}
    """
    r = qdf(sql).iloc[0]
    def row(lbl, unit, mn, mx, step, decimals):
        mn = float(mn) if mn is not None else 0.0
        mx = float(mx) if mx is not None else 1.0
        if mx < mn: mx, mn = mn, mx
        return {"label": lbl, "unit": unit, "min_val": mn, "max_val": mx, "default_step": step, "decimals": decimals}
    return {
        "BATTERY_TEMPERATURE":      row("Température", "°C", r["t_min"],      r["t_max"],      1.0, 0),
        "BATTERY_SOC":              row("SOC",        "",   r["soc_min"],    r["soc_max"],    0.02, 2),
        "BATTERY_CURRENT_POSITIVE": row("Courant Charge", "A", 0.0,           r["cur_pos_max"], 5.0, 0),
        "BATTERY_CURRENT_NEGATIVE": row("Courant Décharge", "A", r["cur_neg_min"], 0.0,        5.0, 0),
    }

def node_choices(level: str):
    if level not in ("asset","container","rack","module"):
        return []
    sql = f"""
      SELECT
        toUInt64(
          multiIf(
            {{lvl:String}}='asset',     asset_sk,
            {{lvl:String}}='container', container_sk,
            {{lvl:String}}='rack',      rack_sk,
                                       module_sk
          )
        ) AS sk,
        id AS label,
        toUInt64(asset_sk) AS asset_sk
      FROM {DIM_TABLE}
      WHERE level = {{lvl:String}} AND sk != 0
      ORDER BY label
    """
    df = qdf(sql, {"lvl": level})
    out = []
    for _, row in df.iterrows():
        try:
            out.append({"label": str(row["label"]), "sk": int(row["sk"]), "asset_sk": int(row["asset_sk"])})
        except Exception:
            continue
    return out

def exploration_grid(x_axis, y_axis,
                     xmin, xmax, xs,
                     ymin, ymax, ys,
                     d1, d2, sel_node_sks, level):
    col = LVL_COL.get(level, "module_sk")
    sql = f"""
    WITH
      toFloat64({{xmin:Float64}}) AS x_min,
      toFloat64({{xmax:Float64}}) AS x_max,
      toUInt16(ceil( (x_max - x_min) / {{xs:Float64}} )) AS x_bins,
      toFloat64({{ymin:Float64}}) AS y_min,
      toFloat64({{ymax:Float64}}) AS y_max,
      toUInt16(ceil( (y_max - y_min) / {{ys:Float64}} )) AS y_bins,
      base AS (
        SELECT
          CASE
            WHEN {{xa:String}}='BATTERY_TEMPERATURE'       THEN toFloat64(f.battery_temperature)
            WHEN {{xa:String}}='BATTERY_CURRENT_POSITIVE'  THEN toFloat64(greatest(f.battery_current,0))
            WHEN {{xa:String}}='BATTERY_CURRENT_NEGATIVE'  THEN toFloat64(least(f.battery_current,0))
            ELSE toFloat64(f.battery_soc)
          END AS x_val,
          CASE
            WHEN {{ya:String}}='BATTERY_TEMPERATURE'       THEN toFloat64(f.battery_temperature)
            WHEN {{ya:String}}='BATTERY_CURRENT_POSITIVE'  THEN toFloat64(greatest(f.battery_current,0))
            WHEN {{ya:String}}='BATTERY_CURRENT_NEGATIVE'  THEN toFloat64(least(f.battery_current,0))
            ELSE toFloat64(f.battery_soc)
          END AS y_val,
          f.duration_seconds AS sec
        FROM {FACT_TABLE} AS f
        PREWHERE toDate(f.event_hour_utc) BETWEEN {{d1:Date}} AND {{d2:Date}}
          AND toUInt64(f.{col}) IN {{mods:Array(UInt64)}}
        WHERE isFinite(x_val) AND isFinite(y_val)
      )
    SELECT
      greatest(1, least(widthBucket(x_val, x_min, x_max, x_bins), x_bins)) - 1 AS x_code,
      greatest(1, least(widthBucket(y_val, y_min, y_max, y_bins), y_bins)) - 1 AS y_code,
      100.0 * sum(sec) / NULLIF(sum(sum(sec)) OVER (), 0) AS pct
    FROM base
    GROUP BY x_code, y_code
    ORDER BY x_code, y_code
    """
    return qdf(sql, {
        "xa": x_axis, "ya": y_axis,
        "xmin": float(xmin), "xmax": float(xmax), "xs": float(xs),
        "ymin": float(ymin), "ymax": float(ymax), "ys": float(ys),
        "d1": d1, "d2": d2, "mods": [int(x) for x in sel_node_sks]
    })

st.set_page_config(page_title=TXT["page_title"], layout="wide")
st.sidebar.markdown(f"### {TXT['sidebar_title']}")

dmin, dmax = date_bounds()
date_sel   = st.sidebar.date_input(TXT["period"], (dmin, dmax), min_value=dmin, max_value=dmax)
level      = st.sidebar.selectbox(TXT["level"], ["asset","container","rack","module"], index=0)
opts = node_choices(level) 
labels   = [o["label"] for o in opts]
by_label = {o["label"]: o for o in opts}
selected_labels = st.sidebar.multiselect(TXT["nodes"], labels, default=labels[:1] if labels else [])
selected_rows = [by_label[l] for l in selected_labels if l in by_label]

if level == "asset" and len(selected_rows) > 1:
    selected_rows = selected_rows[:1]
elif level in ("container","rack","module"):
    asset_set = {r["asset_sk"] for r in selected_rows}
    if len(asset_set) > 1:
        first_asset = selected_rows[0]["asset_sk"] if selected_rows else None
        kept = [r for r in selected_rows if r["asset_sk"] == first_asset]
        selected_rows = kept

selected = [r["sk"] for r in selected_rows]

palette    = st.sidebar.selectbox(TXT["palette"], ["Inferno","Turbo","Viridis","Cividis"], index=0)
color_cap  = st.sidebar.slider(TXT["cap"], 1, 100, 25)
temp_band  = st.sidebar.slider(TXT["band"], -10.0, 45.0, (18.0, 22.0))
lock_ticks = st.sidebar.checkbox(TXT["lock"], value=True)

meta = axes_meta()
axis_ids = ["BATTERY_TEMPERATURE","BATTERY_SOC","BATTERY_CURRENT_POSITIVE","BATTERY_CURRENT_NEGATIVE"]

c1, c2, _ = st.columns(3)
with c1: x_axis = st.selectbox(TXT["x_axis"], axis_ids, index=0)
with c2: y_axis = st.selectbox(TXT["y_axis"], axis_ids, index=1)

x_step = st.number_input(TXT["x_step"], value=float(meta[x_axis]["default_step"]),
                         min_value=0.0001, step=float(meta[x_axis]["default_step"]), format="%.4f")
y_step = st.number_input(TXT["y_step"], value=float(meta[y_axis]["default_step"]),
                         min_value=0.0001, step=float(meta[y_axis]["default_step"]), format="%.4f")

if not selected:
    st.info(TXT["need_node"])
else:
    d1, d2 = date_sel
    xmin, xmax = float(meta[x_axis]["min_val"]), float(meta[x_axis]["max_val"])
    ymin, ymax = float(meta[y_axis]["min_val"]), float(meta[y_axis]["max_val"])
    xs, ys     = float(x_step), float(y_step)

    with st.spinner("Calcul en cours..."):
        df, e2e_ms = timed(
            exploration_grid, x_axis, y_axis,
            xmin, xmax, xs, ymin, ymax, ys,
            d1, d2, selected, level
        )

    if df.empty:
        st.info(TXT["no_data"])
    else:
        xe, xeu, _ = build_edges(meta[x_axis], step=xs)
        ye, yeu, _ = build_edges(meta[y_axis], step=ys)
        y_is_pct = (y_axis == "BATTERY_SOC")
        y_is_neg = (y_axis == "BATTERY_CURRENT_NEGATIVE")
        xc, yc_tmp, z, yed_tmp, yeud_tmp = grid_from_df(df, xe, xeu, ye, yeu,
                                                        y_abs=y_is_neg, y_pct=y_is_pct)
        if y_is_neg:
            yed, yeud = -yed_tmp, -yeud_tmp
            yc = (yed + yeud) / 2.0
        else:
            yed, yeud, yc = yed_tmp, yeud_tmp, yc_tmp
        x_unit = meta[x_axis]["unit"] + (" (%)" if x_axis=="BATTERY_SOC" else "")
        y_unit = "%" if y_is_pct else meta[y_axis]["unit"]
        xed_disp = xe * (100.0 if x_axis == "BATTERY_SOC" else 1.0)
        xeu_disp = xeu * (100.0 if x_axis == "BATTERY_SOC" else 1.0)
        txt = text_grid(
            xed_disp, xeu_disp, yed, yeud, z,
            meta[x_axis]["unit"] if x_axis!="BATTERY_SOC" else "%",
            y_unit, dx=0 if x_axis=="BATTERY_SOC" else 2, dy=0 if y_is_pct else 2
        )
        label, highlight, pct = max_cell(
            z, xed_disp, xeu_disp, yed, yeud,
            meta[x_axis]["unit"] if x_axis!="BATTERY_SOC" else "%", y_unit
        )
        if label:
            st.metric("Cellule la plus fréquente", f"{pct:.2f} %", help=label)
        st.markdown(f"**{TXT['resp']} :** {e2e_ms:.2f} ms (~{e2e_ms/1000.0:.3f} s)")
        fig = make_heatmap(
            (xed_disp + xeu_disp)/2.0, yc, z,
            meta[x_axis]["label"] + (" (%)" if x_axis=="BATTERY_SOC" else ""),
            meta[y_axis]["label"] + (" (%)" if y_is_pct else ""),
            palette, color_cap, temp_band, txt, highlight
        )
        apply_ticks(fig, x_axis, y_axis, lock_ticks)
        st.plotly_chart(fig, use_container_width=True)
        st.download_button(TXT["export_csv"], df.to_csv(index=False).encode(), "exploration_grid.csv")
