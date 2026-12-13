"""Smart BI Builder — upload Excel/CSV → clean → score quality → scan → filter → findings → charts → export.

Run:  streamlit run app.py
"""
import hashlib
import io
import re
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from core import charts, cleaner, exporters, filters, insights, profiler, quality, recommender, warehouse

VERSION = "4.0"
REPO = "https://github.com/Rushishah19/smart-bi"
SAMPLE = Path(__file__).parent / "sample" / "messy_sales.xlsx"
ACCENT = charts.PALETTE[0]

st.set_page_config(page_title="Smart BI Builder", page_icon=":material/insights:", layout="wide")

st.markdown("""
<style>
.block-container {padding-top: 2.2rem; max-width: 1280px;}
.hero-kicker {color: #0D9488; font-weight: 600; font-size: .85rem; letter-spacing: .08em; text-transform: uppercase;}
.hero-title {font-size: 2.6rem; line-height: 1.15; font-weight: 700; margin: .3rem 0 .6rem 0; color: #0F172A;}
.hero-sub {font-size: 1.1rem; color: #475569; max-width: 720px;}
.step-card {border: 1px solid #E2E8F0; border-radius: 12px; padding: 18px 18px 16px; background: #F8FAFC; min-height: 210px;}
.step-card .num {color: #0D9488; font-weight: 700; font-size: .8rem; letter-spacing: .06em;}
.step-card .title {font-weight: 600; font-size: 1.05rem; margin: .25rem 0 .35rem; color: #0F172A;}
.step-card .body {color: #475569; font-size: .92rem; line-height: 1.45;}
.app-title {font-size: 1.7rem; font-weight: 700; color: #0F172A; margin: 0;}
.app-sub {color: #64748B; font-size: .95rem; margin-top: .1rem;}
.side-foot {color: #64748B; font-size: .82rem; line-height: 1.6;}
div[data-testid="stMetric"] {background: #FFFFFF;}
</style>
""", unsafe_allow_html=True)

# ---------- session state ----------
st.session_state.setdefault("use_sample", False)
st.session_state.setdefault("upload_n", 0)
upload_key = f"upload_{st.session_state.upload_n}"


def _use_sample():
    st.session_state.use_sample = True


def _start_over():
    st.session_state.use_sample = False
    st.session_state.upload_n += 1  # a fresh key empties the file uploader
    st.session_state.pop("processed", None)


def _uploader():
    return st.file_uploader("Data file (Excel or CSV)", type=["xlsx", "xls", "xlsm", "csv"], key=upload_key,
                            label_visibility="collapsed")


# ---------- sidebar: header now, filters later, footer last ----------
with st.sidebar:
    st.markdown("### :material/insights: Smart BI Builder")
    st.caption("Messy spreadsheet in → clean data, findings and BI-ready charts out.")
side_source = st.sidebar.container()
side_filters = st.sidebar.container()
with st.sidebar:
    st.divider()
    st.markdown(f"<div class='side-foot'>Version {VERSION} · Python, pandas, Streamlit, Plotly, SQLite<br>"
                f"<a href='{REPO}' target='_blank'>View the code on GitHub</a></div>", unsafe_allow_html=True)

