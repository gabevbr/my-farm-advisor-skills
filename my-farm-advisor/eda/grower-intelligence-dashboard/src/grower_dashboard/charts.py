"""Plotly figure builders for the grower intelligence dashboard.

Pure data -> figure functions so chart behavior can be tested without Streamlit
or a browser. Empty/missing data returns a labelled placeholder panel rather
than a blank plot.
"""

from __future__ import annotations

import json
import math
from typing import Any

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from .metrics import SOIL_LABELS

# Every text element drawn on a chart uses black so it stays legible on the
# white chart canvas in both light and dark Streamlit themes.
CHART_TEXT = "#000000"

# Okabe-Ito colorblind-safe palette.
PALETTE = {
    "blue": "#0072B2",
    "orange": "#D55E00",
    "green": "#009E73",
    "sky": "#56B4E9",
    "yellow": "#F0E442",
    "vermilion": "#D55E00",
    "purple": "#CC79A7",
    "grey": "#8C8C8C",
    "ink": "#1F2937",
    "grid": "#E5E7EB",
}
CROP_COLORS = {
    "Corn": PALETTE["orange"],
    "Soybeans": PALETTE["blue"],
    "Grass/Pasture": PALETTE["green"],
    "Other": PALETTE["grey"],
}
MAP_METRICS: dict[str, dict[str, str]] = {
    "scouting_priority_score": {
        "label": "Scouting Priority (higher = scout sooner)",
        "colorscale": "YlOrRd",
        "kind": "continuous",
    },
    "soil_health_score": {
        "label": "Soil Health Score (higher = better)",
        "colorscale": "RdYlGn",
        "kind": "continuous",
    },
    "ndvi_peak": {
        "label": "Peak NDVI",
        "colorscale": "YlGn",
        "kind": "continuous",
    },
    "variability_rating": {
        "label": "Field Variability Rating (higher = more uniform)",
        "colorscale": "RdYlGn",
        "kind": "continuous",
    },
    "crop_stress_indicator": {
        "label": "Crop Stress Indicator (higher = more stress)",
        "colorscale": "YlOrRd",
        "kind": "continuous",
    },
    "crop": {
        "label": "Crop in reference year",
        "colorscale": "",
        "kind": "categorical",
    },
}


def _natural_key(value: object) -> tuple:
    import re

    parts = re.split(r"(\d+)", str(value))
    return tuple((0, int(part)) if part.isdigit() else (1, part.casefold()) for part in parts)


def _force_black_chart_text(fig: go.Figure) -> go.Figure:
    """Force every chart text element to explicit black.

    Streamlit's default Plotly theme follows the app's light/dark mode and can
    inject light text, so the dashboard passes ``theme=None`` and the builders
    also set font colours directly.
    """
    fig.update_layout(
        font=dict(color=CHART_TEXT),
        title=dict(font=dict(color=CHART_TEXT)),
        legend=dict(
            font=dict(color=CHART_TEXT),
            title=dict(font=dict(color=CHART_TEXT)),
        ),
        hoverlabel=dict(font=dict(color=CHART_TEXT)),
    )
    fig.update_xaxes(tickfont=dict(color=CHART_TEXT), title_font=dict(color=CHART_TEXT))
    fig.update_yaxes(tickfont=dict(color=CHART_TEXT), title_font=dict(color=CHART_TEXT))
    fig.update_annotations(font=dict(color=CHART_TEXT))
    if bool(fig.layout.coloraxis):
        fig.update_coloraxes(
            colorbar=dict(
                tickfont=dict(color=CHART_TEXT),
                title=dict(font=dict(color=CHART_TEXT)),
            )
        )
    for index, trace in enumerate(fig.data):
        if getattr(trace, "textfont", None) is not None:
            fig.data[index].update(textfont=dict(color=CHART_TEXT))
        if getattr(trace, "colorbar", None) is not None:
            fig.data[index].update(
                colorbar=dict(
                    tickfont=dict(color=CHART_TEXT),
                    title=dict(font=dict(color=CHART_TEXT)),
                )
            )
    return fig


def _title_dict(title: str, context: str = "") -> dict[str, Any]:
    payload: dict[str, Any] = {
        "text": title,
        "x": 0.01,
        "xanchor": "left",
        "font": dict(size=17, color=CHART_TEXT),
    }
    if context:
        payload["subtitle"] = {
            "text": context,
            "font": dict(size=12, color=CHART_TEXT),
        }
    return payload


def _style(
    fig: go.Figure, *, title: str, height: int = 420, context: str = ""
) -> go.Figure:
    fig.update_layout(
        title=_title_dict(title, context),
        height=height,
        margin=dict(l=24, r=24, t=82 if context else 62, b=36),
        paper_bgcolor="white",
        plot_bgcolor="white",
        font=dict(color=CHART_TEXT, size=12),
        hoverlabel=dict(bgcolor="white", font=dict(color=CHART_TEXT), font_size=12),
    )
    fig.update_xaxes(showgrid=False, linecolor="#D1D5DB", zeroline=False)
    fig.update_yaxes(showgrid=True, gridcolor=PALETTE["grid"], linecolor="#D1D5DB", zeroline=False)
    return _force_black_chart_text(fig)


def placeholder_figure(message: str, *, height: int = 320) -> go.Figure:
    fig = go.Figure()
    fig.add_annotation(
        x=0.5,
        y=0.5,
        xref="paper",
        yref="paper",
        text=message,
        showarrow=False,
        font=dict(size=14, color=CHART_TEXT),
        align="center",
    )
    fig.update_xaxes(visible=False)
    fig.update_yaxes(visible=False)
    fig.update_layout(
        height=height,
        margin=dict(l=12, r=12, t=12, b=12),
        paper_bgcolor="white",
        font=dict(color=CHART_TEXT),
    )
    return _force_black_chart_text(fig)


def _crop_color(crop: str) -> str:
    if crop in CROP_COLORS:
        return CROP_COLORS[crop]
    extra = [PALETTE["green"], PALETTE["purple"], PALETTE["sky"], PALETTE["yellow"]]
    index = abs(hash(str(crop))) % len(extra)
    return extra[index]


def _boxes_overlap(a: tuple[float, float, float, float], b: tuple[float, float, float, float], pad: float) -> bool:
    return not (
        a[2] + pad < b[0]
        or b[2] + pad < a[0]
        or a[3] + pad < b[1]
        or b[3] + pad < a[1]
    )


