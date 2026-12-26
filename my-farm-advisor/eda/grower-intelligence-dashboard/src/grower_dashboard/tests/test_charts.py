"""Chart builder tests over the synthetic fixture runtime.

Run directly or under pytest:

    python my-farm-advisor/eda/grower-intelligence-dashboard/src/grower_dashboard/tests/test_charts.py
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

import pandas as pd

PACKAGE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PACKAGE))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from grower_dashboard import charts  # noqa: E402
from grower_dashboard.loaders import load_grower  # noqa: E402
from grower_dashboard.pipeline import assemble_dashboard  # noqa: E402
from test_pipeline import GROWER, build_runtime  # noqa: E402


def _dataset(tmp: str):
    root = build_runtime(tmp, "both")
    return assemble_dashboard(load_grower(root, GROWER), reference_year=2023, compute_pixels=True)


def test_core_figures_have_data_and_legible_labels() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        dataset = _dataset(tmp)
        fields = dataset.fields
        geojson = charts.boundaries_to_geojson(dataset.boundaries)

        map_fig = charts.fig_map(geojson, fields, "scouting_priority_score")
        assert map_fig.data
        assert any("N ↑" in str(annotation.text) for annotation in map_fig.layout.annotations)

        categorical_map = charts.fig_map(geojson, fields, "crop")
        assert categorical_map.data
        assert categorical_map.layout.showlegend is True

        soil_scatter = charts.fig_soil_scatter(fields)
        assert soil_scatter.data
        assert soil_scatter.layout.title.text

        soil_components = charts.fig_soil_components(fields)
        assert soil_components.data

        comparison = charts.fig_soil_source_comparison(dataset.soil_comparison)
        assert len(comparison.data) >= 2  # field points + 1:1 line
        assert comparison.data[0].x is not None

        property_fig = charts.fig_soil_property_comparison(dataset.soil_comparison, "ph", "Topsoil pH")
        assert property_fig.data

        priority = charts.fig_scouting_priority(fields)
        assert priority.data

        ndvi = charts.fig_ndvi_by_field(fields, 2023)
        assert ndvi.data

        # Correlations need at least three fields with data; repeat the fixture
        # fields with slight offsets so the two-field fixture exercises the plot.
        extra = pd.concat([fields, fields.assign(field_id=["f3", "f4"])], ignore_index=True)
        extra["ndvi_peak"] = extra["ndvi_peak"] + [0.0, 0.01, -0.02, 0.03]
        corr = charts.fig_correlation_heatmap(extra)
        assert corr.data

        rotation = charts.fig_rotation_heatmap(dataset.crop_history)
        assert rotation.data

        acres = charts.fig_crop_acres(fields)
        assert acres.data

        weather = charts.fig_weather_trend(dataset.summary, 2023)
        assert len(weather.data) >= 2

        detail = charts.fig_weather_detail(dataset.weather_daily, "f1", 2023)
        assert len(detail.data) >= 3

        storyline = charts.fig_field_storyline(dataset.scenes, dataset.weather_daily, "f1", 2023, "Soybeans")
        assert storyline.data


def _assert_black_chart_text(fig, name: str) -> None:
    checks: list[tuple[str, object]] = []

    def add(label: str, value: object) -> None:
        if value is not None:
            checks.append((label, str(value).lower()))

    add("layout.font", fig.layout.font.color)
    add("title", fig.layout.title.font.color)
    subtitle = getattr(fig.layout.title, "subtitle", None)
    if subtitle is not None:
        add("subtitle", subtitle.font.color)
    add("hoverlabel", fig.layout.hoverlabel.font.color)
    for key in fig.layout.to_plotly_json():
        if key.startswith("xaxis") or key.startswith("yaxis"):
            axis = getattr(fig.layout, key)
            add(f"{key}.tickfont", axis.tickfont.color)
            add(f"{key}.title", axis.title.font.color)
        if key.startswith("legend"):
            legend = getattr(fig.layout, key)
            add(f"{key}.font", legend.font.color)
            add(f"{key}.title", legend.title.font.color)
    for index, annotation in enumerate(fig.layout.annotations):
        add(f"annotation[{index}]", annotation.font.color)
    coloraxis = getattr(fig.layout, "coloraxis", None)
    if coloraxis is not None and coloraxis.colorbar is not None:
        add("coloraxis.tickfont", coloraxis.colorbar.tickfont.color)
        add("coloraxis.title", coloraxis.colorbar.title.font.color)
    for index, trace in enumerate(fig.data):
        textfont = getattr(trace, "textfont", None)
        if textfont is not None:
            add(f"trace[{index}].textfont", textfont.color)
        colorbar = getattr(trace, "colorbar", None)
        if colorbar is not None:
            add(f"trace[{index}].colorbar.tickfont", colorbar.tickfont.color)
            add(f"trace[{index}].colorbar.title", colorbar.title.font.color)
        hoverlabel = getattr(trace, "hoverlabel", None)
        if hoverlabel is not None:
            add(f"trace[{index}].hoverlabel", hoverlabel.font.color)
    wrong = [(label, color) for label, color in checks if color != "#000000"]
    assert not wrong, f"{name} has non-black chart text: {wrong}"
    assert checks, f"{name} had no text colours to verify"


def test_all_chart_text_is_black() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        dataset = _dataset(tmp)
        fields = dataset.fields
        geojson = charts.boundaries_to_geojson(dataset.boundaries)
        context = "test context"
        extra = pd.concat([fields, fields.assign(field_id=["f3", "f4"])], ignore_index=True)
        extra["ndvi_peak"] = extra["ndvi_peak"] + [0.0, 0.01, -0.02, 0.03]
        figures = {
            "map": charts.fig_map(geojson, fields, "scouting_priority_score", context=context),
            "categorical_map": charts.fig_map(geojson, fields, "crop", context=context),
            "soil_scatter": charts.fig_soil_scatter(fields, context=context),
            "soil_components": charts.fig_soil_components(fields, context=context),
            "soil_comparison": charts.fig_soil_source_comparison(dataset.soil_comparison, context=context),
            "soil_property": charts.fig_soil_property_comparison(
                dataset.soil_comparison, "ph", "Topsoil pH", context=context
            ),
            "scouting": charts.fig_scouting_priority(fields, context=context),
            "ndvi": charts.fig_ndvi_by_field(fields, 2023, context=context),
            "correlation": charts.fig_correlation_heatmap(extra, context=context),
            "rotation": charts.fig_rotation_heatmap(dataset.crop_history, context=context),
            "acres": charts.fig_crop_acres(fields, context=context),
            "weather": charts.fig_weather_trend(dataset.summary, 2023, context=context),
            "weather_detail": charts.fig_weather_detail(dataset.weather_daily, "f1", 2023, context=context),
            "storyline": charts.fig_field_storyline(
                dataset.scenes, dataset.weather_daily, "f1", 2023, "Soybeans", context=context
            ),
            "placeholder": charts.placeholder_figure("No data"),
        }
        for name, figure in figures.items():
            _assert_black_chart_text(figure, name)


def test_empty_data_returns_labelled_placeholders() -> None:
    empty_soil = charts.fig_soil_source_comparison(pd.DataFrame())
    assert not empty_soil.data
    assert "No paired" in str(empty_soil.layout.annotations[0].text)

    empty_ndvi = charts.fig_ndvi_by_field(pd.DataFrame({"field_id": ["f1"], "ndvi_peak": [float("nan")]}), 2023)
    assert not empty_ndvi.data
    assert "2023" in str(empty_ndvi.layout.annotations[0].text)

    empty_story = charts.fig_field_storyline(pd.DataFrame(), pd.DataFrame(), "f1", 2023)
    assert not empty_story.data


if __name__ == "__main__":
    for name, value in sorted(globals().items()):
        if name.startswith("test_") and callable(value):
            value()
    print("ok: charts")
