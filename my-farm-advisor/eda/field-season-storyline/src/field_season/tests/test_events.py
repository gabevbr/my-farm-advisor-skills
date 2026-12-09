"""Event-rule tests, especially the suppression guards.

Run directly or under pytest (no network, no fixtures on disk):

    python my-farm-advisor/eda/field-season-storyline/src/field_season/tests/test_events.py
"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

PACKAGE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PACKAGE))

from field_season.events import (  # noqa: E402
    cool_spell_events,
    detect_events,
    dry_spell_events,
    heat_events,
    ndvi_events,
    rain_events,
)


def _weather(year: int = 2022) -> pd.DataFrame:
    dates = pd.date_range(f"{year}-01-01", f"{year}-12-31", freq="D")
    return pd.DataFrame(
        {
            "date": dates,
            "T2M_MAX": 24.0,
            "T2M_MIN": 12.0,
            "PRECTOTCORR": 0.0,
        }
    )


def _ndvi(rows: list[tuple[str, float, float]]) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {"date": pd.Timestamp(day), "mean": mean, "valid_share": share}
            for day, mean, share in rows
        ]
    )


def test_heavy_rain_keeps_only_the_two_biggest_days() -> None:
    weather = _weather()
    for day, amount in [("2022-06-01", 25.0), ("2022-06-02", 40.0), ("2022-06-03", 30.0)]:
        weather.loc[weather["date"] == day, "PRECTOTCORR"] = amount
    events = rain_events(weather)
    assert len(events) == 2
    assert {event.value for event in events} == {40.0, 30.0}


def test_extreme_rain_is_separate_from_heavy() -> None:
    weather = _weather()
    weather.loc[weather["date"] == "2022-06-02", "PRECTOTCORR"] = 60.0
    events = rain_events(weather)
    assert [event.kind for event in events] == ["extreme_rain"]
    assert events[0].value == 60.0


def test_dry_spell_needs_fourteen_days() -> None:
    weather = _weather()
    weather["PRECTOTCORR"] = 5.0  # every day wet unless stated otherwise
    # 13 dry days: no event.
    weather.loc[weather["date"].between("2022-06-10", "2022-06-22"), "PRECTOTCORR"] = 0.0
    assert dry_spell_events(weather) == []

    weather.loc[weather["date"].between("2022-07-01", "2022-07-14"), "PRECTOTCORR"] = 0.0
    events = dry_spell_events(weather)
    assert len(events) == 1
    assert events[0].value == 14.0


def test_dry_spell_is_reset_by_a_heavy_rain_day() -> None:
    weather = _weather()
    weather["PRECTOTCORR"] = 5.0
    weather.loc[weather["date"].between("2022-07-01", "2022-07-20"), "PRECTOTCORR"] = 0.0
    weather.loc[weather["date"] == "2022-07-21", "PRECTOTCORR"] = 30.0
    weather.loc[weather["date"].between("2022-07-22", "2022-08-01"), "PRECTOTCORR"] = 0.0
    events = dry_spell_events(weather)
    # 20 days before the storm is one run; 11 after it is too short to report.
    assert len(events) == 1
    assert events[0].value == 20.0


def test_dry_spell_ignores_winter_dryness() -> None:
    weather = _weather()
    # Winter is dry; the monitored window is wet. Only June–August can fire.
    weather.loc[weather["date"].dt.month.between(6, 8), "PRECTOTCORR"] = 5.0
    assert dry_spell_events(weather) == []


def test_heat_run_below_three_days_is_not_labelled() -> None:
    weather = _weather()
    weather.loc[weather["date"].between("2022-07-01", "2022-07-02"), "T2M_MAX"] = 35.0
    assert heat_events(weather) == []


def test_heat_run_is_labelled_with_its_peak() -> None:
    weather = _weather()
    weather.loc[weather["date"].between("2022-07-01", "2022-07-05"), "T2M_MAX"] = 34.0
    weather.loc[weather["date"] == "2022-07-03", "T2M_MAX"] = 38.0
    events = heat_events(weather)
    assert len(events) == 1
    assert events[0].value == 38.0
    assert events[0].days == 5


def test_cool_spell_needs_june_or_july() -> None:
    weather = _weather()
    weather.loc[weather["date"].between("2022-05-10", "2022-05-20"), "T2M_MAX"] = 15.0
    assert cool_spell_events(weather) == []
    weather.loc[weather["date"].between("2022-06-10", "2022-06-12"), "T2M_MAX"] = 15.0
    assert len(cool_spell_events(weather)) == 1


def test_ndvi_rise_fires_within_the_gap_guard() -> None:
    frame = _ndvi([("2022-06-01", 0.20, 1.0), ("2022-07-01", 0.55, 1.0)])
    events = ndvi_events(frame)
    assert [event.kind for event in events] == ["ndvi_rise"]
    assert abs(events[0].value - 0.35) < 1e-9


def test_ndvi_rise_is_suppressed_across_a_wide_gap() -> None:
    frame = _ndvi([("2022-06-01", 0.20, 1.0), ("2022-07-20", 0.80, 1.0)])
    assert ndvi_events(frame) == []


def test_ndvi_drop_is_suppressed_when_a_scene_is_cloudy() -> None:
    frame = _ndvi([("2022-08-01", 0.85, 1.0), ("2022-08-20", 0.55, 0.6)])
    assert ndvi_events(frame) == []


def test_ndvi_dip_fires_when_both_scenes_are_clean() -> None:
    frame = _ndvi([("2022-08-01", 0.85, 1.0), ("2022-08-20", 0.65, 0.95)])
    assert [event.kind for event in ndvi_events(frame)] == ["ndvi_dip"]


def test_detect_events_is_sorted_by_panel_then_date() -> None:
    weather = _weather()
    weather.loc[weather["date"] == "2022-08-01", "PRECTOTCORR"] = 30.0
    weather.loc[weather["date"].between("2022-07-01", "2022-07-05"), "T2M_MAX"] = 35.0
    frame = _ndvi([("2022-06-01", 0.20, 1.0), ("2022-07-01", 0.55, 1.0)])
    events = detect_events(weather, frame)
    panels = [event.panel for event in events]
    assert panels == sorted(panels)
    assert panels[0] == 1


if __name__ == "__main__":
    for name, value in sorted(globals().items()):
        if name.startswith("test_") and callable(value):
            value()
    print("ok: events")
