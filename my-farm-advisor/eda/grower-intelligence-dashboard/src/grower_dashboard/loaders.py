"""Read-only loaders for a grower's built My Farm Advisor runtime.

The skill discovers grower/farm/field assets from canonical runtime paths and
never downloads data itself. The derived tables are written separately by the
pipeline under ``growers/<grower>/derived/dashboards/<grower>_intelligence/``.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import geopandas as gpd
import pandas as pd

BOUNDARY_COLUMNS = ("field_id", "area_ha_est", "area_acres", "crop", "geometry")
WEATHER_COLUMNS = ("field_id", "date", "T2M_MAX", "T2M_MIN", "PRECTOTCORR")
CDL_COLUMNS = ("field_id", "year", "crop_name", "pct")
CDL_PATTERN = re.compile(r"_(?P<year>\d{4})_cdl\.csv$")


class LoadError(RuntimeError):
    """Raised when the runtime cannot supply the requested grower inputs."""


@dataclass
class FarmData:
    grower_slug: str
    grower_name: str
    farm_slug: str
    farm_name: str
    root: Path
    fields: gpd.GeoDataFrame
    weather: pd.DataFrame
    cdl: pd.DataFrame
    rotation: pd.DataFrame
    soil: pd.DataFrame
    soilgrids: pd.DataFrame
    soil_provenance: dict[str, Any]
    ndvi_manifests: dict[str, dict[str, Any]]
    ndvi_manifest_paths: dict[str, Path]
    field_slug_map: dict[str, str]
    inputs: list[Path] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


@dataclass
class GrowerData:
    grower_slug: str
    grower_name: str
    data_root: Path
    farms: list[FarmData]
    inputs: list[Path] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def fields(self) -> gpd.GeoDataFrame:
        frames = [farm.fields.assign(farm_slug=farm.farm_slug) for farm in self.farms]
        if not frames:
            return gpd.GeoDataFrame(columns=["field_id", "farm_slug", "geometry"], crs="EPSG:4326")
        combined = gpd.GeoDataFrame(pd.concat(frames, ignore_index=True), geometry="geometry", crs="EPSG:4326")
        return combined


def resolve_data_root(raw: str | Path | None = None) -> Path:
    """Accept either the runtime base or its ``data-pipeline`` directory."""
    value = raw or os.environ.get("DATA_PIPELINE_DATA_ROOT")
    if not value:
        raise LoadError("DATA_PIPELINE_DATA_ROOT is required or pass --data-root")
    root = Path(value).expanduser().resolve()
    for candidate in (root, root / "data-pipeline"):
        if (candidate / "growers").is_dir():
            return candidate
    raise LoadError(f"no growers/ directory under {root} or {root / 'data-pipeline'}")


def _read_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def _natural_key(value: object) -> tuple:
    parts = re.split(r"(\d+)", str(value))
    return tuple((0, int(part)) if part.isdigit() else (1, part.casefold()) for part in parts)


def _require_columns(frame: pd.DataFrame, columns: tuple[str, ...], path: Path) -> None:
    missing = [column for column in columns if column not in frame.columns]
    if missing:
        raise LoadError(f"{path}: missing columns {missing}")


def _pick_table(tables_dir: Path, pattern: str, label: str, warnings: list[str]) -> Path | None:
    matches = sorted(tables_dir.glob(pattern))
    if not matches:
        return None
    if len(matches) > 1:
        matches.sort(key=lambda path: path.stat().st_mtime, reverse=True)
        warnings.append(
            f"{label}: {len(matches)} matching tables, using newest {matches[0].name} "
            f"and ignoring {[path.name for path in matches[1:]]}"
        )
    return matches[0]


def _load_inventory(farm_root: Path, fields: gpd.GeoDataFrame, warnings: list[str], inputs: list[Path]) -> dict[str, str]:
    path = farm_root / "manifests" / "field-inventory.csv"
    mapping: dict[str, str] = {}
    if path.is_file():
        inventory = pd.read_csv(path, dtype=str)
        if {"field_id", "field_slug"}.issubset(inventory.columns):
            mapping = {
                str(row["field_id"]).strip(): str(row["field_slug"]).strip()
                for _, row in inventory.dropna(subset=["field_id", "field_slug"]).iterrows()
            }
            inputs.append(path)
        else:
            warnings.append(f"field-inventory.csv missing field_id/field_slug columns: {path}")
    for field_id in fields["field_id"].astype(str):
        mapping.setdefault(field_id, field_id)
    return mapping


def _load_weather(
    farm_root: Path,
    fields: gpd.GeoDataFrame,
    warnings: list[str],
    inputs: list[Path],
) -> pd.DataFrame:
    tables_dir = farm_root / "derived" / "tables"
    path = _pick_table(tables_dir, "*_weather_*.csv", "weather", warnings)
    frames: list[pd.DataFrame] = []
    if path is not None:
        frame = pd.read_csv(path)
        _require_columns(frame, WEATHER_COLUMNS, path)
        frames.append(frame)
        inputs.append(path)
    else:
        # Fallback: field-level daily weather files written by the pipeline.
        for daily in sorted((farm_root / "fields").glob("*/weather/daily_weather.csv")):
            frame = pd.read_csv(daily)
            if set(WEATHER_COLUMNS).issubset(frame.columns):
                frames.append(frame)
                inputs.append(daily)
        if frames:
            warnings.append("weather: farm-level table missing; combined field-level daily_weather.csv files")
    if not frames:
        warnings.append("weather: no daily weather table found")
        return pd.DataFrame(columns=list(WEATHER_COLUMNS))

    weather = pd.concat(frames, ignore_index=True)
    weather["field_id"] = weather["field_id"].astype(str)
    weather["date"] = pd.to_datetime(weather["date"], errors="coerce")
    bad_dates = int(weather["date"].isna().sum())
    if bad_dates:
        warnings.append(f"weather: dropped {bad_dates} rows with unparseable dates")
        weather = weather.dropna(subset=["date"])
    for column in ("T2M", "T2M_MAX", "T2M_MIN", "PRECTOTCORR", "ALLSKY_SFC_SW_DWN", "RH2M", "WS10M"):
        if column in weather.columns:
            weather[column] = pd.to_numeric(weather[column], errors="coerce")
    weather = weather.sort_values(["field_id", "date"]).reset_index(drop=True)

    boundary_ids = set(fields["field_id"].astype(str))
    weather_ids = set(weather["field_id"])
    missing = sorted(boundary_ids - weather_ids, key=_natural_key)
    if missing:
        warnings.append(f"weather: no rows for fields {missing}")
    extra = sorted(weather_ids - boundary_ids, key=_natural_key)
    if extra:
        warnings.append(f"weather: rows for unknown fields {extra}")
    if not weather.empty:
        years = sorted(int(year) for year in weather["date"].dt.year.unique())
        if len(years) < 5:
            warnings.append(f"weather: only {len(years)} years present ({years})")
    return weather


def _load_cdl(
    farm_root: Path,
    fields: gpd.GeoDataFrame,
    warnings: list[str],
    inputs: list[Path],
) -> pd.DataFrame:
    tables_dir = farm_root / "derived" / "tables"
    paths = sorted(path for path in tables_dir.glob("*_cdl.csv") if CDL_PATTERN.search(path.name))
    if not paths:
        warnings.append("cdl: no derived/tables/*_<year>_cdl.csv tables found")
        return pd.DataFrame(columns=list(CDL_COLUMNS))
    frames = []
    for path in paths:
        frame = pd.read_csv(path)
        _require_columns(frame, CDL_COLUMNS, path)
        frames.append(frame)
        inputs.append(path)
    cdl = pd.concat(frames, ignore_index=True)
    cdl["field_id"] = cdl["field_id"].astype(str)
    cdl["year"] = pd.to_numeric(cdl["year"], errors="coerce").astype("Int64")
    cdl["pct"] = pd.to_numeric(cdl["pct"], errors="coerce")
    cdl["crop_name"] = cdl["crop_name"].astype(str)
    cdl = cdl.dropna(subset=["year"]).copy()
    cdl["year"] = cdl["year"].astype(int)
    boundary_ids = set(fields["field_id"].astype(str))
    missing = sorted(boundary_ids - set(cdl["field_id"]), key=_natural_key)
    if missing:
        warnings.append(f"cdl: no rows for fields {missing}")
    return cdl.sort_values(["field_id", "year", "pct"], ascending=[True, True, False]).reset_index(drop=True)


def _load_rotation(
    farm_root: Path,
    warnings: list[str],
    inputs: list[Path],
) -> pd.DataFrame:
    tables_dir = farm_root / "derived" / "tables"
    path = _pick_table(tables_dir, "*_crop_rotation.csv", "rotation", warnings)
    if path is None:
        warnings.append("rotation: optional *_crop_rotation.csv table not found; recomputing from CDL")
        return pd.DataFrame()
    frame = pd.read_csv(path)
    if "field_id" not in frame.columns:
        warnings.append(f"rotation: {path.name} has no field_id column; ignoring")
        return pd.DataFrame()
    frame["field_id"] = frame["field_id"].astype(str)
    inputs.append(path)
    return frame


def _load_soil(
    farm_root: Path,
    fields: gpd.GeoDataFrame,
    field_slug_map: dict[str, str],
    warnings: list[str],
    inputs: list[Path],
) -> pd.DataFrame:
    tables_dir = farm_root / "derived" / "tables"
    candidates = sorted(tables_dir.glob("*_full_ssurgo.csv"))
    frames: list[pd.DataFrame] = []
    if candidates:
        source = candidates[0]
        frame = pd.read_csv(source)
        if "field_id" in frame.columns:
            frames.append(frame)
            inputs.append(source)
    if not frames:
        for field_id in fields["field_id"].astype(str):
            slug = field_slug_map.get(field_id, field_id)
            field_path = farm_root / "fields" / slug / "soil" / "ssurgo_full.csv"
            if field_path.is_file():
                frame = pd.read_csv(field_path)
                if "field_id" in frame.columns:
                    frames.append(frame)
                    inputs.append(field_path)
    if not frames:
        return pd.DataFrame()
    soil = pd.concat(frames, ignore_index=True)
    soil["field_id"] = soil["field_id"].astype(str)
    boundary_ids = set(fields["field_id"].astype(str))
    soil_ids = set(soil["field_id"])
    missing = sorted(boundary_ids - soil_ids, key=_natural_key)
    if missing:
        warnings.append(f"soil: no SSURGO rows for fields {missing}")
    extra = sorted(soil_ids - boundary_ids, key=_natural_key)
    if extra:
        warnings.append(f"soil: rows for unknown fields {extra}")
    return soil


def _load_soilgrids(
    data_root: Path,
    fields: gpd.GeoDataFrame,
    warnings: list[str],
    inputs: list[Path],
) -> pd.DataFrame:
    """Load SoilGrids 250 m per-field zonal statistics from the shared runtime."""
    path = data_root / "shared" / "soilgrids" / "tables" / "soilgrids_field_stats.parquet"
    if not path.is_file():
        return pd.DataFrame()
    try:
        frame = pd.read_parquet(path)
    except Exception as exc:  # pragma: no cover - corrupt/unsupported parquet
        warnings.append(f"soilgrids: could not read {path}: {exc}")
        return pd.DataFrame()
    required = {"field_id", "band", "depth", "mean"}
    if not required.issubset(frame.columns):
        warnings.append(f"soilgrids: {path.name} missing columns {sorted(required - set(frame.columns))}")
        return pd.DataFrame()
    inputs.append(path)
    frame = frame.copy()
    frame["field_id"] = frame["field_id"].astype(str)
    frame["band"] = frame["band"].astype(str).str.lower()
    frame["depth"] = frame["depth"].astype(str)
    frame["mean"] = pd.to_numeric(frame["mean"], errors="coerce")
    boundary_ids = set(fields["field_id"].astype(str))
    frame = frame[frame["field_id"].isin(boundary_ids)].reset_index(drop=True)
    grid_ids = set(frame["field_id"])
    missing = sorted(boundary_ids - grid_ids, key=_natural_key)
    if missing:
        warnings.append(f"soilgrids: no zonal stats for fields {missing}")
    return frame


def _load_soil_provenance(
    farm_root: Path,
    data_root: Path,
    inputs: list[Path],
) -> dict[str, Any]:
    provenance: dict[str, Any] = {}
    for key, path in (
        ("ssurgo", farm_root / "manifests" / "ssurgo_provenance.json"),
        ("soilgrids", farm_root / "manifests" / "soilgrids_provenance.json"),
    ):
        payload = _read_json(path)
        if payload:
            provenance[key] = payload
            inputs.append(path)
    shared_journal = data_root / "shared" / "soilgrids" / "manifests" / "sha256_journal.json"
    if shared_journal.is_file():
        provenance["soilgrids_journal_path"] = str(shared_journal)
    return provenance


def _load_ndvi_manifests(
    farm_root: Path,
    fields: gpd.GeoDataFrame,
    field_slug_map: dict[str, str],
    warnings: list[str],
    inputs: list[Path],
) -> tuple[dict[str, dict[str, Any]], dict[str, Path]]:
    manifests: dict[str, dict[str, Any]] = {}
    paths: dict[str, Path] = {}
    missing_manifest: list[str] = []
    for field_id in fields["field_id"].astype(str):
        slug = field_slug_map.get(field_id, field_id)
        path = farm_root / "fields" / slug / "satellite" / "sentinel" / "manifest.json"
        if path.is_file():
            manifests[field_id] = _read_json(path)
            paths[field_id] = path
            inputs.append(path)
        else:
            manifests[field_id] = {"years": []}
            missing_manifest.append(field_id)
    if missing_manifest:
        warnings.append(f"sentinel: no manifest for fields {missing_manifest}")
    return manifests, paths


def _load_farm(grower_dir: Path, farm_dir: Path, grower_name: str, data_root: Path) -> FarmData:
    warnings: list[str] = []
    inputs: list[Path] = []

    boundary_path = farm_dir / "boundary" / "field_boundaries.geojson"
    if not boundary_path.is_file():
        raise LoadError(f"{farm_dir.name}: missing {boundary_path}")
    fields = gpd.read_file(boundary_path)
    _require_columns(fields, BOUNDARY_COLUMNS, boundary_path)
    if fields.crs is None:
        raise LoadError(f"{boundary_path}: boundary has no CRS")
    if fields.crs.to_string() != "EPSG:4326":
        warnings.append(
            f"boundary CRS is {fields.crs.to_string()}, expected EPSG:4326; map and area use EPSG:5070"
        )
    fields = fields.to_crs("EPSG:4326")
    fields["field_id"] = fields["field_id"].astype(str)
    if fields["field_id"].duplicated().any():
        duplicates = sorted(fields.loc[fields["field_id"].duplicated(), "field_id"].unique(), key=_natural_key)
        raise LoadError(f"{boundary_path}: duplicate field_id values {duplicates}")
    fields["area_ha_est"] = pd.to_numeric(fields.get("area_ha_est"), errors="coerce")
    fields["area_acres"] = pd.to_numeric(fields.get("area_acres"), errors="coerce")
    if "crop" in fields.columns:
        fields["crop"] = fields["crop"].astype(str)
    fields = fields.sort_values("field_id", key=lambda series: series.map(_natural_key)).reset_index(drop=True)
    inputs.append(boundary_path)

    farm_meta = _read_json(farm_dir / "farm.json")
    farm_name = str(farm_meta.get("display_name") or farm_meta.get("farm_name") or farm_dir.name)
    field_slug_map = _load_inventory(farm_dir, fields, warnings, inputs)
    weather = _load_weather(farm_dir, fields, warnings, inputs)
    cdl = _load_cdl(farm_dir, fields, warnings, inputs)
    rotation = _load_rotation(farm_dir, warnings, inputs)
    soil = _load_soil(farm_dir, fields, field_slug_map, warnings, inputs)
    soilgrids = _load_soilgrids(data_root, fields, warnings, inputs)
    soil_provenance = _load_soil_provenance(farm_dir, data_root, inputs)
    if soil.empty and soilgrids.empty:
        warnings.append("soil: no SSURGO or SoilGrids soil tables found for this farm")
    ndvi_manifests, ndvi_paths = _load_ndvi_manifests(farm_dir, fields, field_slug_map, warnings, inputs)

    return FarmData(
        grower_slug=grower_dir.name,
        grower_name=grower_name,
        farm_slug=farm_dir.name,
        farm_name=farm_name,
        root=farm_dir,
        fields=fields,
        weather=weather,
        cdl=cdl,
        rotation=rotation,
        soil=soil,
        soilgrids=soilgrids,
        soil_provenance=soil_provenance,
        ndvi_manifests=ndvi_manifests,
        ndvi_manifest_paths=ndvi_paths,
        field_slug_map=field_slug_map,
        inputs=inputs,
        warnings=warnings,
    )


def load_grower(
    data_root: Path,
    grower_slug: str,
    farm_slug: str | None = None,
) -> GrowerData:
    """Load one grower's farms and all canonical field assets.

    The dashboard is grower-level: every farm under the grower is discovered
    unless ``farm_slug`` is provided for a narrower run.
    """
    grower_dir = data_root / "growers" / grower_slug
    if not grower_dir.is_dir():
        raise LoadError(f"grower not found: {grower_dir}")
    meta = _read_json(grower_dir / "grower.json")
    grower_name = str(meta.get("display_name") or grower_slug)
    farms_dir = grower_dir / "farms"
    if not farms_dir.is_dir():
        raise LoadError(f"no farms/ directory for grower {grower_slug}")
    farm_dirs = sorted(path for path in farms_dir.iterdir() if path.is_dir())
    if farm_slug:
        farm_dirs = [path for path in farm_dirs if path.name == farm_slug]
    if not farm_dirs:
        raise LoadError(f"no farms matched for grower {grower_slug}" + (f" farm {farm_slug}" if farm_slug else ""))

    farms = [_load_farm(grower_dir, farm_dir, grower_name, data_root) for farm_dir in farm_dirs]
    all_ids: list[str] = []
    for farm in farms:
        all_ids.extend(farm.fields["field_id"].astype(str).tolist())
    duplicates = sorted({field_id for field_id in all_ids if all_ids.count(field_id) > 1}, key=_natural_key)
    if duplicates:
        raise LoadError(
            "field_id values must be unique within a grower for dashboard joins; "
            f"duplicates across farms: {duplicates}"
        )

    inputs: list[Path] = []
    seen: set[Path] = set()
    warnings: list[str] = []
    for farm in farms:
        for path in farm.inputs:
            resolved = path.resolve()
            if resolved not in seen:
                seen.add(resolved)
                inputs.append(path)
        warnings.extend(f"{farm.farm_slug}: {message}" for message in farm.warnings)
    return GrowerData(
        grower_slug=grower_slug,
        grower_name=grower_name,
        data_root=data_root,
        farms=farms,
        inputs=inputs,
        warnings=warnings,
    )


def available_cdl_years(cdl: pd.DataFrame) -> list[int]:
    if cdl is None or cdl.empty or "year" not in cdl.columns:
        return []
    return sorted(int(year) for year in cdl["year"].dropna().unique())
