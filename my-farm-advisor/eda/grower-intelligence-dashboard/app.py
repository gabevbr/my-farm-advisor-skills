"""Row Crop Intelligence Data Dashboard (Streamlit + Plotly).

Run from a repository checkout with a built My Farm Advisor runtime:

    export DATA_PIPELINE_DATA_ROOT="$HOME/my-farm-advisor-runtime"
    "$DATA_PIPELINE_DATA_ROOT/data-pipeline/.venv/bin/python" -m streamlit run \
        my-farm-advisor/eda/grower-intelligence-dashboard/app.py

The dashboard is grower-level: every farm and field under the selected grower is
loaded, scored with the same deterministic formulas as the CLI pipeline, and
rendered with honest source labels, coverage, and warnings.
"""

from __future__ import annotations

import html
import json
import os
import re
import sys
from pathlib import Path

import pandas as pd
import streamlit as st

SKILL_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SKILL_DIR / "src"))

from grower_dashboard import charts  # noqa: E402
from grower_dashboard.loaders import LoadError, load_grower, resolve_data_root  # noqa: E402
from grower_dashboard.naming import (  # noqa: E402
    farm_labels as _farm_labels_for_root,
    grower_labels as _grower_labels_for_root,
    prettify_slug as _prettify_slug,
)
from grower_dashboard.pipeline import assemble_dashboard  # noqa: E402

st.set_page_config(
    page_title="Row Crop Intelligence Dashboard",
    page_icon="🌱",
    layout="wide",
    initial_sidebar_state="expanded",
)

CSS = """
<style>
.block-container { padding-top: 1.2rem; padding-bottom: 2.5rem; max-width: 1500px; }
.kpi-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 0.75rem; margin: 0.4rem 0 1rem 0; }
@media (max-width: 900px) { .kpi-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
@media (max-width: 560px) { .kpi-grid { grid-template-columns: 1fr; } }
.kpi-card { background: #f8fafc; border: 1px solid #e2e8f0; border-left: 4px solid #0072B2; border-radius: 8px; padding: 0.85rem 1rem; }
.kpi-card .label { font-size: 0.78rem; text-transform: uppercase; letter-spacing: 0.04em; color: #475569; }
.kpi-card .value { font-size: 1.65rem; font-weight: 700; color: #0f172a; line-height: 1.25; }
.kpi-card .sub { font-size: 0.78rem; color: #64748b; }
.source-strip { display: flex; flex-wrap: wrap; gap: 0.45rem; margin: 0.35rem 0 0.9rem 0; }
.badge { display: inline-block; padding: 0.22rem 0.6rem; border-radius: 999px; font-size: 0.76rem; font-weight: 600; border: 1px solid transparent; }
.badge-blue { background: #e0f2fe; color: #075985; border-color: #bae6fd; }
.badge-green { background: #dcfce7; color: #166534; border-color: #bbf7d0; }
.badge-amber { background: #fef3c7; color: #92400e; border-color: #fde68a; }
.badge-orange { background: #ffedd5; color: #9a3412; border-color: #fed7aa; }
.badge-grey { background: #f1f5f9; color: #334155; border-color: #e2e8f0; }
.rank-row { display: flex; align-items: center; gap: 0.65rem; padding: 0.5rem 0.65rem; border: 1px solid #e2e8f0; border-radius: 8px; margin-bottom: 0.45rem; background: #ffffff; }
.rank-num { width: 1.8rem; height: 1.8rem; border-radius: 50%; background: #0f172a; color: white; display: flex; align-items: center; justify-content: center; font-weight: 700; font-size: 0.85rem; flex: 0 0 auto; }
.rank-body { flex: 1; min-width: 0; }
.rank-title { font-weight: 650; color: #0f172a; }
.rank-sub { font-size: 0.78rem; color: #64748b; }
.note-box { background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 8px; padding: 0.75rem 0.9rem; font-size: 0.9rem; color: #334155; line-height: 1.45; }
.note-box .note-line { margin-bottom: 0.28rem; }
.note-box .note-line:last-child { margin-bottom: 0; }
.note-box strong { color: #0f172a; }
.note-box code { background: #e2e8f0; color: #0f172a; padding: 0.05rem 0.32rem; border-radius: 4px; font-size: 0.85em; }
h1 { font-size: 2.0rem !important; }
</style>
"""
st.markdown(CSS, unsafe_allow_html=True)


def _fmt(value: object, digits: int = 1, suffix: str = "", dash: str = "—") -> str:
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return dash
    if pd.isna(number):
        return dash
    return f"{number:,.{digits}f}{suffix}"


def _badge(text: str, kind: str = "grey") -> str:
    return f'<span class="badge badge-{kind}">{text}</span>'


def _inline_html(text: str) -> str:
    """Escape text for HTML blocks, then render **bold** and `code` spans."""
    escaped = html.escape(str(text))
    escaped = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", escaped)
    escaped = re.sub(r"`([^`]+)`", r"<code>\1</code>", escaped)
    return escaped