# ---------- landing page (no data yet) ----------
has_data = st.session_state.get(upload_key) is not None or st.session_state.use_sample
if not has_data:
    st.markdown("<div class='hero-kicker'>Data cleaning · Quality scoring · BI recommendations</div>"
                "<div class='hero-title'>Turn a messy spreadsheet into<br>BI-ready data and charts</div>"
                "<div class='hero-sub'>Upload an Excel or CSV file. Smart BI Builder cleans it, scores its quality, "
                "finds the story in it and recommends the best Power BI and Tableau charts, ready to export.</div>",
                unsafe_allow_html=True)
    st.write("")
    b1, b2 = st.columns([1, 2], vertical_alignment="center")
    b1.button("Try with sample data", icon=":material/play_arrow:", type="primary", on_click=_use_sample,
              width="stretch")
    b2.caption("400 rows of deliberately messy sales data: title rows, mixed date formats, '$1,200' text, "
               "'N/A' placeholders, duplicates.")
    with st.container(border=True):
        st.markdown("**Or upload your own file** (Excel .xlsx / .xls or CSV)")
        up = _uploader()
    st.write("")
    steps = [
        ("01", "Clean", "Finds the real header row, converts currency, percentages and mixed-format dates, "
                        "fixes capitalisation and removes duplicates. Every change is logged."),
        ("02", "Score", "A 0–100 data quality score before and after cleaning, plus unusual values you can "
                        "keep or remove."),
        ("03", "Explore", "Plain-English key findings and the strongest charts, ranked by how much signal they "
                          "carry. Filter by date or category."),
        ("04", "Export", "Excel package, clean CSV, chart plan, SQLite star schema, Power Query M and DAX "
                         "measures for Power BI or Tableau."),
    ]
    for col, (n, t, body) in zip(st.columns(4), steps):
        col.markdown(f"<div class='step-card'><div class='num'>STEP {n}</div><div class='title'>{t}</div>"
                     f"<div class='body'>{body}</div></div>", unsafe_allow_html=True)
    if up is None:
        st.stop()
    st.rerun()

# ---------- data source (file or sample) ----------
with side_source:
    with st.expander(":material/upload_file: Data source", expanded=False):
        up = _uploader()
        st.button("Start over", icon=":material/restart_alt:", on_click=_start_over, width="stretch")

if up is not None:
    file_name, file_bytes = up.name, up.getvalue()
elif st.session_state.use_sample:
    file_name, file_bytes = SAMPLE.name, SAMPLE.read_bytes()
else:
    st.rerun()
is_csv = file_name.lower().endswith(".csv")

if is_csv:
    sheet = "CSV"
else:
    try:
        sheets = cleaner.list_sheets(io.BytesIO(file_bytes))
    except Exception as e:
        st.error(f"Could not read the Excel file: {e}")
        st.stop()
    sheet = side_source.selectbox("Sheet", sheets) if len(sheets) > 1 else sheets[0]


@st.cache_data(show_spinner=False)
def run_clean(data: bytes, sheet, is_csv: bool = False):
    return cleaner.clean(io.BytesIO(data), sheet, is_csv=is_csv)


@st.cache_data(show_spinner=False)
def run_raw(data: bytes, sheet, is_csv: bool = False) -> pd.DataFrame:
    return cleaner.read_table(io.BytesIO(data), sheet, is_csv=is_csv)


@st.cache_data(show_spinner=False)
def run_quality(raw_df: pd.DataFrame, clean_df: pd.DataFrame):
    return quality.assess(raw_df), quality.assess(clean_df)


# ---------- process, with a progress status the first time a file is seen ----------
file_id = (file_name, sheet, hashlib.md5(file_bytes).hexdigest())
first_time = st.session_state.get("processed") != file_id
status_box = st.container()  # always present, so the tabs below keep their place on reruns
status = status_box.status("Processing your file…", expanded=True) if first_time else None


def _step(msg):
    if status:
        status.write(msg)


try:
    _step(":material/cleaning_services: Cleaning the data…")
    df, log = run_clean(file_bytes, sheet, is_csv=is_csv)
    log = list(log)
    _step(":material/fact_check: Scoring data quality…")
    try:
        raw_df = run_raw(file_bytes, sheet, is_csv=is_csv)
        before, after = run_quality(raw_df, df)
    except Exception as e:
        raw_df, before, after = None, None, None
        st.warning(f"Quality assessment could not be generated: {e}")
    _step(":material/manage_search: Scanning the columns…")
    profiles = profiler.profile(df)
except Exception as e:
    if status:
        status.update(label="Could not process this file", state="error", expanded=True)
    st.error(f"Failed to process and clean the file: {e}")
    st.stop()

