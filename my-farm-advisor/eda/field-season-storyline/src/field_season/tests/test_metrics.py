"""Seasonal metric tests: GDD convention, season window, and totals.

Run directly or under pytest (no network, no fixtures on disk):

    python my-farm-advisor/eda/field-season-storyline/src/field_season/tests/test_metrics.py
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

PACKAGE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PACKAGE))

from field_season.metrics import (  # noqa: E402
    cumulative_gdd,
    daily_gdd,
    season_mask,
    season_metrics,
)


def _weather(year: int = 2022) -> pd.DataFrame:
    dates = pd.date_range(f"{year}-01-01", f"{year}-12-31", freq="D")
    return pd.DataFrame(
        {
            "date": dates,
            "T2M_MAX": 30.0,
            "T2M_MIN": 30.0,
            "PRECTOTCORR": 0.0,
        }
    )


def test_gdd_caps_both_extremes() -> None:
    # (30 + 30)/2 - 10 = 20, regardless of how far past the cap the inputs are.
    assert daily_gdd(pd.Series([45.0]), pd.Series([40.0])).iloc[0] == 20.0
    # (30 + 30)/2 - 10 would be 20 if TMAX alone were capped; both are.
    assert daily_gdd(pd.Series([35.0]), pd.Series([35.0])).iloc[0] == 20.0


def test_gdd_floors_at_zero() -> None:
    assert daily_gdd(pd.Series([8.0]), pd.Series([2.0])).iloc[0] == 0.0
    assert daily_gdd(pd.Series([-5.0]), pd.Series([-10.0])).iloc[0] == 0.0


def test_gdd_midrange_matches_mean_method() -> None:
    assert daily_gdd(pd.Series([20.0]), pd.Series([10.0])).iloc[0] == 5.0


def test_season_mask_is_april_through_october() -> None:
    dates = pd.Series(pd.to_datetime(["2022-03-31", "2022-04-01", "2022-10-31", "2022-11-01"]))
    assert season_mask(dates).tolist() == [False, True, True, False]


def test_season_mask_handles_multiple_years() -> None:
    dates = pd.Series(pd.to_datetime(["2021-05-01", "2022-05-01", "2022-11-15"]))
    assert season_mask(dates).tolist() == [True, True, False]


def test_season_totals_only_count_the_window() -> None:
    weather = _weather()
    weather.loc[weather["date"] == "2022-01-15", "PRECTOTCORR"] = 100.0  # outside
    weather.loc[weather["date"] == "2022-07-15", "PRECTOTCORR"] = 10.0  # inside
    metrics = season_metrics(weather)
    assert metrics.precip_mm == 10.0
    assert metrics.days == 214  # Apr 1 .. Oct 31
    # 20 GDD/day * 214 days
    assert metrics.gdd_c == 20.0 * 214


def test_heat_and_wet_day_counts() -> None:
    weather = _weather()
    weather.loc[weather["date"] == "2022-07-01", "T2M_MAX"] = 33.0
    weather.loc[weather["date"] == "2022-07-02", "T2M_MAX"] = 32.0
    weather.loc[weather["date"] == "2022-07-03", "T2M_MAX"] = 31.9
    weather.loc[weather["date"] == "2022-07-04", "PRECTOTCORR"] = 25.0
    weather.loc[weather["date"] == "2022-07-05", "PRECTOTCORR"] = 50.0
    metrics = season_metrics(weather)
    assert metrics.heat_days == 2
    assert metrics.heavy_rain_days == 2
    assert metrics.extreme_rain_days == 1
    assert metrics.wet_days == 2


def test_cumulative_gdd_starts_in_april_and_is_monotonic() -> None:
    frame = cumulative_gdd(_weather())
    assert frame["date"].iloc[0] == pd.Timestamp("2022-04-01")
    assert frame["date"].iloc[-1] == pd.Timestamp("2022-10-31")
    assert np.all(np.diff(frame["cum_gdd"].to_numpy()) >= 0)
    assert frame["cum_gdd"].iloc[-1] == season_metrics(_weather()).gdd_c


def test_half_gdd_date_is_the_crossing_day() -> None:
    weather = _weather()
    # Nothing accumulates before July; the crossing then lands ~62 days into
    # July, i.e. the end of August, not mid-season.
    weather.loc[weather["date"] < "2022-07-01", ["T2M_MAX", "T2M_MIN"]] = [5.0, 5.0]
    metrics = season_metrics(weather)
    assert metrics.gdd_half_date is not None
    assert pd.Timestamp("2022-08-25") <= metrics.gdd_half_date <= pd.Timestamp("2022-09-05")


def test_leap_year_does_not_shift_the_window() -> None:
    metrics = season_metrics(_weather(2024))
    assert metrics.days == 214
    assert metrics.gdd_c == 20.0 * 214


if __name__ == "__main__":
    for name, value in sorted(globals().items()):
        if name.startswith("test_") and callable(value):
            value()
    print("ok: metrics")
