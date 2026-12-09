# Data Contract

Everything this subskill reads is a runtime artifact produced by the My Farm Advisor data
pipeline. Nothing is downloaded, resampled, or invented here. This document is the
narrowed field-eda contract: one field-year instead of many fields, plus Sentinel NDVI.

## Runtime layout

`--data-root` may be either the runtime base (the directory containing `data-pipeline/`)
or the `data-pipeline/` directory itself. Resolution order is documented in
`loaders.resolve_data_root`:

```text
<data-root>/growers/<grower>/farms/<farm>/
├── boundary/field_boundaries.geojson
├── derived/tables/*_weather_*.csv
├── derived/tables/*_<year>_cdl.csv
└── fields/<field_id>/satellite/sentinel/manifest.json
```

`DATA_PIPELINE_DATA_ROOT` is used when `--data-root` is not passed.

## Inputs

### Field boundary — `boundary/field_boundaries.geojson`

| Column | Use |
| --- | --- |
| `field_id` | Selects the field; matched as a string |
| `area_ha_est` | Shown in the dashboard title |
| geometry | Field polygon, read as EPSG:4326 |

The file must declare a CRS. Geometry is reprojected to EPSG:4326 for raster masking; no
area is recomputed here, so shape metrics stay in `field-eda`.

### Daily weather — `derived/tables/*_weather_*.csv`

Discovery is glob-based because table prefixes differ per farm (`iowa_weather_2021_2025`,
`illinois_demo_weather_...`). The most recently modified match wins.

Required columns: `field_id`, `date`, `T2M_MAX`, `T2M_MIN`, `PRECTOTCORR`. `T2M`,
`ALLSKY_SFC_SW_DWN`, `RH2M`, and `WS10M` may be present and are ignored.

- `date` parses to a daily timestamp; unparsable rows are dropped.
- Units are provider defaults: °C and mm/day. The runtime does not restate them.
- Rows for other fields are filtered out; a field with zero rows for a requested year is
  a `LoadError`.

### CDL crop label — `derived/tables/*_<year>_cdl.csv`

Long format, one row per field-year-class, with `field_id`, `year`, `crop_code`,
`crop_name`, `pct`. The loader takes the highest-`pct` class as the field-year's crop and
keeps its share as purity.

A missing CDL table is not fatal on its own: the crop name falls back to empty and the
year is excluded from the default selection, because `available_years` intersects CDL,
NDVI, and weather.

### Sentinel NDVI — `fields/<field_id>/satellite/sentinel/manifest.json`

```json
{
  "years": [
    {
      "year": 2022,
      "scenes": [
        {
          "scene_id": "S2B_MSIL2A_...",
          "scene_date": "2022-08-04",
          "ndvi_tif": "growers/.../2022/20220804_ndvi.tif",
          "processing_baseline": 4.0,
          "boa_add_offset": -1000.0
        }
      ]
    }
  ]
}
```

- `ndvi_tif` is relative to the runtime base (the directory containing `growers/`).
- NDVI is computed by the data pipeline as `(NIR − RED) / (NIR + RED)` on Sentinel-2 L2A
  reflectance, with the ESA `BOA_ADD_OFFSET` applied for processing baseline ≥ 04.00 and
  SCL classes `{3, 8, 9, 10, 11}` masked.
- Per-scene mean and valid share are computed here by masking the raster with the field
  polygon, so the number in the figure is the number behind the CSV.
- A scene whose raster is missing is skipped and recorded as a warning.

### Scene selection and expected coverage

The pipeline selects, per growing-season month (March–November), the least-cloudy scene
at ≤20 % scene cloud cover, capped at nine scenes per year. That is a monthly best
observation, **not** a daily series: a month can be missing and a month can contribute one
scene.

## Outputs

Under `<data-root>/eda/field-season-storyline/<run-id>/`:

### `tables/season_metrics.csv`

Long format: `field_id, year, metric, value`. Metrics are `precip_mm`, `gdd_c`,
`heat_days`, `heavy_rain_days`, `extreme_rain_days`, `wet_days`, `max_tmax_c`,
`min_tmin_c`, `season_days`, `gdd_half_date`, `first_autumn_frost`, `crop`, `crop_pct`.

Totals use April 1 – October 31 of the field-year.

### `tables/events.csv`

`field_id, year, kind, start, end, days, value, detail`. One row per detected event, in
the order they appear in the figure.

### `tables/ndvi_observations.csv`

`field_id, year, date, mean_ndvi, valid_share, scene_id`. One row per plotted scene —
the same numbers the NDVI panel draws.

### `captions.json`

The exact title and summary-box lines used in each figure, so a reviewer can diff text
without OCR.

### `manifest.json`

`run_id`, `generated_at`, `data_root`, `resolved_data_root`, `thresholds`, `field_years`
(scene inventory, metrics, events, warnings), `inputs` (SHA-256, bytes, mtime per file),
`outputs`, `warnings`, and `environment`.

## Warnings vs errors

Warnings are printed and recorded in the manifest; the run continues. They cover:

- a scene listed in the manifest whose raster file is missing;
- any scene with less than 50 % valid pixels inside the field;
- a year that produced no usable NDVI scenes.

Errors stop the run with exit code 2: unknown grower/farm/field, unreadable boundary,
missing weather columns, no weather rows for the requested year, or a requested year with
no complete layer.

## Deliberate non-inputs

- No Landsat. Sentinel-2 is the NDVI source for this skill.
- No soil, terrain, or management records.
- No daily NDVI interpolation.
- No CDL years beyond the pipeline's external-data cutoff.