if status:
    status.update(label="File processed", state="complete", expanded=False)
    st.session_state.processed = file_id
    st.toast(f"{file_name} is ready: {len(df):,} clean rows.", icon=":material/check_circle:")

# ---------- header ----------
h1, h2 = st.columns([3, 1], vertical_alignment="bottom")
h1.markdown(f"<div class='app-title'>Smart BI Builder</div>"
            f"<div class='app-sub'>{file_name}{'' if is_csv else ' · sheet ' + str(sheet)}"
            f"{' · sample data' if up is None else ''}</div>", unsafe_allow_html=True)
if up is None:
    h2.button("Use my own file", icon=":material/upload_file:", on_click=_start_over, width="stretch")

kpi_box = st.container()
t_over, t_quality, t_find, t_charts, t_export = st.tabs([
    ":material/dashboard: Overview", ":material/fact_check: Data quality", ":material/lightbulb: Key findings",
    ":material/bar_chart: Charts", ":material/download: Export"])

DATE_FMT = {c: st.column_config.DatetimeColumn(format="YYYY-MM-DD") for c in df.columns
            if pd.api.types.is_datetime64_any_dtype(df[c])}
ROLE_LABEL = {"measure": "Measure", "dimension": "Category", "date": "Date", "id": "ID", "text": "Free text"}

# ---------- column roles (Overview tab; applied before everything else) ----------
roles = {p.name: p.role for p in profiles}
with t_over:
    with st.expander(":material/tune: Column roles (change any the scanner got wrong)", expanded=False):
        cols = st.columns(3)
        for i, p in enumerate(profiles):
            roles[p.name] = cols[i % 3].selectbox(
                f"{p.name}  ·  {p.unique} unique, {p.missing_pct}% blank",
                list(ROLE_LABEL), index=list(ROLE_LABEL).index(p.role),
                format_func=ROLE_LABEL.get, key=f"role_{p.name}")
for p in profiles:
    p.role = roles[p.name]

