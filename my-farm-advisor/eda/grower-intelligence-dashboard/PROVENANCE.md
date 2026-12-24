# Grower Intelligence Dashboard Provenance

This file records where the subskill's data, defaults, and methods come from and what
is intentionally not part of it. It documents a repo-local analysis package; it does
not vendor any external skill.

## Origin

- Created as the final-project deliverable for the Row Crop Intelligence Data Dashboard
  inside the My Farm Advisor skill catalog.
- Subskill path: `my-farm-advisor/eda/grower-intelligence-dashboard/`; frontmatter name
  `grower-intelligence-dashboard`.
- The analysis consumes a runtime already built by the My Farm Advisor data pipeline.
  It does not download boundaries, soil, weather, CDL, or imagery itself except for the
  optional SSURGO county-package helper described below.

## Input provenance

- **Field boundaries** — USDA Common Spatial Boundaries polygons selected by county, as
  built in the runtime (`field_boundaries.geojson`, EPSG:4326, properties include
  `field_id`, `area_ha_est`, `crop`). For the demo runtime: `ia-grower` /
  `iowa-demo-farm`, 10 fields, Kossuth County, Iowa, 6,409.2 acres (2,593.8 ha).
- **SSURGO (primary soil source)** — USDA NRCS Soil Survey Geographic Database for
  Kossuth County, Iowa, survey area `IA109` (2015 publication / 2017 Iowa Geodata
  mirror), ingested from the official county SSURGO distribution package
  `soils_SSURGO_55.zip` published through Iowa Geodata (`iowageodata2.s3.us-east-2.amazonaws.com/geoscientificInformation/surficial/soils/Soils_SSURGO/soils_SSURGO_55.zip`).
  - The canonical USDA Soil Data Access host timed out in the build environment; this
    alternate official route was approved and used. `scripts/ingest_ssurgo_county.py`
    documents the route, extracts shapefile sidecars plus component/chorizon/mapunit
    tables, overlays map-unit polygons on field boundaries in EPSG:5070, and stores
    `area_share` so field-level topsoil averages are weighted by mapped area.
  - Horizon rows are 0–30 cm truncated; weights are
    `thickness × comppct_r / 100 × area_share`; major components are preferred with a
    highest-percentage fallback if no major component is flagged. Missing attributes are
    left empty, never fabricated.
  - Runtime outputs: farm `derived/tables/*_full_ssurgo.csv`, `*_ssurgo_summary.csv`,
    `*_fields_soil.csv`, `*_ssurgo_mapunit_composition.csv`, and
    `manifests/ssurgo_provenance.json` (survey area, package SHA-256, vintage, notes).
- **SoilGrids 250 m (second source / fallback)** — ISRIC SoilGrids 250 m zonal statistics
  per field (`shared/soilgrids/tables/soilgrids_field_stats.parquet`), bands `soc`,
  `phh2o`, `cec`, `clay`, `sand`, `silt`, `bdod`, `nitrogen` at depths `0-5cm`,
  `5-15cm`, `15-30cm`. Physical units come from the runtime pipeline's scale factors
  (e.g. `soc` hg/cdm3, `phh2o` pH, `cec` cmol(+)/kg, texture %). Depth-weighted to
  0–30 cm; organic matter is converted as `om_pct = soc / 10 × 1.724` (documented as
  directional evidence). Provenance is in `manifests/soilgrids_provenance.json`.
- **NDVI** — Sentinel-2 L2A surface reflectance from the Planetary Computer STAC API,
  clipped to field boundaries and reduced to NDVI by the upstream pipeline with the
  `BOA_ADD_OFFSET` fix for processing baseline 04.00+. Scene selection is the monthly
  least-cloudy scene at ≤20 % cloud cover, capped at nine scenes per year. The dashboard
  samples NDVI rasters inside field polygons (or, with `--no-pixels`, uses manifest
  per-scene statistics). In this runtime all 10 fields have 2023 scenes; `ia-r3` also
  has 2021 and 2022.
- **Weather** — NASA POWER daily point series per field grid cell (`T2M_MAX`, `T2M_MIN`,
  `PRECTOTCORR`, etc.). Season window is April 1 – October 31. Neighbouring fields can
  share grid cells; weather is year context, not a field ranking.
- **CDL** — USDA NASS Cropland Data Layer per-year class shares built by the runtime
  pipeline. The pipeline's external-data cutoff caps usable crop labels at 2023; the
  dashboard does not extend it.

## Method provenance

- **Season window** — April 1 – October 31 for totals, shared with the sibling
  `field-eda` and `field-season-storyline` subskills.
- **GDD** — base 10 °C, both extremes capped at 30 °C, mean method:
  `max(0, (min(TMAX,30) + min(TMIN,30))/2 − 10)`. Heat day = TMAX ≥ 32 °C; dry day =
  precipitation < 1 mm; longest dry run is June–August.
- **NDVI Variability Rating** — `100 × (1 − mean(p90 − p10) / 0.35)` over valid
  June–September scenes with ≥50 % valid pixels; higher = more uniform.
- **Crop Stress Indicator** — weighted mean of NDVI shortfall from 0.85 (0.60), heat
  days above 20 (0.25), and dry run above 7 days (0.15); available components
  renormalize; weights tuned as a screening index, not an agronomic standard.
- **Soil Health Score** — weighted mean of organic matter (30 %), pH suitability in the
  6–7 optimum band (25 %), drainage class score (20 %), AWC (15 %), and CEC (10 %).
  Missing sub-scores are dropped and weights renormalized. SoilGrids fallback therefore
  uses only organic matter, pH, and CEC.
- **Scouting Priority Score** — `0.45 × Crop Stress + 0.30 × (100 − Variability) +
  0.25 × (100 − Soil Health)`. Decision-support ranking, not a prescription.
- **Palette** — Okabe–Ito colorblind-safe palette for categorical colors; continuous
  metrics use bounded Plotly scales.
- **Captions/text** — deterministic Streamlit text and computed captions; no language
  model runs inside the dashboard.

## Explicit non-sources

- No lab soil tests, management records, planting dates, hybrids, or yield data.
- No vendored or copied Superior Byte Works skill content.
- No generated runtime tables or downloaded bundles are committed with this package.
- Reviewed static gallery images are committed only under `examples/**/output/` per the
  repository asset policy.

## Change rules

- Keep score formulas and thresholds in `src/grower_dashboard/metrics.py`; the app,
  pipeline, summary metric definitions, and tests must read the same constants.
- A change to a figure renderer re-triggers review of every gallery figure; record the
  verdict in the commit message and in [`references/figure-specs.md`](references/figure-specs.md).
- If an input column, source, or unit assumption changes, update
  [`references/data-contract.md`](references/data-contract.md) in the same change.
- Never silently change soil source priority or fallback labels; the dashboard must keep
  per-field `soil_source` and `soil_source_label` visible.
