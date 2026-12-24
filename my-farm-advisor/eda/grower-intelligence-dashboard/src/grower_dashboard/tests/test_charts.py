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
