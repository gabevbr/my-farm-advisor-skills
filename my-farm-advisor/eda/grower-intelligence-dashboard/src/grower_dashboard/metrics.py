"""Transparent scoring and seasonal metrics for the grower dashboard.

Every score in the dashboard is defined here as a deterministic function of
runtime inputs. The formulas are intentionally simple and bounded to 0-100 so a
reader can reproduce them from the exported CSV tables.

Conventions shared with the sibling field-EDA and field-season-storyline
subskills:

- Growing season: 1 April .. 31 October.
- Daily GDD: base 10 C, both TMAX and TMIN capped at 30 C, floored at 0.
- Heat day: TMAX >= 32 C.
- Dry day: precipitation < 1 mm; longest summer run uses June-August.

Soil scores use the top 0-30 cm soil profile. SSURGO horizons are weighted by
thickness x component percentage x map-unit area share. When SSURGO is absent,
SoilGrids 250 m 0-30 cm bands provide a fallback that renormalises the Soil
Health Score weights over the available sub-scores (organic matter, pH, CEC).
Either way the score is a screening index, not a laboratory soil health test.
"""

from __future__ import annotations

from typing import Mapping

import numpy as np
import pandas as pd

# Shared season conventions
GDD_BASE_C = 10.0
GDD_CAP_C = 30.0
HEAT_DAY_C = 32.0
SEASON_START = (4, 1)
SEASON_END = (10, 31)
DRY_DAY_MM = 1.0
DRY_MONTHS = (6, 7, 8)

# Soil screening index
SOIL_DEPTH_CM = 30.0
SOIL_WEIGHTS: dict[str, float] = {
    "organic_matter": 0.30,
    "ph": 0.25,
    "drainage": 0.20,
    "awc": 0.15,
    "cec": 0.10,
}
SOIL_LABELS: dict[str, str] = {
    "organic_matter": "Organic matter (30%)",
    "ph": "pH suitability (25%)",
    "drainage": "Drainage (20%)",
    "awc": "Available water capacity (15%)",
    "cec": "Cation exchange capacity (10%)",
}
# SoilGrids `soc` is reported in hg/cdm3 (about g C/kg at bulk density ~1.0);
# SOC% = soc / 10 and organic matter = SOC% x 1.724. Used only for the fallback
# and cross-check; the guide documents this as directional evidence.
SOILGRIDS_SOC_TO_OM = 1.724 / 10.0
SOILGRIDS_DEPTH_MAX_CM = 30.0
OM_FULL_SCORE_PCT = 5.0
PH_OPTIMUM_LOW = 6.0
PH_OPTIMUM_HIGH = 7.0
PH_SCORE_MIN = 4.5
PH_SCORE_MAX = 9.0
AWC_FULL_SCORE = 0.20
CEC_FULL_SCORE = 25.0
DRAINAGE_SCORES: dict[str, float] = {
    "excessively drained": 55.0,
    "somewhat excessively drained": 65.0,
    "well drained": 100.0,
    "moderately well drained": 90.0,
    "somewhat poorly drained": 55.0,
    "poorly drained": 30.0,
    "very poorly drained": 10.0,
    "submerged": 0.0,
}

# NDVI and stress
MIN_VALID_SHARE = 0.50
VARIABILITY_MONTHS = (6, 7, 8, 9)
VARIABILITY_SPREAD_FULL_SCORE = 0.35
PEAK_NDVI_REFERENCE = 0.85
NDVI_SHORTFALL_RANGE = 0.35
HEAT_DAYS_LOW = 20.0
HEAT_DAYS_RANGE = 30.0
DRY_RUN_LOW_DAYS = 7.0
DRY_RUN_RANGE_DAYS = 14.0
STRESS_WEIGHTS: dict[str, float] = {
    "vegetation": 0.60,
    "heat": 0.25,
    "dry": 0.15,
}
SCOUTING_WEIGHTS: dict[str, float] = {
    "stress": 0.45,
    "variability": 0.30,
    "soil": 0.25,
}


def _clamp01(value: float) -> float:
    if value is None or not np.isfinite(value):
        return float("nan")
    return float(np.clip(value, 0.0, 1.0))


def daily_gdd(tmax: pd.Series, tmin: pd.Series) -> pd.Series:
    """Daily growing degree days, base 10 C, both extremes capped at 30 C."""
    tmax_capped = pd.to_numeric(tmax, errors="coerce").clip(upper=GDD_CAP_C)
    tmin_capped = pd.to_numeric(tmin, errors="coerce").clip(upper=GDD_CAP_C)
    return ((tmax_capped + tmin_capped) / 2.0 - GDD_BASE_C).clip(lower=0.0)


