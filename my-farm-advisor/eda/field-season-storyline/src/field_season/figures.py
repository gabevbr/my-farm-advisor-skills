"""The four-panel aligned field-season dashboard (Agg backend, deterministic).

One figure per field-year, one shared time axis, one gridline per month. Panel 1
NDVI, panel 2 daily precipitation, panel 3 daily temperature extremes, panel 4
cumulative GDD. Callouts are limited to three and only ever point at a detected
event.
"""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.gridspec import GridSpec
from matplotlib.patches import Patch

from .captions import Caption, box_text
from .events import NDVI_MAX_GAP_DAYS, Event
from .loaders import FieldYear
from .metrics import SeasonMetrics, cumulative_gdd, season_curve

COLOR_NDVI = "#009E73"
COLOR_RAIN = "#56B4E9"
COLOR_RAIN_HEAVY = "#0072B2"
COLOR_RAIN_EXTREME = "#D55E00"
COLOR_TMAX = "#D55E00"
COLOR_TMIN = "#0072B2"
COLOR_GDD = "#E69F00"
COLOR_GRID = "#DDDDDD"
COLOR_SEASON = "#999999"
MAX_CALLOUTS_PER_PANEL = 3


def _style() -> None:
    plt.rcParams.update(
        {
            "figure.dpi": 150,
            "savefig.dpi": 150,
            "font.size": 9,
            "axes.titlesize": 10.5,
            "axes.titleweight": "bold",
            "axes.labelsize": 9,
            "axes.edgecolor": "#444444",
            "axes.linewidth": 0.8,
            "xtick.labelsize": 8,
            "ytick.labelsize": 8,
            "legend.fontsize": 8,
            "legend.frameon": False,
        }
    )


def _season_dates(year: int) -> tuple[pd.Timestamp, pd.Timestamp]:
    return pd.Timestamp(year, 3, 1), pd.Timestamp(year, 11, 30)


def _shared_axis(axes, year: int) -> None:
    start, end = _season_dates(year)
    for ax in axes:
        ax.set_xlim(start, end)
        ax.xaxis.set_major_locator(mdates.MonthLocator(bymonth=range(3, 12)))
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%b"))
        ax.grid(axis="x", color=COLOR_GRID, linewidth=0.6)
        ax.grid(axis="y", color=COLOR_GRID, linewidth=0.4, alpha=0.7)
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)
        # Season window (Apr 1 – Oct 31) is what the caption totals use.
        ax.axvline(pd.Timestamp(year, 4, 1), color=COLOR_SEASON, linestyle=":", linewidth=0.8)
        ax.axvline(pd.Timestamp(year, 10, 31), color=COLOR_SEASON, linestyle=":", linewidth=0.8)
    for ax in axes[:-1]:
        ax.tick_params(labelbottom=False)


def _annotate(ax, x, y, text: str, *, above: bool = True, color: str = "#333333") -> None:
    offset = 12 if above else -16
    ax.annotate(
        text,
        xy=(x, y),
        xytext=(0, offset),
        textcoords="offset points",
        ha="center",
        va="bottom" if above else "top",
        fontsize=7.5,
        color=color,
        bbox={"boxstyle": "round,pad=0.2", "fc": "white", "ec": color, "lw": 0.5, "alpha": 0.9},
    )