# ---------- DATA QUALITY tab ----------
with t_quality:
    if before and after:
        g1, g2 = st.columns([1, 1.4])
        with g1:
            gauge = go.Figure(go.Indicator(
                mode="gauge+number+delta", value=after.score,
                number={"valueformat": ".0f", "font": {"size": 34}},
                delta={"reference": before.score, "valueformat": ".1f", "increasing": {"color": ACCENT}},
                title={"text": "Quality score after cleaning", "font": {"size": 15}},
                gauge={"axis": {"range": [0, 100], "tickwidth": 0, "tickvals": [0, 50, 100]}, "bar": {"color": ACCENT, "thickness": 0.3},
                       "bgcolor": "#F1F5F9", "borderwidth": 0,
                       "steps": [{"range": [0, before.score], "color": "#CCFBF1"}],
                       "threshold": {"line": {"color": "#64748B", "width": 2}, "value": before.score}}))
            gauge.update_layout(template=charts.TEMPLATE, height=260, margin=dict(l=30, r=30, t=60, b=10))
            st.plotly_chart(gauge, key="gauge", config={"displayModeBar": False})
            st.caption(f"Grey marker = score of the original file ({before.score:.0f}/100).")
        with g2:
            checks = pd.DataFrame({"Check": [k.capitalize() for k in after.checks],
                                   "Before": list(before.checks.values()), "After": list(after.checks.values())})
            st.markdown("**Score breakdown**")
            st.dataframe(checks, hide_index=True, width="stretch", column_config={
                "Before": st.column_config.ProgressColumn("Before", min_value=0, max_value=100, format="%.0f%%"),
                "After": st.column_config.ProgressColumn("After", min_value=0, max_value=100, format="%.0f%%")})
            st.caption("Weights: completeness 40%, consistency 30%, uniqueness 20%, tidiness 10%.")
            with st.expander("Problems found in the original file"):
                for issue in before.issues or ["No problems found."]:
                    st.write("• " + issue)
                if after.issues:
                    st.markdown("**Still present after cleaning:**")
                    for issue in after.issues:
                        st.write("• " + issue)

    st.markdown("#### :material/compare: Before and after")
    changed = sorted({c for line in log for c in re.findall(r"'([^']+)'", line) if c in df.columns})
    if raw_df is not None and st.toggle("Compare the original file with the cleaned data", value=False):
        st.caption("Columns the cleaner changed are highlighted.")
        r1, r2 = st.columns(2)

        def _hl(frame):
            return frame.style.apply(lambda s: ["background-color: #CCFBF1" if s.name in changed else ""] * len(s))

        r1.markdown("**Original**")
        r1.dataframe(_hl(raw_df.head(30).astype(str)), width="stretch", height=320)
        r2.markdown("**Cleaned**")
        r2.dataframe(_hl(df.head(30)), width="stretch", height=320, column_config=DATE_FMT)

    with st.expander(f":material/checklist: Cleaning log ({len(log)} steps)", expanded=False):
        for line in log:
            st.markdown(f":material/check_circle: {line}")

    st.markdown("#### :material/warning: Unusual values")
    measures_all = [p.name for p in profiles if p.role == "measure"]
    outliers = quality.find_outliers(df, measures_all)
    if outliers:
        st.dataframe(pd.DataFrame([{
            "Column": o.column, "Outliers": o.count, "Normal range": f"{o.low:,.2f} – {o.high:,.2f}",
            "Most extreme": ", ".join(f"{v:,.2f}" for v in o.examples)} for o in outliers]),
            width="stretch", hide_index=True)
        drop_cols = st.multiselect("Remove outlier rows for these columns (leave empty to keep everything)",
                                   [o.column for o in outliers])
        if drop_cols:
            mask = quality.outlier_mask(df, [o for o in outliers if o.column in drop_cols])
            df = df[~mask].reset_index(drop=True)
            log.append(f"Removed {int(mask.sum())} outlier row(s) in {', '.join(drop_cols)}.")
            st.info(f"Removed {int(mask.sum())} row(s). Findings, charts and exports use the remaining {len(df):,}.")
    else:
        st.caption("No unusual values found in the number columns (IQR method).")

# ---------- FILTERS (sidebar) ----------
spec = filters.FilterSpec()
with side_filters:
    st.markdown("#### :material/filter_alt: Filters")
    st.caption("Apply to key findings and every chart.")
    date_cols = [p.name for p in profiles if p.role == "date" and df[p.name].notna().any()]
    if date_cols:
        spec.date_col = st.selectbox("Date column", date_cols) if len(date_cols) > 1 else date_cols[0]
        lo, hi = df[spec.date_col].min().date(), df[spec.date_col].max().date()
        picked = st.date_input(f"{spec.date_col} range", (lo, hi), min_value=lo, max_value=hi)
        if isinstance(picked, (tuple, list)) and len(picked) == 2 and (picked[0], picked[1]) != (lo, hi):
            spec.date_range = (picked[0], picked[1])
    for p in profiles:
        if p.role == "dimension" and 2 <= df[p.name].nunique() <= 30:
            opts = sorted(df[p.name].dropna().unique(), key=str)
            spec.categories[p.name] = st.multiselect(p.name, opts, placeholder="All")

view = filters.apply(df, spec)
active = filters.describe(spec)

# Re-profile the filtered rows (keeping the user's role choices) so scores reflect what's on screen
view_profiles = profiler.profile(view) if not view.empty else []
for p in view_profiles:
    p.role = roles[p.name]
found = insights.key_findings(view, view_profiles) if not view.empty else []
recs = recommender.recommend(view, view_profiles) if not view.empty else []