@st.cache_data(show_spinner="Loading grower assets and scoring fields...")
def build_dataset(
    data_root: str,
    grower_slug: str,
    farm_slug: str | None,
    reference_year: int | None,
    compute_pixels: bool,
):
    root = resolve_data_root(data_root)
    grower = load_grower(root, grower_slug, farm_slug)
    return assemble_dashboard(grower, reference_year=reference_year, compute_pixels=compute_pixels)


def _growers_for_root(root_text: str) -> list[str]:
    try:
        root = resolve_data_root(root_text)
    except LoadError:
        return []
    growers_dir = root / "growers"
    if not growers_dir.is_dir():
        return []
    return sorted(path.name for path in growers_dir.iterdir() if (path / "farms").is_dir())


def _farms_for_grower(root_text: str, grower_slug: str) -> list[str]:
    try:
        root = resolve_data_root(root_text)
    except LoadError:
        return []
    farms_dir = root / "growers" / grower_slug / "farms"
    if not farms_dir.is_dir():
        return []
    return sorted(path.name for path in farms_dir.iterdir() if path.is_dir())


def _grower_labels(root_text: str, growers: list[str]) -> dict[str, str]:
    try:
        root = resolve_data_root(root_text)
    except LoadError:
        return {slug: _prettify_slug(slug) for slug in growers}
    return _grower_labels_for_root(root, growers)


def _farm_labels(root_text: str, grower_slug: str, farms: list[str]) -> dict[str, str]:
    try:
        root = resolve_data_root(root_text)
    except LoadError:
        return {slug: _prettify_slug(slug) for slug in farms}
    return _farm_labels_for_root(root, grower_slug, farms)


# --------------------------------------------------------------------------- #
# Sidebar controls
# --------------------------------------------------------------------------- #
default_root = os.environ.get("DATA_PIPELINE_DATA_ROOT", str(Path.home() / "my-farm-advisor-runtime"))
with st.sidebar:
    st.markdown("### Grower selection")
    data_root_text = st.text_input(
        "Runtime data root",
        value=default_root,
        help="Base runtime directory, or its data-pipeline/ directory. Defaults to DATA_PIPELINE_DATA_ROOT.",
    )
    growers = _growers_for_root(data_root_text)
    if not growers:
        st.error(
            "No grower runtime found. Build the My Farm Advisor runtime or point to a directory "
            "containing growers/<grower>/farms/<farm>/."
        )
        st.stop()
    grower_labels = _grower_labels(data_root_text, growers)
    default_grower = os.environ.get("AG_GROWER_SLUG") if os.environ.get("AG_GROWER_SLUG") in growers else None
    grower_slug = st.selectbox(
        "Grower",
        options=growers,
        index=growers.index(default_grower) if default_grower else 0,
        format_func=lambda slug: f"{grower_labels.get(slug, _prettify_slug(slug))} ({slug})",
    )
    farms = _farms_for_grower(data_root_text, grower_slug)
    farm_labels = _farm_labels(data_root_text, grower_slug, farms)
    farm_choice = st.selectbox(
        "Farm scope",
        options=["All farms"] + farms,
        index=0,
        format_func=lambda value: value
        if value == "All farms"
        else f"{farm_labels.get(value, _prettify_slug(value))} ({value})",
    )
    farm_slug = None if farm_choice == "All farms" else farm_choice
    compute_pixels = st.toggle(
        "Sample NDVI pixels inside boundaries",
        value=True,
        help=(
            "Samples each NDVI raster to compute per-scene valid-pixel share and p10/p90 spread. "
            "Turn off for a faster table pass using manifest scene statistics."
        ),
    )
    st.divider()
    st.caption(
        "Data: USDA NRCS SSURGO + ISRIC SoilGrids 250 m, Sentinel-2 SR NDVI, "
        "NASA POWER weather, USDA CDL. All scores are decision-support screening tools."
    )

if not data_root_text:
    st.error("Set DATA_PIPELINE_DATA_ROOT or enter a runtime data root in the sidebar.")
    st.stop()

try:
    initial = build_dataset(data_root_text, grower_slug, farm_slug, None, compute_pixels)
except (LoadError, FileNotFoundError, ValueError) as error:
    st.error(f"Could not load grower data: {error}")
    st.stop()

with st.sidebar:
    st.markdown("### Analysis window")
    ndvi_counts = initial.coverage.get("fields_with_ndvi_by_analysis_year", {})
    analysis_years = initial.analysis_years or [initial.reference_year]
    year_options = [
        year for year in analysis_years if int(ndvi_counts.get(str(year), 0) or 0) > 0
    ]
    if not year_options:
        year_options = [initial.reference_year]
    default_year = initial.reference_year if initial.reference_year in year_options else year_options[-1]
    reference_year = st.selectbox(
        "Reference year (crop + NDVI snapshot)",
        options=year_options,
        index=year_options.index(default_year),
        help=(
            "Only analysis years with Sentinel-2 NDVI coverage in this runtime are listed. "
            "The year controls the field map, crop comparison, and scouting ranking; CDL crop "
            "labels and Sentinel-2 coverage end in 2023."
        ),
    )

if reference_year != initial.reference_year:
    dataset = build_dataset(data_root_text, grower_slug, farm_slug, int(reference_year), compute_pixels)
else:
    dataset = initial