def _circle_hits_box(cx: float, cy: float, radius: float, box: tuple[float, float, float, float], pad: float) -> bool:
    nearest_x = min(max(cx, box[0]), box[2])
    nearest_y = min(max(cy, box[1]), box[3])
    return (nearest_x - cx) ** 2 + (nearest_y - cy) ** 2 < (radius + pad) ** 2


def _place_scatter_labels(
    labels: list[str],
    xs: list[float],
    ys: list[float],
    radii: list[float],
    *,
    x_range: tuple[float, float],
    y_range: tuple[float, float],
    plot_width: float = 830.0,
    plot_height: float = 360.0,
    obstacles: list[tuple[str, float, float]] | None = None,
) -> dict[int, tuple[float, float, bool]]:
    """Greedy collision-free label offsets in pixel space around scatter bubbles."""
    span_x = max(x_range[1] - x_range[0], 1e-9)
    span_y = max(y_range[1] - y_range[0], 1e-9)
    px = [(value - x_range[0]) / span_x * plot_width for value in xs]
    py = [(value - y_range[0]) / span_y * plot_height for value in ys]
    widths = [6.4 * len(str(text)) + 10.0 for text in labels]
    height = 17.0
    angle_order = [
        0.0,
        90.0,
        180.0,
        270.0,
        45.0,
        135.0,
        225.0,
        315.0,
        22.5,
        67.5,
        112.5,
        157.5,
        202.5,
        247.5,
        292.5,
        337.5,
    ]
    placed_boxes: list[tuple[float, float, float, float]] = []
    for text, ox, oy in obstacles or []:
        width = 6.4 * len(text) + 10.0
        cx = (ox - x_range[0]) / span_x * plot_width
        cy = (oy - y_range[0]) / span_y * plot_height
        placed_boxes.append((cx - width / 2.0, cy - height / 2.0, cx + width / 2.0, cy + height / 2.0))

    order = sorted(
        range(len(labels)),
        key=lambda i: (
            -sum(
                1
                for j in range(len(labels))
                if j != i and math.hypot(px[i] - px[j], py[i] - py[j]) < 78.0
            ),
            str(labels[i]),
        ),
    )
    offsets: dict[int, tuple[float, float, bool]] = {}
    for index in order:
        width = widths[index]
        own_cx, own_cy = px[index], py[index]
        chosen: tuple[float, float, float, float, float] | None = None
        for gap in (4.0, 10.0, 18.0, 28.0, 40.0, 54.0, 70.0, 88.0, 108.0, 130.0):
            for angle in angle_order:
                ux = math.cos(math.radians(angle))
                uy = math.sin(math.radians(angle))
                support = abs(ux) * width / 2.0 + abs(uy) * height / 2.0
                distance = radii[index] + gap + support
                cx = own_cx + ux * distance
                cy = own_cy + uy * distance
                box = (cx - width / 2.0, cy - height / 2.0, cx + width / 2.0, cy + height / 2.0)
                if (
                    box[0] < 3.0
                    or box[1] < 3.0
                    or box[2] > plot_width - 3.0
                    or box[3] > plot_height - 3.0
                ):
                    continue
                if any(
                    _circle_hits_box(px[j], py[j], radii[j], box, 3.0)
                    for j in range(len(labels))
                ):
                    continue
                if any(_boxes_overlap(box, other, 4.0) for other in placed_boxes):
                    continue
                chosen = (cx, cy, box[0], box[1], distance)
                placed_boxes.append(box)
                break
            if chosen is not None:
                break
        if chosen is None:
            # Deterministic fallback: push right of the bubble.
            distance = radii[index] + 10.0 + width / 2.0
            cx = own_cx + distance
            cy = own_cy
            box = (cx - width / 2.0, cy - height / 2.0, cx + width / 2.0, cy + height / 2.0)
            placed_boxes.append(box)
            chosen = (cx, cy, box[0], box[1], distance)
        cx, cy, _, _, distance = chosen
        dx = cx - own_cx
        dy = cy - own_cy
        show_arrow = distance - support > radii[index] + 16.0
        offsets[index] = (dx, dy, show_arrow)
    return offsets


def fig_soil_scatter(fields: pd.DataFrame, *, context: str = "") -> go.Figure:
    data = fields.dropna(subset=["soil_ph", "soil_om_pct"]).reset_index(drop=True)
    if data.empty:
        return placeholder_figure("No soil pH / organic matter data available for this grower.")
    data = data.sort_values("field_id", key=lambda s: s.map(_natural_key)).reset_index(drop=True)
    fig = px.scatter(
        data,
        x="soil_ph",
        y="soil_om_pct",
        size="area_acres",
        color="soil_health_score",
        color_continuous_scale="RdYlGn",
        range_color=[0, 100],
        hover_name="field_id",
        hover_data={
            "soil_ph": ":.2f",
            "soil_om_pct": ":.2f",
            "soil_health_score": ":.0f",
            "soil_drainage_class": True,
            "soil_source_label": True,
            "area_acres": ":.0f",
        },
        text="field_id",
        size_max=38,
    )
    fig.update_traces(
        text=None,
        marker_line_width=1,
        marker_line_color="white",
        hoverlabel=dict(bgcolor="white", font=dict(color=CHART_TEXT)),
    )
    y_max = float(data["soil_om_pct"].max()) if data["soil_om_pct"].notna().any() else 5.0
    y_min = float(data["soil_om_pct"].min()) if data["soil_om_pct"].notna().any() else 0.0
    y_pad = max((y_max - y_min) * 0.14, 0.25)
    x_max = float(data["soil_ph"].max()) if data["soil_ph"].notna().any() else 7.5
    x_min = float(data["soil_ph"].min()) if data["soil_ph"].notna().any() else 5.5
    x_pad = max((x_max - x_min) * 0.14, 0.12)
    x_range = (x_min - x_pad, x_max + x_pad)
    y_range = (y_min - y_pad, y_max + y_pad)
    band_lo = max(6.0, x_range[0])
    band_hi = min(7.0, x_range[1])
    band_obstacles: list[tuple[str, float, float]] = []
    if band_hi > band_lo:
        band_x = (band_lo + band_hi) / 2.0
        band_y = y_range[1] - y_pad * 0.35
        band_obstacles.append(("pH 6–7 optimum band", band_x, band_y))
    if "area_acres" in data.columns:
        areas = pd.to_numeric(data["area_acres"], errors="coerce")
        fill_value = float(areas.min()) if areas.notna().any() else 1.0
        areas = areas.fillna(fill_value).astype(float)
    else:
        areas = pd.Series([1.0] * len(data))
    max_area = float(areas.max()) if float(areas.max()) > 0 else 1.0
    radii = [
        0.5 * 38.0 * math.sqrt(max(float(area), 0.0) / max_area) + 2.0
        for area in areas
    ]
    offsets = _place_scatter_labels(
        data["field_id"].astype(str).tolist(),
        data["soil_ph"].astype(float).tolist(),
        data["soil_om_pct"].astype(float).tolist(),
        radii,
        x_range=x_range,
        y_range=y_range,
        obstacles=band_obstacles,
    )
    for index, (_, row) in enumerate(data.iterrows()):
        dx, dy, show_arrow = offsets[index]
        fig.add_annotation(
            x=float(row["soil_ph"]),
            y=float(row["soil_om_pct"]),
            xref="x",
            yref="y",
            text=str(row["field_id"]),
            showarrow=show_arrow,
            arrowhead=0,
            arrowwidth=1,
            arrowcolor="#64748B",
            xshift=int(round(dx)),
            yshift=int(round(dy)),
            xanchor="center",
            yanchor="middle",
            font=dict(size=11, color=CHART_TEXT),
            bgcolor="rgba(255,255,255,0.88)",
            borderpad=1,
        )
    fig.add_vrect(x0=6.0, x1=7.0, fillcolor="#009E73", opacity=0.08, line_width=0, layer="below")
    if band_hi > band_lo:
        fig.add_annotation(
            x=band_x,
            y=band_y,
            text="pH 6–7 optimum band",
            showarrow=False,
            font=dict(size=11, color=CHART_TEXT),
        )
    fig.update_xaxes(title="Topsoil pH (0–30 cm)", range=list(x_range))
    fig.update_yaxes(title="Organic matter (%)", range=list(y_range))
    fig.update_layout(
        coloraxis_colorbar=dict(
            title=dict(text="Soil Health<br>Score", font=dict(color=CHART_TEXT)),
            tickfont=dict(color=CHART_TEXT),
        )
    )
    return _style(
        fig,
        title="Soil condition: pH vs organic matter (bubble = field acreage)",
        height=460,
        context=context,
    )


