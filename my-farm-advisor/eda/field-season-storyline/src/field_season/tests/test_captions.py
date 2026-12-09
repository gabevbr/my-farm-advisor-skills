"""Caption tests: determinism, units, and the box event cap.

Run directly or under pytest (no network, no fixtures on disk):

    python my-farm-advisor/eda/field-season-storyline/src/field_season/tests/test_captions.py
"""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pandas as pd

PACKAGE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PACKAGE))

from field_season.captions import MAX_BOX_EVENTS, build_caption  # noqa: E402
from field_season.events import Event  # noqa: E402
from field_season.metrics import SeasonMetrics  # noqa: E402


def _field_year() -> SimpleNamespace:
    ndvi = pd.DataFrame(
        [
            {"date": pd.Timestamp("2022-07-20"), "mean": 0.85, "valid_share": 1.0},
            {"date": pd.Timestamp("2022-08-04"), "mean": 0.88, "valid_share": 1.0},
        ]
    )
    return SimpleNamespace(
        field_id="ia-r3",
        year=2022,
        crop="Corn",
        crop_pct=98.4,
        area_ha=267.9,
        ndvi=ndvi,
        grower="ia-grower",
        farm="iowa-demo-farm",
    )


def _metrics() -> SeasonMetrics:
    return SeasonMetrics(
        precip_mm=455.0,
        gdd_c=1788.0,
        heat_days=36,
        heavy_rain_days=2,
        extreme_rain_days=0,
        wet_days=64,
        max_tmax_c=39.0,
        min_tmin_c=-7.0,
        days=214,
        gdd_half_date=pd.Timestamp("2022-07-22"),
        first_autumn_frost=None,
    )


def _events(count: int) -> list[Event]:
    kinds = ["heavy_rain", "heat", "ndvi_rise", "ndvi_dip", "dry_spell"]
    return [
        Event(
            kind=kinds[index % len(kinds)],
            start=pd.Timestamp(f"2022-07-{index + 1:02d}"),
            end=pd.Timestamp(f"2022-07-{index + 1:02d}"),
            value=0.3,
            panel=1 + index % 4,
            label="x",
            detail=f"event {index}",
        )
        for index in range(count)
    ]


def test_title_has_field_year_crop_and_area() -> None:
    caption = build_caption(_field_year(), _metrics(), [])
    assert caption.title == "ia-r3 · 2022 · Corn (268 ha)"


def test_crop_share_is_a_percentage_not_a_fraction() -> None:
    caption = build_caption(_field_year(), _metrics(), [])
    assert "98.4% of pixels" in caption.lines[0]
    assert "9840.0%" not in "\n".join(caption.lines)


def test_caption_is_deterministic() -> None:
    first = build_caption(_field_year(), _metrics(), _events(5))
    second = build_caption(_field_year(), _metrics(), _events(5))
    assert first == second


def test_box_never_exceeds_the_event_cap() -> None:
    caption = build_caption(_field_year(), _metrics(), _events(9))
    event_lines = [line for line in caption.lines if line.startswith(("Heavy", "Extreme", "Ndvi", "Dry", "Ndvi", "Event"))]
    assert len(event_lines) <= MAX_BOX_EVENTS


def test_empty_events_still_produce_a_complete_box() -> None:
    caption = build_caption(_field_year(), _metrics(), [])
    text = "\n".join(caption.lines)
    assert "No heavy-rain, dry-spell, or NDVI swing events" in text
    assert "Peak NDVI 0.88 on Aug 04" in text
    assert "9 NDVI scenes" not in text  # this fixture has 2 scenes
    assert "2 NDVI scenes, Jul 20–Aug 04" in text


def test_missing_crop_is_named_not_invented() -> None:
    field_year = _field_year()
    field_year.crop = ""
    field_year.crop_pct = float("nan")
    caption = build_caption(field_year, _metrics(), [])
    assert caption.lines[0].startswith("Crop n/a")


if __name__ == "__main__":
    for name, value in sorted(globals().items()):
        if name.startswith("test_") and callable(value):
            value()
    print("ok: captions")