def season_mask(
    dates: pd.Series,
    start: tuple[int, int] = SEASON_START,
    end: tuple[int, int] = SEASON_END,
) -> pd.Series:
    """True where a date falls inside the season window of its own year."""
    years = dates.dt.year.astype("Int64").astype(str)
    start_dt = pd.to_datetime(years + f"-{start[0]:02d}-{start[1]:02d}", errors="coerce")
    end_dt = pd.to_datetime(years + f"-{end[0]:02d}-{end[1]:02d}", errors="coerce")
    return (dates >= start_dt) & (dates <= end_dt)


def longest_true_run(mask: pd.Series) -> int:
    """Longest consecutive True run in a boolean series."""
    longest = 0
    current = 0
    for value in mask.fillna(False).astype(bool):
        if value:
            current += 1
            longest = max(longest, current)
        else:
            current = 0
    return int(longest)


def weather_season_metrics(weather: pd.DataFrame) -> dict[str, float | int]:
    """Season weather summary for one field-year."""
    empty = {
        "precip_mm": float("nan"),
        "gdd_c": float("nan"),
        "heat_days": float("nan"),
        "heavy_rain_days": float("nan"),
        "max_tmax_c": float("nan"),
        "min_tmin_c": float("nan"),
        "max_dry_run_days": float("nan"),
        "wet_days": float("nan"),
        "weather_days": 0,
    }
    if weather is None or weather.empty or "date" not in weather.columns:
        return empty

    frame = weather.copy()
    frame["date"] = pd.to_datetime(frame["date"], errors="coerce")
    frame = frame.dropna(subset=["date"])
    season = frame.loc[season_mask(frame["date"])].sort_values("date").reset_index(drop=True)
    if season.empty:
        return empty

    tmax = pd.to_numeric(season.get("T2M_MAX"), errors="coerce")
    tmin = pd.to_numeric(season.get("T2M_MIN"), errors="coerce")
    precip = pd.to_numeric(season.get("PRECTOTCORR"), errors="coerce")
    gdd = daily_gdd(tmax, tmin)

    summer = season.loc[season["date"].dt.month.isin(DRY_MONTHS)].copy()
    summer_precip = pd.to_numeric(summer.get("PRECTOTCORR"), errors="coerce")
    dry_mask = summer_precip < DRY_DAY_MM
    max_dry = longest_true_run(dry_mask) if not summer.empty else 0

    return {
        "precip_mm": float(precip.sum(min_count=1)),
        "gdd_c": float(gdd.sum(min_count=1)),
        "heat_days": float((tmax >= HEAT_DAY_C).sum()) if tmax.notna().any() else float("nan"),
        "heavy_rain_days": float((precip >= 25.0).sum()) if precip.notna().any() else float("nan"),
        "max_tmax_c": float(tmax.max()) if tmax.notna().any() else float("nan"),
        "min_tmin_c": float(tmin.min()) if tmin.notna().any() else float("nan"),
        "max_dry_run_days": float(max_dry) if not summer.empty and summer_precip.notna().any() else float("nan"),
        "wet_days": float((precip >= 1.0).sum()) if precip.notna().any() else float("nan"),
        "weather_days": int(len(season)),
    }


def _weighted_mean(values: pd.Series, weights: pd.Series) -> float:
    numeric = pd.to_numeric(values, errors="coerce")
    weight = pd.to_numeric(weights, errors="coerce")
    valid = numeric.notna() & weight.notna() & (weight > 0)
    if not valid.any():
        return float("nan")
    denom = float(weight[valid].sum())
    if denom <= 0:
        return float("nan")
    return float((numeric[valid] * weight[valid]).sum() / denom)


