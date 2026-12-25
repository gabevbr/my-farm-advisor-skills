# Grower Intelligence Dashboard

**Integrated Field Intelligence & Scouting Priority** — a grower-level Row Crop
Intelligence Data Dashboard built from the My Farm Advisor runtime.

The demo runtime carries three grower/farm portfolios, 10 fields each (30 fields total):

| Grower | Farm | Location | Fields | 2023 Sentinel-2 scenes |
| --- | --- | --- | --- | --- |
| `ia-grower` | `iowa-demo-farm` | Kossuth County, Iowa | `ia-r1`–`ia-r10` | 99 (plus 2021–2022 on `ia-r3`) |
| `il-grower` | `illinois-demo-farm` | Iroquois County, Illinois | `il-r1`–`il-r10` | 76 |
| `ne-grower` | `nebraska-demo-farm` | York County, Nebraska | `ne-r1`–`ne-r10` | 80 |

For the selected grower the dashboard loads every field under that grower, joins field
boundaries, SSURGO and SoilGrids soil evidence, Sentinel-2 NDVI, NASA POWER weather, and
CDL crop history, scores each field with deterministic formulas, and serves the result as
a Streamlit + Plotly application. The sidebar switches between growers, farm scope, and
reference year.

## Skill at a glance

- **Name:** `grower-intelligence-dashboard`, a subskill of `my-farm-advisor`
- **Lives in:** `my-farm-advisor/eda/grower-intelligence-dashboard/`
- **CLI:** `run_grower_dashboard.py` (thin wrapper around `src/grower_dashboard/cli.py`)
- **App:** `app.py` (Streamlit + Plotly)
- **Writes to:**
  `${DATA_PIPELINE_DATA_ROOT}/data-pipeline/growers/<grower>/derived/dashboards/<grower>_intelligence/`
- **Dependencies:** [`requirements.txt`](requirements.txt)
- **Documentation:** [`DASHBOARD_INFO.md`](DASHBOARD_INFO.md) is the supplementary
  dashboard writeup; [`PROVENANCE.md`](PROVENANCE.md) records sources and method lineage.
- **Gallery:** [`examples/final-project/`](examples/final-project/README.md) — reviewed
  static renderings of the main figures for all three growers
  (`examples/final-project/output/<grower>/`, 24 PNGs).

## What the dashboard shows

| Tab | Contents |
| --- | --- |
| Overview & map | KPI cards, field map colored by scouting priority / soil health / NDVI / variability / stress / crop, scouting ranking, scouting and NDVI bar charts, correlation heatmap |
| Soil health | pH vs organic matter bubble chart, Soil Health Score composition, SSURGO vs SoilGrids source comparison (dumbbell + property bars), per-field soil table, provenance |
| Weather & climate | Season precipitation and GDD by year, weather summary table, daily precipitation and temperature detail |
| Crops & rotation | CDL rotation heatmap, reference-year crop acreage, rotation summary |
| Field detail | Selected field's storyline (scene NDVI + daily weather), soil profile, field-year metrics, scene observations |
| Scouting & data | Priority table, CSV downloads, metric definitions, coverage, warnings, manifest |

### Metrics

All scores are deterministic functions in
[`src/grower_dashboard/metrics.py`](src/grower_dashboard/metrics.py), clipped to 0–100.

- **Soil Health Score** — weighted mean of organic matter 30 %, pH suitability 25 %,
  drainage 20 %, available water capacity 15 %, CEC 10 %, over the top 0–30 cm profile.
  SSURGO rows are weighted by thickness × component percentage × map-unit area share.
  If SSURGO is missing, SoilGrids 250 m 0–30 cm bands provide the fallback and weights
  renormalize over organic matter, pH, and CEC (no drainage or AWC in SoilGrids bands).
  This is a screening index, not a lab soil health test.
- **Field Variability Rating** — `100 × (1 − mean(p90 − p10) / 0.35)` from valid
  June–September NDVI scenes; higher = more uniform in-field canopy.
- **Crop Stress Indicator** — weighted blend of peak-NDVI shortfall (0.60), heat days
  (0.25), and longest June–August dry run (0.15); higher = more stress.
