# Data Contract

Everything this subskill reads is a runtime artifact produced by the My Farm Advisor data
pipeline. The CLI/app never downloads boundaries, imagery, weather, CDL, or soil data
itself; the only helper that touches source archives is
`scripts/ingest_ssurgo_county.py`, which rebuilds the canonical runtime soil tables from
an official NRCS county package or state SQLite SSURGO GeoPackage when requested.

`--data-root` may be the runtime base (the directory containing `data-pipeline/`) or the
`data-pipeline/` directory itself. `DATA_PIPELINE_DATA_ROOT` is used when `--data-root`
is omitted.

## Runtime layout

```text
<data-root>/
├── growers/<grower>/
│   ├── grower.json
│   └── farms/<farm>/
│       ├── boundary/field_boundaries.geojson
│       ├── manifests/field-inventory.csv
│       ├── manifests/ssurgo_provenance.json
│       ├── manifests/soilgrids_provenance.json
│       ├── derived/tables/*_weather_*.csv
│       ├── derived/tables/*_<year>_cdl.csv
│       ├── derived/tables/*_full_ssurgo.csv
│       └── fields/<field_slug>/satellite/sentinel/manifest.json (+ NDVI rasters)
└── shared/soilgrids/tables/soilgrids_field_stats.parquet
```

Growers are discovered under `growers/`; farms under `growers/<grower>/farms/`. Passing
`--farm` narrows to one farm, otherwise all farms under the grower are combined. A
missing boundary or required weather/CDL columns raise `LoadError`; missing optional
layers produce warnings and empty/fallback handling.

## Inputs

### Field boundaries — `boundary/field_boundaries.geojson`

Required columns: `field_id`, `area_ha_est`, `area_acres`, `crop`, `geometry`. Must
declare a CRS (expected EPSG:4326; area calculations use EPSG:5070). Duplicate `field_id`
values are an error. Centroid latitude/longitude are derived for map labels.

### Daily weather — `derived/tables/*_weather_*.csv`

Discovery is glob-based; the most recently modified match wins, falling back to
`fields/*/weather/daily_weather.csv`. Required columns: `field_id`, `date`, `T2M_MAX`,
`T2M_MIN`, `PRECTOTCORR` (provider defaults: °C, mm/day). Supporting columns such as
`T2M`, `ALLSKY_SFC_SW_DWN`, `RH2M`, `WS10M` are carried into `weather_daily.csv` when
present.

- Season window: April 1 – October 31.
- GDD base 10 °C, TMAX and TMIN capped at 30 °C, mean method.
- Heat day: TMAX ≥ 32 °C. Dry day: precipitation < 1 mm; longest run over June–August.
- Shared NASA POWER grid cells are allowed; the summary flags
  `weather_shared_across_fields` when reference-year values are identical.

### CDL crop history — `derived/tables/*_<year>_cdl.csv`

Required columns: `field_id`, `year`, `crop_name`, `pct` (long format, one row per
field-year-crop class; optional `crop_code`). Dominant class per field-year gives crop and
purity; rotation sequence uses available years ordered ascending (2019–2023 in the demo
runtime). Project cutoff caps usable labels at 2023.

### SSURGO topsoil — `derived/tables/*_full_ssurgo.csv`

First matching `*_full_ssurgo.csv`, or per-field `fields/<field_slug>/soil/ssurgo_full.csv`.
Required for scoring:

| Column | Meaning |
| --- | --- |
| `field_id` | Field join key |
| `hzdept_r`, `hzdepb_r` | Horizon top/bottom depth, cm |
| `om_r` | Organic matter, % |
| `ph1to1h2o_r` | pH (1:1 water) |
| `awc_r` | Available water capacity, in/in |
| `cec7_r` | CEC at pH 7, meq/100 g |
| `claytotal_r`, `sandtotal_r`, `silttotal_r` | Texture, % |
| `dbthirdbar_r` | Bulk density, g/cm³ |
| `comppct_r` | Component percentage |
| `drainagecl` | Drainage class |
| `muname` | Map-unit name |
| `mukey` | Map-unit key |
| `area_share` | Optional map-unit polygon share of field (used by county ingest) |

Topsoil horizons are truncated to 0–30 cm and weighted by
`horizon_overlap_cm × comppct_r/100 × area_share` (missing `comppct_r` defaults to 100,
missing `area_share` defaults to 1). Missing attributes remain NaN/empty; no rows are
fabricated.

### SoilGrids zonal statistics — `shared/soilgrids/tables/soilgrids_field_stats.parquet`

