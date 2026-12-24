#!/usr/bin/env python3
"""Render the reviewed static gallery figures from a built runtime.

The interactive dashboard is ``app.py`` (Streamlit + Plotly). This helper
renders the same Plotly figures to PNG for documentation and offline review.
It needs the optional ``kaleido`` package and Chrome (``plotly_get_chrome``).

Usage::

    python scripts/render_gallery.py --grower ia-grower --farm iowa-demo-farm \
        --out my-farm-advisor/eda/grower-intelligence-dashboard/examples/final-project/output
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL_DIR / "src"))

from grower_dashboard import charts  # noqa: E402
from grower_dashboard.loaders import LoadError, load_grower, resolve_data_root  # noqa: E402
from grower_dashboard.pipeline import assemble_dashboard  # noqa: E402


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", default=None, help="Runtime base; defaults to DATA_PIPELINE_DATA_ROOT")
    parser.add_argument("--grower", default="ia-grower")
    parser.add_argument("--farm", default=None)
    parser.add_argument("--reference-year", type=int, default=2023)
    parser.add_argument("--field", default="ia-r3", help="Field used for the season storyline panel")
    parser.add_argument("--out", required=True, help="Output directory for PNG figures")
    parser.add_argument("--no-pixels", action="store_true", help="Skip raster pixel sampling")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        import plotly.io as pio
    except ImportError:
        print("error: plotly is required", file=sys.stderr)
        return 2
    try:
        root = resolve_data_root(args.data_root)
        grower = load_grower(root, args.grower, args.farm)
    except LoadError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2

    dataset = assemble_dashboard(
        grower,
        reference_year=args.reference_year,
        compute_pixels=not args.no_pixels,
    )
    out = Path(args.out).expanduser().resolve()
    out.mkdir(parents=True, exist_ok=True)
    geojson = charts.boundaries_to_geojson(dataset.boundaries)
    storyline_crop = ""
    if not dataset.fields.empty:
        match = dataset.fields[dataset.fields["field_id"].astype(str) == str(args.field)]
        if not match.empty:
            storyline_crop = str(match.iloc[0].get("crop") or "")

    figures = {
        "field_map_scouting_priority.png": (
            charts.fig_map(geojson, dataset.fields, "scouting_priority_score"),
            660,
        ),
        "scouting_priority.png": (charts.fig_scouting_priority(dataset.fields), 560),
        "peak_ndvi_by_field.png": (charts.fig_ndvi_by_field(dataset.fields, dataset.reference_year), 560),
        "soil_condition_ph_om.png": (charts.fig_soil_scatter(dataset.fields), 560),
        "soil_health_source_comparison.png": (charts.fig_soil_source_comparison(dataset.soil_comparison), 560),
        "weather_by_year.png": (charts.fig_weather_trend(dataset.summary, dataset.reference_year), 560),
        "field_storyline.png": (
            charts.fig_field_storyline(
                dataset.scenes,
                dataset.weather_daily,
                args.field,
                dataset.reference_year,
                storyline_crop,
            ),
            560,
        ),
        "crop_rotation_history.png": (charts.fig_rotation_heatmap(dataset.crop_history), 560),
    }
    written = []
    for filename, (figure, height) in figures.items():
        target = out / filename
        try:
            pio.write_image(figure, str(target), width=1100, height=height, scale=2)
        except Exception as error:  # pragma: no cover - optional Chrome dependency
            print(f"error: could not render {filename}: {error}", file=sys.stderr)
            return 3
        written.append(target)
        print(f"wrote {target} ({target.stat().st_size} bytes)")
    print(f"wrote {len(written)} figures to {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