- **Scouting Priority Score** — `0.45 × Crop Stress + 0.30 × (100 − Variability) +
  0.25 × (100 − Soil Health)`; higher = scout sooner. Decision support, not a
  prescription.
- **Weather** — season window April 1 – October 31; GDD base 10 °C with both TMAX and
  TMIN capped at 30 °C; heat day = TMAX ≥ 32 °C.

## Run

### Prerequisites

A built runtime at `~/my-farm-advisor-runtime` (or `--data-root`) containing the
grower/farm tables, field boundaries, Sentinel-2 NDVI rasters/manifests, and weather/CDL
tables. The runtime virtualenv must include the packages in
[`requirements.txt`](requirements.txt); the current runtime already has them.

### 1. Build the scored runtime tables and manifest

```bash
export DATA_PIPELINE_DATA_ROOT="$HOME/my-farm-advisor-runtime"
P="$HOME/my-farm-advisor-runtime/data-pipeline/.venv/bin/python"

# Fast inspect without writing (any grower):
$P my-farm-advisor/eda/grower-intelligence-dashboard/run_grower_dashboard.py \
    --grower ia-grower --farm iowa-demo-farm --reference-year 2023 --dry-run

# Write tables, GeoJSON boundaries, summary, and manifest for each grower:
for grower in ia-grower il-grower ne-grower; do
  $P my-farm-advisor/eda/grower-intelligence-dashboard/run_grower_dashboard.py \
      --grower "$grower" --reference-year 2023
done
```

Omit `--farm` to include every farm under the grower — the grower-level default.
`--no-pixels` skips raster pixel sampling; `--out DIR` overrides the output directory.
`--reference-year` defaults to the latest year that has both weather and CDL labels.

### 2. Launch the dashboard

```bash
P="$HOME/my-farm-advisor-runtime/data-pipeline/.venv/bin/python"
$P -m streamlit run my-farm-advisor/eda/grower-intelligence-dashboard/app.py
```

Open the printed local URL (default `http://localhost:8501`). The sidebar selects the
runtime root, grower, farm scope, reference year, and field detail; all fields for the
chosen grower are loaded and scored with the same formulas as the CLI.

### Hosted dashboard

The same app is hosted at <https://my-farm-advisor.world-building-advisor.com/>
(Dokploy compose service `my-farm-advisor-dashboard`, deployed from the `final-project`
branch). The container image contains code and dependencies only; on first start it
downloads a minimal runtime snapshot (metadata, derived tables, 255 Sentinel-2 NDVI
rasters, shared SoilGrids stats) from workspace FileX/S3 into `/data`. The snapshot is
built by [`scripts/export_runtime_snapshot.py`](scripts/export_runtime_snapshot.py) and
never committed. See [`deploy/README.md`](deploy/README.md) for the container bundle,
snapshot export/upload commands, and Dokploy configuration.

### 3. Optional: render the static gallery

Needs `kaleido` and Chrome (`$P -m pip install kaleido && $P -m plotly_get_chrome`).

```bash
# Default renders every grower into output/<grower>/ (8 figures each, 24 total).
$P my-farm-advisor/eda/grower-intelligence-dashboard/scripts/render_gallery.py \
    --out my-farm-advisor/eda/grower-intelligence-dashboard/examples/final-project/output
# Optional subset: --grower il-grower --farm illinois-demo-farm --field il-r10
```

The reviewed gallery lives under `examples/final-project/output/<grower>/`; the final
project report (`reports/final-project-intelligence-dashboard/`) embeds all 24 figures.

## Runtime locations

Inputs are read from the built runtime (`${DATA_PIPELINE_DATA_ROOT}/data-pipeline/`):

- `growers/<grower>/farms/<farm>/boundary/field_boundaries.geojson`
- `growers/<grower>/farms/<farm>/manifests/field-inventory.csv`,
  `ssurgo_provenance.json`, `soilgrids_provenance.json`
- `growers/<grower>/farms/<farm>/derived/tables/` — weather, CDL, and
  `*_full_ssurgo.csv` soil tables
