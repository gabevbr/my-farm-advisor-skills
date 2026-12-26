"""Assemble integrated grower-level tables, scores, coverage, and runtime outputs."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import geopandas as gpd
import numpy as np
import pandas as pd

from .loaders import GrowerData, available_cdl_years
from .manifest import build_manifest, write_json
from .metrics import (
    AWC_FULL_SCORE,
    CEC_FULL_SCORE,
    DRAINAGE_SCORES,
    DRY_RUN_LOW_DAYS,
    GDD_BASE_C,
    GDD_CAP_C,
    HEAT_DAYS_LOW,
    HEAT_DAY_C,
    NDVI_SHORTFALL_RANGE,
    OM_FULL_SCORE_PCT,
    PEAK_NDVI_REFERENCE,
    PH_OPTIMUM_HIGH,
    PH_OPTIMUM_LOW,
    SCOUTING_WEIGHTS,
    SOIL_DEPTH_CM,
    SOIL_LABELS,
    SOIL_WEIGHTS,
    STRESS_WEIGHTS,
    VARIABILITY_SPREAD_FULL_SCORE,
    crop_stress_indicator,
    daily_gdd,
    ndvi_field_year_metrics,
    scouting_priority_score,
    season_mask,
    soil_component_contributions,
    soil_health_score,
    soil_sub_scores,
    soil_topsoil_metrics,
    soilgrids_topsoil_metrics,
    weather_season_metrics,
)
from .ndvi import farm_ndvi_scenes

DASHBOARD_SUBDIR = "derived/dashboards"
METRIC_DEFINITIONS: dict[str, dict[str, Any]] = {
    "soil_health_score": {
        "label": "Soil Health Score",
        "unit": "0–100",
        "direction": "Higher is better",
        "description": (
            "Screening index over the top 0–30 cm soil profile. SSURGO is the primary "
            "source (depth-, component-, and map-unit-area-weighted). If SSURGO is "
            "unavailable for a field, SoilGrids 250 m supplies a fallback. It is not a "
            "laboratory soil health test."
        ),
        "formula": (
            "Weighted mean of sub-scores: organic matter 30%, pH suitability 25%, "
            "drainage 20%, available water capacity 15%, CEC 10%. Missing sub-scores "
            "are dropped and weights renormalised; the SoilGrids fallback has no "
            "drainage or AWC band, so it renormalises over organic matter, pH and CEC."
        ),
        "details": {
            "depth_cm": SOIL_DEPTH_CM,
            "primary_source": "ssurgo",
            "fallback_source": "soilgrids_250m",
            "organic_matter_full_score_pct": OM_FULL_SCORE_PCT,
            "ph_optimum": [PH_OPTIMUM_LOW, PH_OPTIMUM_HIGH],
            "awc_full_score_in_in": AWC_FULL_SCORE,
            "cec_full_score_meq_100g": CEC_FULL_SCORE,
            "weights": SOIL_WEIGHTS,
            "labels": SOIL_LABELS,
            "drainage_scores": DRAINAGE_SCORES,
            "soilgrids_om_conversion": "organic matter % = SoilGrids soc (hg/cdm3) / 10 × 1.724",
        },
    },
    "soil_source_crosscheck": {
        "label": "Soil source cross-check",
        "unit": "SSURGO vs SoilGrids 250 m",
        "direction": "Agreement check, not a ranking",
        "description": (
            "Every field carries both the SSURGO primary value and the SoilGrids 250 m "
            "value. SSURGO is the field-scale survey used for the dashboard score; "
            "SoilGrids is a 250 m modelled grid shown as a second source and fallback."
        ),
        "formula": (
            "Each source is summarised over 0–30 cm and scored with the same sub-score "
            "functions. Differences are reported descriptively; the two products have "
            "different resolutions, vintage, and lab methods."
        ),
        "details": {"primary": "ssurgo", "secondary": "soilgrids_250m"},
    },
    "field_variability_rating": {
        "label": "Field Variability Rating",
        "unit": "0–100",
        "direction": "Higher = more uniform",
        "description": (
            "Within-field NDVI uniformity during the June–September growing window, "
            "averaged across valid Sentinel-2 scenes."
        ),
        "formula": (
            "100 × (1 − mean(p90 − p10) / 0.35), clipped to 0–100. Scenes need at "
            "least 50% valid pixels inside the field boundary."
        ),
        "details": {
            "months": [6, 7, 8, 9],
            "full_score_spread_ndvi": VARIABILITY_SPREAD_FULL_SCORE,
            "min_valid_share": 0.50,
        },
    },
    "crop_stress_indicator": {
        "label": "Crop Stress Indicator",
        "unit": "0–100",
        "direction": "Higher = more stress",
        "description": (
            "Combines NDVI shortfall against a 0.85 reference with seasonal heat and "
            "dry-spell exposure. Weather is a grower-wide NASA POWER grid series, so "
            "weather contributes the same exposure to neighbouring fields."
        ),
        "formula": (
            "100 × weighted mean of [0.60 × clip((0.85 − peak NDVI) / 0.35) + "
            "0.25 × clip((heat days − 20) / 30) + 0.15 × clip((max dry run − 7) / 14)]. "
            "Available components renormalise."
        ),
        "details": {
            "peak_ndvi_reference": PEAK_NDVI_REFERENCE,
            "shortfall_range": NDVI_SHORTFALL_RANGE,
            "heat_day_threshold_c": HEAT_DAY_C,
            "heat_days_low": HEAT_DAYS_LOW,
            "dry_run_low_days": DRY_RUN_LOW_DAYS,
            "weights": STRESS_WEIGHTS,
        },
    },
    "scouting_priority_score": {
        "label": "Scouting Priority Score",
        "unit": "0–100",
        "direction": "Higher = scout sooner",
        "description": (
            "Decision-support ranking that combines stress, variability, and soil "
            "health. Requires stress, variability, and soil health to be present."
        ),
        "formula": (
            "0.45 × Crop Stress Indicator + 0.30 × (100 − Field Variability Rating) + "
            "0.25 × (100 − Soil Health Score)."
        ),
        "details": {"weights": SCOUTING_WEIGHTS},
    },
    "weather": {
        "label": "Season weather summary",
        "unit": "mm / °C / days",
        "direction": "Context, not a field ranking",
        "description": (
            "April 1–October 31 seasonal total precipitation, GDD (base 10 °C, cap "
            "30 °C), heat days (TMAX ≥ 32 °C), and longest June–August dry run "
            "(<1 mm/day)."
        ),
        "formula": "Daily NASA POWER values aggregated over the season window.",
        "details": {"gdd_base_c": GDD_BASE_C, "gdd_cap_c": GDD_CAP_C},
    },
    "ndvi": {
        "label": "Peak NDVI",
        "unit": "NDVI",
        "direction": "Higher = denser green canopy",
        "description": (
            "Maximum valid Sentinel-2 scene mean NDVI inside the field boundary "
            "during April–October. Scenes with <50% valid pixels after masking are "
            "ignored for the peak."
        ),
        "formula": "Per-scene field mean from clipped Sentinel-2 NDVI rasters; peak = max valid scene mean.",
        "details": {"min_valid_share": 0.50},
    },
}


@dataclass
class DashboardDataset:
    grower_slug: str
    grower_name: str
    data_root: Path
    reference_year: int
    analysis_years: list[int]
    weather_years: list[int]
    cdl_years: list[int]
    fields: pd.DataFrame
    field_years: pd.DataFrame
    scenes: pd.DataFrame
    weather_daily: pd.DataFrame
    crop_history: pd.DataFrame
    soil_comparison: pd.DataFrame
    boundaries: gpd.GeoDataFrame
    summary: dict[str, Any]
    coverage: dict[str, Any]
    warnings: list[str]
    soil_provenance: dict[str, Any] = field(default_factory=dict)
    inputs: list[Path] = field(default_factory=list)


def _as_float(value: object) -> float:
    try:
        return float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return float("nan")


def _dominant_crop(cdl: pd.DataFrame, field_id: str, year: int) -> tuple[str, float]:
    if cdl.empty:
        return "", float("nan")
    rows = cdl[(cdl["field_id"] == field_id) & (cdl["year"].astype(int) == int(year))]
    if rows.empty:
        return "", float("nan")
    rows = rows.sort_values("pct", ascending=False)
    return str(rows["crop_name"].iloc[0]), _as_float(rows["pct"].iloc[0])


def _rotation_info(farm, field_id: str, cdl: pd.DataFrame, years: list[int]) -> dict[str, Any]:
    if farm.rotation is not None and not farm.rotation.empty and "field_id" in farm.rotation.columns:
        rows = farm.rotation[farm.rotation["field_id"].astype(str) == str(field_id)]
        if not rows.empty:
            row = rows.iloc[0]
            sequence = str(row.get("rotation_sequence") or "")
            start_raw = row.get("history_start_year")
            end_raw = row.get("history_end_year")
            start = _as_float(start_raw)
            end = _as_float(end_raw)
            rotation_years = (
                f"{int(start)}-{int(end)}" if np.isfinite(start) and np.isfinite(end) else ""
            )
            return {
                "rotation_sequence": sequence,
                "rotation_diversity": _as_float(row.get("crop_diversity")),
                "rotation_years": rotation_years,
                "corn_years": _as_float(row.get("corn_years")),
                "soybean_years": _as_float(row.get("soybean_years")),
            }
    crops: list[str] = []
    for year in sorted(years):
        crop, _ = _dominant_crop(cdl, field_id, year)
        if crop:
            crops.append(crop)
    return {
        "rotation_sequence": " -> ".join(crops),
        "rotation_diversity": float(len(set(crops))) if crops else float("nan"),
        "rotation_years": f"{min(years)}-{max(years)}" if years and crops else "",
        "corn_years": float(sum(1 for c in crops if c.lower() == "corn")) if crops else float("nan"),
        "soybean_years": float(sum(1 for c in crops if "soybean" in c.lower())) if crops else float("nan"),
    }


def _mean_or_nan(series: pd.Series) -> float:
    values = pd.to_numeric(series, errors="coerce").dropna()
    return float(values.mean()) if not values.empty else float("nan")


def assemble_dashboard(
    grower: GrowerData,
    *,
    reference_year: int | None = None,
    compute_pixels: bool = True,
) -> DashboardDataset:
    """Compute the integrated grower tables and scores without writing files."""
    warnings = list(grower.warnings)
    inputs = list(grower.inputs)

    field_frames: list[gpd.GeoDataFrame] = []
    weather_frames: list[pd.DataFrame] = []
    cdl_frames: list[pd.DataFrame] = []
    scene_frames: list[pd.DataFrame] = []
    farm_by_field: dict[str, Any] = {}
    for farm in grower.farms:
        fields = farm.fields.copy()
        fields["farm_slug"] = farm.farm_slug
        fields["farm_name"] = farm.farm_name
        field_frames.append(fields)
        for field_id in fields["field_id"].astype(str):
            farm_by_field[field_id] = farm
        if not farm.weather.empty:
            weather_frames.append(farm.weather.assign(farm_slug=farm.farm_slug))
        if not farm.cdl.empty:
            cdl_frames.append(farm.cdl.assign(farm_slug=farm.farm_slug))
        scenes, scene_inputs, scene_warnings = farm_ndvi_scenes(
            grower.data_root, farm, compute_pixels=compute_pixels
        )
        scene_frames.append(scenes)
        inputs.extend(scene_inputs)
        warnings.extend(f"{farm.farm_slug}: {message}" for message in scene_warnings)

    boundaries = gpd.GeoDataFrame(pd.concat(field_frames, ignore_index=True), geometry="geometry", crs="EPSG:4326")
    boundaries["field_id"] = boundaries["field_id"].astype(str)
    boundaries["area_ha_projected"] = boundaries.to_crs("EPSG:5070").area / 10_000.0
    centroids = boundaries.to_crs("EPSG:5070").centroid.to_crs("EPSG:4326")
    boundaries["latitude"] = centroids.y
    boundaries["longitude"] = centroids.x
    boundaries["area_ha"] = boundaries["area_ha_est"].where(boundaries["area_ha_est"].notna(), boundaries["area_ha_projected"])
    boundaries["area_acres"] = boundaries["area_acres"].where(boundaries["area_acres"].notna(), boundaries["area_ha"] * 2.4710538147)
    boundaries["field_slug"] = [
        farm_by_field[field_id].field_slug_map.get(field_id, field_id)
        for field_id in boundaries["field_id"].astype(str)
    ]

    weather_all = (
        pd.concat(weather_frames, ignore_index=True)
        if weather_frames
        else pd.DataFrame(columns=["field_id", "date", "T2M_MAX", "T2M_MIN", "PRECTOTCORR"])
    )
    if not weather_all.empty:
        weather_all["date"] = pd.to_datetime(weather_all["date"])
        weather_all = weather_all.sort_values(["field_id", "date"]).reset_index(drop=True)
    weather_daily = weather_all.copy()
    if not weather_daily.empty:
        weather_daily["gdd"] = daily_gdd(weather_daily["T2M_MAX"], weather_daily["T2M_MIN"])
        keep = [c for c in ("field_id", "date", "T2M", "T2M_MAX", "T2M_MIN", "PRECTOTCORR", "gdd") if c in weather_daily.columns]
        weather_daily = weather_daily[keep]

    cdl = (
        pd.concat(cdl_frames, ignore_index=True)
        if cdl_frames
        else pd.DataFrame(columns=["field_id", "year", "crop_name", "pct"])
    )
    if not cdl.empty:
        cdl["field_id"] = cdl["field_id"].astype(str)
        cdl = cdl.drop_duplicates(subset=["field_id", "year", "crop_name"]).reset_index(drop=True)
    crop_history = cdl.copy()

    scenes = (
        pd.concat(scene_frames, ignore_index=True)
        if scene_frames
        else pd.DataFrame(columns=["field_id", "year", "date", "mean", "p10", "p90", "valid_share"])
    )
    if not scenes.empty:
        scenes["field_id"] = scenes["field_id"].astype(str)
        scenes["year"] = scenes["year"].astype(int)
        scenes["date"] = pd.to_datetime(scenes["date"])
        scenes = scenes.sort_values(["field_id", "date"]).reset_index(drop=True)

    weather_years = sorted(int(year) for year in weather_all["date"].dt.year.unique()) if not weather_all.empty else []
    cdl_years = available_cdl_years(cdl)
    analysis_years = sorted(set(weather_years) & set(cdl_years))
    if reference_year is None:
        reference_year = max(analysis_years) if analysis_years else (max(cdl_years) if cdl_years else 2023)
    reference_year = int(reference_year)

    # Static soil metrics per field: SSURGO primary + SoilGrids cross-check/fallback.
    soil_lookup: dict[str, dict[str, Any]] = {}
    soil_missing: list[str] = []
    fallback_fields: list[str] = []
    for field_id in boundaries["field_id"].astype(str):
        farm = farm_by_field[field_id]
        field_soil = farm.soil[farm.soil["field_id"].astype(str) == field_id] if not farm.soil.empty else farm.soil
        ssurgo_topsoil = soil_topsoil_metrics(field_soil)
        ssurgo_sub = soil_sub_scores(ssurgo_topsoil)
        ssurgo_score = soil_health_score(ssurgo_sub)
        ssurgo_contrib = soil_component_contributions(ssurgo_sub)
        if np.isfinite(ssurgo_score):
            ssurgo_topsoil["soil_source"] = str(ssurgo_topsoil.get("soil_source") or "ssurgo") or "ssurgo"
        else:
            ssurgo_topsoil["soil_source"] = ""

        soilgrids_topsoil = soilgrids_topsoil_metrics(farm.soilgrids, field_id)
        soilgrids_sub = soil_sub_scores(soilgrids_topsoil)
        soilgrids_score = soil_health_score(soilgrids_sub)
        soilgrids_contrib = soil_component_contributions(soilgrids_sub)

        if np.isfinite(ssurgo_score):
            primary_source = "ssurgo"
            primary_topsoil, primary_sub, primary_contrib, primary_score = (
                ssurgo_topsoil,
                ssurgo_sub,
                ssurgo_contrib,
                ssurgo_score,
            )
        elif np.isfinite(soilgrids_score):
            primary_source = "soilgrids_250m"
            primary_topsoil, primary_sub, primary_contrib, primary_score = (
                soilgrids_topsoil,
                soilgrids_sub,
                soilgrids_contrib,
                soilgrids_score,
            )
            fallback_fields.append(field_id)
        else:
            primary_source = ""
            primary_topsoil, primary_sub, primary_contrib, primary_score = (
                ssurgo_topsoil,
                ssurgo_sub,
                ssurgo_contrib,
                ssurgo_score,
            )
            soil_missing.append(field_id)

        gap = (
            soilgrids_score - ssurgo_score
            if np.isfinite(soilgrids_score) and np.isfinite(ssurgo_score)
            else float("nan")
        )
        source_labels = {
            "ssurgo": "SSURGO (primary)",
            "soilgrids_250m": "SoilGrids 250 m (fallback)",
        }
        soil_lookup[field_id] = {
            **primary_topsoil,
            **{f"soil_sub_{key}": value for key, value in primary_sub.items()},
            **{f"soil_contrib_{key}": value for key, value in primary_contrib.items()},
            "soil_health_score": primary_score,
            "soil_source": primary_source,
            "soil_source_label": source_labels.get(primary_source, "missing"),
            "soil_is_fallback": bool(primary_source == "soilgrids_250m"),
            "soil_ssurgo_health_score": ssurgo_score,
            "soil_soilgrids_health_score": soilgrids_score,
            "soil_health_gap_soilgrids_minus_ssurgo": gap,
            "soil_ssurgo_om_pct": ssurgo_topsoil.get("om_pct"),
            "soil_ssurgo_ph": ssurgo_topsoil.get("ph"),
            "soil_ssurgo_awc_in_in": ssurgo_topsoil.get("awc_in_in"),
            "soil_ssurgo_cec": ssurgo_topsoil.get("cec"),
            "soil_ssurgo_clay_pct": ssurgo_topsoil.get("clay_pct"),
            "soil_ssurgo_sand_pct": ssurgo_topsoil.get("sand_pct"),
            "soil_ssurgo_silt_pct": ssurgo_topsoil.get("silt_pct"),
            "soil_ssurgo_bulk_density_g_cm3": ssurgo_topsoil.get("bulk_density_g_cm3"),
            "soil_ssurgo_drainage_class": ssurgo_topsoil.get("drainage_class"),
            "soil_ssurgo_dominant_soil": ssurgo_topsoil.get("dominant_soil"),
            "soil_soilgrids_om_pct": soilgrids_topsoil.get("om_pct"),
            "soil_soilgrids_ph": soilgrids_topsoil.get("ph"),
            "soil_soilgrids_cec": soilgrids_topsoil.get("cec"),
            "soil_soilgrids_clay_pct": soilgrids_topsoil.get("clay_pct"),
            "soil_soilgrids_sand_pct": soilgrids_topsoil.get("sand_pct"),
            "soil_soilgrids_silt_pct": soilgrids_topsoil.get("silt_pct"),
            "soil_soilgrids_bulk_density_g_cm3": soilgrids_topsoil.get("bulk_density_g_cm3"),
            "soil_soilgrids_nitrogen_g_kg": soilgrids_topsoil.get("soilgrids_nitrogen_g_kg"),
        }
    if fallback_fields:
        warnings.append(
            f"soil: SSURGO unavailable for fields {sorted(fallback_fields)}; using SoilGrids 250 m fallback"
        )
    if soil_missing:
        warnings.append(f"soil: Soil Health Score unavailable for fields {sorted(soil_missing)}")

    soil_comparison_rows: list[dict[str, Any]] = []
    for field_id in boundaries["field_id"].astype(str):
        soil = soil_lookup[field_id]
        comparison = {
            "field_id": field_id,
            "farm_slug": farm_by_field[field_id].farm_slug,
            "soil_source": soil.get("soil_source"),
            "soil_source_label": soil.get("soil_source_label"),
            "soil_is_fallback": soil.get("soil_is_fallback"),
            "ssurgo_health_score": soil.get("soil_ssurgo_health_score"),
            "ssurgo_om_pct": soil.get("soil_ssurgo_om_pct"),
            "ssurgo_ph": soil.get("soil_ssurgo_ph"),
            "ssurgo_cec": soil.get("soil_ssurgo_cec"),
            "ssurgo_clay_pct": soil.get("soil_ssurgo_clay_pct"),
            "ssurgo_sand_pct": soil.get("soil_ssurgo_sand_pct"),
            "ssurgo_silt_pct": soil.get("soil_ssurgo_silt_pct"),
            "ssurgo_awc_in_in": soil.get("soil_ssurgo_awc_in_in"),
            "ssurgo_drainage_class": soil.get("soil_ssurgo_drainage_class"),
            "ssurgo_dominant_soil": soil.get("soil_ssurgo_dominant_soil"),
            "soilgrids_health_score": soil.get("soil_soilgrids_health_score"),
            "soilgrids_om_pct": soil.get("soil_soilgrids_om_pct"),
            "soilgrids_ph": soil.get("soil_soilgrids_ph"),
            "soilgrids_cec": soil.get("soil_soilgrids_cec"),
            "soilgrids_clay_pct": soil.get("soil_soilgrids_clay_pct"),
            "soilgrids_sand_pct": soil.get("soil_soilgrids_sand_pct"),
            "soilgrids_silt_pct": soil.get("soil_soilgrids_silt_pct"),
            "soilgrids_bulk_density_g_cm3": soil.get("soil_soilgrids_bulk_density_g_cm3"),
            "soilgrids_nitrogen_g_kg": soil.get("soil_soilgrids_nitrogen_g_kg"),
        }
        comparison["health_gap_soilgrids_minus_ssurgo"] = (
            _as_float(comparison["soilgrids_health_score"]) - _as_float(comparison["ssurgo_health_score"])
            if np.isfinite(_as_float(comparison["soilgrids_health_score"]))
            and np.isfinite(_as_float(comparison["ssurgo_health_score"]))
            else float("nan")
        )
        for metric in ("om_pct", "ph", "cec", "clay_pct", "sand_pct", "silt_pct"):
            sg = _as_float(comparison[f"soilgrids_{metric}"])
            ss = _as_float(comparison[f"ssurgo_{metric}"])
            comparison[f"{metric}_gap_soilgrids_minus_ssurgo"] = (
                sg - ss if np.isfinite(sg) and np.isfinite(ss) else float("nan")
            )
        soil_comparison_rows.append(comparison)
    soil_comparison = pd.DataFrame(soil_comparison_rows)

    # Seasonal precipitation reference per field for anomalies.
    precip_refs: dict[str, float] = {}
    if not weather_all.empty:
        for field_id, group in weather_all.groupby("field_id"):
            yearly = []
            for year in weather_years:
                metrics = weather_season_metrics(group[group["date"].dt.year == year])
                if np.isfinite(_as_float(metrics["precip_mm"])):
                    yearly.append(float(metrics["precip_mm"]))
            if yearly:
                precip_refs[str(field_id)] = float(np.mean(yearly))

    year_rows: list[dict[str, Any]] = []
    for field_id in boundaries["field_id"].astype(str):
        farm = farm_by_field[field_id]
        soil = soil_lookup[field_id]
        for year in weather_years:
            field_weather = weather_all[
                (weather_all["field_id"].astype(str) == field_id)
                & (weather_all["date"].dt.year == int(year))
            ]
            weather_metrics = weather_season_metrics(field_weather)
            crop, crop_purity = _dominant_crop(cdl, field_id, year)
            field_scenes = scenes[(scenes["field_id"] == field_id) & (scenes["year"] == year)] if not scenes.empty else scenes
            ndvi_metrics = ndvi_field_year_metrics(field_scenes)
            stress = crop_stress_indicator(
                _as_float(ndvi_metrics["ndvi_peak"]),
                _as_float(weather_metrics["heat_days"]),
                _as_float(weather_metrics["max_dry_run_days"]),
            )
            priority = scouting_priority_score(
                stress,
                _as_float(ndvi_metrics["variability_rating"]),
                _as_float(soil.get("soil_health_score")),
            )
            precip = _as_float(weather_metrics["precip_mm"])
            ref = precip_refs.get(field_id)
            anomaly = ((precip - ref) / ref * 100.0) if ref and np.isfinite(ref) and np.isfinite(precip) else float("nan")
            year_rows.append(
                {
                    "field_id": field_id,
                    "farm_slug": farm.farm_slug,
                    "year": int(year),
                    "crop": crop,
                    "crop_purity_pct": crop_purity,
                    **weather_metrics,
                    "precip_anomaly_pct": anomaly,
                    **ndvi_metrics,
                    "soil_health_score": soil.get("soil_health_score"),
                    "crop_stress_indicator": stress,
                    "scouting_priority_score": priority,
                }
            )
    field_years = pd.DataFrame(year_rows)
    if field_years.empty:
        field_years = pd.DataFrame(columns=["field_id", "year"])

    # Field-level reference-year table.
    field_rows: list[dict[str, Any]] = []
    for _, boundary_row in boundaries.iterrows():
        field_id = str(boundary_row["field_id"])
        farm = farm_by_field[field_id]
        soil = soil_lookup[field_id]
        ref = field_years[(field_years["field_id"] == field_id) & (field_years["year"] == reference_year)]
        if ref.empty:
            ref_row: dict[str, Any] = {}
            warnings.append(f"reference year {reference_year}: no field-year row for {field_id}")
        else:
            ref_row = ref.iloc[0].to_dict()
        field_scene_years = sorted(
            int(y)
            for y in (
                scenes.loc[
                    (scenes["field_id"] == field_id) & (scenes["year"] <= reference_year),
                    "year",
                ].unique()
                if not scenes.empty
                else []
            )
        )
        rotation = _rotation_info(farm, field_id, cdl, cdl_years)
        row = {
            "field_id": field_id,
            "farm_slug": farm.farm_slug,
            "farm_name": farm.farm_name,
            "field_slug": farm.field_slug_map.get(field_id, field_id),
            "county": boundary_row.get("county", ""),
            "state": boundary_row.get("state", ""),
            "area_ha": _as_float(boundary_row.get("area_ha")),
            "area_acres": _as_float(boundary_row.get("area_acres")),
            "latitude": _as_float(boundary_row.get("latitude")),
            "longitude": _as_float(boundary_row.get("longitude")),
            "reference_year": reference_year,
            "crop": ref_row.get("crop", boundary_row.get("crop", "")),
            "crop_purity_pct": ref_row.get("crop_purity_pct", float("nan")),
            "rotation_sequence": rotation["rotation_sequence"],
            "rotation_diversity": rotation["rotation_diversity"],
            "rotation_years": rotation["rotation_years"],
            "corn_years": rotation["corn_years"],
            "soybean_years": rotation["soybean_years"],
            "ndvi_years_available": ",".join(str(year) for year in field_scene_years),
            "ndvi_year_count": len(field_scene_years),
            **{
                key: ref_row.get(key, float("nan"))
                for key in (
                    "precip_mm",
                    "precip_anomaly_pct",
                    "gdd_c",
                    "heat_days",
                    "max_dry_run_days",
                    "max_tmax_c",
                    "min_tmin_c",
                    "ndvi_peak",
                    "ndvi_peak_date",
                    "ndvi_peak_window_mean",
                    "ndvi_peak_spread",
                    "scene_count",
                    "valid_scene_count",
                    "variability_rating",
                    "crop_stress_indicator",
                    "scouting_priority_score",
                )
            },
            "soil_health_score": soil.get("soil_health_score"),
            "soil_om_pct": soil.get("om_pct"),
            "soil_ph": soil.get("ph"),
            "soil_awc_in_in": soil.get("awc_in_in"),
            "soil_cec": soil.get("cec"),
            "soil_clay_pct": soil.get("clay_pct"),
            "soil_sand_pct": soil.get("sand_pct"),
            "soil_silt_pct": soil.get("silt_pct"),
            "soil_bulk_density_g_cm3": soil.get("bulk_density_g_cm3"),
            "soil_drainage_class": soil.get("drainage_class"),
            "soil_dominant_soil": soil.get("dominant_soil"),
            "soil_source": soil.get("soil_source"),
            "soil_source_label": soil.get("soil_source_label"),
            "soil_is_fallback": soil.get("soil_is_fallback"),
            "soil_ssurgo_health_score": soil.get("soil_ssurgo_health_score"),
            "soil_soilgrids_health_score": soil.get("soil_soilgrids_health_score"),
            "soil_health_gap_soilgrids_minus_ssurgo": soil.get("soil_health_gap_soilgrids_minus_ssurgo"),
            "soil_mukey_count": soil.get("soil_mukey_count"),
            "soil_sub_organic_matter": soil.get("soil_sub_organic_matter"),
            "soil_sub_ph": soil.get("soil_sub_ph"),
            "soil_sub_drainage": soil.get("soil_sub_drainage"),
            "soil_sub_awc": soil.get("soil_sub_awc"),
            "soil_sub_cec": soil.get("soil_sub_cec"),
            "soil_contrib_organic_matter": soil.get("soil_contrib_organic_matter"),
            "soil_contrib_ph": soil.get("soil_contrib_ph"),
            "soil_contrib_drainage": soil.get("soil_contrib_drainage"),
            "soil_contrib_awc": soil.get("soil_contrib_awc"),
            "soil_contrib_cec": soil.get("soil_contrib_cec"),
        }
        if np.isfinite(_as_float(row["ndvi_peak"])):
            row["ndvi_status"] = "ok"
        else:
            row["ndvi_status"] = "no valid NDVI scenes"
        row["soil_status"] = "ok" if np.isfinite(_as_float(row["soil_health_score"])) else "missing soil data"
        field_rows.append(row)
    fields_table = pd.DataFrame(field_rows)
    fields_table["scouting_rank"] = fields_table["scouting_priority_score"].rank(method="min", ascending=False)

    # Enrich boundary layer for the map.
    map_columns = [
        "field_id",
        "farm_slug",
        "area_ha",
        "area_acres",
        "latitude",
        "longitude",
        "crop",
        "crop_purity_pct",
        "soil_health_score",
        "ndvi_peak",
        "variability_rating",
        "crop_stress_indicator",
        "scouting_priority_score",
        "scouting_rank",
        "soil_drainage_class",
        "soil_source_label",
        "ndvi_status",
        "soil_status",
    ]
    map_attrs = fields_table[[column for column in map_columns if column in fields_table.columns]].copy()
    boundaries_out = boundaries.drop(columns=[column for column in map_attrs.columns if column not in ("field_id", "farm_slug") and column in boundaries.columns], errors="ignore")
    boundaries_out = boundaries_out.merge(map_attrs, on=["field_id", "farm_slug"], how="left")
    keep_geom = ["field_id", "farm_slug", "geometry"] + [
        column for column in map_attrs.columns if column not in ("field_id", "farm_slug")
    ]
    boundaries_out = gpd.GeoDataFrame(boundaries_out[keep_geom], geometry="geometry", crs="EPSG:4326")

    # Coverage and summary.
    ref_fields = fields_table
    ndvi_by_year: dict[str, int] = {}
    for year in analysis_years:
        rows = field_years[(field_years["year"] == year) & field_years["ndvi_peak"].notna()]
        ndvi_by_year[str(year)] = int(rows["field_id"].nunique())
    coverage = {
        "fields_total": int(len(fields_table)),
        "farms": [{"farm_slug": farm.farm_slug, "farm_name": farm.farm_name, "fields": int(len(farm.fields))} for farm in grower.farms],
        "fields_with_soil": int(ref_fields["soil_health_score"].notna().sum()),
        "fields_with_ssurgo": int(ref_fields["soil_ssurgo_health_score"].notna().sum()),
        "fields_with_soilgrids": int(ref_fields["soil_soilgrids_health_score"].notna().sum()),
        "soil_primary_sources": {
            str(source): int(count)
            for source, count in ref_fields["soil_source"].fillna("missing").value_counts().items()
        },
        "soil_fallback_fields": sorted(fallback_fields),
        "fields_with_ndvi_reference_year": int(ref_fields["ndvi_peak"].notna().sum()),
        "fields_with_scouting_score": int(ref_fields["scouting_priority_score"].notna().sum()),
        "fields_with_ndvi_by_analysis_year": ndvi_by_year,
        "ndvi_years_by_field": {
            str(row["field_id"]): str(row["ndvi_years_available"])
            for _, row in ref_fields.iterrows()
        },
        "fields_missing_ndvi_reference_year": sorted(ref_fields.loc[ref_fields["ndvi_peak"].isna(), "field_id"].astype(str).tolist()),
        "fields_missing_soil": sorted(soil_missing),
    }

    if coverage["fields_with_ndvi_reference_year"] < len(fields_table):
        warnings.append(
            f"ndvi: only {coverage['fields_with_ndvi_reference_year']} of {len(fields_table)} "
            f"fields have valid NDVI scenes in reference year {reference_year}"
        )

    weather_shared = False
    if not field_years.empty and analysis_years:
        first_year = field_years[field_years["year"] == reference_year]
        if not first_year.empty:
            precip_values = first_year["precip_mm"].dropna().round(3)
            gdd_values = first_year["gdd_c"].dropna().round(1)
            weather_shared = precip_values.nunique() <= 1 and gdd_values.nunique() <= 1

    # Weather summary by year (all weather years, including years without CDL/NDVI).
    weather_by_year: list[dict[str, Any]] = []
    for year in weather_years:
        subset = field_years[field_years["year"] == year]
        weather_by_year.append(
            {
                "year": int(year),
                "precip_mm": _mean_or_nan(subset["precip_mm"]) if not subset.empty else float("nan"),
                "gdd_c": _mean_or_nan(subset["gdd_c"]) if not subset.empty else float("nan"),
                "heat_days": _mean_or_nan(subset["heat_days"]) if not subset.empty else float("nan"),
                "max_dry_run_days": _mean_or_nan(subset["max_dry_run_days"]) if not subset.empty else float("nan"),
                "max_tmax_c": _mean_or_nan(subset["max_tmax_c"]) if not subset.empty else float("nan"),
                "fields": int(subset["field_id"].nunique()) if not subset.empty else 0,
            }
        )

    crop_counts: dict[str, dict[str, float]] = {}
    for crop, group in ref_fields.dropna(subset=["crop"]).groupby("crop"):
        if str(crop).strip():
            crop_counts[str(crop)] = {
                "fields": int(len(group)),
                "area_acres": float(pd.to_numeric(group["area_acres"], errors="coerce").sum()),
            }
    sorted_ref = ref_fields.sort_values("scouting_priority_score", ascending=False, na_position="last")
    top_scouting = [
        {
            "field_id": str(row["field_id"]),
            "score": _as_float(row.get("scouting_priority_score")),
        }
        for _, row in sorted_ref.head(3).iterrows()
        if np.isfinite(_as_float(row.get("scouting_priority_score")))
    ]
    kpis = {
        "reference_year_precip_mm": _mean_or_nan(ref_fields["precip_mm"]),
        "reference_year_gdd_c": _mean_or_nan(ref_fields["gdd_c"]),
        "avg_ndvi_peak": _mean_or_nan(ref_fields["ndvi_peak"]),
        "avg_soil_health_score": _mean_or_nan(ref_fields["soil_health_score"]),
        "avg_variability_rating": _mean_or_nan(ref_fields["variability_rating"]),
        "avg_crop_stress_indicator": _mean_or_nan(ref_fields["crop_stress_indicator"]),
        "avg_scouting_priority_score": _mean_or_nan(ref_fields["scouting_priority_score"]),
    }
    summary = {
        "generated_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "grower_slug": grower.grower_slug,
        "grower_name": grower.grower_name,
        "reference_year": reference_year,
        "analysis_years": analysis_years,
        "weather_years": weather_years,
        "cdl_years": cdl_years,
        "farms": coverage["farms"],
        "field_count": int(len(fields_table)),
        "total_area_ha": float(pd.to_numeric(fields_table["area_ha"], errors="coerce").sum()),
        "total_area_acres": float(pd.to_numeric(fields_table["area_acres"], errors="coerce").sum()),
        "kpis": kpis,
        "weather_by_year": weather_by_year,
        "weather_shared_across_fields": bool(weather_shared),
        "crop_counts_reference_year": crop_counts,
        "soil_sources": coverage["soil_primary_sources"],
        "top_scouting_fields": top_scouting,
        "metric_definitions": METRIC_DEFINITIONS,
        "coverage": coverage,
        "notes": [
            "Soil Health Score is a screening index over the top 0–30 cm soil profile; SSURGO is primary, SoilGrids 250 m is the fallback and cross-check. It is not a laboratory test.",
            "Weather is a NASA POWER grid series; neighbouring fields can share identical seasonal totals, so weather is used for year context rather than field ranking.",
            "NDVI is Sentinel-2 per-scene field statistics; missing scenes are left as missing, never interpolated.",
            "CDL crop labels end in 2023 in this runtime; 2024–2025 weather has no crop/NDVI join.",
            "Scouting Priority Score is decision-support ranking, not a prescription.",
        ],
        "warnings": warnings,
    }

    return DashboardDataset(
        grower_slug=grower.grower_slug,
        grower_name=grower.grower_name,
        data_root=grower.data_root,
        reference_year=reference_year,
        analysis_years=analysis_years,
        weather_years=weather_years,
        cdl_years=cdl_years,
        fields=fields_table,
        field_years=field_years,
        scenes=scenes,
        weather_daily=weather_daily,
        crop_history=crop_history,
        soil_comparison=soil_comparison,
        boundaries=boundaries_out,
        summary=summary,
        coverage=coverage,
        warnings=warnings,
        soil_provenance={
            farm.farm_slug: farm.soil_provenance
            for farm in grower.farms
            if farm.soil_provenance
        },
        inputs=inputs,
    )


def default_output_dir(data_root: Path, grower_slug: str) -> Path:
    return data_root / "growers" / grower_slug / DASHBOARD_SUBDIR / f"{grower_slug}_intelligence"


def write_dashboard(
    dataset: DashboardDataset,
    out_dir: Path | None = None,
    *,
    settings: dict[str, Any] | None = None,
) -> dict[str, Path]:
    """Write the derived runtime dashboard tables, boundaries, summary, and manifest."""
    target = out_dir or default_output_dir(dataset.data_root, dataset.grower_slug)
    target.mkdir(parents=True, exist_ok=True)

    def _write_csv(frame: pd.DataFrame, name: str, date_columns: tuple[str, ...] = ()) -> Path:
        path = target / name
        output = frame.copy()
        for column in date_columns:
            if column in output.columns:
                output[column] = pd.to_datetime(output[column]).dt.strftime("%Y-%m-%d")
        output.to_csv(path, index=False)
        return path

    outputs: list[Path] = []
    outputs.append(_write_csv(dataset.fields, "field_intelligence.csv", ("ndvi_peak_date",)))
    outputs.append(_write_csv(dataset.soil_comparison, "soil_source_comparison.csv"))
    outputs.append(_write_csv(dataset.field_years, "field_year_metrics.csv", ("ndvi_peak_date",)))
    outputs.append(_write_csv(dataset.scenes, "ndvi_scenes.csv", ("date",)))
    outputs.append(_write_csv(dataset.weather_daily, "weather_daily.csv", ("date",)))
    outputs.append(_write_csv(dataset.crop_history, "crop_history.csv"))

    boundary_path = target / "field_boundaries.geojson"
    dataset.boundaries.to_file(boundary_path, driver="GeoJSON")
    outputs.append(boundary_path)

    summary_path = write_json(target / "grower_summary.json", dataset.summary)
    outputs.append(summary_path)

    manifest = build_manifest(
        data_root=dataset.data_root,
        grower_slug=dataset.grower_slug,
        reference_year=dataset.reference_year,
        inputs=dataset.inputs,
        outputs=outputs,
        warnings=dataset.warnings,
        settings=settings or {},
        coverage=dataset.coverage,
    )
    manifest_path = write_json(target / "manifest.json", manifest)
    outputs.append(manifest_path)
    return {path.name: path for path in outputs}