# ---------- KPI row ----------
with kpi_box:
    if active:
        st.info(f"Filtered to {len(view):,} of {len(df):,} rows · {active}", icon=":material/filter_alt:")
    if view.empty:
        st.warning("No rows match the filters. Loosen them in the sidebar.", icon=":material/filter_alt_off:")
    k1, k2, k3, k4 = st.columns(4)
    raw_rows = len(raw_df) if raw_df is not None else None
    k1.metric("Rows", f"{len(view):,}", border=True,
              delta=f"{len(df) - raw_rows:+,} removed" if raw_rows is not None and len(df) != raw_rows else None,
              delta_color="off")
    k2.metric("Quality score", f"{after.score:.0f}/100" if after else "–", border=True,
              delta=f"{after.score - before.score:+.1f}" if after else None)
    k3.metric("Key findings", len(found), border=True)
    k4.metric("Charts suggested", len(recs), border=True)

# ---------- OVERVIEW tab ----------
KIND = {"trend": ("Trend", ":material/trending_up:", "blue"),
        "leader": ("Leader", ":material/emoji_events:", "green"),
        "concentration": ("Concentration", ":material/donut_large:", "violet"),
        "relationship": ("Relationship", ":material/link:", "orange"),
        "data": ("Data note", ":material/warning:", "red")}


def finding_card(f, container):
    label, icon, color = KIND.get(f.kind, ("Finding", ":material/info:", "gray"))
    with container.container(border=True):
        st.badge(label, icon=icon, color=color)
        st.markdown(f.text)


with t_over:
    o1, o2 = st.columns([1.6, 1])
    with o1:
        st.markdown("**Clean data preview**")
        st.dataframe(view.head(100), width="stretch", height=360, column_config=DATE_FMT)
    with o2:
        st.markdown("**Top findings**")
        if found:
            for f in found[:3]:
                finding_card(f, st)
        else:
            st.caption("No strong patterns found yet. Try another filter or check the column roles.")
    st.markdown("**Columns**")
    st.dataframe(pd.DataFrame([{
        "Column": p.name, "Role": ROLE_LABEL[p.role], "Type": p.dtype, "Unique values": p.unique,
        "Blank": p.missing_pct} for p in profiles]), hide_index=True, width="stretch",
        column_config={"Blank": st.column_config.ProgressColumn("Blank", min_value=0, max_value=100,
                                                                format="%.0f%%")})

# ---------- KEY FINDINGS tab ----------
with t_find:
    if found:
        st.caption("Strongest first. These update when you change the filters.")
        cols = st.columns(2)
        for i, f in enumerate(found):
            finding_card(f, cols[i % 2])
    else:
        st.info("No strong patterns found. Try another filter or check the column roles.")

# ---------- CHARTS tab ----------
chosen = []
with t_charts:
    if not recs:
        st.warning("Couldn't find chartable columns. Check the column roles on the Overview tab "
                   "(you need at least one Measure or Category).")
    else:
        ranked = recommender.suggested_goals(recs)
        goal_opts = [g for g, _ in ranked]
        c1, c2, c3 = st.columns([2, 1.4, 1])
        goals = c1.multiselect(
            "What do you want to learn?", goal_opts, default=goal_opts[:2],
            format_func=lambda g: f"{recommender.GOALS[g]} (signal {dict(ranked)[g]:.0f})",
            help="Questions with the strongest answers in your data come first.")
        measures = [p.name for p in view_profiles if p.role == "measure"]
        focus = c2.multiselect("Focus on these numbers (optional)", measures)
        top_n = c3.slider("Charts to show", 2, 16, 6, step=2)
        pool = [r for r in recs if r.goal in goals and (not focus or r.y in focus or r.x in focus or r.y is None)]
        pool = pool[:top_n]
        if not pool:
            st.info("No charts match that combination. Try another question or clear the number filter.")
        grid = st.columns(2)
        for i, r in enumerate(pool):
            with grid[i % 2].container(border=True):
                a, b = st.columns([4, 1], vertical_alignment="center")
                a.markdown(f"**{i + 1}. {r.title}**")
                with b:
                    st.badge(f"{r.score:.0f}", icon=":material/bolt:", color="primary")
                st.caption(r.insight)
                try:
                    st.plotly_chart(charts.build(view, r, height=170 if r.chart == "kpi" else 320),
                                    key=f"fig_{i}", config={"displayModeBar": False})
                except Exception as e:  # keep the app alive if one chart fails
                    st.error(f"Preview failed: {e}")
                f1, f2 = st.columns([3, 1], vertical_alignment="center")
                f1.caption(f"Power BI: **{r.powerbi_visual}** · Tableau: **{r.tableau_mark}**")
                if f2.checkbox("Include", value=True, key=f"keep_{i}"):
                    chosen.append(r)