fields = dataset.fields.copy()
soil_comparison = dataset.soil_comparison.copy()
summary = dataset.summary
coverage = dataset.coverage
field_years = dataset.field_years.copy()

with st.sidebar:
    if not fields.empty:
        field_ids = fields["field_id"].astype(str).tolist()
        ranked_fields = fields.dropna(subset=["scouting_priority_score"]).sort_values(
            "scouting_priority_score", ascending=False
        )
        default_detail = (
            str(ranked_fields.iloc[0]["field_id"]) if not ranked_fields.empty else field_ids[0]
        )
        rank_by_field = fields.set_index(fields["field_id"].astype(str))["scouting_rank"].to_dict()
        detail_field = st.selectbox(
            "Field detail",
            options=field_ids,
            index=field_ids.index(default_detail) if default_detail in field_ids else 0,
            format_func=lambda field_id: (
                f"{field_id} — scouting rank #{int(rank_by_field[field_id])}"
                if field_id in rank_by_field and pd.notna(rank_by_field[field_id])
                else field_id
            ),
            key=f"detail_field::{dataset.grower_slug}::{farm_slug or 'all'}::{dataset.reference_year}",
        )
    else:
        detail_field = None
    st.divider()
    st.caption(f"Fields: {len(fields)} · Warnings: {len(dataset.warnings)}")

# --------------------------------------------------------------------------- #
# Header, interpretation, and KPI cards
# --------------------------------------------------------------------------- #
st.markdown("# Row Crop Intelligence Data Dashboard")
grower_display = grower_labels.get(dataset.grower_slug, dataset.grower_name or _prettify_slug(dataset.grower_slug))
farm_scope_bits = []
for farm in summary.get("farms", []):
    farm_slug_value = str(farm.get("farm_slug") or "")
    farm_name_value = str(farm.get("farm_name") or "")
    if not farm_name_value or farm_name_value in {farm_slug_value, "Default Farm"}:
        farm_name_value = _prettify_slug(farm_slug_value)
    farm_scope_bits.append(f"**{farm_name_value}** (`{farm_slug_value}`)")
location_bits = []
if "county" in fields.columns and fields["county"].notna().any():
    location_bits.append(str(fields["county"].dropna().iloc[0]))
if "state" in fields.columns and fields["state"].notna().any():
    location_bits.append(str(fields["state"].dropna().iloc[0]))
location_text = f" · {', '.join(location_bits)}" if location_bits else ""
st.markdown(
    f"**{grower_display}** (`{dataset.grower_slug}`) · "
    + (", ".join(farm_scope_bits) + " · " if farm_scope_bits else "")
    + f"{len(fields)} fields · {_fmt(fields['area_acres'].sum(), 0)} acres"
    + f"{location_text} · reference year **{dataset.reference_year}**"
)

source_bits = [
    f"SSURGO (primary): {coverage.get('fields_with_ssurgo', 0)}/{len(fields)} fields",
    f"SoilGrids 250 m (cross-check): {coverage.get('fields_with_soilgrids', 0)}/{len(fields)} fields",
    f"Sentinel-2 NDVI in {dataset.reference_year}: {coverage.get('fields_with_ndvi_reference_year', 0)}/{len(fields)} fields",
    f"CDL years: {', '.join(str(y) for y in dataset.cdl_years) if dataset.cdl_years else 'none'}",
    "Weather: NASA POWER (shared grid cells)",
]
st.markdown(
    '<div class="source-strip">'
    + "".join(
        _badge(bits, "blue" if index == 0 else ("green" if index == 1 else "grey"))
        for index, bits in enumerate(source_bits)
    )
    + "</div>",
    unsafe_allow_html=True,
)

if coverage.get("soil_fallback_fields"):
    st.warning(
        "SSURGO was unavailable for fields "
        + ", ".join(coverage["soil_fallback_fields"])
        + "; those fields use the SoilGrids 250 m fallback score (organic matter, pH, and CEC only)."
    )

kpis = summary.get("kpis", {})
top_scouting = summary.get("top_scouting_fields", [])
crop_counts = summary.get("crop_counts_reference_year", {})
crop_summary = " · ".join(
    f"{crop}: {data['fields']} fields ({data['area_acres']:,.0f} ac)"
    for crop, data in sorted(crop_counts.items(), key=lambda item: -item[1]["area_acres"])
)
st.markdown(
    f'<div class="kpi-grid">'
    f'<div class="kpi-card"><div class="label">Fields / acres</div>'
    f'<div class="value">{len(fields)}</div>'
    f'<div class="sub">{_fmt(fields["area_acres"].sum(), 0)} acres monitored</div></div>'
    f'<div class="kpi-card"><div class="label">Avg Soil Health Score</div>'
    f'<div class="value">{_fmt(kpis.get("avg_soil_health_score"), 1)}</div>'
    f'<div class="sub">0–100 screening index · SSURGO primary</div></div>'
    f'<div class="kpi-card"><div class="label">Avg peak NDVI</div>'
    f'<div class="value">{_fmt(kpis.get("avg_ndvi_peak"), 2)}</div>'
    f'<div class="sub">peak valid Sentinel-2 scene, {dataset.reference_year}</div></div>'
    f'<div class="kpi-card"><div class="label">Avg scouting priority</div>'
    f'<div class="value">{_fmt(kpis.get("avg_scouting_priority_score"), 1)}</div>'
    f'<div class="sub">0–100 · higher = scout sooner</div></div>'
    f'<div class="kpi-card"><div class="label">Season precipitation</div>'
    f'<div class="value">{_fmt(kpis.get("reference_year_precip_mm"), 0, " mm")}</div>'
    f'<div class="sub">Apr 1 – Oct 31, grower mean</div></div>'
    f'<div class="kpi-card"><div class="label">Season GDD</div>'
    f'<div class="value">{_fmt(kpis.get("reference_year_gdd_c"), 0, " °C·d")}</div>'
    f'<div class="sub">base 10 °C, cap 30 °C</div></div>'
    f"</div>",
    unsafe_allow_html=True,
)

