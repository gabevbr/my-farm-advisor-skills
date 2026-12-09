"""Run manifest: exact inputs, thresholds, scene inventory, and outputs."""

from __future__ import annotations

import hashlib
import json
import platform
import sys
from datetime import UTC, datetime
from pathlib import Path

import geopandas as gpd
import matplotlib
import pandas as pd

from .events import (
    COOL_SPELL_C,
    COOL_SPELL_DAYS,
    DRY_SPELL_DAYS,
    DRY_SPELL_MM,
    NDVI_DIP,
    NDVI_MAX_GAP_DAYS,
    NDVI_MIN_VALID,
    NDVI_RISE,
)
from .metrics import (
    EXTREME_RAIN_MM,
    GDD_BASE_C,
    GDD_CAP_C,
    HEAT_DAY_C,
    HEAVY_RAIN_MM,
    SEASON_END,
    SEASON_START,
)


def sha256(path: Path, chunk_size: int = 1 << 20) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(chunk_size), b""):
            digest.update(chunk)
    return digest.hexdigest()


def thresholds() -> dict[str, object]:
    return {
        "season_start": f"{SEASON_START[0]:02d}-{SEASON_START[1]:02d}",
        "season_end": f"{SEASON_END[0]:02d}-{SEASON_END[1]:02d}",
        "gdd_base_c": GDD_BASE_C,
        "gdd_cap_c": GDD_CAP_C,
        "heat_day_c": HEAT_DAY_C,
        "heavy_rain_mm": HEAVY_RAIN_MM,
        "extreme_rain_mm": EXTREME_RAIN_MM,
        "dry_spell_days": DRY_SPELL_DAYS,
        "dry_spell_mm": DRY_SPELL_MM,
        "cool_spell_days": COOL_SPELL_DAYS,
        "cool_spell_c": COOL_SPELL_C,
        "ndvi_rise": NDVI_RISE,
        "ndvi_dip": NDVI_DIP,
        "ndvi_min_valid": NDVI_MIN_VALID,
        "ndvi_max_gap_days": NDVI_MAX_GAP_DAYS,
    }


def build_manifest(
    *,
    run_id: str,
    data_root: Path,
    data_root_input: str,
    field_years,
    output_dir: Path,
    figures: list[Path],
    tables: list[Path],
    warnings: list[str],
) -> dict:
    inputs: dict[str, dict[str, object]] = {}
    entries = []
    for record in field_years:
        field_year = record.field_year
        for label, raw in field_year.inputs.items():
            path = Path(raw)
            if not path.is_file():
                continue
            try:
                relative = path.relative_to(data_root)
            except ValueError:
                relative = path
            stat = path.stat()
            inputs[str(relative)] = {
                "bytes": stat.st_size,
                "mtime_utc": datetime.fromtimestamp(stat.st_mtime, UTC).isoformat(),
                "sha256": sha256(path),
            }
        entries.append(
            {
                "field_id": field_year.field_id,
                "year": field_year.year,
                "crop": field_year.crop,
                "crop_pct": None if pd.isna(field_year.crop_pct) else round(field_year.crop_pct, 4),
                "area_ha": None if pd.isna(field_year.area_ha) else round(field_year.area_ha, 2),
                "weather_rows": int(len(field_year.weather)),
                "ndvi_scenes": [
                    {
                        "date": observation.date.date().isoformat(),
                        "mean": None if pd.isna(observation.mean) else round(float(observation.mean), 4),
                        "valid_share": None
                        if pd.isna(observation.valid_share)
                        else round(float(observation.valid_share), 4),
                        "scene_id": observation.scene_id,
                    }
                    for observation in record.observations
                ],
                "metrics": record.metrics_dict(),
                "events": [
                    {
                        "kind": event.kind,
                        "start": event.start.date().isoformat(),
                        "end": event.end.date().isoformat(),
                        "value": round(float(event.value), 3),
                        "detail": event.detail,
                    }
                    for event in record.events
                ],
                "warnings": list(field_year.warnings),
            }
        )

    return {
        "run_id": run_id,
        "generated_at": datetime.now(UTC).isoformat(),
        "data_root": data_root_input,
        "resolved_data_root": str(data_root),
        "thresholds": thresholds(),
        "field_years": entries,
        "inputs": inputs,
        "outputs": {
            "root": str(output_dir),
            "figures": [path.name for path in figures],
            "tables": [path.name for path in tables],
        },
        "warnings": warnings,
        "environment": {
            "python": sys.version.split()[0],
            "platform": platform.platform(),
            "pandas": pd.__version__,
            "geopandas": gpd.__version__,
            "matplotlib": matplotlib.__version__,
        },
    }


def write_manifest(path: Path, payload: dict) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=False) + "\n", encoding="utf-8")
    return path
