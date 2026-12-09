"""Seasonal weather metrics for one field-year.

Conventions are shared with the Assignment 2 field-EDA skill so numbers quoted
in a storyline are comparable with that analysis:

- daily GDD  = ((min(TMAX, 30) + min(TMIN, 30)) / 2 - 10), floored at 0
- season     = 1 April .. 31 October (panels still span Mar .. Nov)
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

GDD_BASE_C = 10.0
GDD_CAP_C = 30.0
SEASON_START = (4, 1)
SEASON_END = (10, 31)
HEAT_DAY_C = 32.0
HEAVY_RAIN_MM = 25.0
EXTREME_RAIN_MM = 50.0


def daily_gdd(tmax: pd.Series, tmin: pd.Series) -> pd.Series:
    """Daily growing degree days, base 10 C, both extremes capped at 30 C."""
    tmax_capped = pd.to_numeric(tmax, errors="coerce").clip(upper=GDD_CAP_C)
    tmin_capped = pd.to_numeric(tmin, errors="coerce").clip(upper=GDD_CAP_C)
    return ((tmax_capped + tmin_capped) / 2.0 - GDD_BASE_C).clip(lower=0.0)


def season_mask(dates: pd.Series, start: tuple[int, int] = SEASON_START, end: tuple[int, int] = SEASON_END) -> pd.Series:
    """True where a date falls inside the season window, per its own year."""
    years = dates.dt.year.astype("Int64").astype(str)
    start_dt = pd.to_datetime(
        years + f"-{start[0]:02d}-{start[1]:02d}", errors="coerce"
    )
    end_dt = pd.to_datetime(years + f"-{end[0]:02d}-{end[1]:02d}", errors="coerce")
    return (dates >= start_dt) & (dates <= end_dt)


@dataclass(frozen=True)
class SeasonMetrics:
    precip_mm: float
    gdd_c: float
    heat_days: int
    heavy_rain_days: int
    extreme_rain_days: int
    wet_days: int
    max_tmax_c: float
    min_tmin_c: float
    days: int
    gdd_half_date: pd.Timestamp | None
    first_autumn_frost: pd.Timestamp | None


def cumulative_gdd(weather: pd.DataFrame) -> pd.DataFrame:
    """Cumulative GDD over the season window, indexed from 1 April."""
    frame = weather.copy()
    frame["gdd"] = daily_gdd(frame["T2M_MAX"], frame["T2M_MIN"])
    mask = season_mask(frame["date"])
    frame = frame.loc[mask, ["date", "gdd"]].sort_values("date").reset_index(drop=True)
    frame["cum_gdd"] = frame["gdd"].cumsum()
    return frame


def season_metrics(weather: pd.DataFrame) -> SeasonMetrics:
    frame = weather.copy()
    frame["gdd"] = daily_gdd(frame["T2M_MAX"], frame["T2M_MIN"])
    season = frame.loc[season_mask(frame["date"])].sort_values("date").reset_index(drop=True)
    if season.empty:
        raise ValueError("no rows inside the season window")

    precip = pd.to_numeric(season["PRECTOTCORR"], errors="coerce").fillna(0.0)
    gdd = season["gdd"]
    total = float(gdd.sum())
    half_date = None
    if total > 0:
        half_date = pd.Timestamp(season.loc[(gdd.cumsum() >= total / 2).idxmax(), "date"])

    autumn = season[season["date"].dt.month >= 8]
    frost = autumn.loc[pd.to_numeric(autumn["T2M_MIN"], errors="coerce") <= 0.0, "date"]
    return SeasonMetrics(
        precip_mm=float(precip.sum()),
        gdd_c=total,
        heat_days=int((pd.to_numeric(season["T2M_MAX"], errors="coerce") >= HEAT_DAY_C).sum()),
        heavy_rain_days=int((precip >= HEAVY_RAIN_MM).sum()),
        extreme_rain_days=int((precip >= EXTREME_RAIN_MM).sum()),
        wet_days=int((precip >= 1.0).sum()),
        max_tmax_c=float(pd.to_numeric(season["T2M_MAX"], errors="coerce").max()),
        min_tmin_c=float(pd.to_numeric(season["T2M_MIN"], errors="coerce").min()),
        days=int(len(season)),
        gdd_half_date=None if half_date is None else half_date,
        first_autumn_frost=None if frost.empty else pd.Timestamp(frost.iloc[0]),
    )


def season_curve(weather: pd.DataFrame) -> pd.DataFrame:
    """Rows inside the season window with daily GDD, for plotting."""
    frame = weather.copy()
    frame["gdd"] = daily_gdd(frame["T2M_MAX"], frame["T2M_MIN"])
    return frame.loc[season_mask(frame["date"])].sort_values("date").reset_index(drop=True)