if not fields.empty:
    top_field = fields.sort_values("scouting_priority_score", ascending=False, na_position="last").iloc[0]
    low_ndvi = fields.dropna(subset=["ndvi_peak"]).sort_values("ndvi_peak").iloc[0] if fields["ndvi_peak"].notna().any() else None
    highest_var = fields.dropna(subset=["variability_rating"]).sort_values("variability_rating").iloc[0] if fields["variability_rating"].notna().any() else None
    interpretation = [
        f"**Scout first: `{top_field['field_id']}`** (priority {_fmt(top_field['scouting_priority_score'], 1)}; "
        f"{top_field.get('crop', '')}, peak NDVI {_fmt(top_field.get('ndvi_peak'), 2)}, "
        f"stress {_fmt(top_field.get('crop_stress_indicator'), 1)}).",
    ]
    if low_ndvi is not None:
        interpretation.append(
            f"**Lowest peak NDVI:** `{low_ndvi['field_id']}` at {_fmt(low_ndvi['ndvi_peak'], 2)} "
            f"on {str(low_ndvi.get('ndvi_peak_date', ''))[:10]}."
        )
    if highest_var is not None:
        interpretation.append(
            f"**Most within-field NDVI spread:** `{highest_var['field_id']}` "
            f"(variability rating {_fmt(highest_var['variability_rating'], 0)}; lower = less uniform)."
        )
    interpretation.append(
        f"**Soil:** mean Soil Health Score {_fmt(kpis.get('avg_soil_health_score'), 1)} across "
        f"{coverage.get('fields_with_ssurgo', 0)} SSURGO-scored fields; SoilGrids 250 m provides a "
        f"second source and cross-check ({coverage.get('fields_with_soilgrids', 0)} fields)."
    )
    interpretation.append(f"**Crop mix ({dataset.reference_year}):** {crop_summary}")
    st.markdown(
        '<div class="note-box">'
        + "".join(f'<div class="note-line">• {_inline_html(line)}</div>' for line in interpretation)
        + "</div>",
        unsafe_allow_html=True,
    )

# --------------------------------------------------------------------------- #
# Tabs
# --------------------------------------------------------------------------- #
tabs = st.tabs(
    [
        "Overview & map",
        "Soil health (both sources)",
        "Weather & climate",
        "Crops & rotation",
        "Field detail",
        "Scouting & data",
    ]
)

