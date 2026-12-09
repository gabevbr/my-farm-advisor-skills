"""Assemble one field-year into everything the dashboard needs."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from .captions import Caption, build_caption
from .events import Event, detect_events
from .loaders import FieldYear, NdviObservation, load_field_year
from .metrics import SeasonMetrics, season_metrics


@dataclass
class Storyline:
    field_year: FieldYear
    metrics: SeasonMetrics
    events: list[Event]
    caption: Caption
    observations: list[NdviObservation]

    def metrics_dict(self) -> dict[str, object]:
        metrics = self.metrics
        return {
            "precip_mm": round(metrics.precip_mm, 1),
            "gdd_c": round(metrics.gdd_c, 1),
            "heat_days": metrics.heat_days,
            "heavy_rain_days": metrics.heavy_rain_days,
            "extreme_rain_days": metrics.extreme_rain_days,
            "wet_days": metrics.wet_days,
            "max_tmax_c": round(metrics.max_tmax_c, 1),
            "min_tmin_c": round(metrics.min_tmin_c, 1),
            "season_days": metrics.days,
            "gdd_half_date": None
            if metrics.gdd_half_date is None
            else metrics.gdd_half_date.date().isoformat(),
            "first_autumn_frost": None
            if metrics.first_autumn_frost is None
            else metrics.first_autumn_frost.date().isoformat(),
        }

    def table(self) -> pd.DataFrame:
        rows = []
        for key, value in self.metrics_dict().items():
            rows.append({"field_id": self.field_year.field_id, "year": self.field_year.year, "metric": key, "value": value})
        rows.append(
            {
                "field_id": self.field_year.field_id,
                "year": self.field_year.year,
                "metric": "crop",
                "value": self.field_year.crop,
            }
        )
        rows.append(
            {
                "field_id": self.field_year.field_id,
                "year": self.field_year.year,
                "metric": "crop_pct",
                "value": round(float(self.field_year.crop_pct), 4)
                if not pd.isna(self.field_year.crop_pct)
                else None,
            }
        )
        return pd.DataFrame(rows)


def assemble_storyline(
    data_root: Path,
    grower: str,
    farm: str,
    field_id: str,
    year: int,
    *,
    compute_pixels: bool = True,
) -> Storyline:
    field_year = load_field_year(
        data_root, grower, farm, field_id, year, compute_pixels=compute_pixels
    )
    metrics = season_metrics(field_year.weather)
    events = detect_events(field_year.weather, field_year.ndvi)
    caption = build_caption(field_year, metrics, events)
    observations = [
        NdviObservation(
            date=pd.Timestamp(row["date"]),
            mean=float(row["mean"]),
            valid_share=float(row["valid_share"]),
            scene_id=str(row["scene_id"]),
        )
        for _, row in field_year.ndvi.iterrows()
    ]
    return Storyline(
        field_year=field_year,
        metrics=metrics,
        events=events,
        caption=caption,
        observations=observations,
    )


def events_table(storylines: list[Storyline]) -> pd.DataFrame:
    rows = []
    for storyline in storylines:
        for event in storyline.events:
            rows.append(
                {
                    "field_id": storyline.field_year.field_id,
                    "year": storyline.field_year.year,
                    "kind": event.kind,
                    "start": event.start.date().isoformat(),
                    "end": event.end.date().isoformat(),
                    "days": event.days,
                    "value": round(float(event.value), 3),
                    "detail": event.detail,
                }
            )
    return pd.DataFrame(rows)


def observations_table(storylines: list[Storyline]) -> pd.DataFrame:
    rows = []
    for storyline in storylines:
        for observation in storyline.observations:
            rows.append(
                {
                    "field_id": storyline.field_year.field_id,
                    "year": storyline.field_year.year,
                    "date": observation.date.date().isoformat(),
                    "mean_ndvi": None if pd.isna(observation.mean) else round(observation.mean, 4),
                    "valid_share": None
                    if pd.isna(observation.valid_share)
                    else round(observation.valid_share, 4),
                    "scene_id": observation.scene_id,
                }
            )
    return pd.DataFrame(rows)
