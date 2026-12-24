"""Metric tests: season conventions, soil weighting, SoilGrids fallback, scores.

Run directly or under pytest (no network, no runtime files on disk):

    python my-farm-advisor/eda/grower-intelligence-dashboard/src/grower_dashboard/tests/test_metrics.py
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

PACKAGE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PACKAGE))

from grower_dashboard.metrics import (  # noqa: E402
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


def test_gdd_caps_both_extremes_and_floors_at_zero() -> None:
    assert daily_gdd(pd.Series([45.0]), pd.Series([40.0])).iloc[0] == 20.0
    assert daily_gdd(pd.Series([8.0]), pd.Series([2.0])).iloc[0] == 0.0


def test_season_mask_is_april_through_october() -> None:
    dates = pd.Series(pd.to_datetime(["2023-03-31", "2023-04-01", "2023-10-31", "2023-11-01"]))
    assert season_mask(dates).tolist() == [False, True, True, False]


def test_weather_season_metrics_counts_extremes() -> None:
    dates = pd.date_range("2023-04-01", "2023-10-31", freq="D")
    weather = pd.DataFrame(
        {
            "date": dates,
            "T2M_MAX": 28.0,
            "T2M_MIN": 12.0,
            "PRECTOTCORR": 2.0,
        }
    )
    weather.loc[weather["date"] == "2023-07-10", "T2M_MAX"] = 33.0
    weather.loc[weather["date"] == "2023-07-11", "T2M_MAX"] = 32.0
    metrics = weather_season_metrics(weather)
    assert metrics["weather_days"] == 214
    assert metrics["heat_days"] == 2.0
    assert metrics["precip_mm"] == 2.0 * 214
    # Both TMAX extremes cap at 30 C for GDD: (30 + 12) / 2 - 10 = 11 per day.
    expected_gdd = 10.0 * 212 + 11.0 * 2
    assert np.isclose(metrics["gdd_c"], expected_gdd)
    assert metrics["max_dry_run_days"] == 0.0


def test_ssurgo_topsoil_weights_area_share_and_thickness() -> None:
    soil = pd.DataFrame(
        {
            "field_id": ["f1"] * 4,
            "mukey": ["1", "1", "2", "2"],
            "muname": ["Unit A", "Unit A", "Unit B", "Unit B"],
            "compname": ["A", "A", "B", "B"],
            "comppct_r": [100, 100, 100, 100],
            "drainagecl": ["Well drained"] * 4,
            "hzdept_r": [0, 15, 0, 15],
            "hzdepb_r": [15, 30, 15, 30],
            "om_r": [10.0, 10.0, 2.0, 2.0],
            "ph1to1h2o_r": [6.5] * 4,
            "awc_r": [0.2] * 4,
            "claytotal_r": [30.0] * 4,
            "sandtotal_r": [30.0] * 4,
            "silttotal_r": [40.0] * 4,
            "dbthirdbar_r": [1.3] * 4,
            "cec7_r": [25.0] * 4,
            "area_share": [0.75, 0.75, 0.25, 0.25],
            "soil_source": ["ssurgo"] * 4,
        }
    )
    metrics = soil_topsoil_metrics(soil)
    # 0.75 x 10% + 0.25 x 2% = 8% organic matter
    assert np.isclose(metrics["om_pct"], 8.0)
    assert metrics["drainage_class"] == "Well drained"
    assert metrics["soil_mukey_count"] == 2
    assert metrics["soil_source"] == "ssurgo"


def test_ssurgo_depth_truncates_at_30_cm() -> None:
    soil = pd.DataFrame(
        {
            "field_id": ["f1", "f1"],
            "mukey": ["1", "1"],
            "muname": ["Unit A", "Unit A"],
            "compname": ["A", "A"],
            "comppct_r": [100, 100],
            "drainagecl": ["Well drained", "Well drained"],
            "hzdept_r": [0, 20],
            "hzdepb_r": [20, 60],
            "om_r": [8.0, 1.0],
            "ph1to1h2o_r": [6.5, 7.2],
            "awc_r": [0.2, 0.2],
            "cec7_r": [25.0, 25.0],
            "area_share": [1.0, 1.0],
            "soil_source": ["ssurgo", "ssurgo"],
        }
    )
    metrics = soil_topsoil_metrics(soil)
    # 20 cm at 8% + 10 cm at 1% over 30 cm = 5.666...%
    assert np.isclose(metrics["om_pct"], (20 * 8.0 + 10 * 1.0) / 30.0)


def test_soilgrids_topsoil_conversion_and_depth_weights() -> None:
    stats = pd.DataFrame(
        {
            "field_id": ["f1"] * 6,
            "band": ["soc", "soc", "soc", "phh2o", "phh2o", "phh2o"],
            "depth": ["0-5cm", "5-15cm", "15-30cm"] * 2,
            "mean": [30.0, 20.0, 10.0, 6.0, 6.5, 7.0],
        }
    )
    metrics = soilgrids_topsoil_metrics(stats, "f1")
    soc = (30 * 5 + 20 * 10 + 10 * 15) / 30.0
    assert np.isclose(metrics["om_pct"], soc / 10.0 * 1.724)
    assert np.isclose(metrics["ph"], (6.0 * 5 + 6.5 * 10 + 7.0 * 15) / 30.0)
    assert np.isnan(metrics["awc_in_in"])
    assert metrics["soil_source"] == "soilgrids_250m"


def test_soil_component_contributions_tolerates_missing_drainage() -> None:
    sub = soil_sub_scores(
        {
            "om_pct": 4.0,
            "ph": 6.5,
            "cec": 25.0,
            "awc_in_in": float("nan"),
            "drainage_class": "",
        }
    )
    assert np.isnan(sub["drainage"])
    contributions = soil_component_contributions(sub)
    assert np.isnan(contributions["drainage"])
    score = soil_health_score(sub)
    assert 0.0 <= score <= 100.0
    # Weights renormalise over OM 0.30, pH 0.25, CEC 0.10 -> total 0.65
    expected = (0.30 * 80.0 + 0.25 * 100.0 + 0.10 * 100.0) / 0.65
    assert np.isclose(score, expected)


def test_soil_health_score_renormalises_over_available() -> None:
    score = soil_health_score({"organic_matter": 80.0, "ph": 100.0})
    assert np.isclose(score, 0.30 / 0.55 * 80.0 + 0.25 / 0.55 * 100.0)


def test_ndvi_metrics_and_scores_are_ordered() -> None:
    scenes = pd.DataFrame(
        {
            "date": pd.to_datetime(["2023-07-15", "2023-08-15"]),
            "mean": [0.80, 0.90],
            "p10": [0.70, 0.80],
            "p90": [0.90, 0.95],
            "valid_share": [0.95, 0.90],
        }
    )
    metrics = ndvi_field_year_metrics(scenes)
    assert metrics["ndvi_peak"] == 0.90
    assert metrics["valid_scene_count"] == 2
    # Mean June-September p90-p10 spread is 0.175; full score at 0.35.
    assert np.isclose(metrics["variability_rating"], 50.0)
    assert np.isnan(crop_stress_indicator(float("nan"), 25.0, 7.0))
    stressed = crop_stress_indicator(0.70, 35.0, 14.0)
    healthy = crop_stress_indicator(0.90, 10.0, 2.0)
    assert stressed > healthy
    assert np.isnan(scouting_priority_score(20.0, 50.0, float("nan")))
    assert 0 <= scouting_priority_score(20.0, 50.0, 80.0) <= 100


if __name__ == "__main__":
    for name, value in sorted(globals().items()):
        if name.startswith("test_") and callable(value):
            value()
    print("ok: metrics")