# ------------------------------- Overview ---------------------------------- #
with tabs[0]:
    map_col, side_col = st.columns([2.1, 1.0])
    with map_col:
        metric_labels = {
            "scouting_priority_score": "Scouting Priority Score",
            "soil_health_score": "Soil Health Score",
            "ndvi_peak": "Peak NDVI",
            "variability_rating": "Field Variability Rating",
            "crop_stress_indicator": "Crop Stress Indicator",
            "crop": "Crop (reference year)",
        }
        map_metric = st.selectbox(
            "Map metric",
            options=list(metric_labels),
            format_func=lambda key: metric_labels[key],
            index=0,
        )
        geojson = charts.boundaries_to_geojson(dataset.boundaries)
        st.plotly_chart(
            charts.fig_map(geojson, fields, map_metric),
            width="stretch",
            config={"displaylogo": False, "scrollZoom": True},
            theme=None,
        )
        st.caption(
            f"{len(fields)} USDA CSB field boundaries (EPSG:4326) over an OpenStreetMap basemap, "
            f"coloured by {metric_labels[map_metric]} for {dataset.reference_year}. Hover a field for "
            "crop, acreage, soil, and NDVI context; the white boxed arrow is true north."
        )
    with side_col:
        st.markdown("#### Scouting priority")
        ranked = fields.dropna(subset=["scouting_priority_score"]).sort_values(
            "scouting_priority_score", ascending=False
        )
        if ranked.empty:
            st.info("Scouting Priority Score requires NDVI, variability, and soil health.")
        else:
            for index, (_, row) in enumerate(ranked.head(5).iterrows(), start=1):
                reasons = (
                    f"{row.get('crop', '')} · stress {_fmt(row.get('crop_stress_indicator'), 0)} · "
                    f"uniformity {_fmt(row.get('variability_rating'), 0)} · "
                    f"soil {_fmt(row.get('soil_health_score'), 0)}"
                )
                st.markdown(
                    f'<div class="rank-row"><div class="rank-num">{index}</div>'
                    f'<div class="rank-body"><div class="rank-title">{row["field_id"]} — '
                    f'{_fmt(row["scouting_priority_score"], 1)}</div>'
                    f'<div class="rank-sub">{reasons}</div></div></div>',
                    unsafe_allow_html=True,
                )
            st.caption(
                "Priority = 0.45 × Crop Stress Indicator + 0.30 × (100 − Field Variability Rating) "
                "+ 0.25 × (100 − Soil Health Score). Decision support, not a prescription."
            )
        st.markdown("#### Reference-year snapshot")
        snapshot = fields[
            ["field_id", "crop", "ndvi_peak", "crop_stress_indicator", "scouting_priority_score"]
        ].copy()
        st.dataframe(
            snapshot.sort_values("scouting_priority_score", ascending=False),
            hide_index=True,
            width="stretch",
            column_config={
                "field_id": "Field",
                "crop": "Crop",
                "ndvi_peak": st.column_config.NumberColumn("Peak NDVI", format="%.2f"),
                "crop_stress_indicator": st.column_config.NumberColumn("Stress", format="%.0f"),
                "scouting_priority_score": st.column_config.NumberColumn("Priority", format="%.1f"),
            },
        )

    chart_col1, chart_col2 = st.columns(2)
    with chart_col1:
        st.plotly_chart(charts.fig_scouting_priority(fields), width="stretch", config={"displaylogo": False}, theme=None)
        st.caption(
            f"{dataset.reference_year} Scouting Priority Score by field, sorted from highest "
            "(scout sooner) to lowest; bar colour is the reference-year crop. Triage aid, not a prescription."
        )
    with chart_col2:
        st.plotly_chart(
            charts.fig_ndvi_by_field(fields, dataset.reference_year),
            width="stretch",
            config={"displaylogo": False}, theme=None,
        )
        st.caption(
            f"Peak valid April–October Sentinel-2 scene mean for {dataset.reference_year}; dashed "
            "line is the grower mean. A high peak can still hide wide within-field spread."
        )

    st.markdown("#### Relationship between field indicators")
    st.plotly_chart(charts.fig_correlation_heatmap(fields), width="stretch", config={"displaylogo": False}, theme=None)
    st.caption(
        f"Correlations are descriptive across the {len(fields)} fields in this grower's "
        f"{dataset.reference_year} table (fields with complete data); they are exploratory and not causal."
    )