def fig_soil_components(fields: pd.DataFrame, *, context: str = "") -> go.Figure:
    components = [
        ("organic_matter", "soil_contrib_organic_matter"),
        ("ph", "soil_contrib_ph"),
        ("drainage", "soil_contrib_drainage"),
        ("awc", "soil_contrib_awc"),
        ("cec", "soil_contrib_cec"),
    ]
    data = fields.dropna(subset=["soil_health_score"]).copy()
    if data.empty:
        return placeholder_figure("No Soil Health Score data available.")
    data = data.sort_values("soil_health_score", ascending=True, key=lambda s: s)
    order = data["field_id"].astype(str).tolist()
    rows = []
    for _, row in data.iterrows():
        for key, column in components:
            rows.append(
                {
                    "field_id": str(row["field_id"]),
                    "component": SOIL_LABELS[key],
                    "points": row.get(column, np.nan),
                }
            )
    long = pd.DataFrame(rows)
    color_map = {
        SOIL_LABELS["organic_matter"]: "#0072B2",
        SOIL_LABELS["ph"]: "#009E73",
        SOIL_LABELS["drainage"]: "#56B4E9",
        SOIL_LABELS["awc"]: "#CC79A7",
        SOIL_LABELS["cec"]: "#E69F00",
    }
    fig = px.bar(
        long,
        x="points",
        y="field_id",
        color="component",
        orientation="h",
        category_orders={"field_id": order, "component": list(color_map)},
        color_discrete_map=color_map,
        hover_data={"points": ":.1f"},
    )
    fig.update_layout(barmode="stack", legend_title_text="Weighted contribution")
    fig.update_xaxes(title="Weighted points toward Soil Health Score (0–100)", range=[0, 102])
    fig.update_yaxes(title="")
    return _style(
        fig,
        title="Soil Health Score composition by field",
        height=460,
        context=context,
    )


def fig_ndvi_by_field(fields: pd.DataFrame, year: int, *, context: str = "") -> go.Figure:
    data = fields.dropna(subset=["ndvi_peak"]).copy()
    if data.empty:
        return placeholder_figure(f"No valid Sentinel-2 NDVI scenes for {year}.")
    data = data.sort_values("ndvi_peak", ascending=True)
    data["crop"] = data["crop"].fillna("Unknown").astype(str)
    fig = px.bar(
        data,
        x="ndvi_peak",
        y="field_id",
        color="crop",
        orientation="h",
        category_orders={"field_id": data["field_id"].astype(str).tolist()[::-1]},
        color_discrete_map={key: _crop_color(key) for key in data["crop"].unique()},
        hover_data={
            "ndvi_peak": ":.3f",
            "ndvi_peak_date": True,
            "variability_rating": ":.0f",
            "crop_purity_pct": ":.1f",
        },
        text=data["ndvi_peak"].map(lambda value: f"{value:.2f}"),
    )
    fig.update_traces(
        textposition="outside",
        textfont=dict(color=CHART_TEXT),
        cliponaxis=False,
    )
    mean_peak = float(data["ndvi_peak"].mean())
    fig.add_vline(
        x=mean_peak,
        line_dash="dash",
        line_color=PALETTE["ink"],
        layer="below",
        annotation_text=f"Grower mean {mean_peak:.2f}",
        annotation_position="top",
    )
    missing = len(fields) - len(data)
    if missing > 0:
        fig.add_annotation(
            x=0.99,
            y=0.02,
            xref="paper",
            yref="paper",
            xanchor="right",
            text=f"{missing} field(s) have no valid NDVI scene for {year}",
            showarrow=False,
            font=dict(size=11, color=CHART_TEXT),
        )
    fig.update_xaxes(title="Peak valid scene NDVI", range=[0, 1.16])
    fig.update_yaxes(title="")
    fig.update_layout(legend_title_text="CDL crop")
    return _style(
        fig,
        title=f"Peak-season NDVI by field ({year})",
        height=460,
        context=context,
    )