def _panel_ndvi(ax, field_year: FieldYear, events: list[Event]) -> None:
    ndvi = field_year.ndvi
    if ndvi.empty:
        ax.text(0.5, 0.5, "no NDVI scenes", transform=ax.transAxes, ha="center", va="center")
        ax.set_ylim(0, 1)
    else:
        sizes = 18 + 70 * ndvi["valid_share"].clip(0, 1).fillna(0)
        # A gap wider than the event guard (35 days) is drawn dashed: the line
        # between two scenes is a connector, never an observation.
        for index in range(1, len(ndvi)):
            previous = ndvi.iloc[index - 1]
            current = ndvi.iloc[index]
            gap = int((current["date"] - previous["date"]).days)
            wide = gap > NDVI_MAX_GAP_DAYS
            ax.plot(
                [previous["date"], current["date"]],
                [previous["mean"], current["mean"]],
                color=COLOR_NDVI,
                linewidth=1.2,
                alpha=0.85,
                linestyle="--" if wide else "-",
                zorder=2,
            )
        ax.scatter(
            ndvi["date"],
            ndvi["mean"],
            s=sizes,
            color=COLOR_NDVI,
            edgecolor="white",
            linewidth=0.7,
            zorder=3,
        )
        ax.set_ylim(0, 1)
        ax.set_ylabel("NDVI")
        chosen = [event for event in events if event.panel == 1][:MAX_CALLOUTS_PER_PANEL]
        means = dict(zip(ndvi["date"], ndvi["mean"]))
        for index, event in enumerate(chosen):
            value = means.get(event.start)
            if value is None or not np.isfinite(value):
                continue
            _annotate(ax, event.start, value, event.label, above=index % 2 == 0)
        ax.text(
            0.01,
            0.97,
            f"{len(ndvi)} scenes · marker size = valid pixel share",
            transform=ax.transAxes,
            ha="left",
            va="top",
            fontsize=7.5,
            color="#555555",
        )
    ax.set_title("1 · Canopy greenness (Sentinel-2 NDVI)", loc="left")


def _panel_rain(ax, season: pd.DataFrame, metrics: SeasonMetrics, events: list[Event]) -> None:
    precip = pd.to_numeric(season["PRECTOTCORR"], errors="coerce").fillna(0.0)
    colors = np.where(
        precip >= 50, COLOR_RAIN_EXTREME, np.where(precip >= 25, COLOR_RAIN_HEAVY, COLOR_RAIN)
    )
    ax.bar(season["date"], precip, width=1.0, color=colors, linewidth=0)
    ax.set_ylabel("Precipitation\n(mm/day)")
    top = max(30.0, float(precip.max()) * 1.35)
    ax.set_ylim(0, top)
    chosen = [event for event in events if event.panel == 2]
    chosen = _thin(chosen, MAX_CALLOUTS_PER_PANEL)
    for index, event in enumerate(chosen):
        _annotate(ax, event.start, event.value, event.label, above=index % 2 == 0, color=COLOR_RAIN_HEAVY)
    ax.text(
        0.01,
        0.97,
        f"season total {metrics.precip_mm:,.0f} mm · {metrics.wet_days} wet days",
        transform=ax.transAxes,
        ha="left",
        va="top",
        fontsize=7.5,
        color="#555555",
    )
    handles = [
        Patch(facecolor=COLOR_RAIN, label="wet day"),
        Patch(facecolor=COLOR_RAIN_HEAVY, label="≥25 mm"),
        Patch(facecolor=COLOR_RAIN_EXTREME, label="≥50 mm"),
    ]
    ax.legend(
        handles=handles,
        loc="upper right",
        ncols=3,
        fontsize=7,
        handlelength=1.0,
        columnspacing=1.0,
        borderpad=0.2,
    )
    ax.set_title("2 · Water supply (daily precipitation)", loc="left")


def _panel_temperature(ax, season: pd.DataFrame, metrics: SeasonMetrics, events: list[Event]) -> None:
    tmax = pd.to_numeric(season["T2M_MAX"], errors="coerce")
    tmin = pd.to_numeric(season["T2M_MIN"], errors="coerce")
    ax.fill_between(season["date"], tmin, tmax, color="#F0E0C8", linewidth=0)
    ax.plot(season["date"], tmax, color=COLOR_TMAX, linewidth=1.1, label="TMAX")
    ax.plot(season["date"], tmin, color=COLOR_TMIN, linewidth=1.1, label="TMIN")
    hot = tmax >= 32
    ax.scatter(
        season.loc[hot, "date"],
        tmax[hot],
        s=9,
        color=COLOR_TMAX,
        zorder=3,
        label="≥32 °C",
    )
    ax.set_ylabel("Temperature\n(°C)")
    ax.legend(loc="upper left", ncols=3, fontsize=7.5, handlelength=1.6)
    chosen = [event for event in events if event.panel == 3][:MAX_CALLOUTS_PER_PANEL]
    for event in chosen:
        middle = event.start + (event.end - event.start) / 2
        if event.kind == "heat":
            # Below the peak, inside the axes: above the line would collide with
            # the previous panel's x-axis band.
            _annotate(ax, middle, event.value, event.label, above=False)
        else:
            _annotate(ax, middle, event.value, event.label, above=True, color=COLOR_TMIN)
    ax.set_title("3 · Temperature and extremes", loc="left")