# ---------------------------------- Soil ----------------------------------- #
with tabs[1]:
    st.markdown("### Soil health: SSURGO primary + SoilGrids 250 m cross-check")
    st.markdown(
        f'<div class="source-strip">'
        + _badge(f"SSURGO primary: {coverage.get('fields_with_ssurgo', 0)} fields", "blue")
        + _badge(f"SoilGrids 250 m cross-check: {coverage.get('fields_with_soilgrids', 0)} fields", "green")
        + _badge(
            f"Fallback fields: {len(coverage.get('soil_fallback_fields', []))}",
            "amber" if coverage.get("soil_fallback_fields") else "grey",
        )
        + "</div>",
        unsafe_allow_html=True,
    )
    st.markdown(
        "The dashboard Soil Health Score uses **SSURGO** (0–30 cm, depth × component × map-unit "
        "area-share weighted). **SoilGrids 250 m** is carried for every field as a second modelled "
        "source and fallback; because SoilGrids has no drainage class or AWC band, its fallback score "
        "renormalises over organic matter, pH, and CEC."
    )
    soil_col1, soil_col2 = st.columns(2)
    with soil_col1:
        st.plotly_chart(charts.fig_soil_scatter(fields), width="stretch", config={"displaylogo": False}, theme=None)
        st.caption(
            "SSURGO topsoil (0–30 cm) pH vs organic matter; bubble size = acres, colour = Soil "
            "Health Score. Green band marks the 6.0–7.0 pH optimum."
        )
    with soil_col2:
        st.plotly_chart(charts.fig_soil_components(fields), width="stretch", config={"displaylogo": False}, theme=None)
        st.caption(
            "Weighted points toward the 0–100 Soil Health Score: organic matter 30%, pH 25%, "
            "drainage 20%, AWC 15%, CEC 10%."
        )

    st.markdown("#### SSURGO vs SoilGrids cross-check")
    comp_col1, comp_col2 = st.columns(2)
    with comp_col1:
        st.plotly_chart(
            charts.fig_soil_source_comparison(soil_comparison),
            width="stretch",
            config={"displaylogo": False}, theme=None,
        )
        st.caption(
            "Each line connects one field's SSURGO primary score to its SoilGrids 250 m score; "
            "longer lines mean larger source disagreement, not a better or worse field."
        )
    with comp_col2:
        property_labels = {
            "om_pct": "Organic matter (%)",
            "ph": "Topsoil pH",
            "cec": "CEC (cmol(+)/kg)",
            "clay_pct": "Clay (%)",
            "sand_pct": "Sand (%)",
            "silt_pct": "Silt (%)",
        }
        soil_metric = st.selectbox(
            "Compare soil property",
            options=list(property_labels),
            format_func=lambda key: property_labels[key],
            index=0,
        )
        st.plotly_chart(
            charts.fig_soil_property_comparison(
                soil_comparison, soil_metric, property_labels[soil_metric]
            ),
            width="stretch",
            config={"displaylogo": False}, theme=None,
        )
        gap = soil_comparison["health_gap_soilgrids_minus_ssurgo"].dropna()
        if not gap.empty:
            st.caption(
                f"Mean SoilGrids minus SSURGO score gap: {_fmt(gap.mean(), 1)} points "
                f"(range {_fmt(gap.min(), 1)} to {_fmt(gap.max(), 1)}). SoilGrids is a 250 m "
                "modelled grid; SSURGO is a field-scale soil survey. Different resolution, "
                "vintage, and lab methods, so this is an agreement check, not a ranking."
            )

    soil_table_cols = [
        "field_id",
        "soil_source_label",
        "soil_dominant_soil",
        "soil_drainage_class",
        "soil_om_pct",
        "soil_ph",
        "soil_cec",
        "soil_awc_in_in",
        "soil_clay_pct",
        "soil_sand_pct",
        "soil_silt_pct",
        "soil_health_score",
        "soil_ssurgo_health_score",
        "soil_soilgrids_health_score",
        "soil_health_gap_soilgrids_minus_ssurgo",
    ]
    present_cols = [column for column in soil_table_cols if column in fields.columns]
    st.markdown("#### Field soil evidence and source scores")
    st.dataframe(
        fields[present_cols].sort_values("field_id"),
        hide_index=True,
        width="stretch",
        column_config={
            "field_id": "Field",
            "soil_source_label": "Primary source",
            "soil_health_score": st.column_config.NumberColumn("Soil Health Score", format="%.1f"),
            "soil_ssurgo_health_score": st.column_config.NumberColumn("SSURGO score", format="%.1f"),
            "soil_soilgrids_health_score": st.column_config.NumberColumn("SoilGrids score", format="%.1f"),
            "soil_health_gap_soilgrids_minus_ssurgo": st.column_config.NumberColumn(
                "Grid − SSURGO", format="%.1f"
            ),
        },
    )
    st.caption(
        "Soil Health Score is a screening index over mapped topsoil properties, not a laboratory "
        "soil health test. SSURGO drainage classes are categorical survey classes."
    )
    with st.expander("Soil data provenance and limitations"):
        for farm_slug, provenance in (dataset.soil_provenance or {}).items():
            st.markdown(f"**Farm `{farm_slug}`**")
            for key in ("ssurgo", "soilgrids"):
                payload = provenance.get(key)
                if not payload:
                    continue
                st.json(payload, expanded=False)

# ------------------------------ Weather tab -------------------------------- #
with tabs[2]:
    st.markdown("### Weather and climate context")
    st.caption(
        "Growing season (April 1 – October 31). Daily GDD uses base 10 °C with "
        "both TMIN and TMAX capped at 30 °C; heat day is TMAX ≥ 32 °C; longest dry run is the longest "
        "June–August run with precipitation < 1 mm."
    )
    if summary.get("weather_shared_across_fields"):
        st.info(
            "All fields share one weather series in this runtime. Weather is shown for year context "
            "and is not a field-level differentiator."
        )
    else:
        st.info(
            "Fields sample a small number of NASA POWER grid cells, so several fields share identical "
            "seasonal weather. Use weather as year context, not as a field ranking."
        )
    st.plotly_chart(
        charts.fig_weather_trend(summary, dataset.reference_year),
        width="stretch",
        config={"displaylogo": False}, theme=None,
    )
    st.caption(
        f"Orange highlight marks the selected reference year ({dataset.reference_year}). Values are "
        "grower means from the shared NASA POWER grid series; 2024–2025 are weather context only."
    )
    weather_rows = summary.get("weather_by_year", [])
    if weather_rows:
        st.markdown("#### Seasonal weather summary by year")
        st.dataframe(
            pd.DataFrame(weather_rows),
            hide_index=True,
            width="stretch",
            column_config={
                "year": "Year",
                "precip_mm": st.column_config.NumberColumn("Precipitation (mm)", format="%.0f"),
                "gdd_c": st.column_config.NumberColumn("GDD (°C·d)", format="%.0f"),
                "heat_days": st.column_config.NumberColumn("Heat days ≥32 °C", format="%.0f"),
                "max_dry_run_days": st.column_config.NumberColumn("Max dry run (days)", format="%.0f"),
                "max_tmax_c": st.column_config.NumberColumn("Max TMAX (°C)", format="%.1f"),
                "fields": "Fields",
            },
        )
    st.markdown("#### Daily weather detail")
    detail_years = sorted(field_years["year"].dropna().astype(int).unique().tolist()) if not field_years.empty else []
    weather_field = st.selectbox(
        "Field for daily weather",
        options=fields["field_id"].astype(str).tolist() if not fields.empty else [],
        key="weather_field",
    )
    if weather_field and detail_years:
        weather_year = st.selectbox(
            "Weather year",
            options=detail_years,
            index=detail_years.index(dataset.reference_year) if dataset.reference_year in detail_years else 0,
            key="weather_year",
        )
        st.plotly_chart(
            charts.fig_weather_detail(dataset.weather_daily, weather_field, int(weather_year)),
            width="stretch",
            config={"displaylogo": False}, theme=None,
        )