def fig_scouting_priority(fields: pd.DataFrame, *, context: str = "") -> go.Figure:
    data = fields.dropna(subset=["scouting_priority_score"]).copy()
    if data.empty:
        return placeholder_figure("Scouting Priority Score unavailable (needs NDVI, variability and soil).")
    data = data.sort_values("scouting_priority_score", ascending=True)
    data["crop"] = data.get("crop", "Unknown").fillna("Unknown").astype(str)
    fig = px.bar(
        data,
        x="scouting_priority_score",
        y="field_id",
        orientation="h",
        category_orders={"field_id": data["field_id"].astype(str).tolist()[::-1]},
        color="crop",
        color_discrete_map={crop: _crop_color(crop) for crop in data["crop"].unique()},
        hover_data={
            "scouting_priority_score": ":.1f",
            "crop_stress_indicator": ":.1f",
            "variability_rating": ":.0f",
            "soil_health_score": ":.0f",
        },
        text=data["scouting_priority_score"].map(lambda value: f"{value:.0f}"),
    )
    fig.update_traces(textposition="outside", cliponaxis=False)
    fig.update_xaxes(title="Scouting Priority Score (0–100, higher = scout sooner)", range=[0, 108])
    fig.update_yaxes(title="")
    fig.update_layout(legend_title_text="CDL crop")
    return _style(
        fig, title="Scouting priority across fields", height=460, context=context
    )


def fig_correlation_heatmap(fields: pd.DataFrame, *, context: str = "") -> go.Figure:
    columns = {
        "ndvi_peak": "Peak NDVI",
        "ndvi_peak_spread": "NDVI spread",
        "soil_health_score": "Soil health",
        "soil_ph": "Soil pH",
        "soil_om_pct": "Organic matter",
        "soil_awc_in_in": "AWC",
        "soil_cec": "CEC",
        "area_acres": "Acreage",
        "crop_stress_indicator": "Crop stress",
        "scouting_priority_score": "Scouting priority",
    }
    present = {column: label for column, label in columns.items() if column in fields.columns}
    numeric = fields[list(present)].apply(pd.to_numeric, errors="coerce")
    numeric = numeric.loc[:, numeric.notna().sum() >= 3]
    if numeric.shape[1] < 2:
        return placeholder_figure("Not enough numeric field indicators for a correlation view.")
    corr = numeric.corr()
    labels = [present[column] for column in corr.columns]
    fig = go.Figure(
        data=go.Heatmap(
            z=corr.values,
            x=labels,
            y=labels,
            zmin=-1,
            zmax=1,
            zmid=0,
            colorscale="RdBu_r",
            text=np.round(corr.values, 2),
            texttemplate="%{text}",
            textfont=dict(size=10, color=CHART_TEXT),
            colorbar=dict(
                title=dict(text="Pearson r", font=dict(color=CHART_TEXT)),
                tickfont=dict(color=CHART_TEXT),
            ),
            hoverongaps=False,
        )
    )
    fig.update_layout(
        title=_title_dict(
            f"Relationships between field indicators (n = {len(numeric)} fields with data)",
            context,
        ),
        height=560,
        margin=dict(l=24, r=24, t=102 if context else 82, b=90),
        paper_bgcolor="white",
        font=dict(color=CHART_TEXT, size=11),
    )
    fig.update_xaxes(tickangle=-35)
    fig.add_annotation(
        x=0.0,
        y=-0.22,
        xref="paper",
        yref="paper",
        text=(
            f"Small sample ({len(numeric)} fields); descriptive only. Weather is shared across "
            "fields and excluded from this correlation."
        ),
        showarrow=False,
        font=dict(size=10, color=CHART_TEXT),
        xanchor="left",
    )
    return _force_black_chart_text(fig)


def fig_rotation_heatmap(
    crop_history: pd.DataFrame,
    field_order: list[str] | None = None,
    *,
    context: str = "",
) -> go.Figure:
    if crop_history is None or crop_history.empty:
        return placeholder_figure("No CDL crop history available.")
    frame = crop_history.copy()
    frame["field_id"] = frame["field_id"].astype(str)
    frame["year"] = pd.to_numeric(frame["year"], errors="coerce")
    frame["pct"] = pd.to_numeric(frame["pct"], errors="coerce")
    frame = frame.dropna(subset=["year"])
    dominant = (
        frame.sort_values("pct", ascending=False)
        .groupby(["field_id", "year"], as_index=False)
        .first()
    )
    pivot = dominant.pivot(index="field_id", columns="year", values="crop_name")
    years = sorted(int(year) for year in pivot.columns)
    pivot = pivot.reindex(columns=years)
    fields = field_order or sorted(pivot.index.astype(str).tolist(), key=_natural_key)
    pivot = pivot.reindex([f for f in fields if f in pivot.index])
    crops = sorted({str(value) for value in pivot.to_numpy().ravel() if isinstance(value, str) and value})
    crops = [crop for crop in ("Corn", "Soybeans", "Grass/Pasture", "Other") if crop in crops] + [
        crop for crop in crops if crop not in {"Corn", "Soybeans", "Grass/Pasture", "Other"}
    ]
    code = {crop: index for index, crop in enumerate(crops)}
    z = [[code.get(str(value), None) for value in row] for row in pivot.to_numpy()]
    if crops:
        # Discrete colorscale: one color band per category.
        colors = [_crop_color(crop) for crop in crops]
        colorscale = []
        for index, color in enumerate(colors):
            low = index / len(colors)
            high = (index + 1) / len(colors)
            colorscale.append([low, color])
            colorscale.append([high, color])
    else:
        colorscale = [[0, PALETTE["grey"]], [1, PALETTE["grey"]]]
    fig = go.Figure(
        data=go.Heatmap(
            z=z,
            x=[str(year) for year in years],
            y=pivot.index.astype(str).tolist(),
            text=pivot.map(lambda value: str(value) if pd.notna(value) else "—").to_numpy(),
            texttemplate="%{text}",
            textfont=dict(size=10, color=CHART_TEXT),
            colorscale=colorscale,
            zmin=-0.5,
            zmax=max(len(crops) - 0.5, 0.5),
            showscale=True,
            colorbar=dict(
                tickvals=list(range(len(crops))),
                ticktext=crops,
                tickfont=dict(color=CHART_TEXT),
                title=dict(text="Dominant CDL crop", font=dict(color=CHART_TEXT)),
                len=0.75,
            ),
            xgap=2,
            ygap=2,
            hoverongaps=False,
        )
    )
    fig.update_xaxes(title="CDL year", type="category")
    fig.update_yaxes(title="", autorange="reversed")
    fig.update_layout(title=_title_dict("Crop rotation history (dominant CDL class)", context))
    fig.update_layout(
        height=max(440 if context else 420, 32 * len(pivot) + (170 if context else 150)),
        margin=dict(l=24, r=24, t=90 if context else 70, b=40),
        paper_bgcolor="white",
        font=dict(color=CHART_TEXT, size=12),
    )
    return _force_black_chart_text(fig)


