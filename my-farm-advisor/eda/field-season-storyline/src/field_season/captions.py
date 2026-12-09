"""Deterministic captions: every sentence is tied to a number and a panel.

No language model, no adjective that the data did not earn. If an event list is
empty the box says so instead of padding itself with filler.
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from .events import Event
from .loaders import FieldYear
from .metrics import SeasonMetrics

MAX_BOX_EVENTS = 3


def _number(value: float, digits: int = 0) -> str:
    if pd.isna(value):
        return "n/a"
    return f"{value:,.{digits}f}"


def title(field_year: FieldYear) -> str:
    crop = field_year.crop or "unknown crop"
    return (
        f"{field_year.field_id} · {field_year.year} · {crop} "
        f"({_number(field_year.area_ha, 0)} ha)"
    )


@dataclass(frozen=True)
class Caption:
    title: str
    lines: tuple[str, ...]


def build_caption(
    field_year: FieldYear,
    metrics: SeasonMetrics,
    events: list[Event],
    *,
    max_events: int = MAX_BOX_EVENTS,
) -> Caption:
    crop_pct = (
        f"{field_year.crop_pct:.1f}% of pixels"
        if not pd.isna(field_year.crop_pct)
        else "crop share n/a"
    )
    scenes = len(field_year.ndvi)
    first = field_year.ndvi["date"].min() if scenes else None
    last = field_year.ndvi["date"].max() if scenes else None
    coverage = (
        f"{scenes} NDVI scenes, {first:%b %d}–{last:%b %d}"
        if scenes and first is not None and last is not None
        else "no NDVI scenes"
    )

    lines: list[str] = [
        f"{field_year.crop or 'Crop n/a'} — {crop_pct} · {coverage}",
        (
            f"Apr 1–Oct 31: {_number(metrics.precip_mm)} mm precipitation, "
            f"{_number(metrics.gdd_c)} GDD, {metrics.heat_days} days ≥32 °C"
        ),
    ]

    if metrics.gdd_half_date is not None:
        lines.append(
            f"Half the season's GDD accumulated by {metrics.gdd_half_date:%b %d}"
            f" (peak {_number(metrics.max_tmax_c, 0)} °C, low {_number(metrics.min_tmin_c, 0)} °C)"
        )
    else:
        lines.append("GDD total unavailable")

    if scenes:
        peak = field_year.ndvi.loc[field_year.ndvi["mean"].idxmax()]
        lines.append(f"Peak NDVI {peak['mean']:.2f} on {peak['date']:%b %d}")

    if events:
        chosen = _select_box_events(events, max_events)
        for event in chosen:
            lines.append(event.detail[0].upper() + event.detail[1:])
    else:
        lines.append("No heavy-rain, dry-spell, or NDVI swing events cleared their guards")

    return Caption(title=title(field_year), lines=tuple(lines))


def _select_box_events(events: list[Event], limit: int) -> list[Event]:
    """One event per kind first, then fill by strength; keeps the box readable."""
    priority = {
        "extreme_rain": 0,
        "heavy_rain": 1,
        "dry_spell": 2,
        "heat": 3,
        "cool_spell": 4,
        "ndvi_rise": 5,
        "ndvi_dip": 6,
    }
    ordered = sorted(events, key=lambda event: (priority.get(event.kind, 99), event.start))
    first_of_kind: list[Event] = []
    seen: set[str] = set()
    for event in ordered:
        if event.kind in seen:
            continue
        seen.add(event.kind)
        first_of_kind.append(event)
    extras = [event for event in ordered if event not in first_of_kind]
    chain = first_of_kind + extras
    return chain[:limit]


def box_text(caption: Caption) -> str:
    return "\n".join(caption.lines)