# ------------------------------ Crops tab ---------------------------------- #
with tabs[3]:
    st.markdown("### Crop rotation and reference-year acreage")
    crop_col1, crop_col2 = st.columns(2)
    with crop_col1:
        st.plotly_chart(
            charts.fig_rotation_heatmap(
                dataset.crop_history,
                field_order=fields["field_id"].astype(str).tolist() if not fields.empty else None,
            ),
            width="stretch",
            config={"displaylogo": False}, theme=None,
        )
    with crop_col2:
        st.plotly_chart(charts.fig_crop_acres(fields), width="stretch", config={"displaylogo": False}, theme=None)
    st.caption(
        "CDL labels are cropland class fractions per field-year; the heatmap shows the single dominant "
        "class per field-year. CDL history in this runtime covers 2019–2023, capped at the project "
        "data cutoff."
    )
    st.markdown("#### Field-year rotation summary")
    rotation_cols = [
        "field_id",
        "rotation_sequence",
        "rotation_diversity",
        "rotation_years",
        "corn_years",
        "soybean_years",
    ]
    rotation_frame = fields[[column for column in rotation_cols if column in fields.columns]].copy()
    st.dataframe(rotation_frame, hide_index=True, width="stretch")

# --------------------------- Field detail tab ------------------------------ #
with tabs[4]:
    if not fields.empty and detail_field:
        row = fields[fields["field_id"].astype(str) == str(detail_field)].iloc[0]
        st.markdown(f"### Field `{detail_field}`")
        badges = [
            _badge(f"{row.get('crop', 'Unknown')} · {dataset.reference_year}", "orange" if row.get("crop") == "Corn" else "blue"),
            _badge(row.get("soil_source_label", "soil missing"), "green" if not row.get("soil_is_fallback") else "amber"),
            _badge(f"Scouting rank #{_fmt(row.get('scouting_rank'), 0, '', '—')}", "grey"),
            _badge(f"{_fmt(row.get('area_acres'), 0)} acres", "grey"),
        ]
        st.markdown('<div class="source-strip">' + "".join(badges) + "</div>", unsafe_allow_html=True)
        metric_cols = st.columns(6)
        detail_kpis = [
            ("Peak NDVI", _fmt(row.get("ndvi_peak"), 2)),
            ("Variability", _fmt(row.get("variability_rating"), 0)),
            ("Crop Stress", _fmt(row.get("crop_stress_indicator"), 1)),
            ("Scouting Priority", _fmt(row.get("scouting_priority_score"), 1)),
            ("Soil Health", _fmt(row.get("soil_health_score"), 1)),
            ("Season precip", _fmt(row.get("precip_mm"), 0, " mm")),
        ]
        for column, (label, value) in zip(metric_cols, detail_kpis):
            with column:
                st.metric(label, value)

        field_years_available = sorted(
            field_years[field_years["field_id"].astype(str) == str(detail_field)]["year"]
            .dropna()
            .astype(int)
            .unique()
            .tolist()
        )
        storyline_year = st.selectbox(
            "Storyline year",
            options=field_years_available or [dataset.reference_year],
            index=(field_years_available.index(dataset.reference_year) if dataset.reference_year in field_years_available else 0),
            key="storyline_year",
        )
        crop_value = str(row.get("crop") or "")
        st.plotly_chart(
            charts.fig_field_storyline(
                dataset.scenes,
                dataset.weather_daily,
                detail_field,
                int(storyline_year),
                crop=crop_value if int(storyline_year) == dataset.reference_year else "",
            ),
            width="stretch",
            config={"displaylogo": False}, theme=None,
        )
        st.caption(
            "Sentinel-2 scenes are plotted as observations with a dashed connector across gaps wider "
            "than 35 days; NDVI is never interpolated to daily values. Weather is daily NASA POWER."
        )

        info_col1, info_col2 = st.columns(2)
        with info_col1:
            st.markdown("#### Soil profile summary")
            soil_info = pd.DataFrame(
                [
                    ("Dominant SSURGO map unit", row.get("soil_dominant_soil", "")),
                    ("Drainage class", row.get("soil_drainage_class", "")),
                    ("Organic matter (%)", _fmt(row.get("soil_om_pct"), 2)),
                    ("Topsoil pH", _fmt(row.get("soil_ph"), 2)),
                    ("CEC (cmol(+)/kg)", _fmt(row.get("soil_cec"), 1)),
                    ("AWC (in/in)", _fmt(row.get("soil_awc_in_in"), 2)),
                    ("Clay / sand / silt (%)", f"{_fmt(row.get('soil_clay_pct'), 1)} / {_fmt(row.get('soil_sand_pct'), 1)} / {_fmt(row.get('soil_silt_pct'), 1)}"),
                    ("SSURGO score", _fmt(row.get("soil_ssurgo_health_score"), 1)),
                    ("SoilGrids 250 m score", _fmt(row.get("soil_soilgrids_health_score"), 1)),
                    ("Primary source", row.get("soil_source_label", "missing")),
                ],
                columns=["Attribute", "Value"],
            )
            st.dataframe(soil_info, hide_index=True, width="stretch")
        with info_col2:
            st.markdown("#### Field-year metrics")
            fy = field_years[field_years["field_id"].astype(str) == str(detail_field)].copy()
            fy_cols = [
                "year",
                "crop",
                "precip_mm",
                "gdd_c",
                "heat_days",
                "max_dry_run_days",
                "ndvi_peak",
                "variability_rating",
                "crop_stress_indicator",
                "scouting_priority_score",
            ]
            st.dataframe(
                fy[[column for column in fy_cols if column in fy.columns]],
                hide_index=True,
                width="stretch",
                column_config={
                    "ndvi_peak": st.column_config.NumberColumn("Peak NDVI", format="%.2f"),
                    "precip_mm": st.column_config.NumberColumn("Precip (mm)", format="%.0f"),
                    "gdd_c": st.column_config.NumberColumn("GDD", format="%.0f"),
                },
            )
        with st.expander("NDVI scene observations for this field"):
            scenes = dataset.scenes[
                dataset.scenes["field_id"].astype(str) == str(detail_field)
            ].copy()
            if scenes.empty:
                st.info("No Sentinel-2 NDVI scenes available for this field.")
            else:
                scene_cols = [
                    "year",
                    "date",
                    "mean",
                    "p10",
                    "p90",
                    "std",
                    "valid_share",
                    "n_pixels",
                ]
                st.dataframe(
                    scenes[[column for column in scene_cols if column in scenes.columns]],
                    hide_index=True,
                    width="stretch",
                )
    else:
        st.info("Select a field in the sidebar to inspect its detail storyline.")