def fig_crop_acres(fields: pd.DataFrame, *, context: str = "") -> go.Figure:
    data = fields.dropna(subset=["crop"]).copy()
    if data.empty:
        return placeholder_figure("No crop labels available for the reference year.")
    grouped = data.groupby("crop", as_index=False)["area_acres"].sum().sort_values("area_acres", ascending=True)
    fig = px.bar(
        grouped,
        x="area_acres",
        y="crop",
        orientation="h",
        color="crop",
        color_discrete_map={crop: _crop_color(crop) for crop in grouped["crop"].astype(str)},
        text=grouped["area_acres"].map(lambda value: f"{value:,.0f} ac"),
    )
    fig.update_traces(textposition="outside", cliponaxis=False)
    fig.update_layout(showlegend=False)
    fig.update_xaxes(title="Acres")
    fig.update_yaxes(title="")
    return _style(fig, title="Crop acreage in reference year", height=360, context=context)


def fig_weather_trend(
    summary: dict[str, Any], selected_year: int, *, context: str = ""
) -> go.Figure:
    rows = summary.get("weather_by_year") or []
    if not rows:
        return placeholder_figure("No weather summary available.")
    frame = pd.DataFrame(rows).sort_values("year")
    years = frame["year"].astype(int).astype(str).tolist()
    selected = str(selected_year)
    colors = [PALETTE["orange"] if year == selected else PALETTE["blue"] for year in years]
    fig = make_subplots(
        rows=2,
        cols=1,
        shared_xaxes=True,
        vertical_spacing=0.14,
        subplot_titles=("Season precipitation (mm, Apr 1 – Oct 31)", "Season GDD (base 10 °C, cap 30 °C)"),
    )
    fig.add_trace(
        go.Bar(
            x=years,
            y=frame["precip_mm"],
            marker_color=colors,
            text=[f"{value:.0f}" if pd.notna(value) else "—" for value in frame["precip_mm"]],
            textposition="outside",
            name="Precipitation",
            hovertemplate="%{x}: %{y:.0f} mm<extra></extra>",
        ),
        row=1,
        col=1,
    )
    fig.add_trace(
        go.Scatter(
            x=years,
            y=frame["gdd_c"],
            mode="lines+markers+text",
            line=dict(color=PALETTE["green"], width=2.5),
            marker=dict(size=9, color=PALETTE["green"]),
            text=[f"{value:,.0f}" if pd.notna(value) else "—" for value in frame["gdd_c"]],
            textposition="top center",
            name="GDD",
            hovertemplate="%{x}: %{y:,.0f} GDD<extra></extra>",
        ),
        row=2,
        col=1,
    )
    selected_position = next((index for index, year in enumerate(years) if year == selected), None)
    if selected_position is not None:
        fig.add_vrect(
            x0=selected_position - 0.5,
            x1=selected_position + 0.5,
            fillcolor="rgba(213,94,0,0.08)",
            line_width=0,
            layer="below",
            row=1,
            col=1,
        )
    precip_values = pd.to_numeric(frame["precip_mm"], errors="coerce")
    gdd_values = pd.to_numeric(frame["gdd_c"], errors="coerce")
    if precip_values.notna().any():
        p_max = float(precip_values.max())
        fig.update_yaxes(range=[0, p_max * 1.2], row=1, col=1)
    if gdd_values.notna().any():
        g_min, g_max = float(gdd_values.min()), float(gdd_values.max())
        g_pad = max((g_max - g_min) * 0.25, 40.0)
        fig.update_yaxes(range=[g_min - g_pad, g_max + g_pad], row=2, col=1)
    fig.update_xaxes(type="category", title="Year (orange = selected)", row=2, col=1)
    fig.update_yaxes(title="Precipitation (mm)", row=1, col=1)
    fig.update_yaxes(title="GDD (°C-days)", row=2, col=1)
    fig.update_traces(cliponaxis=False, selector=dict(type="bar"))
    fig.update_traces(cliponaxis=False, selector=dict(type="scatter"))
    fig.update_layout(
        title=_title_dict(
            "Season weather by year (April 1 – October 31; grower-wide NASA POWER series)",
            context,
        ),
        height=540 if context else 520,
        margin=dict(l=24, r=24, t=112 if context else 90, b=40),
        showlegend=False,
        paper_bgcolor="white",
        plot_bgcolor="white",
        font=dict(color=CHART_TEXT, size=12),
    )
    fig.update_xaxes(showgrid=False)
    fig.update_yaxes(gridcolor=PALETTE["grid"], zeroline=False)
    return _force_black_chart_text(fig)


def fig_weather_detail(
    weather_daily: pd.DataFrame, field_id: str, year: int, *, context: str = ""
) -> go.Figure:
    if weather_daily is None or weather_daily.empty:
        return placeholder_figure("Daily weather table not available.")
    frame = weather_daily[
        (weather_daily["field_id"].astype(str) == str(field_id))
        & (pd.to_datetime(weather_daily["date"]).dt.year == int(year))
    ].copy()
    if frame.empty:
        return placeholder_figure(f"No daily weather rows for {field_id} in {year}.")
    frame["date"] = pd.to_datetime(frame["date"])
    frame = frame.sort_values("date")
    season = frame[(frame["date"].dt.month > 4) | ((frame["date"].dt.month == 4) & (frame["date"].dt.day >= 1))]
    season = season[(season["date"].dt.month < 10) | ((season["date"].dt.month == 10) & (season["date"].dt.day <= 31))]
    plot = season if not season.empty else frame
    precip = pd.to_numeric(plot.get("PRECTOTCORR"), errors="coerce").fillna(0.0)
    tmax = pd.to_numeric(plot.get("T2M_MAX"), errors="coerce")
    tmin = pd.to_numeric(plot.get("T2M_MIN"), errors="coerce")
    fig = make_subplots(
        rows=2,
        cols=1,
        shared_xaxes=True,
        vertical_spacing=0.12,
        subplot_titles=("Daily precipitation (mm)", "Daily TMAX / TMIN (°C)"),
    )
    fig.add_trace(
        go.Bar(x=plot["date"], y=precip, marker_color=PALETTE["blue"], name="Precipitation", hovertemplate="%{x|%b %d}: %{y:.1f} mm<extra></extra>"),
        row=1,
        col=1,
    )
    fig.add_trace(
        go.Scatter(x=plot["date"], y=tmax, mode="lines", line=dict(color=PALETTE["orange"], width=1.8), name="TMAX", hovertemplate="%{x|%b %d}: %{y:.1f} °C<extra></extra>"),
        row=2,
        col=1,
    )
    fig.add_trace(
        go.Scatter(x=plot["date"], y=tmin, mode="lines", line=dict(color=PALETTE["sky"], width=1.8), name="TMIN", hovertemplate="%{x|%b %d}: %{y:.1f} °C<extra></extra>"),
        row=2,
        col=1,
    )
    fig.add_hline(y=32.0, line_dash="dot", line_color=PALETTE["orange"], row=2, col=1, annotation_text="32 °C heat threshold", annotation_position="top left")
    fig.update_layout(
        title=_title_dict(f"Season weather detail — {field_id} {year}", context),
        height=540 if context else 520,
        margin=dict(l=24, r=24, t=112 if context else 90, b=40),
        legend=dict(orientation="h", y=1.08, x=0),
        paper_bgcolor="white",
        plot_bgcolor="white",
        font=dict(color=CHART_TEXT, size=12),
    )
    fig.update_xaxes(showgrid=False)
    fig.update_yaxes(gridcolor=PALETTE["grid"], zeroline=False)
    return _force_black_chart_text(fig)