def soil_topsoil_metrics(soil: pd.DataFrame) -> dict[str, object]:
    """Compute depth-weighted topsoil (0-30 cm) properties for one field."""
    props = ("om_pct", "ph", "awc_in_in", "cec", "clay_pct", "sand_pct", "silt_pct", "bulk_density_g_cm3")
    empty: dict[str, object] = {key: float("nan") for key in props}
    empty.update(
        {
            "drainage_class": "",
            "dominant_soil": "",
            "soil_source": "",
            "soil_mukey_count": 0,
            "soil_horizon_rows": 0,
        }
    )
    if soil is None or soil.empty:
        return empty
    if "hzdept_r" not in soil.columns or "hzdepb_r" not in soil.columns:
        return empty

    frame = soil.copy()
    frame["hzdept_r"] = pd.to_numeric(frame["hzdept_r"], errors="coerce")
    frame["hzdepb_r"] = pd.to_numeric(frame["hzdepb_r"], errors="coerce")
    frame = frame.dropna(subset=["hzdept_r"])
    if frame.empty:
        return empty

    lo = frame["hzdept_r"].clip(lower=0.0)
    hi = frame["hzdepb_r"].fillna(lo + SOIL_DEPTH_CM).clip(upper=SOIL_DEPTH_CM)
    overlap = (hi - lo).clip(lower=0.0)
    frame = frame.loc[overlap > 0].copy()
    if frame.empty:
        return empty

    lo = frame["hzdept_r"].clip(lower=0.0)
    hi = frame["hzdepb_r"].fillna(lo + SOIL_DEPTH_CM).clip(upper=SOIL_DEPTH_CM)
    overlap = (hi - lo).clip(lower=0.0)
    comp = pd.to_numeric(frame.get("comppct_r"), errors="coerce").fillna(100.0).clip(lower=1.0)
    weight = overlap * (comp / 100.0)
    if "area_share" in frame.columns:
        area_share = pd.to_numeric(frame["area_share"], errors="coerce").fillna(1.0).clip(lower=0.0)
        weight = weight * area_share

    column_map = {
        "om_pct": "om_r",
        "ph": "ph1to1h2o_r",
        "awc_in_in": "awc_r",
        "cec": "cec7_r",
        "clay_pct": "claytotal_r",
        "sand_pct": "sandtotal_r",
        "silt_pct": "silttotal_r",
        "bulk_density_g_cm3": "dbthirdbar_r",
    }
    out: dict[str, object] = {}
    for key, column in column_map.items():
        if column in frame.columns:
            out[key] = _weighted_mean(frame[column], weight)
        else:
            out[key] = float("nan")

    drainage = ""
    if "drainagecl" in frame.columns:
        classes = frame["drainagecl"].dropna().astype(str).str.strip()
        classes = classes[classes != ""]
        if not classes.empty:
            weights = weight.loc[classes.index]
            by_class = weights.groupby(classes).sum().sort_values(ascending=False)
            drainage = str(by_class.index[0])
    dominant_soil = ""
    if "muname" in frame.columns:
        names = frame["muname"].dropna().astype(str).str.strip()
        names = names[names != ""]
        if not names.empty:
            dominant_soil = str(weight.loc[names.index].groupby(names).sum().sort_values(ascending=False).index[0])
    soil_source = ""
    if "soil_source" in frame.columns:
        sources = frame["soil_source"].dropna().astype(str)
        soil_source = str(sources.iloc[0]) if not sources.empty else ""
    mukeys = frame["mukey"].dropna().astype(str).nunique() if "mukey" in frame.columns else 0
    out.update(
        {
            "drainage_class": drainage,
            "dominant_soil": dominant_soil,
            "soil_source": soil_source,
            "soil_mukey_count": int(mukeys),
            "soil_horizon_rows": int(len(frame)),
        }
    )
    return out


def _depth_interval_cm(label: object) -> tuple[float, float] | None:
    text = str(label).lower().replace("cm", "").strip()
    if "-" not in text:
        return None
    low, _, high = text.partition("-")
    try:
        return float(low), float(high)
    except ValueError:
        return None


