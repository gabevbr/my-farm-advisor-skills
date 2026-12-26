"""Sentinel-2 NDVI scene statistics sampled inside each field boundary."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import rasterio
from rasterio.features import geometry_mask
from rasterio.warp import transform_geom

NDVI_COLUMNS = (
    "field_id",
    "farm_slug",
    "year",
    "scene_id",
    "date",
    "mean",
    "p10",
    "p90",
    "std",
    "min",
    "max",
    "valid_share",
    "n_pixels",
    "ndvi_tif",
)


def _resolve_tif(data_root: Path, farm_root: Path, raw_path: str) -> Path | None:
    raw = Path(raw_path)
    if raw.is_absolute():
        return raw if raw.is_file() else None
    for base in (data_root, farm_root, farm_root.parent.parent.parent):
        candidate = base / raw
        if candidate.is_file():
            return candidate
    return None


def ndvi_raster_stats(path: Path, geometry: Any) -> dict[str, float]:
    """Summary statistics for valid NDVI pixels inside one field geometry."""
    empty = {
        "mean": float("nan"),
        "p10": float("nan"),
        "p90": float("nan"),
        "std": float("nan"),
        "min": float("nan"),
        "max": float("nan"),
        "valid_share": 0.0,
        "n_pixels": 0,
    }
    with rasterio.open(path) as src:
        projected = transform_geom("EPSG:4326", src.crs, geometry.__geo_interface__)
        inside = geometry_mask(
            [projected],
            out_shape=(src.height, src.width),
            transform=src.transform,
            invert=True,
        )
        if not inside.any():
            return empty
        values = src.read(1)[inside].astype(float)
    finite = np.isfinite(values) & (values >= -1.0) & (values <= 1.0)
    valid = values[finite]
    if valid.size == 0:
        return {**empty, "valid_share": 0.0}
    p10, p90 = np.percentile(valid, [10, 90])
    return {
        "mean": float(valid.mean()),
        "p10": float(p10),
        "p90": float(p90),
        "std": float(valid.std()),
        "min": float(valid.min()),
        "max": float(valid.max()),
        "valid_share": float(valid.size / values.size),
        "n_pixels": int(valid.size),
    }


def farm_ndvi_scenes(
    data_root: Path,
    farm,
    *,
    compute_pixels: bool = True,
) -> tuple[pd.DataFrame, list[Path], list[str]]:
    """Return one row per Sentinel scene with field-clipped NDVI statistics."""
    rows: list[dict[str, Any]] = []
    inputs: list[Path] = []
    warnings: list[str] = []
    geometries = {str(row["field_id"]): row.geometry for _, row in farm.fields.iterrows()}
    for field_id, manifest in farm.ndvi_manifests.items():
        for year_entry in manifest.get("years", []) or []:
            try:
                year = int(year_entry.get("year"))
            except (TypeError, ValueError):
                continue
            scenes = year_entry.get("scenes") or []
            if not scenes:
                continue
            for scene in scenes:
                raw_tif = scene.get("ndvi_tif")
                raw_date = scene.get("scene_date")
                if not raw_tif or not raw_date:
                    continue
                tif_path = _resolve_tif(data_root, farm.root, str(raw_tif))
                stats = {
                    "mean": float("nan"),
                    "p10": float("nan"),
                    "p90": float("nan"),
                    "std": float("nan"),
                    "min": float("nan"),
                    "max": float("nan"),
                    "valid_share": float("nan"),
                    "n_pixels": 0,
                }
                if tif_path is None:
                    warnings.append(f"sentinel: NDVI raster missing for {field_id} {raw_date}: {raw_tif}")
                else:
                    inputs.append(tif_path)
                    if compute_pixels:
                        try:
                            stats = ndvi_raster_stats(tif_path, geometries[field_id])
                        except Exception as exc:  # pragma: no cover - defensive against corrupt rasters
                            warnings.append(f"sentinel: could not read NDVI raster for {field_id} {raw_date}: {exc}")
                rows.append(
                    {
                        "field_id": str(field_id),
                        "farm_slug": farm.farm_slug,
                        "year": year,
                        "scene_id": str(scene.get("scene_id", "")),
                        "date": pd.Timestamp(raw_date),
                        "mean": stats["mean"],
                        "p10": stats["p10"],
                        "p90": stats["p90"],
                        "std": stats["std"],
                        "min": stats["min"],
                        "max": stats["max"],
                        "valid_share": stats["valid_share"],
                        "n_pixels": stats["n_pixels"],
                        "ndvi_tif": str(tif_path) if tif_path is not None else str(raw_tif),
                    }
                )
    frame = pd.DataFrame(rows, columns=list(NDVI_COLUMNS))
    if not frame.empty:
        frame["date"] = pd.to_datetime(frame["date"])
        frame = frame.sort_values(["field_id", "date"]).reset_index(drop=True)
    return frame, inputs, warnings