def _break_large_gaps(dates: pd.Series, values: pd.Series, max_gap_days: int = 35) -> tuple[list, list]:
    x_out: list[Any] = []
    y_out: list[Any] = []
    previous = None
    for date, value in zip(dates, values):
        if previous is not None and (date - previous).days > max_gap_days:
            x_out.append(None)
            y_out.append(None)
        x_out.append(date)
        y_out.append(value)
        previous = date
    return x_out, y_out


def fig_field_storyline(
    scenes: pd.DataFrame,
    weather_daily: pd.DataFrame,
    field_id: str,
    year: int,
    crop: str = "",
    *,
    context: str = "",
) -> go.Figure:
    scene_frame = scenes[
        (scenes["field_id"].astype(str) == str(field_id)) & (scenes["year"].astype(int) == int(year))
    ].copy() if scenes is not None and not scenes.empty else pd.DataFrame()
    weather_frame = (
        weather_daily[
            (weather_daily["field_id"].astype(str) == str(field_id))
            & (pd.to_datetime(weather_daily["date"]).dt.year == int(year))
        ].copy()
        if weather_daily is not None and not weather_daily.empty
        else pd.DataFrame()
    )
    if scene_frame.empty and weather_frame.empty:
        return placeholder_figure(f"No NDVI or weather observations for {field_id} in {year}.")
    fig = make_subplots(
        rows=2,
        cols=1,
        shared_xaxes=True,
        vertical_spacing=0.12,
        subplot_titles=("Sentinel-2 NDVI (scene observations, never daily-interpolated)", "Daily precipitation (mm)"),
        row_heights=[0.58, 0.42],
    )
    if not scene_frame.empty:
        scene_frame["date"] = pd.to_datetime(scene_frame["date"])
        valid = scene_frame[scene_frame["mean"].notna()].sort_values("date")
        if not valid.empty:
            x_line, y_line = _break_large_gaps(valid["date"], valid["mean"], max_gap_days=35)
            fig.add_trace(
                go.Scatter(
                    x=x_line,
                    y=y_line,
                    mode="lines",
                    line=dict(color=PALETTE["green"], width=2),
                    connectgaps=False,
                    showlegend=False,
                    hoverinfo="skip",
                ),
                row=1,
                col=1,
            )
            valid["valid_pct"] = pd.to_numeric(valid.get("valid_share"), errors="coerce") * 100.0
            valid["spread"] = pd.to_numeric(valid.get("p90"), errors="coerce") - pd.to_numeric(valid.get("p10"), errors="coerce")
            fig.add_trace(
                go.Scatter(
                    x=valid["date"],
                    y=valid["mean"],
                    mode="markers",
                    marker=dict(
                        color=PALETTE["green"],
                        size=10,
                        line=dict(color="white", width=1.5),
                    ),
                    customdata=np.stack([valid["valid_pct"], valid["spread"]], axis=-1),
                    hovertemplate="%{x|%b %d}: NDVI %{y:.3f}<br>valid pixels %{customdata[0]:.0f}%<br>p10–p90 spread %{customdata[1]:.2f}<extra></extra>",
                    showlegend=False,
                ),
                row=1,
                col=1,
            )
        else:
            fig.add_annotation(x=0.5, y=0.88, xref="paper", yref="paper", text=f"No valid NDVI scene for {field_id} in {year}", showarrow=False, font=dict(size=12, color=CHART_TEXT))
    else:
        fig.add_annotation(x=0.5, y=0.88, xref="paper", yref="paper", text=f"No NDVI scenes for {field_id} in {year}", showarrow=False, font=dict(size=12, color=CHART_TEXT))
    if not weather_frame.empty:
        weather_frame["date"] = pd.to_datetime(weather_frame["date"])
        weather_frame = weather_frame.sort_values("date")
        precip = pd.to_numeric(weather_frame.get("PRECTOTCORR"), errors="coerce").fillna(0.0)
        fig.add_trace(
            go.Bar(x=weather_frame["date"], y=precip, marker_color=PALETTE["blue"], name="Precipitation", hovertemplate="%{x|%b %d}: %{y:.1f} mm<extra></extra>", showlegend=False),
            row=2,
            col=1,
        )
    fig.update_yaxes(title="NDVI", range=[0, 1], row=1, col=1)
    fig.update_yaxes(title="Precipitation (mm)", row=2, col=1)
    fig.update_xaxes(showgrid=False)
    fig.update_xaxes(title="Date", row=2, col=1)
    title = f"Field season storyline — {field_id} {year}"
    if crop:
        title += f" ({crop})"
    fig.update_layout(
        title=_title_dict(title, context),
        height=580 if context else 560,
        margin=dict(l=24, r=24, t=108 if context else 86, b=40),
        paper_bgcolor="white",
        plot_bgcolor="white",
        font=dict(color=CHART_TEXT, size=12),
        hovermode="closest",
    )
    fig.update_yaxes(gridcolor=PALETTE["grid"], zeroline=False)
    return _force_black_chart_text(fig)