def soilgrids_topsoil_metrics(stats: pd.DataFrame, field_id: str) -> dict[str, object]:
    """Depth-weighted 0-30 cm SoilGrids 250 m values for one field.

    The shared zonal-stats table supplies one row per (field, band, depth)
    with physical units already applied. SoilGrids has no drainage class, no
    available-water-capacity band, and no per-map-unit structure, so those
    fields are left empty rather than estimated.
    """
    props = ("om_pct", "ph", "awc_in_in", "cec", "clay_pct", "sand_pct", "silt_pct", "bulk_density_g_cm3")
    empty: dict[str, object] = {key: float("nan") for key in props}
    empty.update(
        {
            "drainage_class": "",
            "dominant_soil": "",
            "soil_source": "",
            "soil_mukey_count": 0,
            "soil_horizon_rows": 0,
            "soilgrids_band_depths": 0,
            "soilgrids_nitrogen_g_kg": float("nan"),
        }
    )
    if stats is None or stats.empty:
        return empty
    required = {"field_id", "band", "depth", "mean"}
    if not required.issubset(stats.columns):
        return empty

    frame = stats[stats["field_id"].astype(str) == str(field_id)].copy()
    if frame.empty:
        return {**empty, "soil_source": ""}
    frame["band"] = frame["band"].astype(str).str.lower()
    frame["mean"] = pd.to_numeric(frame["mean"], errors="coerce")
    weights: list[float] = []
    for depth in frame["depth"]:
        interval = _depth_interval_cm(depth)
        if interval is None:
            weights.append(0.0)
            continue
        low, high = interval
        overlap = max(0.0, min(high, SOILGRIDS_DEPTH_MAX_CM) - max(low, 0.0))
        weights.append(overlap)
    frame["_weight"] = weights
    frame = frame[(frame["_weight"] > 0) & frame["mean"].notna()].copy()
    if frame.empty:
        return {**empty, "soil_source": "soilgrids_250m"}

    def band_mean(band: str) -> float:
        rows = frame[frame["band"] == band]
        if rows.empty:
            return float("nan")
        total_weight = float(rows["_weight"].sum())
        if total_weight <= 0:
            return float("nan")
        return float((rows["mean"] * rows["_weight"]).sum() / total_weight)

    om_pct = band_mean("soc") * SOILGRIDS_SOC_TO_OM
    out: dict[str, object] = {
        "om_pct": om_pct,
        "ph": band_mean("phh2o"),
        "awc_in_in": float("nan"),
        "cec": band_mean("cec"),
        "clay_pct": band_mean("clay"),
        "sand_pct": band_mean("sand"),
        "silt_pct": band_mean("silt"),
        "bulk_density_g_cm3": band_mean("bdod"),
        "drainage_class": "",
        "dominant_soil": "",
        "soil_source": "soilgrids_250m",
        "soil_mukey_count": 0,
        "soil_horizon_rows": int(len(frame)),
        "soilgrids_band_depths": int(len(frame)),
        "soilgrids_nitrogen_g_kg": band_mean("nitrogen"),
    }
    return out


def soil_sub_scores(soil_metrics: Mapping[str, object]) -> dict[str, float]:
    """Convert topsoil properties into bounded 0-100 sub-scores."""
    om = _as_float(soil_metrics.get("om_pct"))
    ph = _as_float(soil_metrics.get("ph"))
    awc = _as_float(soil_metrics.get("awc_in_in"))
    cec = _as_float(soil_metrics.get("cec"))
    drainage_raw = str(soil_metrics.get("drainage_class") or "").strip().lower()
    drainage_score = DRAINAGE_SCORES.get(drainage_raw, float("nan"))

    om_score = _clamp01(om / OM_FULL_SCORE_PCT) * 100.0 if np.isfinite(om) else float("nan")
    if not np.isfinite(ph):
        ph_score = float("nan")
    elif PH_OPTIMUM_LOW <= ph <= PH_OPTIMUM_HIGH:
        ph_score = 100.0
    elif ph < PH_OPTIMUM_LOW:
        ph_score = _clamp01((ph - PH_SCORE_MIN) / (PH_OPTIMUM_LOW - PH_SCORE_MIN)) * 100.0
    else:
        ph_score = _clamp01((PH_SCORE_MAX - ph) / (PH_SCORE_MAX - PH_OPTIMUM_HIGH)) * 100.0
    awc_score = _clamp01(awc / AWC_FULL_SCORE) * 100.0 if np.isfinite(awc) else float("nan")
    cec_score = _clamp01(cec / CEC_FULL_SCORE) * 100.0 if np.isfinite(cec) else float("nan")
    return {
        "organic_matter": float(om_score),
        "ph": float(ph_score),
        "drainage": float(drainage_score),
        "awc": float(awc_score),
        "cec": float(cec_score),
    }


def soil_health_score(sub_scores: Mapping[str, float], weights: Mapping[str, float] | None = None) -> float:
    """Weighted mean of available sub-scores; weights renormalise over available data."""
    weights = weights or SOIL_WEIGHTS
    total_weight = 0.0
    total = 0.0
    for key, weight in weights.items():
        value = _as_float(sub_scores.get(key))
        if np.isfinite(value):
            total += float(weight) * float(value)
            total_weight += float(weight)
    if total_weight <= 0:
        return float("nan")
    return float(np.clip(total / total_weight, 0.0, 100.0))


def soil_component_contributions(sub_scores: Mapping[str, float], weights: Mapping[str, float] | None = None) -> dict[str, float]:
    """Weighted points each soil sub-score contributes to the 0-100 total."""
    weights = weights or SOIL_WEIGHTS
    available = {k: _as_float(sub_scores.get(k)) for k in weights}
    available = {k: v for k, v in available.items() if np.isfinite(v)}
    total_weight = sum(weights[k] for k in available)
    if total_weight <= 0:
        return {k: float("nan") for k in weights}
    return {
        k: float((weights[k] / total_weight) * available[k]) if k in available else float("nan")
        for k in weights
    }


