"""Command line entry point for the field-season storyline subskill.

    python run_field_season_storyline.py --field ia-r3 --grower ia-grower \
        --farm iowa-demo-farm --years 2021 2022 2023
"""

from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from .figures import render_dashboard
from .loaders import LoadError, available_years, farm_dir, resolve_data_root
from .manifest import build_manifest, write_manifest
from .storyline import Storyline, assemble_storyline, events_table, observations_table


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "One aligned per-field-year dashboard from Sentinel-2 NDVI, daily NASA "
            "POWER weather, and CDL crop labels."
        )
    )
    parser.add_argument("--data-root", default=None, help="Runtime base; defaults to DATA_PIPELINE_DATA_ROOT")
    parser.add_argument("--grower", required=True, help="Grower slug, e.g. ia-grower")
    parser.add_argument("--farm", required=True, help="Farm slug, e.g. iowa-demo-farm")
    parser.add_argument("--field", required=True, help="Field id, e.g. ia-r3")
    parser.add_argument(
        "--years",
        nargs="+",
        type=int,
        default=None,
        help="Years to render; defaults to every year with CDL + NDVI + weather",
    )
    parser.add_argument(
        "--start-year",
        type=int,
        default=None,
        help="With --end-year, render an inclusive range",
    )
    parser.add_argument("--end-year", type=int, default=None)
    parser.add_argument("--out", default=None, help="Output directory; defaults to <data-root>/eda/field-season-storyline/<run-id>")
    parser.add_argument("--run-id", default=None)
    parser.add_argument("--dry-run", action="store_true", help="Load and report, write nothing")
    parser.add_argument("--no-figures", action="store_true", help="Write tables and manifest only")
    parser.add_argument(
        "--no-pixels",
        action="store_true",
        help="Skip per-scene raster sampling (fast; figures lose valid-share sizing)",
    )
    return parser.parse_args(argv)


def _selected_years(
    farm_path: Path, field_id: str, args: argparse.Namespace
) -> list[int]:
    available = available_years(farm_path, field_id)
    if args.years:
        requested = [int(year) for year in args.years]
    elif args.start_year is not None or args.end_year is not None:
        start = args.start_year if args.start_year is not None else min(available)
        end = args.end_year if args.end_year is not None else max(available)
        requested = list(range(start, end + 1))
    else:
        requested = available
    missing = [year for year in requested if year not in available]
    if missing:
        raise LoadError(
            f"field {field_id} has no complete year for {missing}; available: {available}"
        )
    return requested


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        data_root = resolve_data_root(args.data_root)
        farm_path = farm_dir(data_root, args.grower, args.farm)
        years = _selected_years(farm_path, args.field, args)
    except LoadError as error:
        print(f"error: {error}")
        return 2

    compute_pixels = not args.no_pixels
    storylines: list[Storyline] = []
    warnings: list[str] = []
    for year in years:
        try:
            storyline = assemble_storyline(
                data_root,
                args.grower,
                args.farm,
                args.field,
                year,
                compute_pixels=compute_pixels,
            )
        except (LoadError, ValueError) as error:
            warnings.append(f"{args.field} {year}: {error}")
            print(f"skip {args.field} {year}: {error}")
            continue
        storylines.append(storyline)
        for warning in storyline.field_year.warnings:
            warnings.append(f"{args.field} {year}: {warning}")

    if not storylines:
        print("error: nothing to render")
        return 1

    run_id = args.run_id or datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    output_dir = Path(args.out).expanduser() if args.out else (
        data_root / "eda" / "field-season-storyline" / run_id
    )

    print(f"run {run_id}: {args.field} {years} -> {output_dir}")
    for storyline in storylines:
        metrics = storyline.metrics
        print(
            f"  {storyline.field_year.year} {storyline.field_year.crop:<10} "
            f"precip {metrics.precip_mm:6.0f} mm  GDD {metrics.gdd_c:6.0f}  "
            f"scenes {len(storyline.observations):2d}  events {len(storyline.events)}"
        )
    for warning in warnings:
        print(f"  warn: {warning}")

    if args.dry_run:
        for storyline in storylines:
            print(f"\n{storyline.caption.title}")
            for line in storyline.caption.lines:
                print(f"  {line}")
        return 0

    figures_dir = output_dir / "figures"
    tables_dir = output_dir / "tables"
    figures: list[Path] = []
    tables: list[Path] = []

    tables_dir.mkdir(parents=True, exist_ok=True)
    metrics_frame = pd.concat([storyline.table() for storyline in storylines], ignore_index=True)
    metrics_path = tables_dir / "season_metrics.csv"
    metrics_frame.to_csv(metrics_path, index=False)
    tables.append(metrics_path)

    events_frame = events_table(storylines)
    events_path = tables_dir / "events.csv"
    events_frame.to_csv(events_path, index=False)
    tables.append(events_path)

    observations_frame = observations_table(storylines)
    observations_path = tables_dir / "ndvi_observations.csv"
    observations_frame.to_csv(observations_path, index=False)
    tables.append(observations_path)

    if not args.no_figures:
        for storyline in storylines:
            path = figures_dir / f"{args.field}_{storyline.field_year.year}_dashboard.png"
            figures.append(
                render_dashboard(
                    storyline.field_year,
                    storyline.metrics,
                    storyline.events,
                    storyline.caption,
                    path,
                )
            )
            print(f"  wrote {path}")
        captions = [
            {
                "field_id": storyline.field_year.field_id,
                "year": storyline.field_year.year,
                "title": storyline.caption.title,
                "lines": list(storyline.caption.lines),
            }
            for storyline in storylines
        ]
        caption_path = output_dir / "captions.json"
        caption_path.write_text(json.dumps(captions, indent=2) + "\n", encoding="utf-8")
        tables.append(caption_path)

    manifest = build_manifest(
        run_id=run_id,
        data_root=data_root,
        data_root_input=args.data_root or "DATA_PIPELINE_DATA_ROOT",
        field_years=storylines,
        output_dir=output_dir,
        figures=figures,
        tables=tables,
        warnings=warnings,
    )
    manifest_path = write_manifest(output_dir / "manifest.json", manifest)
    print(f"  wrote {manifest_path}")
    print(f"done: {len(figures)} figure(s), {len(tables)} table(s), {len(warnings)} warning(s)")
    return 0