def fig_soil_source_comparison(
    soil_comparison: pd.DataFrame, *, context: str = ""
) -> go.Figure:
    """Paired per-field Soil Health Score: SSURGO primary vs SoilGrids cross-check.

    Scores cluster in a narrow band, so a per-field dumbbell plot is far more
    readable than a scatter in a crowded corner: the connecting segment is the
    systematic source gap for that field.
    """
    required = {"field_id", "ssurgo_health_score", "soilgrids_health_score"}
    if soil_comparison is None or soil_comparison.empty or not required.issubset(soil_comparison.columns):
        return placeholder_figure("No paired SSURGO / SoilGrids soil scores available.")
    data = soil_comparison.copy()
    data["ssurgo_health_score"] = pd.to_numeric(data["ssurgo_health_score"], errors="coerce")
    data["soilgrids_health_score"] = pd.to_numeric(data["soilgrids_health_score"], errors="coerce")
    data = data.dropna(subset=["ssurgo_health_score", "soilgrids_health_score"])
    if data.empty:
        return placeholder_figure("No field has both SSURGO and SoilGrids scores.")
    data["field_id"] = data["field_id"].astype(str)
    data = data.sort_values("field_id", key=lambda s: s.map(_natural_key)).reset_index(drop=True)
    data["gap"] = data["soilgrids_health_score"] - data["ssurgo_health_score"]

    line_x: list[float | None] = []
    line_y: list[str | None] = []
    for _, row in data.iterrows():
        line_x.extend([float(row["ssurgo_health_score"]), float(row["soilgrids_health_score"]), None])
        line_y.extend([str(row["field_id"]), str(row["field_id"]), None])

    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            x=line_x,
            y=line_y,
            mode="lines",
            line=dict(color="#CBD5E1", width=3),
            hoverinfo="skip",
            showlegend=False,
        )
    )
    fig.add_trace(
        go.Scatter(
            x=data["ssurgo_health_score"],
            y=data["field_id"],
            mode="markers",
            name="SSURGO (primary)",
            marker=dict(size=11, color=PALETTE["blue"], line=dict(width=1.2, color="white")),
            customdata=np.stack(
                [
                    data["soilgrids_health_score"],
                    data["gap"],
                    data.get("ssurgo_om_pct"),
                    data.get("ssurgo_ph"),
                ],
                axis=-1,
            ),
            hovertemplate=(
                "%{y}<br>SSURGO %{x:.1f} · SoilGrids %{customdata[0]:.1f}"
                "<br>gap %{customdata[1]:+.1f} pts"
                "<br>SSURGO OM %{customdata[2]:.2f}% · pH %{customdata[3]:.2f}<extra></extra>"
            ),
        )
    )
    fig.add_trace(
        go.Scatter(
            x=data["soilgrids_health_score"],
            y=data["field_id"],
            mode="markers",
            name="SoilGrids 250 m",
            marker=dict(size=11, color=PALETTE["orange"], symbol="diamond", line=dict(width=1.2, color="white")),
            hovertemplate="%{y}<br>SoilGrids %{x:.1f}<extra></extra>",
        )
    )
    lo_raw = float(min(data["ssurgo_health_score"].min(), data["soilgrids_health_score"].min()))
    hi_raw = float(max(data["ssurgo_health_score"].max(), data["soilgrids_health_score"].max()))
    lo = max(0.0, math.floor(lo_raw / 10.0) * 10.0 - 5.0)
    hi = 100.0
    mean_gap = float(data["gap"].mean())
    fig.update_xaxes(title="Soil Health Score (0–100, higher = better)", range=[lo, hi])
    fig.update_yaxes(title="", autorange="reversed")
    styled = _style(
        fig,
        title=f"Soil Health Score by source (mean gap {mean_gap:+.1f} pts; agreement check, not a ranking)",
        height=480,
        context=context,
    )
    styled.update_layout(
        legend=dict(
            orientation="h",
            y=1.015,
            yanchor="bottom",
            x=0.01,
            xanchor="left",
            title_text="",
        ),
        margin=dict(l=24, r=24, t=116 if context else 96, b=44),
    )
    return styled


def fig_soil_property_comparison(
    soil_comparison: pd.DataFrame,
    metric: str = "om_pct",
    label: str = "Organic matter (%)",
    *,
    context: str = "",
) -> go.Figure:
    """Per-field grouped bars comparing a SoilGrids property with SSURGO."""
    ssurgo_col = f"ssurgo_{metric}"
    grid_col = f"soilgrids_{metric}"
    required = {"field_id", ssurgo_col, grid_col}
    if soil_comparison is None or soil_comparison.empty or not required.issubset(soil_comparison.columns):
        return placeholder_figure(f"No paired SSURGO / SoilGrids values for {label}.")
    data = soil_comparison[["field_id", ssurgo_col, grid_col]].copy()
    for column in (ssurgo_col, grid_col):
        data[column] = pd.to_numeric(data[column], errors="coerce")
    data = data.dropna(subset=[ssurgo_col, grid_col], how="all")
    if data.empty:
        return placeholder_figure(f"No paired SSURGO / SoilGrids values for {label}.")
    data["field_id"] = data["field_id"].astype(str)
    long = data.melt(
        id_vars="field_id",
        value_vars=[ssurgo_col, grid_col],
        var_name="source",
        value_name="value",
    ).dropna(subset=["value"])
    long["source"] = long["source"].map(
        {ssurgo_col: "SSURGO (primary)", grid_col: "SoilGrids 250 m"}
    )
    order = sorted(data["field_id"].unique().tolist(), key=_natural_key)
    fig = px.bar(
        long,
        x="field_id",
        y="value",
        color="source",
        barmode="group",
        category_orders={"field_id": order},
        color_discrete_map={
            "SSURGO (primary)": PALETTE["blue"],
            "SoilGrids 250 m": PALETTE["orange"],
        },
        hover_data={"value": ":.2f"},
    )
    fig.update_xaxes(title="", type="category")
    values = pd.to_numeric(long["value"], errors="coerce")
    upper = float(values.max()) * 1.15 if values.notna().any() else 1.0
    fig.update_yaxes(title=label, range=[0, upper])
    styled = _style(
        fig,
        title=f"{label}: SSURGO vs SoilGrids 250 m",
        height=440,
        context=context,
    )
    styled.update_layout(
        legend_title_text="",
        legend=dict(orientation="h", y=1.015, yanchor="bottom", x=0.01, xanchor="left"),
        margin=dict(l=24, r=24, t=116 if context else 96, b=44),
    )
    return styled