def _panel_gdd(ax, season: pd.DataFrame, metrics: SeasonMetrics, year: int) -> None:
    curve = cumulative_gdd(season)
    if curve.empty:
        ax.text(0.5, 0.5, "no GDD window", transform=ax.transAxes, ha="center", va="center")
    else:
        ax.step(curve["date"], curve["cum_gdd"], where="post", color=COLOR_GDD, linewidth=1.6)
        ax.fill_between(curve["date"], 0, curve["cum_gdd"], step="post", color=COLOR_GDD, alpha=0.15)
        ax.set_ylabel("Cumulative GDD\n(°C·day)")
        ax.set_ylim(0, max(curve["cum_gdd"].max() * 1.15, 100))
        ax.text(
            0.02,
            0.95,
            f"{metrics.gdd_c:,.0f} GDD · base 10 °C, cap 30 °C",
            transform=ax.transAxes,
            ha="left",
            va="top",
            fontsize=7.5,
            color="#555555",
        )
        if metrics.gdd_half_date is not None:
            half = float(curve.loc[curve["date"] == metrics.gdd_half_date, "cum_gdd"].iloc[0]) if (
                curve["date"] == metrics.gdd_half_date
            ).any() else metrics.gdd_c / 2
            ax.axhline(metrics.gdd_c / 2, color=COLOR_SEASON, linestyle="--", linewidth=0.7)
            ax.axvline(metrics.gdd_half_date, color=COLOR_SEASON, linestyle="--", linewidth=0.7)
            ax.annotate(
                f"50 % by {metrics.gdd_half_date:%b %d}",
                xy=(metrics.gdd_half_date, metrics.gdd_c / 2),
                xytext=(6, 7),
                textcoords="offset points",
                fontsize=7.5,
                color="#555555",
                va="bottom",
                bbox={"boxstyle": "round,pad=0.15", "fc": "white", "ec": "none", "alpha": 0.85},
            )
    ax.set_title(f"4 · Heat accumulation (Apr 1 – Oct 31, {year})", loc="left")
    ax.set_xlabel("Date")


def _thin(events: list[Event], limit: int) -> list[Event]:
    if len(events) <= limit:
        return events
    return sorted(events, key=lambda event: event.value, reverse=True)[:limit]


def render_dashboard(
    field_year: FieldYear,
    metrics: SeasonMetrics,
    events: list[Event],
    caption: Caption,
    output_path: Path,
) -> Path:
    _style()
    season = season_curve(field_year.weather)
    figure = plt.figure(figsize=(11, 12.6))
    grid = GridSpec(
        4,
        1,
        figure=figure,
        left=0.095,
        right=0.975,
        top=0.865,
        bottom=0.195,
        hspace=0.22,
        height_ratios=[1.0, 0.7, 0.9, 1.0],
    )
    axes = [figure.add_subplot(grid[index, 0]) for index in range(4)]
    _panel_ndvi(axes[0], field_year, events)
    _panel_rain(axes[1], season, metrics, events)
    _panel_temperature(axes[2], season, metrics, events)
    _panel_gdd(axes[3], season, metrics, field_year.year)
    _shared_axis(axes, field_year.year)

    figure.suptitle(caption.title, x=0.095, y=0.975, ha="left", fontsize=15, fontweight="bold")
    figure.text(
        0.095,
        0.937,
        f"{field_year.grower} / {field_year.farm} · shared Mar 1 – Nov 30 axis · "
        "dotted lines mark the Apr 1 – Oct 31 metric window",
        ha="left",
        va="top",
        fontsize=8.5,
        color="#555555",
    )
    figure.text(
        0.095,
        0.012,
        box_text(caption),
        ha="left",
        va="bottom",
        fontsize=8.3,
        color="#222222",
        linespacing=1.55,
        bbox={"boxstyle": "round,pad=0.55", "fc": "#FAFAFA", "ec": "#CCCCCC", "lw": 0.8},
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(output_path, bbox_inches="tight", facecolor="white", metadata={"Software": None})
    plt.close(figure)
    return output_path
