# Events and Thresholds

Every annotation in a storyline comes from a rule in `events.py`. This file lists the
rules, the guard that stops a rule from speaking when the evidence is thin, and the
reason the guard exists.

Changing a threshold means changing this file in the same commit and re-rendering every
figure, because the caption text is generated from the same constants.

## Weather rules

| Event | Rule | Guard | Why |
| --- | --- | --- | --- |
| Heavy rain | `PRECTOTCORR ≥ 25 mm` on one day | At most the two largest days are labelled | Two wet pulses tell the story; nine labels do not |
| Extreme rain | `PRECTOTCORR ≥ 50 mm` | Flagged as its own kind, never merged into heavy | A 50 mm day is a different management event |
| Dry spell | ≥14 consecutive days `<1 mm` inside June–August | Winter dryness is ignored; a ≥25 mm day resets the run | Iowa winter is always dry, and a storm genuinely ends a dry spell |
| Heat | `T2M_MAX ≥ 32 °C` | Count all days; label only the longest run, and only if ≥3 days | One hot afternoon is weather, not a storyline |
| Cool spell | `T2M_MAX ≤ 18 °C` for ≥3 consecutive June–July days | — | A cool June week slows emergence and is worth a callout |

The dry-spell guard is structural rather than a separate check: a day with ≥25 mm cannot
also be `<1 mm`, so the storm day splits the run into two runs that must each clear 14
days on their own.

## NDVI rules

| Event | Rule | Guard | Why |
| --- | --- | --- | --- |
| Rise | `+0.25` between consecutive scenes | Both scenes ≥0.9 valid; gap ≤35 days | NDVI does not jump 0.25 in one step cleanly; usually it is cloud or a gap |
| Dip | `−0.15` between consecutive scenes | Both scenes ≥0.9 valid; gap ≤35 days | A cloudy scene reads low and would fake stress |

The gap guard cuts both ways, and that is intentional. On `ia-r3` 2021 there is no scene
between June 5 and July 20. The real greening of that window is not labelled as a rise,
because the tool cannot separate it from an interpolation artifact. The panel still shows
the points and draws the connector dashed.

## Season window

- Metric window: April 1 – October 31 (`SEASON_START`, `SEASON_END`).
- Panel window: March 1 – November 30, so emergence and senescence are visible.
- Dotted vertical lines mark the metric window on every panel.

## GDD

```text
daily_gdd = max(0, (min(TMAX, 30) + min(TMIN, 30)) / 2 − 10)
season_gdd = sum(daily_gdd) over April 1 – October 31
```

Base 10 °C, both extremes capped at 30 °C, mean method. This is the same convention as
the Assignment 2 field EDA; the cap prevents a 40 °C day from inflating accumulation past
the point where the crop benefits.

The 50 % date is the first day on which cumulative GDD reaches half the season total. It
is a shape statement about the season's heat distribution, not a growth-stage date.

## Callout budget

- At most **3** in-plot callouts per panel (`MAX_CALLOUTS_PER_PANEL`).
- At most **3** events in the summary box (`MAX_BOX_EVENTS`), one per kind first, then
  extras by date.
- The box always contains the crop and purity, the season totals, the 50 % GDD date, the
  peak NDVI, the selected events, and the scene count. If no event clears its guard, the
  box says so explicitly.

## Deliberately not detected

- Frost dates are recorded in the metrics table (`first_autumn_frost`) but not annotated;
  the panel already shows the TMIN line crossing zero.
- Hail, wind, and solar radiation are present in the weather table but out of scope.
- Planting and harvest dates are not inferred from NDVI. A green-up date is a proxy, and
  the runtime has no management record to validate it against.