Required columns: `field_id`, `band`, `depth`, `mean` (plus optional `std`, percentiles,
pixel counts). Bands are lower-cased names: `bdod`, `cec`, `cfvo`, `clay`, `nitrogen`,
`phh2o`, `sand`, `silt`, `soc`. Depths `0-5cm`, `5-15cm`, `15-30cm`.

- Depth weighting: 5/30, 10/30, 15/30 over 0–30 cm.
- Physical units: `bdod` Mg/m³, `cec` cmol(+)/kg, clay/sand/silt %, `phh2o` pH,
  `soc` hg/dm³, `nitrogen` g/kg.
- Organic matter conversion: `om_pct = soc/10 × 1.724` (directional cross-check).

### Sentinel NDVI manifests — `fields/<field_slug>/satellite/sentinel/manifest.json`

```json
{
  "years": [
    {
      "year": 2023,
      "scenes": [
        {
          "scene_id": "S2B_MSIL2A_...",
          "scene_date": "2023-08-12",
          "ndvi_tif": "growers/.../2023/20230812_ndvi.tif",
          "valid_share": 0.94,
          "mean_ndvi": 0.82,
          "p10_ndvi": 0.76,
          "p90_ndvi": 0.88
        }
      ]
    }
  ]
}
```

`ndvi_tif` is relative to the runtime base. With pixel sampling enabled (default), the
dashboard masks each raster inside the field polygon and computes mean, valid share,
p10, and p90. With `--no-pixels`, manifest statistics are used and the run is marked.
Missing rasters are skipped with a warning. Scenes with <50 % valid pixels are excluded
from variability scoring. NDVI is never interpolated to daily values.

### Provenance manifests

`manifests/ssurgo_provenance.json` and `manifests/soilgrids_provenance.json` are carried
into `grower_summary.json` under provenance records. Missing provenance files produce a
warning, not a failure.

## Soil source priority

1. If SSURGO topsoil metrics are finite, they score the field; `soil_source = "ssurgo"`,
   `soil_is_fallback = false`.
2. Else if SoilGrids topsoil metrics are finite, they score the field using OM, pH, and
   CEC only (weights renormalize over those three); `soil_source = "soilgrids"`,
   `soil_is_fallback = true`.
3. If neither is available, the score is NaN and the field is listed under
   `coverage.fields_missing_soil` with a warning.

When SSURGO is primary, a SoilGrids cross-check score is still computed and exported
(`soil_soilgrids_health_score`, `soil_health_gap_soilgrids_minus_ssurgo`) and shown in
the Soil health tab. Labels never hide the source.

## Outputs

Under `<data-root>/growers/<grower>/derived/dashboards/<grower>_intelligence/` (override
with `--out`):

| File | Contents |
| --- | --- |
| `field_intelligence.csv` | One row per field: location, area, crop/purity, rotation, reference-year weather/NDVI, scores, soil metrics/sub-scores/contributions, source labels, status, rank |
| `field_year_metrics.csv` | Long field × year table with weather, NDVI, scores |
| `ndvi_scenes.csv` | One row per scene: field, year, date, scene_id, mean, valid share, p10/p90 spread |
| `weather_daily.csv` | Daily weather rows used (filtered to fields/years in scope) |
| `crop_history.csv` | CDL class shares by field-year |
| `soil_source_comparison.csv` | Per-field paired SSURGO vs SoilGrids scores and properties |
| `field_boundaries.geojson` | EPSG:4326 boundaries joined with reference-year scores |
| `grower_summary.json` | KPIs, weather by year, crop counts, soil sources, top scouting fields, metric definitions, coverage, notes, warnings |
| `manifest.json` | `generated_at`, grower/reference year, hashed inputs/outputs (SHA-256, bytes), settings, coverage, warnings, environment versions |

## Warnings vs errors

Errors stop the run with exit code 2: unknown grower/farm, unreadable boundary, missing
required weather/CDL columns, no grower/farm data.

Warnings are printed, written to `grower_summary.json`, and recorded in `manifest.json`:

- weather rows missing for boundary fields, extra field ids, unparseable dates;
- missing CDL tables or fields;
- no SSURGO rows / no SoilGrids stats / missing provenance;
- missing Sentinel manifests or rasters, scenes with <50 % valid pixels;
- reference-year NDVI coverage below field count;
- no soil source at all for a field.

## Deliberate non-inputs

- No lab soil tests, management records, planting dates, hybrids, or yield data.
- No 2024–2025 CDL labels; weather years beyond 2023 are climate context only.
- No daily or interpolated NDVI.
- No fabricated SSURGO attributes for fields missing from the official NRCS package/GeoPackage.
