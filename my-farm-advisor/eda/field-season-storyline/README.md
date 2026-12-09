# Field-Season Storyline

One field. Several years. One aligned dashboard per year.

This subskill is the storytelling counterpart to [field-eda](../field-eda/README.md). It
reads a built My Farm Advisor runtime, joins Sentinel-2 NDVI with the same field's daily
weather and its CDL crop label, and writes a four-panel figure plus the CSV tables and
`manifest.json` behind it. Annotations are generated from rules, never written by hand.

It is deliberately not a report generator: no HTML, no PDF, no prose document. A human
or a later step consumes the figures and tables.

## Skill at a glance

- **Name:** `field-season-storyline`, a subskill of `my-farm-advisor`
- **Lives in:** `my-farm-advisor/eda/field-season-storyline/` — entrypoint
  `run_field_season_storyline.py`, logic in `src/field_season/`
- **Generates:** one PNG dashboard per field-year, three CSV tables, `captions.json`,
  and a `manifest.json` per run
- **Writes to:**
  `${DATA_PIPELINE_DATA_ROOT}/data-pipeline/eda/field-season-storyline/<run-id>/`
- **Gallery:** `examples/assignment-3/output/` — three reviewed dashboards for `ia-r3`,
  2021–2023

## The four panels

Every panel shares one x-axis, March 1 – November 30, so a rain event, a heat run, and an
NDVI step can be read against each other. The dotted vertical lines mark the April 1 –
October 31 window used for the seasonal totals.

1. **Canopy greenness** — Sentinel-2 NDVI, one marker per scene, marker size = valid
   pixel share after cloud masking. Dashed connectors mark gaps wider than 35 days.
2. **Water supply** — daily precipitation bars; ≥25 mm days are dark blue, ≥50 mm days
   are orange.
3. **Temperature and extremes** — daily TMAX and TMIN with the diurnal band filled; days
   ≥32 °C are marked.
4. **Heat accumulation** — cumulative GDD from April 1, base 10 °C, both extremes capped
   at 30 °C, with the 50 % accumulation date marked.

## Run

```bash
export DATA_PIPELINE_DATA_ROOT="$HOME/my-farm-advisor-runtime"
P="$HOME/my-farm-advisor-runtime/data-pipeline/.venv/bin/python"

# Inspect the caption text and counts without writing anything.
$P my-farm-advisor/eda/field-season-storyline/run_field_season_storyline.py \
    --grower ia-grower --farm iowa-demo-farm --field ia-r3 --dry-run

# Render every year that has CDL + NDVI + weather.
$P my-farm-advisor/eda/field-season-storyline/run_field_season_storyline.py \
    --grower ia-grower --farm iowa-demo-farm --field ia-r3

# Or pin the window.
$P my-farm-advisor/eda/field-season-storyline/run_field_season_storyline.py \
    --grower ia-grower --farm iowa-demo-farm --field ia-r3 --years 2021 2022 2023
```

`--start-year`/`--end-year` select an inclusive range. `--no-pixels` skips raster
sampling for a fast text-only pass (it also disables marker sizing by valid share).
`--no-figures` writes only the tables and manifest. `--out` and `--run-id` override the
runtime output directory and timestamp.

## Outputs

```text
<data-root>/eda/field-season-storyline/<run-id>/
├── figures/ia-r3_2021_dashboard.png
├── figures/ia-r3_2022_dashboard.png
├── figures/ia-r3_2023_dashboard.png
├── tables/season_metrics.csv
├── tables/events.csv
├── tables/ndvi_observations.csv
├── captions.json
└── manifest.json
```

`manifest.json` records every input file with a SHA-256 hash, the scene inventory per
year, the event list, all thresholds, and the environment versions. A reviewed figure
can therefore be tied back to exact source tables.

## What makes it honest

- **No daily NDVI.** Scenes are plotted where they were observed. A connector longer
  than 35 days is dashed and never labelled as a trend.
- **Guards, not adjectives.** A dip needs two clean scenes within 35 days; a rise needs
  +0.25; a dry spell needs 14 consecutive June–August days under 1 mm. Rules and their
  guards are in [references/events.md](references/events.md).
- **Capped callouts.** At most three in-plot callouts per panel and three events in the
  summary box. If nothing clears its guard, the box says so.
- **One crop label, with its purity.** The CDL share is printed next to the crop name,
  so a field that is 82 % corn reads differently from one that is 98 % corn.
- **Season window is explicit.** Panel totals use April 1 – October 31 and the figure
  marks that window; the panels themselves span March–November so emergence and
  senescence stay visible.

## Limits

- Weather is one NASA POWER grid cell per field, so two nearby fields can share identical
  weather. Do not read field-to-field differences as weather differences.
- NDVI is the monthly best scene at ≤20 % scene cloud cover; a month can be missing.
  The 2021 `ia-r3` series has a 45-day June–July gap, which the figure shows as a dashed
  connector and the box does not paper over.
- CDL is a class label, not a management record. Planting date, hybrid, and management
  are not in this runtime.
- GDD uses the mean method with a 30 °C cap; it is a project convention shared with
  `field-eda`, not a universal agronomic standard.

## Worked example

See [examples/assignment-3/README.md](examples/assignment-3/README.md) for the three
reviewed dashboards, the expected numbers, and the verification snippet.