# ------------------------- Scouting & data tab ----------------------------- #
with tabs[5]:
    st.markdown("### Scouting priority and data transparency")
    priority_cols = [
        "scouting_rank",
        "field_id",
        "crop",
        "area_acres",
        "ndvi_peak",
        "variability_rating",
        "crop_stress_indicator",
        "soil_health_score",
        "soil_source_label",
        "scouting_priority_score",
    ]
    st.dataframe(
        fields[[column for column in priority_cols if column in fields.columns]].sort_values(
            "scouting_priority_score", ascending=False
        ),
        hide_index=True,
        width="stretch",
        column_config={
            "scouting_rank": "Rank",
            "field_id": "Field",
            "area_acres": st.column_config.NumberColumn("Acres", format="%.0f"),
            "ndvi_peak": st.column_config.NumberColumn("Peak NDVI", format="%.2f"),
            "variability_rating": st.column_config.NumberColumn("Variability", format="%.0f"),
            "crop_stress_indicator": st.column_config.NumberColumn("Stress", format="%.1f"),
            "soil_health_score": st.column_config.NumberColumn("Soil health", format="%.1f"),
            "scouting_priority_score": st.column_config.NumberColumn("Priority", format="%.1f"),
        },
    )

    st.markdown("#### Download derived tables")
    download_cols = st.columns(3)
    downloads = [
        ("field_intelligence.csv", fields.to_csv(index=False).encode("utf-8")),
        ("soil_source_comparison.csv", soil_comparison.to_csv(index=False).encode("utf-8")),
        ("field_year_metrics.csv", field_years.to_csv(index=False).encode("utf-8")),
    ]
    for column, (filename, payload) in zip(download_cols, downloads):
        with column:
            st.download_button(
                f"Download {filename}",
                data=payload,
                file_name=filename,
                mime="text/csv",
                width="stretch",
            )

    st.markdown("#### Metric definitions")
    for key, definition in summary.get("metric_definitions", {}).items():
        with st.expander(f"{definition.get('label', key)} — {definition.get('unit', '')}"):
            st.markdown(f"**Direction:** {definition.get('direction', '')}")
            st.markdown(definition.get("description", ""))
            st.markdown(f"**Formula:** {definition.get('formula', '')}")
            details = definition.get("details")
            if details:
                st.json(details, expanded=False)

    with st.expander("Coverage and provenance"):
        st.json({"coverage": coverage, "soil_provenance": dataset.soil_provenance}, expanded=False)

    with st.expander("Warnings and caveats", expanded=bool(dataset.warnings)):
        if dataset.warnings:
            for warning in dataset.warnings:
                st.warning(warning)
        else:
            st.success("No data warnings for this run.")
        for note in summary.get("notes", []):
            st.markdown(f"- {note}")

    with st.expander("Manifest inputs and outputs (from the last CLI run)"):
        manifest_path = (
            dataset.data_root
            / "growers"
            / dataset.grower_slug
            / "derived"
            / "dashboards"
            / f"{dataset.grower_slug}_intelligence"
            / "manifest.json"
        )
        if manifest_path.is_file():
            st.caption(f"`{manifest_path}`")
            st.json(json.loads(manifest_path.read_text(encoding="utf-8")), expanded=False)
        else:
            st.info("Run `run_grower_dashboard.py` to write the runtime tables and manifest.")