def ndvi_field_year_metrics(scenes: pd.DataFrame) -> dict[str, object]:
    """Peak NDVI and field variability metrics from scene-level NDVI stats."""
    empty = {
        "scene_count": 0,
        "valid_scene_count": 0,
        "ndvi_peak": float("nan"),
        "ndvi_peak_date": None,
        "ndvi_peak_window_mean": float("nan"),
        "ndvi_peak_spread": float("nan"),
        "variability_rating": float("nan"),
    }
    if scenes is None or scenes.empty:
        return empty
    frame = scenes.copy()
    frame["date"] = pd.to_datetime(frame["date"], errors="coerce")
    frame = frame.dropna(subset=["date"]).sort_values("date").reset_index(drop=True)
    if frame.empty:
        return empty
    for column in ("mean", "p10", "p90", "valid_share"):
        if column in frame.columns:
            frame[column] = pd.to_numeric(frame[column], errors="coerce")

    valid = frame.loc[
        (frame["valid_share"] >= MIN_VALID_SHARE)
        & frame["mean"].notna()
        & frame["mean"].between(-1.0, 1.0)
    ].copy()
    if valid.empty:
        return {**empty, "scene_count": int(len(frame))}

    season = valid.loc[season_mask(valid["date"])]
    if season.empty:
        season = valid
    peak_idx = season["mean"].idxmax()
    peak_row = season.loc[peak_idx]
    peak_window = valid.loc[valid["date"].dt.month.isin(VARIABILITY_MONTHS)]
    if peak_window.empty:
        peak_window = season
    spread = (peak_window["p90"] - peak_window["p10"]).dropna()
    spread_value = float(spread.mean()) if not spread.empty else float("nan")
    variability = (
        float(np.clip(1.0 - spread_value / VARIABILITY_SPREAD_FULL_SCORE, 0.0, 1.0) * 100.0)
        if np.isfinite(spread_value)
        else float("nan")
    )
    return {
        "scene_count": int(len(frame)),
        "valid_scene_count": int(len(valid)),
        "ndvi_peak": float(peak_row["mean"]),
        "ndvi_peak_date": pd.Timestamp(peak_row["date"]),
        "ndvi_peak_window_mean": float(peak_window["mean"].mean()),
        "ndvi_peak_spread": spread_value,
        "variability_rating": variability,
    }


def crop_stress_indicator(
    ndvi_peak: float,
    heat_days: float,
    max_dry_run_days: float,
) -> float:
    """0-100 stress index; higher = more vegetation/heat/dry stress.

    Components are renormalised over available data. The vegetation shortfall
    compares peak NDVI to a 0.85 reference over a 0.35 range (NDVI <= 0.50 is
    full shortfall). Heat and dry scores ramp above 20 heat days and 7 dry days.
    """
    if not np.isfinite(ndvi_peak):
        return float("nan")
    vegetation = _clamp01((PEAK_NDVI_REFERENCE - float(ndvi_peak)) / NDVI_SHORTFALL_RANGE)
    components: dict[str, float] = {"vegetation": vegetation}
    if np.isfinite(heat_days):
        components["heat"] = _clamp01((float(heat_days) - HEAT_DAYS_LOW) / HEAT_DAYS_RANGE)
    if np.isfinite(max_dry_run_days):
        components["dry"] = _clamp01((float(max_dry_run_days) - DRY_RUN_LOW_DAYS) / DRY_RUN_RANGE_DAYS)
    total_weight = sum(STRESS_WEIGHTS[k] for k in components)
    if total_weight <= 0:
        return float("nan")
    score = sum(STRESS_WEIGHTS[k] * v for k, v in components.items()) / total_weight
    return float(np.clip(score * 100.0, 0.0, 100.0))


def scouting_priority_score(
    crop_stress: float,
    variability_rating: float,
    soil_health: float,
) -> float:
    """0-100 priority score; requires all three inputs, higher = scout sooner.

    Formula: 0.45 * stress + 0.30 * (100 - variability_rating)
             + 0.25 * (100 - soil_health_score).
    """
    values = [crop_stress, variability_rating, soil_health]
    if not all(np.isfinite(_as_float(v)) for v in values):
        return float("nan")
    score = (
        SCOUTING_WEIGHTS["stress"] * float(crop_stress)
        + SCOUTING_WEIGHTS["variability"] * (100.0 - float(variability_rating))
        + SCOUTING_WEIGHTS["soil"] * (100.0 - float(soil_health))
    )
    return float(np.clip(score, 0.0, 100.0))


def _as_float(value: object) -> float:
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return float("nan")
    return number