- `shared/soilgrids/tables/soilgrids_field_stats.parquet`
- `growers/<grower>/farms/<farm>/fields/<field_slug>/satellite/sentinel/manifest.json`
  and the NDVI rasters it references

Outputs are written per grower to:

```text
${DATA_PIPELINE_DATA_ROOT}/data-pipeline/growers/<grower>/derived/dashboards/<grower>_intelligence/
├── field_intelligence.csv          # one row per field, reference year
├── soil_source_comparison.csv      # SSURGO vs SoilGrids per field
├── field_year_metrics.csv          # field x year scores and weather
├── ndvi_scenes.csv                 # per-scene NDVI statistics
├── weather_daily.csv               # daily weather rows used
├── crop_history.csv                # CDL class shares by field-year
├── field_boundaries.geojson        # EPSG:4326 boundaries joined with scores
├── grower_summary.json             # KPIs, coverage, metric definitions, notes
└── manifest.json                   # hashed inputs/outputs, warnings, versions
```

The dashboard's "Scouting & data" tab also reads the last written `manifest.json` for
transparency. The dashboard itself does not need the CLI to have been run first; it
computes the same dataset in memory when launched.

## Data sources and honesty

- **SSURGO** — official NRCS soil survey data. In the build environment the USDA Soil
  Data Access host timed out, so `scripts/ingest_ssurgo_county.py` builds the canonical
  `area_share`-weighted field tables from official NRCS distributions instead: the
  Kossuth County (`IA109`, 2015 publication / 2017 Iowa Geodata mirror) county package
  for Iowa, and the official state SQLite SSURGO GeoPackages for Iroquois County,
  Illinois (`IL075`) and York County, Nebraska (`NE185`, 2026-10-01 publication). This is
  documented in [`PROVENANCE.md`](PROVENANCE.md) and each farm's
  `ssurgo_provenance.json`.
- **SoilGrids 250 m** — ISRIC bands `soc`, `phh2o`, `cec`, `clay`, `sand`, `silt`,
  `bdod`, `nitrogen` over 0–5 / 5–15 / 15–30 cm, depth-weighted to 0–30 cm; organic
  matter is `soc (hg/cdm3) / 10 × 1.724`. It is a second source and fallback, not a
  replacement for SSURGO. Where both exist, the app labels the primary source and shows
  the agreement gap rather than ranking by SoilGrids.
- **Sentinel-2 L2A NDVI** — monthly least-cloudy scene at ≤20 % cloud cover, clipped
  inside field boundaries, BOA offset applied upstream. Missing scenes stay missing;
  NDVI is never interpolated to daily values.
- **NASA POWER weather** — daily TMAX/TMIN/precipitation at field grid cells. Several
  fields can share a grid cell; weather is shown as year context, not a field ranking.
- **USDA CDL** — crop class labels capped at 2023 by the project data cutoff. 2024–2025
  weather has no crop/NDVI join here.

## Limits

- Scores are relative screening tools tuned for a 10-field-per-grower demo portfolio and
  descriptive comparison, not agronomic prescriptions or lab results. Compare fields
  within a grower; a score is not calibrated across states or soil regions.
- Soil Health Scores for the Iowa farm cluster tightly (83.6–86.0 SSURGO) because all 10
  fields have poorly drained dominant SSURGO classes and similar high organic matter.
  Differences of one or two points are not meaningful by themselves. The Illinois farm
  has a wider SSURGO range (67.3–82.4) driven by a sandier `il-r3`; the Nebraska farm has
  its own range documented in [`DASHBOARD_INFO.md`](DASHBOARD_INFO.md).
- SoilGrids scores run systematically higher than SSURGO (Iowa mean +11.6 pts) because
  they lack drainage/AWC sub-scores and model organic matter lower; treat the pair as a
  cross-check, not a truth hierarchy.
- Weather values differ slightly between field grid cells but are not a field-level
  performance signal.
- Only `ia-r3` has 2021–2022 NDVI in this runtime; all other fields (including all 20
  Illinois and Nebraska fields) have 2023 Sentinel-2 scenes only.
