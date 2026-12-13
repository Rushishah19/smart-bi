"""Preview a recommendation as a Plotly figure (same spec is exported for Power BI / Tableau)."""
from __future__ import annotations

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import plotly.io as pio

from .recommender import ChartRec

# One palette for the whole app (matches the Streamlit theme in .streamlit/config.toml)
PALETTE = ["#0D9488", "#6366F1", "#F59E0B", "#EC4899", "#0EA5E9", "#84CC16", "#8B5CF6", "#F97316"]
SEQUENTIAL = ["#F0FDFA", "#99F6E4", "#2DD4BF", "#0D9488", "#115E59"]
TEMPLATE = "smart_bi"

pio.templates[TEMPLATE] = go.layout.Template(layout=dict(
    colorway=PALETTE,
    font=dict(family="Inter, -apple-system, Segoe UI, sans-serif", size=13, color="#334155"),
    title=dict(font=dict(size=15, color="#0F172A"), x=0, xanchor="left"),
    paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
    xaxis=dict(showgrid=False, linecolor="#CBD5E1", ticks="", zeroline=False, title_font=dict(size=12)),
    yaxis=dict(gridcolor="#EEF2F6", linecolor="rgba(0,0,0,0)", zeroline=False, title_font=dict(size=12)),
    legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0, title_text=""),
    hoverlabel=dict(bgcolor="white", font_size=12, bordercolor="#E2E8F0"),
    coloraxis=dict(colorscale=SEQUENTIAL),
))


def _agg(df, keys, rec: ChartRec) -> pd.DataFrame:
    if rec.agg == "count" or rec.y is None:
        return df.groupby(keys, dropna=True).size().reset_index(name="Count")
    return df.groupby(keys, dropna=True)[rec.y].agg(rec.agg).reset_index()


def build(df: pd.DataFrame, rec: ChartRec, height: int = 360) -> go.Figure:
    y = rec.y if rec.y and rec.agg != "count" else "Count"

    if rec.chart == "kpi":
        val = df[rec.y].agg(rec.agg)
        fig = go.Figure(go.Indicator(mode="number", value=val, title={"text": rec.title}))
        fig.update_layout(height=180, template=TEMPLATE)
        return fig

    if rec.chart == "line":
        d = df.dropna(subset=[rec.x]).copy()
        d[rec.x] = d[rec.x].dt.to_period(rec.date_grain or "M").dt.start_time
        keys = [rec.x] + ([rec.color] if rec.color else [])
        fig = px.line(_agg(d, keys, rec), x=rec.x, y=y, color=rec.color, markers=True)
    elif rec.chart == "bar":
        g = _agg(df, [rec.x], rec).sort_values(y, ascending=True)
        fig = px.bar(g, x=y, y=rec.x, orientation="h")
    elif rec.chart == "stacked_bar":
        fig = px.bar(_agg(df, [rec.x, rec.color], rec), x=rec.x, y=y, color=rec.color)
    elif rec.chart == "donut":
        fig = px.pie(_agg(df, [rec.x], rec), names=rec.x, values=y, hole=0.5)
    elif rec.chart == "heatmap":
        pv = df.pivot_table(index=rec.y, columns=rec.x, values=rec.color, aggfunc="sum")
        fig = px.imshow(pv, text_auto=".2s", aspect="auto", color_continuous_scale=SEQUENTIAL)
    elif rec.chart == "scatter":
        fig = px.scatter(df, x=rec.x, y=rec.y, color=rec.color, trendline=None, opacity=0.7)
    elif rec.chart == "histogram":
        fig = px.histogram(df, x=rec.x, nbins=30)
    else:
        raise ValueError(rec.chart)

    fig.update_layout(template=TEMPLATE, title_text="", height=height, margin=dict(l=8, r=8, t=30, b=8),
                      bargap=0.25)
    if rec.chart in ("bar", "stacked_bar", "histogram"):
        fig.update_traces(marker_line_width=0)
    if rec.chart == "donut":
        fig.update_traces(textposition="inside", textinfo="percent", sort=False)
    if rec.chart == "line":
        fig.update_traces(line=dict(width=2.5), marker=dict(size=6))
    return fig
