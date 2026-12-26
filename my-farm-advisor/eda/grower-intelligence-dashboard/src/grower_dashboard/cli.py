"""Command line entry point for the grower intelligence dashboard subskill.

Example:
    python run_grower_dashboard.py --grower ia-grower
"""

from __future__ import annotations

import argparse
from pathlib import Path

from .loaders import LoadError, load_grower, resolve_data_root
from .pipeline import assemble_dashboard, write_dashboard


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Build the integrated grower-level field intelligence tables, scores, "
            "coverage summary, and manifest from a My Farm Advisor runtime."
        )
    )
    parser.add_argument("--data-root", default=None, help="Runtime base; defaults to DATA_PIPELINE_DATA_ROOT")
    parser.add_argument("--grower", default="ia-grower", help="Grower slug, e.g. ia-grower")
    parser.add_argument(
        "--farm",
        default=None,
        help="Optional farm slug to narrow the run; defaults to every farm under the grower",
    )
    parser.add_argument(
        "--reference-year",
        type=int,
        default=None,
        help="Reference year for cross-field comparison; defaults to the latest weather+CDL year",
    )
    parser.add_argument("--out", default=None, help="Output directory; defaults to the canonical runtime dashboard path")
    parser.add_argument("--no-pixels", action="store_true", help="Skip raster pixel sampling for a fast pass")
    parser.add_argument("--dry-run", action="store_true", help="Load, score, and report without writing files")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        data_root = resolve_data_root(args.data_root)
        grower = load_grower(data_root, args.grower, args.farm)
    except LoadError as error:
        print(f"error: {error}")
        return 2

    dataset = assemble_dashboard(
        grower,
        reference_year=args.reference_year,
        compute_pixels=not args.no_pixels,
    )
    fields = dataset.fields
    print(
        f"grower {dataset.grower_slug}: {len(fields)} fields, "
        f"reference year {dataset.reference_year}, "
        f"analysis years {dataset.analysis_years}"
    )
    columns = [
        "field_id",
        "crop",
        "precip_mm",
        "gdd_c",
        "ndvi_peak",
        "variability_rating",
        "soil_health_score",
        "soil_source",
        "crop_stress_indicator",
        "scouting_priority_score",
    ]
    present = [column for column in columns if column in fields.columns]
    print(fields[present].round(2).to_string(index=False))
    for warning in dataset.warnings:
        print(f"warn: {warning}")

    if args.dry_run:
        print("dry run: nothing written")
        return 0

    out_dir = Path(args.out).expanduser().resolve() if args.out else None
    written = write_dashboard(
        dataset,
        out_dir=out_dir,
        settings={"no_pixels": bool(args.no_pixels), "farm": args.farm},
    )
    print(f"wrote {len(written)} files to {next(iter(written.values())).parent}")
    for name in sorted(written):
        print(f"  {name}")
    return 0