def _map_view(geojson: dict[str, Any]) -> tuple[dict[str, float], float]:
    lats: list[float] = []
    lons: list[float] = []
    for feature in geojson.get("features", []):
        geometry = feature.get("geometry") or {}
        coords = geometry.get("coordinates") or []
        def _walk(value: Any) -> None:
            if isinstance(value, (list, tuple)):
                if len(value) >= 2 and all(isinstance(v, (int, float)) for v in value[:2]):
                    lons.append(float(value[0]))
                    lats.append(float(value[1]))
                else:
                    for item in value:
                        _walk(item)
        _walk(coords)
    if not lats or not lons:
        return {"lat": 42.0, "lon": -93.5}, 6.0
    center = {"lat": (min(lats) + max(lats)) / 2.0, "lon": (min(lons) + max(lons)) / 2.0}
    lon_span = max(max(lons) - min(lons), 0.01)
    lat_span = max(max(lats) - min(lats), 0.01)
    # Plotly map tiles use 512 px at zoom 0. fit both axes inside the visible
    # map area (about 760 x 520 px after margins/colorbar) with ~30 % padding so
    # edge labels, the north arrow, and the attribution never clip.
    cos_lat = max(math.cos(math.radians(center["lat"])), 0.2)
    padding = 1.3
    zoom_x = math.log2(360.0 * 760.0 / (512.0 * lon_span * padding))
    zoom_y = math.log2(360.0 * 520.0 * cos_lat / (512.0 * lat_span * padding))
    zoom = max(5.0, min(13.0, min(zoom_x, zoom_y)))
    return center, float(zoom)


def fig_map(
    boundaries_geojson: dict[str, Any],
    fields: pd.DataFrame,
    metric: str,
    *,
    context: str = "",
) -> go.Figure:
    config = MAP_METRICS.get(metric)
    if config is None:
        return placeholder_figure(f"Unknown map metric: {metric}")
    data = fields.copy()
    data["field_id"] = data["field_id"].astype(str)
    center, zoom = _map_view(boundaries_geojson)
    if config["kind"] == "categorical":
        data["_map_value"] = data.get("crop", "Unknown").fillna("Unknown").astype(str)
        plot = data.dropna(subset=["_map_value"])
        fig = px.choropleth_map(
            plot,
            geojson=boundaries_geojson,
            locations="field_id",
            featureidkey="properties.field_id",
            color="_map_value",
            color_discrete_map={crop: _crop_color(crop) for crop in plot["_map_value"].unique()},
            category_orders={"_map_value": sorted(plot["_map_value"].unique().tolist())},
            map_style="open-street-map",
            center=center,
            zoom=zoom,
            opacity=0.72,
            hover_name="field_id",
            hover_data={
                "crop": True,
                "area_acres": ":.0f",
                "ndvi_peak": ":.2f",
                "soil_health_score": ":.0f",
                "scouting_priority_score": ":.0f",
            },
            title="",
        )
        fig.update_layout(legend_title_text=config["label"])
    else:
        data[metric] = pd.to_numeric(data.get(metric), errors="coerce")
        plot = data.dropna(subset=[metric])
        if plot.empty:
            return placeholder_figure(f"No values available for {config['label']}.")
        if metric == "ndvi_peak":
            cmin, cmax = 0.0, 1.0
        else:
            cmin, cmax = 0.0, 100.0
        fig = px.choropleth_map(
            plot,
            geojson=boundaries_geojson,
            locations="field_id",
            featureidkey="properties.field_id",
            color=metric,
            color_continuous_scale=config["colorscale"],
            range_color=[cmin, cmax],
            map_style="open-street-map",
            center=center,
            zoom=zoom,
            opacity=0.72,
            hover_name="field_id",
            hover_data={
                "crop": True,
                "area_acres": ":.0f",
                "soil_health_score": ":.0f",
                "ndvi_peak": ":.2f",
                "variability_rating": ":.0f",
                "crop_stress_indicator": ":.0f",
                "scouting_priority_score": ":.0f",
            },
            title="",
        )
        fig.update_layout(
            coloraxis_colorbar=dict(
                title=dict(text=config["label"], font=dict(color=CHART_TEXT)),
                tickfont=dict(color=CHART_TEXT),
                thickness=14,
                len=0.65,
            )
        )
    labels = plot.dropna(subset=["latitude", "longitude"]) if {"latitude", "longitude"}.issubset(plot.columns) else pd.DataFrame()
    if not labels.empty:
        # MapLibre hides colliding long labels; short field suffixes (r1..r10)
        # keep every field labelled while the grower prefix is in the subtitle
        # and full field IDs remain in hover/tables.
        label_text = labels["field_id"].astype(str)
        suffixes = label_text.map(
            lambda value: value.split("-", 1)[1] if "-" in value else value
        )
        if suffixes.duplicated().any():
            suffixes = label_text
        fig.add_trace(
            go.Scattermap(
                lat=labels["latitude"],
                lon=labels["longitude"],
                mode="markers+text",
                marker=dict(size=6, color=PALETTE["ink"]),
                text=suffixes.tolist(),
                textposition="top center",
                textfont=dict(size=12, color=CHART_TEXT),
                hoverinfo="skip",
                showlegend=False,
            )
        )
    fig.update_layout(
        title=_title_dict(f"Field map — {config['label']}", context),
        height=680 if context else 660,
        margin=dict(l=12, r=12, t=76 if context else 58, b=68),
        map=dict(style="open-street-map", center=center, zoom=zoom),
        paper_bgcolor="white",
        font=dict(color=CHART_TEXT, size=12),
        showlegend=config["kind"] == "categorical",
        legend=dict(
            x=0.01,
            y=0.99,
            bgcolor="rgba(255,255,255,0.85)",
            font=dict(color=CHART_TEXT),
            title=dict(font=dict(color=CHART_TEXT)),
        ),
    )
    fig.add_annotation(
        x=0.012,
        y=0.015,
        xref="paper",
        yref="paper",
        xanchor="left",
        yanchor="bottom",
        text="N ↑",
        showarrow=False,
        font=dict(size=13, color=CHART_TEXT),
        bgcolor="rgba(255,255,255,0.88)",
        bordercolor="#374151",
        borderwidth=1,
        borderpad=4,
    )
    fig.add_annotation(
        x=0.988,
        y=0.985,
        xref="paper",
        yref="paper",
        xanchor="right",
        yanchor="top",
        text="Basemap: OpenStreetMap · Boundaries: USDA CSB · EPSG:4326",
        showarrow=False,
        font=dict(size=10, color=CHART_TEXT),
        bgcolor="rgba(255,255,255,0.85)",
    )
    return _force_black_chart_text(fig)


def boundaries_to_geojson(boundaries) -> dict[str, Any]:
    """Convert a GeoDataFrame or GeoJSON path into a plain geometry dict."""
    if hasattr(boundaries, "to_json"):
        return json.loads(boundaries.to_json())
    return dict(boundaries)
