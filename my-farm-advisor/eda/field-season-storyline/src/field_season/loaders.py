"""Loader layer: field boundary, daily weather, CDL crop-year, Sentinel NDVI.

Everything is read from a built My Farm Advisor runtime; nothing here downloads
or invents values. The reader mirrors the contract documented in
``references/data-contract.md``, which is the field-eda contract narrowed to a
single field-year.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
from rasterio.features import geometry_mask
from rasterio.warp import transform_geom

WEATHER_COLUMNS = ("T2M", "T2M_MAX", "T2M_MIN", "PRECTOTCORR")
CDL_PATTERN = re.compile(r"_(?P<year>\d{4})_cdl\.csv$")


class LoadError(RuntimeError):
    """Raised when the runtime cannot supply a required input."""


@dataclass(frozen=True)
class NdviObservation:
    date: pd.Timestamp
    mean: float
    valid_share: float
    scene_id: str


@dataclass
class FieldYear:
    grower: str
    farm: str
    field_id: str
    year: int
    crop: str
    crop_pct: float
    area_ha: float
    geometry: Any
    weather: pd.DataFrame
    ndvi: pd.DataFrame
    inputs: dict[str, str] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)


def resolve_data_root(explicit: str | Path | None = None) -> Path:
    """Accept either the runtime base or its ``data-pipeline`` directory."""
    raw = explicit or os.environ.get("DATA_PIPELINE_DATA_ROOT")
    if not raw:
        raise LoadError(
            "--data-root not given and DATA_PIPELINE_DATA_ROOT is unset"
        )
    root = Path(raw).expanduser().resolve()
    for candidate in (root, root / "data-pipeline"):
        if (candidate / "growers").is_dir():
            return candidate
    raise LoadError(f"no growers/ directory under {root} or {root / 'data-pipeline'}")


def farm_dir(data_root: Path, grower: str, farm: str) -> Path:
    path = data_root / "growers" / grower / "farms" / farm
    if not path.is_dir():
        raise LoadError(f"farm not found: {path}")
    return path


def load_boundary(farm_dir_path: Path, field_id: str) -> gpd.GeoDataFrame:
    path = farm_dir_path / "boundary" / "field_boundaries.geojson"
    if not path.is_file():
        raise LoadError(f"missing boundary file: {path}")
    frame = gpd.read_file(path)
    frame["field_id"] = frame["field_id"].astype(str)
    row = frame[frame["field_id"] == str(field_id)].copy()
    if row.empty:
        raise LoadError(f"field {field_id} not in {path}")
    if row.crs is None:
        raise LoadError(f"boundary file has no CRS: {path}")
    return row.to_crs("EPSG:4326")


def load_weather(farm_dir_path: Path, field_id: str) -> tuple[pd.DataFrame, Path]:
    tables = farm_dir_path / "derived" / "tables"
    candidates = sorted(
        tables.glob("*_weather_*.csv"), key=lambda p: p.stat().st_mtime, reverse=True
    )
    if not candidates:
        raise LoadError(f"no derived/tables/*_weather_*.csv under {tables}")
    path = candidates[0]
    frame = pd.read_csv(path)
    missing = [column for column in ("field_id", "date", *WEATHER_COLUMNS) if column not in frame.columns]
    if missing:
        raise LoadError(f"{path.name} is missing columns: {', '.join(missing)}")
    frame["field_id"] = frame["field_id"].astype(str)
    frame["date"] = pd.to_datetime(frame["date"], errors="coerce")
    frame = frame.dropna(subset=["date"])
    frame = frame[frame["field_id"] == str(field_id)].sort_values("date").reset_index(drop=True)
    if frame.empty:
        raise LoadError(f"no weather rows for field {field_id} in {path.name}")
    return frame, path


def load_cdl_year(
    farm_dir_path: Path, field_id: str, year: int
) -> tuple[str, float, Path | None]:
    path = None
    for candidate in sorted((farm_dir_path / "derived" / "tables").glob("*_cdl.csv")):
        match = CDL_PATTERN.search(candidate.name)
        if match and int(match.group("year")) == int(year):
            path = candidate
            break
    if path is None:
        return "", float("nan"), None
    frame = pd.read_csv(path)
    frame["field_id"] = frame["field_id"].astype(str)
    rows = frame[(frame["field_id"] == str(field_id)) & (frame["year"].astype(int) == int(year))]
    if rows.empty:
        return "", float("nan"), path
    rows = rows.sort_values("pct", ascending=False)
    return str(rows["crop_name"].iloc[0]), float(rows["pct"].iloc[0]), path


def cdl_years(farm_dir_path: Path) -> list[int]:
    years = []
    for candidate in (farm_dir_path / "derived" / "tables").glob("*_cdl.csv"):
        match = CDL_PATTERN.search(candidate.name)
        if match:
            years.append(int(match.group("year")))
    return sorted(set(years))


def sentinel_manifest(farm_dir_path: Path, field_id: str) -> tuple[dict[str, Any], Path]:
    path = farm_dir_path / "fields" / field_id / "satellite" / "sentinel" / "manifest.json"
    if not path.is_file():
        raise LoadError(f"missing Sentinel manifest: {path}")
    return json.loads(path.read_text(encoding="utf-8")), path


def manifest_years(manifest: dict[str, Any]) -> dict[int, list[dict[str, Any]]]:
    out: dict[int, list[dict[str, Any]]] = {}
    for entry in manifest.get("years", []):
        try:
            out[int(entry["year"])] = list(entry.get("scenes", []))
        except (KeyError, TypeError, ValueError):
            continue
    return out


def _ndvi_stats(path: Path, geometry: Any) -> tuple[float, float]:
    with rasterio.open(path) as src:
        projected = transform_geom("EPSG:4326", src.crs, geometry.__geo_interface__)
        inside = geometry_mask(
            [projected],
            out_shape=(src.height, src.width),
            transform=src.transform,
            invert=True,
        )
        if not inside.any():
            return float("nan"), 0.0
        values = src.read(1)[inside]
    finite = np.isfinite(values)
    if not finite.any():
        return float("nan"), 0.0
    return float(values[finite].mean()), float(finite.mean())


def load_ndvi(
    data_root: Path,
    farm_dir_path: Path,
    field_id: str,
    year: int,
    geometry: Any,
    *,
    compute_pixels: bool = True,
) -> tuple[pd.DataFrame, Path, list[dict[str, Any]]]:
    manifest, path = sentinel_manifest(farm_dir_path, field_id)
    scenes = manifest_years(manifest).get(int(year), [])
    rows: list[dict[str, Any]] = []
    warnings: list[str] = []
    for scene in scenes:
        raw_date = scene.get("scene_date")
        raw_tif = scene.get("ndvi_tif")
        if not raw_date or not raw_tif:
            continue
        tif = data_root / str(raw_tif)
        if not tif.is_file():
            warnings.append(f"{year}: NDVI raster missing for scene {raw_date}")
            continue
        if compute_pixels:
            mean, share = _ndvi_stats(tif, geometry)
        else:
            mean, share = float("nan"), float("nan")
        rows.append(
            {
                "date": pd.Timestamp(raw_date),
                "mean": mean,
                "valid_share": share,
                "scene_id": str(scene.get("scene_id", "")),
                "path": str(tif),
            }
        )
    frame = pd.DataFrame(rows)
    if not frame.empty:
        frame = frame.sort_values("date").reset_index(drop=True)
        if compute_pixels:
            if (frame["valid_share"] < 0.5).any():
                warnings.append(
                    f"{year}: {int((frame['valid_share'] < 0.5).sum())} scene(s) under 50 % valid pixels"
                )
    return frame, path, warnings


def available_years(farm_dir_path: Path, field_id: str) -> list[int]:
    """Years that have all three layers (CDL crop, NDVI scene, weather rows)."""
    manifest, _ = sentinel_manifest(farm_dir_path, field_id)
    ndvi_years = set(manifest_years(manifest))
    cdl = set(cdl_years(farm_dir_path))
    weather, _ = load_weather(farm_dir_path, field_id)
    weather_years = set(weather["date"].dt.year.astype(int).unique().tolist())
    return sorted(ndvi_years & cdl & weather_years)


def load_field_year(
    data_root: Path,
    grower: str,
    farm: str,
    field_id: str,
    year: int,
    *,
    compute_pixels: bool = True,
) -> FieldYear:
    farm_path = farm_dir(data_root, grower, farm)
    boundary = load_boundary(farm_path, field_id)
    row = boundary.iloc[0]
    weather, weather_path = load_weather(farm_path, field_id)
    season = weather[weather["date"].dt.year.astype(int) == int(year)].reset_index(drop=True)
    if season.empty:
        raise LoadError(f"no weather rows for {field_id} in {year}")
    crop, crop_pct, cdl_path = load_cdl_year(farm_path, field_id, year)
    ndvi, ndvi_path, warnings = load_ndvi(
        data_root, farm_path, field_id, year, row.geometry, compute_pixels=compute_pixels
    )
    inputs = {
        "boundary": str(farm_path / "boundary" / "field_boundaries.geojson"),
        "weather": str(weather_path),
        "sentinel_manifest": str(ndvi_path),
    }
    if cdl_path is not None:
        inputs["cdl"] = str(cdl_path)
    if ndvi.empty:
        warnings.append(f"{year}: no usable NDVI scenes")
    return FieldYear(
        grower=grower,
        farm=farm,
        field_id=str(field_id),
        year=int(year),
        crop=crop,
        crop_pct=crop_pct,
        area_ha=float(row.get("area_ha_est", float("nan"))),
        geometry=row.geometry,
        weather=season,
        ndvi=ndvi,
        inputs=inputs,
        warnings=warnings,
    )
