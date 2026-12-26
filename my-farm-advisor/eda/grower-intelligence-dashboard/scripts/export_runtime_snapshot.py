#!/usr/bin/env python3
"""Build a minimal, self-contained runtime snapshot for hosted deployments.

The dashboard normally reads a full My Farm Advisor runtime (which can be many
gigabytes because of SSURGO downloads, CDL tiles, and Sentinel raw bands). For a
hosted demo we only need the files the dashboard loaders actually read:

* grower/farm metadata, field boundaries, manifests, and dashboards;
* derived farm tables (weather, CDL composition, rotation, SSURGO);
* Sentinel-2 scene manifests and the NDVI rasters they reference;
* shared SoilGrids 250 m zonal statistics and provenance journal.

The tar.gz keeps the runtime-relative layout (``growers/...``, ``shared/...``)
so extracting it into ``DATA_PIPELINE_DATA_ROOT`` reproduces the local demo
runtime without committing any generated data to Git.

Usage::

    python scripts/export_runtime_snapshot.py \
        --data-root "$HOME/my-farm-advisor-runtime" \
        --out /tmp/opencode/runtime-snapshot.tar.gz
"""

from __future__ import annotations

import argparse
import io
import json
import os
import sys
import tarfile
from pathlib import Path


def _resolve_data_root(raw: str) -> Path:
    root = Path(raw).expanduser().resolve()
    for candidate in (root, root / "data-pipeline"):
        if (candidate / "growers").is_dir():
            return candidate
    raise SystemExit(f"no growers/ directory under {root} or {root / 'data-pipeline'}")


def _add(staged: dict[str, Path], rel: Path, source: Path) -> None:
    if source.is_file():
        staged[str(rel)] = source


def _add_tree(staged: dict[str, Path], data_root: Path, directory: Path) -> None:
    if directory.is_dir():
        for path in sorted(directory.rglob("*")):
            if path.is_file():
                _add(staged, path.relative_to(data_root), path)


def _add_ndvi_rasters(staged: dict[str, Path], data_root: Path, farm_root: Path, field_slug: str) -> int:
    manifest_path = farm_root / "fields" / field_slug / "satellite" / "sentinel" / "manifest.json"
    if not manifest_path.is_file():
        return 0
    _add(staged, manifest_path.relative_to(data_root), manifest_path)
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return 0
    count = 0
    for year_entry in manifest.get("years", []) or []:
        for scene in year_entry.get("scenes") or []:
            raw_tif = scene.get("ndvi_tif")
            if not raw_tif:
                continue
            candidate = Path(raw_tif)
            if not candidate.is_absolute():
                candidate = data_root / candidate
            if candidate.is_file():
                _add(staged, candidate.relative_to(data_root), candidate)
                count += 1
    return count


def collect_snapshot(data_root: Path, growers: list[str]) -> tuple[dict[str, Path], dict]:
    staged: dict[str, Path] = {}
    summary: dict[str, dict] = {"growers": {}, "ndvi_rasters": 0}

    for grower_slug in growers:
        grower_dir = data_root / "growers" / grower_slug
        if not grower_dir.is_dir():
            raise SystemExit(f"grower not found: {grower_dir}")
        _add(staged, grower_dir.relative_to(data_root) / "grower.json", grower_dir / "grower.json")
        _add_tree(staged, data_root, grower_dir / "derived" / "dashboards")
        farm_count = 0
        ndvi_count = 0
        for farm_dir in sorted(path for path in (grower_dir / "farms").iterdir() if path.is_dir()):
            farm_count += 1
            _add(staged, farm_dir.relative_to(data_root) / "farm.json", farm_dir / "farm.json")
            _add_tree(staged, data_root, farm_dir / "boundary")
            _add_tree(staged, data_root, farm_dir / "manifests")
            _add_tree(staged, data_root, farm_dir / "derived" / "tables")
            fields_dir = farm_dir / "fields"
            if fields_dir.is_dir():
                for field_dir in sorted(path for path in fields_dir.iterdir() if path.is_dir()):
                    ndvi_count += _add_ndvi_rasters(staged, data_root, farm_dir, field_dir.name)
        summary["growers"][grower_slug] = {"farms": farm_count, "ndvi_rasters": ndvi_count}
        summary["ndvi_rasters"] += ndvi_count

    soilgrids = data_root / "shared" / "soilgrids"
    _add_tree(staged, data_root, soilgrids / "tables")
    _add_tree(staged, data_root, soilgrids / "manifests")

    if not any(rel.endswith("soilgrids_field_stats.parquet") for rel in staged):
        raise SystemExit(f"missing shared SoilGrids table under {soilgrids / 'tables'}")
    if not staged:
        raise SystemExit("no files collected for snapshot")
    return staged, summary


def write_snapshot(staged: dict[str, Path], out_path: Path, summary: dict) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    manifest = {
        "description": "Minimal dashboard runtime snapshot (metadata, derived tables, NDVI rasters, SoilGrids)",
        "file_count": len(staged),
        "ndvi_rasters": summary["ndvi_rasters"],
        "growers": summary["growers"],
    }
    with tarfile.open(out_path, "w:gz") as archive:
        for rel in sorted(staged):
            archive.add(staged[rel], arcname=rel, recursive=False)
        payload = json.dumps(manifest, indent=2, sort_keys=True).encode("utf-8")
        info = tarfile.TarInfo("snapshot-manifest.json")
        info.size = len(payload)
        info.mode = 0o644
        archive.addfile(info, io.BytesIO(payload))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--data-root",
        default=None,
        help="Runtime base or data-pipeline directory (default: DATA_PIPELINE_DATA_ROOT)",
    )
    parser.add_argument(
        "--growers",
        default="ia-grower,il-grower,ne-grower",
        help="Comma-separated grower slugs (default: ia-grower,il-grower,ne-grower)",
    )
    parser.add_argument("--out", required=True, help="Output tar.gz path")
    args = parser.parse_args()

    raw = args.data_root or os.environ.get("DATA_PIPELINE_DATA_ROOT")
    if not raw:
        raise SystemExit("pass --data-root or set DATA_PIPELINE_DATA_ROOT")
    data_root = _resolve_data_root(raw)
    growers = [slug.strip() for slug in args.growers.split(",") if slug.strip()]
    staged, summary = collect_snapshot(data_root, growers)
    out_path = Path(args.out).expanduser().resolve()
    write_snapshot(staged, out_path, summary)
    size_mb = out_path.stat().st_size / 1_048_576
    print(
        f"wrote {out_path} ({size_mb:.1f} MB, {len(staged)} files, "
        f"{summary['ndvi_rasters']} NDVI rasters across {len(growers)} growers)"
    )
    for slug, counts in summary["growers"].items():
        print(f"  {slug}: {counts['farms']} farm(s), {counts['ndvi_rasters']} NDVI raster(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
