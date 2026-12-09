"""Rule-based season events, each with an explicit suppression guard.

The dashboard carries at most a handful of callouts. A rule that cannot name a
date and a value does not get to speak, and a rule whose evidence is a data gap
rather than a signal stays quiet. The guards below are the difference between a
storyline and a screenshot with arrows on it.
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from .metrics import EXTREME_RAIN_MM, HEAT_DAY_C, HEAVY_RAIN_MM

NDVI_RISE = 0.25
NDVI_DIP = -0.15
NDVI_MIN_VALID = 0.9
NDVI_MAX_GAP_DAYS = 35
DRY_SPELL_DAYS = 14
DRY_SPELL_MM = 1.0
COOL_SPELL_DAYS = 3
COOL_SPELL_C = 18.0

PANEL_NDVI = 1
PANEL_RAIN = 2
PANEL_TEMP = 3
PANEL_GDD = 4


@dataclass(frozen=True)
class Event:
    kind: str
    start: pd.Timestamp
    end: pd.Timestamp
    value: float
    panel: int
    label: str
    detail: str

    @property
    def days(self) -> int:
        return int((self.end - self.start).days) + 1


def _runs(frame: pd.DataFrame, mask: pd.Series) -> list[tuple[pd.Timestamp, pd.Timestamp]]:
    """Contiguous date runs where ``mask`` is true and days are consecutive."""
    runs: list[tuple[pd.Timestamp, pd.Timestamp]] = []
    start: pd.Timestamp | None = None
    previous: pd.Timestamp | None = None
    for date, flag in zip(frame["date"], mask):
        if not flag:
            if start is not None and previous is not None:
                runs.append((start, previous))
            start, previous = None, None
            continue
        if start is None:
            start = date
        elif previous is not None and (date - previous).days != 1:
            runs.append((start, previous))
            start = date
        previous = date
    if start is not None and previous is not None:
        runs.append((start, previous))
    return runs


def rain_events(weather: pd.DataFrame) -> list[Event]:
    """Heavy and extreme rain days; only the biggest two heavy days are labelled."""
    frame = weather.sort_values("date").reset_index(drop=True)
    precip = pd.to_numeric(frame["PRECTOTCORR"], errors="coerce").fillna(0.0)
    events: list[Event] = []
    for index in frame.index[precip >= EXTREME_RAIN_MM]:
        value = float(precip.loc[index])
        events.append(
            Event(
                kind="extreme_rain",
                start=frame.at[index, "date"],
                end=frame.at[index, "date"],
                value=value,
                panel=PANEL_RAIN,
                label=f"{value:.0f} mm",
                detail=f"extreme rain {value:.0f} mm on {frame.at[index, 'date']:%b %d}",
            )
        )
    heavy_mask = (precip >= HEAVY_RAIN_MM) & (precip < EXTREME_RAIN_MM)
    ranked = precip[heavy_mask].sort_values(ascending=False).head(2)
    for index, value in ranked.items():
        events.append(
            Event(
                kind="heavy_rain",
                start=frame.at[index, "date"],
                end=frame.at[index, "date"],
                value=float(value),
                panel=PANEL_RAIN,
                label=f"{float(value):.0f} mm",
                detail=f"heavy rain {float(value):.0f} mm on {frame.at[index, 'date']:%b %d}",
            )
        )
    return events


def dry_spell_events(weather: pd.DataFrame) -> list[Event]:
    """Runs of >=14 days under 1 mm inside June–August, minus rain-reset runs."""
    frame = weather.sort_values("date").reset_index(drop=True)
    precip = pd.to_numeric(frame["PRECTOTCORR"], errors="coerce").fillna(0.0)
    summer = frame["date"].dt.month.between(6, 8)
    dry = (precip < DRY_SPELL_MM) & summer
    events: list[Event] = []
    for start, end in _runs(frame, dry):
        days = (end - start).days + 1
        if days < DRY_SPELL_DAYS:
            continue
        events.append(
            Event(
                kind="dry_spell",
                start=start,
                end=end,
                value=float(days),
                panel=PANEL_RAIN,
                label=f"{days} dry days",
                detail=f"{days} days under {DRY_SPELL_MM:.0f} mm, {start:%b %d}–{end:%b %d}",
            )
        )
    return events


def heat_events(weather: pd.DataFrame) -> list[Event]:
    """Count heat days; annotate only the longest run, and only if it is >=3 days."""
    frame = weather.sort_values("date").reset_index(drop=True)
    tmax = pd.to_numeric(frame["T2M_MAX"], errors="coerce")
    hot = tmax >= HEAT_DAY_C
    runs = _runs(frame, hot.fillna(False))
    if not runs:
        return []
    start, end = max(runs, key=lambda run: ((run[1] - run[0]).days, -run[0].dayofyear))
    days = (end - start).days + 1
    if days < 3:
        return []
    peak = float(tmax.loc[frame["date"].between(start, end)].max())
    return [
        Event(
            kind="heat",
            start=start,
            end=end,
            value=peak,
            panel=PANEL_TEMP,
            label=f"{days} days ≥{HEAT_DAY_C:.0f} °C",
            detail=f"{days}-day heat run ≥{HEAT_DAY_C:.0f} °C, {start:%b %d}–{end:%b %d}, peak {peak:.0f} °C",
        )
    ]


def cool_spell_events(weather: pd.DataFrame) -> list[Event]:
    """>=3 consecutive June–July days with TMAX under 18 °C."""
    frame = weather.sort_values("date").reset_index(drop=True)
    tmax = pd.to_numeric(frame["T2M_MAX"], errors="coerce")
    summer = frame["date"].dt.month.between(6, 7)
    cool = (tmax <= COOL_SPELL_C) & summer
    events: list[Event] = []
    for start, end in _runs(frame, cool.fillna(False)):
        days = (end - start).days + 1
        if days < COOL_SPELL_DAYS:
            continue
        events.append(
            Event(
                kind="cool_spell",
                start=start,
                end=end,
                value=float(tmax.loc[frame["date"].between(start, end)].max()),
                panel=PANEL_TEMP,
                label=f"{days} cool days",
                detail=f"{days} days ≤{COOL_SPELL_C:.0f} °C, {start:%b %d}–{end:%b %d}",
            )
        )
    return events


def _ndvi_pairs(ndvi: pd.DataFrame):
    frame = ndvi.sort_values("date").reset_index(drop=True)
    for index in range(1, len(frame)):
        previous = frame.iloc[index - 1]
        current = frame.iloc[index]
        gap = int((current["date"] - previous["date"]).days)
        yield previous, current, gap


def ndvi_events(ndvi: pd.DataFrame) -> list[Event]:
    """Rise/dip between consecutive scenes, guarded for gaps and cloud masking."""
    events: list[Event] = []
    for previous, current, gap in _ndvi_pairs(ndvi):
        if gap > NDVI_MAX_GAP_DAYS:
            continue
        if min(previous["valid_share"], current["valid_share"]) < NDVI_MIN_VALID:
            continue
        delta = float(current["mean"] - previous["mean"])
        if delta >= NDVI_RISE:
            events.append(
                Event(
                    kind="ndvi_rise",
                    start=current["date"],
                    end=current["date"],
                    value=delta,
                    panel=PANEL_NDVI,
                    label=f"+{delta:.2f}",
                    detail=(
                        f"NDVI +{delta:.2f} in {gap} days "
                        f"({previous['mean']:.2f} → {current['mean']:.2f}, {current['date']:%b %d})"
                    ),
                )
            )
        elif delta <= NDVI_DIP:
            events.append(
                Event(
                    kind="ndvi_dip",
                    start=current["date"],
                    end=current["date"],
                    value=delta,
                    panel=PANEL_NDVI,
                    label=f"{delta:.2f}",
                    detail=(
                        f"NDVI {delta:.2f} in {gap} days "
                        f"({previous['mean']:.2f} → {current['mean']:.2f}, {current['date']:%b %d})"
                    ),
                )
            )
    return events


def detect_events(weather: pd.DataFrame, ndvi: pd.DataFrame) -> list[Event]:
    """All events, ordered by panel then date."""
    events = (
        ndvi_events(ndvi)
        + rain_events(weather)
        + dry_spell_events(weather)
        + heat_events(weather)
        + cool_spell_events(weather)
    )
    return sorted(events, key=lambda event: (event.panel, event.start, event.kind))