# ---------- EXPORT tab ----------
with t_export:
    st.caption(f"{len(chosen)} chart(s) selected on the Charts tab will go into the chart plan.")
    use_filters = bool(active) and st.checkbox(
        "Apply the sidebar filters to the exports", value=False,
        help="Off: export every cleaned row so you can filter inside Power BI / Tableau.")
    out = view if use_filters else df
    base = file_name.rsplit(".", 1)[0]
    tables = warehouse.star_schema(out, profiles)

    def export_card(col, icon, title, body, label, data, fname, mime=None, primary=False):
        with col.container(border=True):
            st.markdown(f"**{icon} {title}**")
            st.caption(body)
            st.download_button(label, data, fname, mime, icon=":material/download:", on_click="ignore",
                               type="primary" if primary else "secondary", width="stretch")

    e1, e2 = st.columns(2)
    export_card(e1, ":material/table_view:", "Excel package",
                "Clean data, the chart plan and the cleaning log in one workbook. Best starting point for "
                "Power BI or Tableau.", "Download Excel", exporters.excel_package(out, chosen, log),
                f"{base}_bi_ready.xlsx", primary=True)
    try:
        db = warehouse.to_sqlite_bytes(tables)
        export_card(e2, ":material/database:", "SQLite database (star schema)",
                    f"{len(tables)} tables: one fact table plus dimension tables and a shared date table, "
                    "with primary and foreign keys.", "Download database", db,
                    f"{warehouse.snake(base)}.db", "application/vnd.sqlite3")
    except Exception as e:
        e2.error(f"Database export failed: {e}")
    e3, e4 = st.columns(2)
    export_card(e3, ":material/csv:", "Clean CSV", f"{len(out):,} rows, ready for any tool.",
                "Download CSV", exporters.csv_bytes(out), "clean_data.csv", "text/csv")
    export_card(e4, ":material/data_object:", "Chart plan (JSON)",
                "Every selected chart: type, fields, aggregation and the matching Power BI / Tableau visual.",
                "Download JSON", exporters.chart_plan_json(chosen), f"{base}_chart_plan.json")

    st.markdown("#### How to load it")
    with st.expander(":material/database: SQL: star schema tables, CREATE statements and an example query"):
        st.dataframe(pd.DataFrame([{"Table": t.name, "Rows": len(t.df), "Primary key": t.primary_key,
                                    "Links to": ", ".join(sorted(set(t.foreign_keys.values()))) or "—"}
                                   for t in tables]), width="stretch", hide_index=True)
        st.code(warehouse.ddl(tables), language="sql")
        st.markdown("**Example query** (total of a measure per category):")
        st.code(warehouse.example_query(tables), language="sql")
    with st.expander(":material/functions: Power BI: Power Query (M) + DAX measures"):
        st.code(exporters.powerquery_m(out, roles), language="powerquery")
        st.code(exporters.dax_measures(chosen), language="dax")
    with st.expander(":material/insert_chart: Tableau: how to use the export"):
        st.markdown("1. **Connect → Microsoft Excel**, open the `_bi_ready.xlsx`, drag the **Data** sheet to "
                    "the canvas.\n2. Open the **Chart Plan** sheet as your build list: put *X / Axis* on Columns, "
                    "*Y / Values* on Rows, *Legend / Color* on Color, and set the mark type shown.")
