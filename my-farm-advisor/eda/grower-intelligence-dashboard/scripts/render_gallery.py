#!/usr/bin/env python3
"""Render the reviewed static gallery figures from a built runtime.

The interactive dashboard is ``app.py`` (Streamlit + Plotly). This helper
renders the same Plotly figures to PNG for documentation and offline review.
It needs the optional ``kaleido`` package and Chrome (``plotly_get_chrome``).

By default every grower in the runtime is rendered into its own subdirectory
(``<out>/<grower>/``) so the static gallery matches the three-grower scope of
the demo runtime. A single grower can be selected with ``--grower``.

Usage::

    python scripts/render_gallery.py --out \
        my-farm-advisor/eda/grower-intelligence-dashboard/examples/final-project/output
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL_DIR / "src"))

from grower_dashboard import charts, naming  # noqa: E402
from grower_dashboard.loaders import LoadError, load_grower, resolve_data_root  # noqa: E402
from grower_dashboard.pipeline import assemble_dashboard  # noqa: E402


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", default=None, help="Runtime base; defaults to DATA_PIPELINE_DATA_ROOT")
    parser.add_argument(
        "--grower",
        default="all",
        help="Grower slug, or 'all' (default) to render every grower found in the runtime",
    )
    parser.add_argument("--farm", default=None, help="Optional farm scope (single-grower runs)")
    parser.add_argument("--reference-year", type=int, default=2023)
    parser.add_argument(
        "--field",
        default=None,
        help="Field used for the season storyline panel; defaults to the top-ranked scouting field",
    )
    parser.add_argument(
        "--out",
        required=True,
        help="Base output directory; figures are written to <out>/<grower>/",
    )
    parser.add_argument("--no-pixels", action="store_true", help="Skip raster pixel sampling")
    return parser.parse_args(argv)


def _growers_in_runtime(root: Path) -> list[str]:
    growers_dir = root / "growers"
    if not growers_dir.is_dir():
        return []
    return sorted(
        path.name for path in growers_dir.iterdir() if (path / "farms").is_dir()
    )


def _context_label(root: Path, dataset, farm_slugs: list[str]) -> str:
    grower_label = naming.grower_labels(root, [dataset.grower_slug])[dataset.grower_slug]
    farm_labels = naming.farm_labels(root, dataset.grower_slug, farm_slugs)
    farm_text = ", ".join(
        farm_labels[slug] for slug in farm_slugs if slug in farm_labels
    )
    fields = dataset.fields
    location_bits: list[str] = []
    if "county" in fields.columns and fields["county"].notna().any():
        location_bits.append(str(fields["county"].dropna().iloc[0]))
    if "state" in fields.columns and fields["state"].notna().any():
        location_bits.append(str(fields["state"].dropna().iloc[0]))
    parts = [grower_label]
    if farm_text:
        parts.append(farm_text)
    if location_bits:
        parts.append(", ".join(location_bits))
    parts.append(f"{dataset.reference_year} reference year")
    parts.append(f"{len(fields)} fields")
    return " · ".join(parts)


def _storyline_field(dataset, requested: str | None) -> str:
    fields = dataset.fields
    if fields.empty:
        return requested or "—"
    field_ids = fields["field_id"].astype(str).tolist()
    if requested:
        if requested not in field_ids:
            raise LoadError(
                f"field {requested!r} not found for {dataset.grower_slug}; "
                f"available: {', '.join(field_ids)}"
            )
        return requested
    ranked = fields.dropna(subset=["scouting_priority_score"]).sort_values(
        "scouting_priority_score", ascending=False
    )
    if not ranked.empty:
        return str(ranked.iloc[0]["field_id"])
    return field_ids[0]


def render_grower(
    root: Path,
    grower_slug: str,
    *,
    farm_slug: str | None,
    reference_year: int,
    requested_field: str | None,
    out_base: Path,
    compute_pixels: bool,
) -> list[Path]:
    import plotly.io as pio

    grower = load_grower(root, grower_slug, farm_slug)
    dataset = assemble_dashboard(
        grower,
        reference_year=reference_year,
        compute_pixels=compute_pixels,
    )
    farm_slugs = [str(farm.get("farm_slug")) for farm in dataset.summary.get("farms", [])]
    if not farm_slugs:
        farm_slugs = sorted(
            {
                str(path.name)
                for path in (root / "growers" / grower_slug / "farms").iterdir()
                if path.is_dir()
            }
        )
    context = _context_label(root, dataset, farm_slugs)
    storyline_id = _storyline_field(dataset, requested_field)
    storyline_crop = ""
    if not dataset.fields.empty:
        match = dataset.fields[dataset.fields["field_id"].astype(str) == storyline_id]
        if not match.empty:
            storyline_crop = str(match.iloc[0].get("crop") or "")
    geojson = charts.boundaries_to_geojson(dataset.boundaries)

    figures = {
        "field_map_scouting_priority.png": charts.fig_map(
            geojson,
            dataset.fields,
            "scouting_priority_score",
            context=context,
        ),
        "scouting_priority.png": charts.fig_scouting_priority(
            dataset.fields, context=context
        ),
        "peak_ndvi_by_field.png": charts.fig_ndvi_by_field(
            dataset.fields, dataset.reference_year, context=context
        ),
        "soil_condition_ph_om.png": charts.fig_soil_scatter(
            dataset.fields, context=context
        ),
        "soil_health_source_comparison.png": charts.fig_soil_source_comparison(
            dataset.soil_comparison, context=context
        ),
        "weather_by_year.png": charts.fig_weather_trend(
            dataset.summary, dataset.reference_year, context=context
        ),
        "field_storyline.png": charts.fig_field_storyline(
            dataset.scenes,
            dataset.weather_daily,
            storyline_id,
            dataset.reference_year,
            storyline_crop,
            context=context,
        ),
        "crop_rotation_history.png": charts.fig_rotation_heatmap(
            dataset.crop_history, context=context
        ),
    }
    out = out_base / grower_slug
    out.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for filename, figure in figures.items():
        target = out / filename
        layout_height = int(figure.layout.height or 560)
        height = 680 if filename.startswith("field_map") else max(layout_height, 560)
        try:
            pio.write_image(figure, str(target), width=1100, height=height, scale=2)
        except Exception as error:  # pragma: no cover - optional Chrome dependency
            raise RuntimeError(f"could not render {filename}: {error}") from error
        written.append(target)
        print(f"wrote {target} ({target.stat().st_size} bytes)")
    print(
        f"rendered {len(written)} figures for {grower_slug} "
        f"(storyline field {storyline_id}; {context})"
    )
    return written


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        import plotly.io  # noqa: F401
    except ImportError:
        print("error: plotly is required", file=sys.stderr)
        return 2
    try:
        root = resolve_data_root(args.data_root)
        if args.grower == "all":
            growers = _growers_in_runtime(root)
            if not growers:
                raise LoadError(f"no grower runtimes found under {root / 'growers'}")
        else:
            growers = [args.grower]
        out_base = Path(args.out).expanduser().resolve()
        total = 0
        for grower_slug in growers:
            written = render_grower(
                root,
                grower_slug,
                farm_slug=args.farm if len(growers) == 1 else None,
                reference_year=args.reference_year,
                requested_field=args.field,
                out_base=out_base,
                compute_pixels=not args.no_pixels,
            )
            total += len(written)
    except (LoadError, RuntimeError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    print(f"wrote {total} figures for {len(growers)} grower(s) to {out_base}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
