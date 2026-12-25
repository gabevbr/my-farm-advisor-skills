# Supplementary Dashboard Information

**Project:** Row Crop Intelligence Data Dashboard — Integrated Field Intelligence & Scouting Priority
**Skill:** `my-farm-advisor/eda/grower-intelligence-dashboard/`
**Demo runtime:** three grower/farm portfolios of 10 fields each (30 fields total) —
`ia-grower` / `iowa-demo-farm` (Kossuth County, Iowa), `il-grower` /
`illinois-demo-farm` (Iroquois County, Illinois), and `ne-grower` / `nebraska-demo-farm`
(York County, Nebraska)
**Reference year:** 2023

This document is the written companion to the runnable Streamlit + Plotly dashboard. It
covers the project overview, the datasets and their provenance, how the dashboard is
organized and how to run it, the analytical interpretation of the current demo run, and
the AI-usage record required by the final-project brief.

---

## 1. Project overview

### Purpose

The Row Crop Intelligence Data Dashboard turns the My Farm Advisor runtime built during
Assignments 1–3 into one grower-level decision-support product. A grower does not farm
one field or one dataset in isolation; they need to look across all their fields and see
where to scout first, which fields are behaving differently, what the soil resource says,
and how the season's weather and rotation context shape the picture.

The dashboard answers one integrated question:

> **Across all of this grower's fields, which fields deserve attention first, and why?**

It does this by joining five field-level layers into one scored table and one visual
experience:

1. Field boundaries and area (USDA Common Spatial Boundaries);
2. Soil evidence from **SSURGO** (primary) and **SoilGrids 250 m** (second source and
   fallback);
3. Sentinel-2 NDVI scene statistics (canopy greenness and in-field variability);
4. NASA POWER daily weather (season precipitation, growing degree days, heat, dry runs);
5. USDA CDL crop history (current crop, rotation sequence, diversity).

### Assignment integration

| Earlier assignment | Contribution carried into the dashboard |
| --- | --- |
| Assignment 1 — farm data rebuild | Canonical runtime layout, field boundaries, weather, imagery and provenance records |
| Assignment 2 — field EDA | Grower/field comparison framing, rotation composition, weather climatology, field-level statistics |
| Assignment 3 — field-season storyline | Sentinel NDVI scene handling, daily weather alignment, season window, honest missing-data conventions |
| Final project adds | Integrated scoring (`metrics.py`), soil-source comparison, scouting ranking, interactive Streamlit app, reproducible CLI/manifest |

### Scope

- **Growers and farms (30 fields total):**
  - `ia-grower` → `iowa-demo-farm`: 10 fields, 6,409.2 acres / 2,593.8 ha, Kossuth
    County, Iowa (FIPS 19109).
  - `il-grower` → `illinois-demo-farm`: 10 fields, 6,444.4 acres / 2,607.8 ha, Iroquois
    County, Illinois (FIPS 17075).
  - `ne-grower` → `nebraska-demo-farm`: 10 fields (`ne-r1`–`ne-r10`), 5,019.8 acres /
    2,031.5 ha, York County, Nebraska (FIPS 31185).
- **Location:** the three counties above, each with surrounding county context on the
  basemap.
- **Reference year:** 2023 (latest year with both CDL crop labels and Sentinel NDVI in
  the runtime).
- **Analysis years:** 2021–2023 for field-year metrics where NDVI exists; weather tables
  span 2021–2025 for climate context, with 2024–2025 having no crop/NDVI join because
  the project data cutoff caps CDL at 2023.
- **Multi-year NDVI coverage:** `ia-r3` carries 2021–2023; the other 29 fields have
  2023 Sentinel-2 scenes only in this runtime (no 2021–2022 backfill for Illinois or
  Nebraska).

---

## 2. Dataset description

### 2.1 Field boundaries

USDA Common Spatial Boundaries polygons stored in the runtime under
`growers/<grower>/farms/<farm>/boundary/field_boundaries.geojson` (EPSG:4326) for
`ia-grower` / `iowa-demo-farm`, `il-grower` / `illinois-demo-farm`, and `ne-grower` /
`nebraska-demo-farm`. Properties include `field_id`, estimated area, crop, and
`state_fips` / `county_fips`, plus boundary source metadata. The dashboard computes
acres/hectares, centroid latitude/longitude for map labels, and joins every other layer
by string `field_id`.

### 2.2 Soil — SSURGO (primary)

- **Source:** USDA NRCS Soil Survey Geographic Database, official distributions for
  three survey areas:
  - Iowa — Kossuth County, `IA109` (2015 publication; 2017 Iowa Geodata mirror).
  - Illinois — Iroquois County, `IL075` (NRCS `SQLite SSURGO (Geopackages)` state file,
    2026-10-01 publication).
  - Nebraska — York County, `NE185` (NRCS `SQLite SSURGO (Geopackages)` state file,
    2026-10-01 publication).
- **Ingest route:** the canonical USDA Soil Data Access host timed out in the build
  environment, so `scripts/ingest_ssurgo_county.py` builds the canonical tables from
  official NRCS distributions instead. Iowa uses the approved official county package
  (`soils_SSURGO_55.zip`, published through Iowa Geodata); Illinois and Nebraska use
  the official NRCS state SQLite SSURGO GeoPackages from the NRCS Box
  `SQLite SSURGO (Geopackages)` folder (linked from the official NRCS SSURGO data
  page). Each route is recorded in the farm manifest
  `manifests/ssurgo_provenance.json` (survey area, source format, package/GeoPackage
  SHA-256, vintage, method notes).
- **Method:** map-unit polygons are overlaid on field boundaries in EPSG:5070; each
  map unit gets an `area_share` of the field. Topsoil horizons (0–30 cm) are weighted by
  thickness × component percentage × map-unit `area_share`. Missing attributes stay
  empty; nothing is fabricated.
- **What it supplies:** dominant soil name, drainage class, organic matter (%), pH,
  available water capacity (AWC, in/in), CEC, texture fractions (clay/sand/silt), bulk
  density, and the component subscores behind the Soil Health Score.
- **Coverage:** 30 of 30 fields (primary source label `SSURGO (primary)`).
- **Resulting ranges:**
  - Iowa: topsoil pH 6.75–7.10, organic matter 5.93–7.97 %, all 10 fields *Poorly
    drained*.
  - Illinois: topsoil pH 6.28–6.75, organic matter 3.41–5.04 %, 9 *Poorly drained* and 1
    *Somewhat poorly drained* (`il-r9`); dominant map units include Bryce, Milford,
    Gilford, Selma, and La Hogue series.
  - Nebraska: topsoil pH 5.85–6.34, organic matter 2.01–2.75 %, all 10 fields *Well
    drained* and dominated by Hastings silt loam (0–1 % and 1–3 % slopes), with AWC
    0.21–0.23 in/in.

### 2.3 Soil — SoilGrids 250 m (second source and fallback)

- **Source:** ISRIC SoilGrids 250 m zonal statistics per field stored at
  `shared/soilgrids/tables/soilgrids_field_stats.parquet` (810 rows = 30 fields × 9
  bands × 3 depths), with per-farm provenance in `manifests/soilgrids_provenance.json`.
- **Bands:** `soc`, `phh2o`, `cec`, `clay`, `sand`, `silt`, `bdod`, `nitrogen` at
  depths `0-5cm`, `5-15cm`, `15-30cm`. Values are converted from the provider's integer
  scaling to physical units by the upstream pipeline.
- **Depth weighting:** 0–5, 5–15, and 15–30 cm bands are thickness-weighted to a 0–30 cm
  topsoil value.
- **Organic matter conversion:** `om_pct = soc (hg/cdm3) / 10 × 1.724`. This is a
  directional cross-check, documented in the code and provenance, not a laboratory
  equivalent.
- **Role:** shown as a second source for every field where a paired value exists and
  used as the scoring fallback when SSURGO is unavailable. Because SoilGrids does not
  provide drainage class or AWC, a SoilGrids-based score renormalizes the Soil Health
  Score weights over organic matter, pH, and CEC only. The dashboard labels the primary
  source per field and never silently substitutes one for the other.

### 2.4 Sentinel-2 NDVI

- **Source:** Sentinel-2 L2A surface reflectance via the Planetary Computer STAC API,
  clipped to field boundaries and reduced to NDVI by the upstream runtime pipeline.
  The ESA `BOA_ADD_OFFSET` correction for processing baseline ≥ 04.00 is applied
  upstream.
- **Scene rule:** per growing-season month (March–November), the least-cloudy scene at
  ≤20 % scene cloud cover, capped at nine scenes per year. This is a monthly-best scene
  series, **not** a daily interpolated signal.
- **Dashboard use:** per-scene mean NDVI, valid pixel share, and p10/p90 spread inside
  the field polygon are computed from the rasters (or manifest statistics with
  `--no-pixels`). Valid scenes need ≥50 % valid pixels for variability scoring.
  Missing scenes remain missing.
- **Coverage:** 2023 has all 30 fields — 99 scenes for Iowa (`ia-r1` 5, `ia-r2` 4,
  9 each for the rest), 76 for Illinois (7–8 scenes per field), and 80 for Nebraska
  (7–9 scenes per field). `ia-r3` also has 2021 (10 scenes with a June–July gap) and
  2022. Illinois and Nebraska have no 2021–2022 scenes in this runtime.

### 2.5 NASA POWER weather

- **Source:** NASA POWER daily point series at each field's grid cell
  (`T2M_MAX`, `T2M_MIN`, `PRECTOTCORR`, plus supporting variables), stored in the
  runtime farm weather table.
- **Season convention:** April 1 – October 31 for seasonal precipitation, GDD, heat
  days, and dry-run metrics.
- **GDD:** base 10 °C, both TMAX and TMIN capped at 30 °C, mean method
  `max(0, (min(TMAX,30) + min(TMIN,30))/2 − 10)`.
- **Heat day:** TMAX ≥ 32 °C. **Dry day:** precipitation < 1 mm; longest dry run is
  counted over June–August.
- **Caveat:** several fields share a NASA POWER grid cell, so weather is year context,
  not a field-level performance ranking.

### 2.6 USDA CDL crop history

- **Source:** USDA NASS Cropland Data Layer class shares per field-year built by the
  runtime pipeline; the project's external-data cutoff caps usable crop labels at 2023.
- **Use:** dominant crop in the reference year, crop purity, five-year rotation sequence
  (2019–2023), rotation diversity, and corn/soybean year counts.

### 2.7 Runtime data locations (not committed)

All operational inputs and generated dashboard outputs live outside Git in the runtime
under `${DATA_PIPELINE_DATA_ROOT}`:

```text
${DATA_PIPELINE_DATA_ROOT}/data-pipeline/
├── growers/<grower>/farms/<farm>/
│   ├── boundary/field_boundaries.geojson
│   ├── manifests/field-inventory.csv, ssurgo_provenance.json, soilgrids_provenance.json
│   ├── derived/tables/*_weather_*.csv, *_<year>_cdl.csv, *_full_ssurgo.csv, ...
│   └── fields/<field>/satellite/sentinel/manifest.json + NDVI rasters
├── shared/soilgrids/tables/soilgrids_field_stats.parquet
└── growers/<grower>/derived/dashboards/<grower>_intelligence/   # dashboard outputs
```

The three demo growers are `ia-grower` (`iowa-demo-farm`), `il-grower`
(`illinois-demo-farm`), and `ne-grower` (`nebraska-demo-farm`).

Generated outputs written by the CLI:

```text
field_intelligence.csv          # one row per field, reference year + derived scores
field_year_metrics.csv          # field × year metrics and weather
ndvi_scenes.csv                 # per-scene NDVI statistics
weather_daily.csv               # daily weather rows used
crop_history.csv                # CDL class shares by field-year
soil_source_comparison.csv      # SSURGO vs SoilGrids per field
field_boundaries.geojson        # EPSG:4326 boundaries joined with scores
grower_summary.json             # KPIs, coverage, metric definitions, notes, warnings
manifest.json                   # hashed inputs/outputs, versions, warnings
```

---

## 3. Dashboard explanation

### 3.1 Technology and structure

- **App:** `app.py` — Streamlit + Plotly, run with
  `python -m streamlit run my-farm-advisor/eda/grower-intelligence-dashboard/app.py`.
- **CLI:** `run_grower_dashboard.py` (thin wrapper) → `src/grower_dashboard/cli.py`,
  builds the same dataset as the app and writes the runtime tables, summary, and
  manifest.
- **Library:** `src/grower_dashboard/`
  - `loaders.py` — runtime resolution, boundary/weather/CDL/soil/provenance loading.
  - `ndvi.py` — Sentinel raster sampling inside field polygons.
  - `metrics.py` — deterministic scoring formulas and shared constants.
  - `pipeline.py` — assembled dashboard dataset, soil source priority/cross-check,
    runtime writers.
  - `charts.py` — pure data → Plotly figure builders (offline-testable).
  - `manifest.py` — input/output hashing and environment record.
- **Dependencies:** `requirements.txt` (`streamlit`, `plotly`, `pandas`, `numpy`,
  `geopandas`, `rasterio`, `pyarrow`; optional `kaleido` + Chrome for static gallery
  export and `access-parser` for the SSURGO county-package ingest).

### 3.2 Controls

The sidebar lets the user choose the runtime root, grower, farm scope (all farms under
the grower by default), reference year, and a field for the detail tab. Changing a
control recomputes the same deterministic dataset and every figure/table without
network access.

### 3.3 Tabs and visualizations

| Tab | What the user sees | Required category covered |
| --- | --- | --- |
| **Overview & map** | KPI cards; interactive field map colored by scouting priority, soil health, peak NDVI, variability, crop stress, or crop; scouting ranking bars; peak-NDVI-by-field bars; correlation heatmap | KPI summary, exploratory charts, geospatial map |
| **Soil health** | pH vs organic matter bubble chart sized by acres and colored by Soil Health Score; Soil Health Score composition; SSURGO-vs-SoilGrids dumbbell comparison and pH/organic-matter property comparison; per-field soil table; source provenance | Soil health / field-intelligence metric |
| **Weather & climate** | Season precipitation and GDD by year with the selected year highlighted; weather summary table; daily precipitation/temperature detail for the chosen field-year | Weather / climate visualization |
| **Crops & rotation** | 2019–2023 CDL rotation heatmap; reference-year crop acreage; rotation summary | Integrated field-level data |
| **Field detail** | Selected field's season storyline (NDVI scenes with gap-break + daily precipitation); soil profile; field-year metrics; scene table | Integrated field-level data |
| **Scouting & data** | Full scouting-priority table with rank/status badges, CSV downloads, metric definitions, coverage counts, warnings, and last manifest | Transparency and reproducibility |

### 3.4 Metric definitions

All formulas live in `src/grower_dashboard/metrics.py` and are exported into
`grower_summary.json`; scores are clipped to 0–100.

- **Soil Health Score** = 0.30 × organic matter score + 0.25 × pH suitability (optimum
  6.0–7.0 band) + 0.20 × drainage score + 0.15 × AWC score + 0.10 × CEC score, over the
  top 0–30 cm profile. Missing sub-scores are dropped and weights renormalized.
  SSURGO is primary; SoilGrids fallback uses only organic matter, pH, and CEC.
- **Field Variability Rating** = `100 × (1 − mean(p90 − p10) / 0.35)` over valid
  June–September NDVI scenes. Higher = more uniform canopy.
- **Crop Stress Indicator** = weighted blend of peak-NDVI shortfall from 0.85 (0.60),
  heat days above 20 (0.25), and longest June–August dry run above 7 days (0.15).
  Higher = more stress.
- **Scouting Priority Score** = `0.45 × Crop Stress + 0.30 × (100 − Variability) +
  0.25 × (100 − Soil Health)`. Higher = scout sooner. This is decision support, not a
  prescription.

### 3.5 Interpretation shown in the app

The Overview tab prints a short, computed interpretation note that names the top
scouting fields and explains the soil source gap. Each table and chart carries units,
direction (higher = better/worse), and hover detail; the Scouting & data tab repeats
the caveats and provenance so a reader can audit any number without the repository.

### 3.6 How to run

```bash
export DATA_PIPELINE_DATA_ROOT="$HOME/my-farm-advisor-runtime"
P="$HOME/my-farm-advisor-runtime/data-pipeline/.venv/bin/python"

# Rebuild the scored tables + manifest from the runtime (one grower or all three)
$P my-farm-advisor/eda/grower-intelligence-dashboard/run_grower_dashboard.py \
    --grower ia-grower --farm iowa-demo-farm --reference-year 2023
for grower in il-grower ne-grower; do
  $P my-farm-advisor/eda/grower-intelligence-dashboard/run_grower_dashboard.py \
      --grower "$grower" --reference-year 2023
done

# Launch the interactive dashboard (sidebar switches grower, farm, year, field)
$P -m streamlit run my-farm-advisor/eda/grower-intelligence-dashboard/app.py
```

**Hosted access:** the same app is deployed at
<https://my-farm-advisor.world-building-advisor.com/> via the container bundle in
[`deploy/`](deploy/README.md) (Dokploy compose service `my-farm-advisor-dashboard`). The
image carries code and dependencies only; on first start it downloads the minimal runtime
snapshot (metadata, derived tables, NDVI rasters, shared SoilGrids table) from workspace
FileX/S3 into `/data`. The snapshot is produced by
`scripts/export_runtime_snapshot.py`, kept outside Git, and contains all three growers
(30 fields) so the sidebar works identically to the local run.

Optional static figure export is documented in
[`examples/final-project/README.md`](examples/final-project/README.md); the reviewed
gallery is committed under `examples/final-project/output/<grower>/` (eight figures per
grower, 24 PNGs across Iowa, Illinois, and Nebraska). The final report PDF under
`reports/final-project-intelligence-dashboard/` embeds all 24 figures and the
three-grower findings.

### 3.7 Verified demo run snapshots

Each grower has its own `growers/<grower>/derived/dashboards/<grower>_intelligence/`
run. All three reference runs record 10 fields, 8 output files plus manifest/summary,
and 0 warnings:

| Grower | Reference run | 2023 NDVI scenes | Hashed inputs | 2023 KPI summary |
| --- | --- | --- | --- | --- |
| `ia-grower` | Iowa | 99 (plus 2021–2022 on `ia-r3`) | 122 | precip 509.24 mm, GDD 1,869.25, peak NDVI 0.890, Soil Health 85.26, Variability 52.94, Crop Stress 19.78, Scouting 26.70 |
| `il-grower` | Illinois | 76 | 99 | precip 544.68 mm, GDD 1,893.49, peak NDVI 0.862, Soil Health 79.50, Variability 70.72, Crop Stress 10.02, Scouting 18.42 |
| `ne-grower` | Nebraska | 80 | 103 | precip 381.99 mm, GDD 2,175.12, peak NDVI 0.870, Soil Health 82.79, Variability 39.08, Crop Stress 30.92, Scouting 36.49 |

The hosted deployment at <https://my-farm-advisor.world-building-advisor.com/> was
verified after Dokploy built the image from this branch: the container log shows the
43.2 MB runtime snapshot downloaded, extracted, and Streamlit started in 5.5 s; the
`/_stcore/health` endpoint returns `200 ok`; and a headless-browser render of `/` shows
the connected app with the title, Iowa Grower header, 10 fields, 0 warnings, and the
KPI cards. The same 43 MB snapshot was extracted locally and passed the three-grower
pipeline check with 0 warnings before upload.

All 30 fields score from `SSURGO (primary)` with SoilGrids 250 m present as the second
source/cross-check. The app loads all three growers from the sidebar and produces the
same 13 Plotly figures and 6 tabs for each selection.

---

## 4. Analytical interpretation

### 4.1 Iowa (`ia-grower` / `iowa-demo-farm`)

**Scouting priority ranking**

| Rank | Field | Crop | Acres | Peak NDVI | Variability | Crop Stress | Soil Health | Scouting Priority |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | ia-r2 | Corn | 731.3 | 0.79 | 46.31 | 30.67 | 85.18 | 33.61 |
| 2 | ia-r5 | Soybeans | 604.1 | 0.93 | 36.28 | 17.62 | 83.65 | 31.13 |
| 3 | ia-r9 | Soybeans | 565.9 | 0.88 | 39.42 | 20.60 | 85.64 | 31.03 |
| 4 | ia-r6 | Soybeans | 595.7 | 0.88 | 38.93 | 17.62 | 85.61 | 29.85 |
| 5 | ia-r3 | Soybeans | 661.9 | 0.89 | 49.47 | 20.60 | 85.65 | 28.02 |
| 6 | ia-r10 | Soybeans | 554.3 | 0.89 | 56.39 | 20.60 | 86.00 | 25.85 |
| 7 | ia-r4 | Corn | 648.1 | 0.90 | 53.33 | 17.62 | 84.63 | 25.77 |
| 8 | ia-r1 | Soybeans | 873.0 | 0.93 | 61.06 | 17.62 | 85.44 | 23.25 |
| 9 | ia-r7 | Soybeans | 595.3 | 0.89 | 63.03 | 17.26 | 84.89 | 22.63 |
| 10 | ia-r8 | Corn | 579.6 | 0.92 | 85.14 | 17.62 | 85.95 | 15.90 |

`ia-r2` ranks first because it combines the lowest peak NDVI (0.79, dated 2023-08-22)
with the highest Crop Stress Indicator (30.67) and moderate in-field variability (46.31).
`ia-r5` ranks second mainly because of high within-field variability (36.28) and lower
Soil Health (83.65), even though its peak NDVI is strong (0.93). `ia-r8` is comfortably
last: high peak NDVI (0.92), the most uniform canopy of the ten fields (85.14), and no
severe stress signal. The ranking is a triage ordering for the next scouting pass, not a
yield prediction.

**Soil intelligence and the SSURGO vs SoilGrids gap**

- All 10 fields are scored from **SSURGO (primary)**. Dominant drainage is *Poorly
  drained* everywhere, topsoil pH is 6.75–7.10, and organic matter is 5.93–7.97 %.
  Because the profile properties are so similar, the SSURGO Soil Health Score spans a
  narrow 83.65–86.00 band; differences of 1–2 points are within the noise of a
  screening index and should not be read as strong field rankings.
- **SoilGrids 250 m scores run systematically higher** (92.74–98.63, mean gap +11.6
  points, field gaps +7.1 to +14.3). This is a method/source gap, not evidence that one
  field's soil is better: SoilGrids lacks drainage and AWC sub-scores (so weights
  renormalize onto OM/pH/CEC), models organic matter lower (4.53–5.82 % vs 5.93–7.97 %
  for SSURGO), and has slightly higher pH on most fields. SoilGrids is therefore a
  sanity check on relative patterns, not ground truth.
- The map and soil tab label the source per field so the comparison stays explicit. The
  bar chart of Soil Health Score composition shows which subscores drive each field
  (drainage and AWC are the largest SSURGO-specific penalties).

**Weather and climate context**

Weather is a shared NASA POWER grid series, displayed as year context rather than field
ranking. 2023 was warmer than 2021–2022 (1,869 °C-days vs 1,832 and 1,739) and slightly
drier than 2021 (509 mm vs 554 mm; 2022 was driest at 478 mm). 2023 also had 36.1 heat
days and a 12-day longest summer dry run in the grower-wide mean, consistent with the
elevated Crop Stress readings and the scouting ranking. 2024–2025 weather is shown only
for climate context because CDL labels end in 2023.

**Crop rotation**

2019–2023 CDL history shows a near-universal corn–soybean alternation: nine fields
alternate every year and `ia-r4` has one repeated corn year (2020–2021). In the 2023
reference year there are 3 corn fields (1,959 acres) and 7 soybean fields (4,450 acres).
Rotation diversity is therefore nearly identical across the portfolio, so rotation is
context rather than a differentiator in the scoring.

**`ia-r3` multi-year storyline**

`ia-r3` is the only field with complete 2021–2023 NDVI in this runtime:

| Year | Crop | Precip (mm) | GDD | Heat days | Max dry run | Peak NDVI | Variability | Stress | Scouting |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2021 | Soybeans | 559.64 | 1,859.70 | 37 | 11 | 0.886 | 68.97 | 18.45 | 21.20 |
| 2022 | Corn | 455.47 | 1,787.53 | 36 | 11 | 0.882 | 76.74 | 17.62 | 18.49 |
| 2023 | Soybeans | 500.29 | 1,896.28 | 37 | 13 | 0.893 | 49.47 | 20.60 | 28.02 |

Peak greenness stayed stable (0.88–0.89) while in-field variability worsened sharply in
2023 (variability rating fell from 69/77 to 49) and the longest summer dry run reached
13 days. That within-field divergence, not a lower peak, is what moved `ia-r3` up the
2023 scouting order. The 2021 series has a June–July scene gap that the storyline chart
leaves unconnected rather than interpolating.

### 4.2 Illinois (`il-grower` / `illinois-demo-farm`)

**Scouting priority ranking**

| Rank | Field | Crop | Acres | Peak NDVI | Variability | Crop Stress | Soil Health | Scouting Priority |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | il-r10 | Corn | 540.7 | 0.82 | 58.48 | 16.21 | 81.92 | 24.27 |
| 2 | il-r4 | Soybeans | 648.5 | 0.88 | 51.22 | 9.29 | 80.02 | 23.81 |
| 3 | il-r3 | Corn | 680.9 | 0.89 | 68.34 | 6.79 | 67.26 | 20.74 |
| 4 | il-r2 | Corn | 715.1 | 0.82 | 70.96 | 13.77 | 80.91 | 19.68 |
| 5 | il-r1 | Corn | 956.9 | 0.86 | 69.77 | 9.29 | 80.74 | 18.06 |
| 6 | il-r6 | Corn | 603.3 | 0.86 | 72.73 | 10.60 | 81.52 | 17.57 |
| 7 | il-r7 | Corn | 601.5 | 0.86 | 74.02 | 10.60 | 82.39 | 16.97 |
| 8 | il-r5 | Corn | 608.3 | 0.88 | 78.14 | 6.79 | 77.74 | 15.18 |
| 9 | il-r9 | Corn | 541.6 | 0.86 | 79.01 | 9.29 | 81.57 | 15.08 |
| 10 | il-r8 | Soybeans | 547.6 | 0.89 | 84.47 | 7.62 | 80.95 | 12.85 |

`il-r10` ranks first with the lowest peak NDVI (0.82) and highest Crop Stress (16.21)
plus moderate variability (58.48). `il-r4` is second because its within-field
variability is the widest in the Illinois portfolio (rating 51.22) even though its peak
NDVI is good (0.88). `il-r3` is third despite a strong peak NDVI (0.89): its Soil Health
Score (67.26) is by far the lowest, driven by the sandier Gilford fine sandy loam
(13.9 % clay, 62.8 % sand, 3.41 % organic matter, CEC 13.5). `il-r8` is last with a high
peak (0.89), the most uniform canopy (84.47), and moderate soil health.

**Soil intelligence and the SSURGO vs SoilGrids gap**

- All 10 fields score from **SSURGO (primary)**: topsoil pH 6.28–6.75, organic matter
  3.41–5.04 %, AWC 0.14–0.17 in/in, and 9 *Poorly drained* fields plus `il-r9`
  (*Somewhat poorly drained*, La Hogue loam). Dominant map units include Bryce, Milford,
  Gilford, Selma, and La Hogue series. The SSURGO Soil Health Score spans 67.26–82.39;
  `il-r3` stands apart because of its sandy texture and low CEC/OM.
- **SoilGrids 250 m runs higher again** (92.76–96.66, mean gap +15.42 points, field gaps
  +10.37 to +28.20). The widest gap is `il-r3` (+28.20), where SoilGrids smooths the
  texture to 23.6 % clay / 49.9 % sand as well as scoring without drainage/AWC
  sub-components. The direction matches Iowa: treat SoilGrids as a cross-check, not a
  replacement for SSURGO.

**Weather, crops, and context**

- Weather is shared-grid context. Across 2021–2025 the Illinois seasonal precipitation
  means are 812.62, 546.06, 544.68, 631.89, and 582.23 mm; GDD is 1,959.85, 1,865.50,
  1,893.49, 2,018.87, and 1,991.22 °C-days; heat days are 7.7, 17.0, 24.9, 19.3, and
  29.3; longest summer dry runs average 7.0, 10.3, 11.6, 10.2, and 10.4 days. 2023 was
  the driest year in that window with the longest average dry run, yet Crop Stress
  stayed low (mean 10.02) because peak NDVI remained high (mean 0.862) and heat stress
  was moderate.
- 2023 crop mix is 8 corn fields (5,248.3 acres) and 2 soybean fields (1,196.1 acres).
  Nine fields alternate corn and soybean across 2019–2023; `il-r3` is continuous corn
  (rotation diversity 1). Rotation is context here rather than a major score
  differentiator.

### 4.3 Nebraska (`ne-grower` / `nebraska-demo-farm`)

**Scouting priority ranking**

| Rank | Field | Crop | Acres | Peak NDVI | Variability | Crop Stress | Soil Health | Scouting Priority |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | ne-r6 | Corn | 512.7 | 0.86 | 0.00 | 29.29 | 80.84 | 47.97 |
| 2 | ne-r10 | Corn | 455.3 | 0.88 | 10.03 | 29.29 | 82.89 | 44.45 |
| 3 | ne-r2 | Corn | 522.2 | 0.86 | 23.11 | 29.29 | 81.92 | 40.77 |
| 4 | ne-r7 | Soybeans | 503.7 | 0.77 | 45.44 | 43.26 | 82.66 | 40.17 |
| 5 | ne-r1 | Soybeans | 548.0 | 0.89 | 30.38 | 29.29 | 83.25 | 38.25 |
| 6 | ne-r8 | Soybeans | 467.2 | 0.84 | 40.73 | 31.64 | 83.38 | 36.17 |
| 7 | ne-r5 | Soybeans | 514.5 | 0.90 | 49.23 | 29.29 | 83.51 | 32.53 |
| 8 | ne-r9 | Corn | 458.2 | 0.89 | 49.36 | 29.29 | 83.78 | 32.43 |
| 9 | ne-r4 | Soybeans | 518.2 | 0.91 | 65.86 | 29.29 | 82.95 | 27.68 |
| 10 | ne-r3 | Corn | 519.8 | 0.90 | 76.68 | 29.29 | 82.74 | 24.49 |

`ne-r6` ranks first because its within-field NDVI spread is the largest in the portfolio
(June–September p90–p10 spread averages >0.35, so the Variability Rating clips to 0) and its
Soil Health Score is the lowest (80.84); the late-August and early-September scenes
include low-NDVI patches (p10 ≈ 0.17–0.28) in an otherwise valid field footprint, which
is exactly the kind of signal a scouting pass should inspect. `ne-r10` (variability
10.03) and `ne-r2` (variability 23.11) follow on the same combination of low canopy
uniformity and heat-driven Crop Stress (29.29). `ne-r7` is fourth despite moderate
variability (45.44) because its peak NDVI is the lowest (0.77, 2023-09-06), giving it
the portfolio's highest Crop Stress (43.26). `ne-r3` is last with peak NDVI 0.90 and the
most uniform canopy (76.68).

**Soil intelligence and the SSURGO vs SoilGrids gap**

- All 10 fields score from **SSURGO (primary)** and share the same dominant soil series,
  Hastings silt loam (0–1 % and 1–3 % slopes), all *Well drained*. Topsoil pH is
  5.85–6.34 (slightly acidic, below the 6–7 optimum band on most fields), organic
  matter 2.01–2.75 %, AWC 0.21–0.23 in/in, and CEC 21.5–23.1 cmol(+)/kg. Consequently
  the SSURGO Soil Health Score spans only 80.84–83.78; `ne-r6` is lowest mainly from
  lower organic matter (2.01 %) and pH 6.34.
- **SoilGrids 250 m is close on average** (mean gap +1.06 points, range −3.72 to +16.41)
  rather than uniformly higher as in Iowa and Illinois. Nine fields agree within about
  ±4 points, but `ne-r8` diverges by +16.41 because SoilGrids estimates 5.06 % organic
  matter and CEC 24.66 vs SSURGO's 2.67 % and 21.53. This is a good example of why
  SoilGrids remains a cross-check and SSURGO stays primary: source disagreement is
  field-specific.

**Weather, crops, and context**

- This is the hottest and driest of the three demo farms in 2023: shared-grid seasonal
  precipitation 381.99 mm, GDD 2,175.12 °C-days, 59.8 heat days (TMAX ≥ 32 °C), and an
  average 11.0-day longest summer dry run. Across 2021–2025, precipitation means are
  482.87, 402.80, 381.99, 522.97, and 616.79 mm; GDD 2,014.26, 2,085.41, 2,175.12,
  2,138.91, and 2,077.78; heat days 43.8, 65.0, 59.8, 43.4, and 35.0. Heat and dryness
  keep Crop Stress near 29.29 on most fields and push the mean Scouting Priority to
  36.49, the highest of the three growers.
- 2023 has 5 corn fields (2,468.2 acres) and 5 soybean fields (2,551.6 acres).
  `ne-r2`, `ne-r3`, and `ne-r6` are continuous corn (2019–2023, diversity 1);
  `ne-r9`/`ne-r10` have one soybean year; `ne-r1`, `ne-r4`, `ne-r5`, `ne-r7`, `ne-r8`
  alternate corn and soybean.

### 4.4 Reading across the three growers

- Compare fields **within** a grower; do not read the ranking as a cross-state soil or
  yield league table. Each grower has its own climate and soil context: Nebraska is the
  driest/hottest in 2023 (381.99 mm, 59.8 heat days) and has the highest mean Scouting
  Priority (36.49); Iowa sits in the middle (509.24 mm, 36.1 heat days, mean priority
  26.70); Illinois had the most uniform canopies (mean Variability 70.72) and lowest
  mean Crop Stress (10.02), giving the lowest mean priority (18.42).
- Soil Health ranges differ by survey area: Iowa 83.65–86.00, Illinois 67.26–82.39
  (sandier `il-r3`), and Nebraska 80.84–83.78. SoilGrids cross-check gaps are medium in
  Iowa/Illinois (+11.6/+15.4 mean) and small in Nebraska (+1.06 mean) except one
  divergent field (`ne-r8`).
- The three farms are also a scalability check on the skill: the same loader, formulas,
  charts, and app render all 30 fields across three growers without hard-coded field
  lists or farm prefixes.

### 4.5 Limits and honest cautions

- Scores are relative screening indices tuned for a 10-field-per-grower demo portfolio,
  not agronomic prescriptions, lab soil tests, or yield forecasts. Do not compare a
  grower's absolute score to another grower's as if the scales were agronomically
  calibrated across regions.
- Soil differences within Iowa and Nebraska are small; the source comparison matters more
  than a one-point Soil Health ranking. In Illinois, `il-r3`'s sandy SSURGO profile is a
  real, large difference worth ground-truthing.
- Weather cells are shared across nearby fields; do not infer field-level weather
  advantage from small differences.
- NDVI is a monthly-best scene series with cloud gaps; missing scenes stay missing.
  `ne-r6`'s clipped variability rating reflects unusually wide low-NDVI tails in two
  late-season scenes (and a 38 % valid-pixel June scene that is excluded from scoring by
  the ≥50 % rule); verify those scenes for cloud/edge effects before treating the 0 as a
  physical field condition.
- 2021–2022 NDVI is present only for `ia-r3`; the other 29 fields (including all Illinois
  and Nebraska fields) have 2023 scenes only, so multi-year claims are limited to
  `ia-r3` and recurring weather.
- CDL 2024–2025 labels are excluded by the project cutoff.

---

## 5. AI usage documentation

### Tools and models used

- **AI coding agent:** an OpenCode coding assistant worked inside
  this repository to scaffold the subskill, write and refactor the Python modules,
  debug Plotly 7 compatibility, write offline tests, run the visual figure review, and
  draft the documentation. It also interpreted command output from the runtime build and
  reported failures before applying workarounds.
- **Data tools / services (not generative AI):** Planetary Computer STAC for Sentinel-2,
  NASA POWER API, USDA CSB boundary source, USDA NREL/USDA CDL tables, ISRIC SoilGrids
  rasters, the official Iowa Geodata SSURGO county package, and the official NRCS state
  SQLite SSURGO GeoPackages for Illinois and Nebraska. These are deterministic data
  providers.
- **Runtime environment:** Python 3.14 virtualenv with Pandas, GeoPandas, Rasterio,
  Plotly, Streamlit, and Kaleido/Chrome for static figure export. The hosted container
  uses `python:3.12-slim` with the same `requirements.txt` plus `boto3` for the runtime
  snapshot download.

### What AI was used for

1. **Code and architecture:** drafting `loaders.py`, `metrics.py`, `pipeline.py`,
   `charts.py`, `ndvi.py`, `manifest.py`, `cli.py`, `app.py`, and the SSURGO county
   ingest helper; keeping formulas in one module and tests offline.
2. **Debugging:** diagnosing the USDA Soil Data Access timeout and proposing the
   approved official county-package route; extending the ingest helper and provenance
   to the official NRCS state SQLite SSURGO GeoPackage route for Illinois and Nebraska;
   fixing Plotly 7 map API changes; fixing dataframe dtypes, label placement, and figure
   clipping found during visual review.
3. **Documentation:** drafting this file, the skill README/SKILL/PROVENANCE, and example
   notes from generated numbers and verified runtime outputs.
4. **Testing and QA:** authoring synthetic-runtime unit tests, running the Streamlit
   headless smoke test, rendering gallery PNGs, and checking them against the
   repository's five-point figure gate.
5. **Deployment:** writing the container bundle (`deploy/`), the minimal runtime
   snapshot exporter (`scripts/export_runtime_snapshot.py`), and the Dokploy compose
   configuration; verifying the live site with container logs, health-checks, and a
   headless-browser render.

### Human oversight and decisions

- The user approved the project narrative (**Integrated Field Intelligence & Scouting
  Priority**), the grower/farm scope, the metric set, and the Streamlit + Plotly stack
  before implementation.
- The user approved the SoilGrids 250 m fallback and explicitly requested that both
  SSURGO and SoilGrids be included, and approved attempting alternate SSURGO ingest
  routes when the primary SDA endpoint timed out. The Illinois and Nebraska state
  GeoPackage route was adopted as an additional official NRCS route and is recorded in
  each farm's `ssurgo_provenance.json` and `PROVENANCE.md`.
- I did not fabricate missing soil attributes, did not commit runtime data, and did not
  use 2024–2025 CDL labels past the project cutoff.
- Figure review was performed by inspecting rendered PNGs against the repository's
  five-point gate; fixes and the final verdict are recorded in
  [`references/figure-specs.md`](references/figure-specs.md) and the commit message.
- The user approved hosted access; the app was deployed to
  <https://my-farm-advisor.world-building-advisor.com/> through the workspace Dokploy
  instance, with runtime data in workspace FileX/S3 and credentials only in Dokploy
  environment variables (never committed).
- Final validation, tests, commit, push, and PR remain human-visible actions in the
  repository; results are reported in the final response.

### AI limitations and reproducibility safeguards

- LLM-generated code can contain subtle analytical errors; formulas are therefore
  deterministic, unit-tested on synthetic fixtures, and exported with their exact
  definitions in `grower_summary.json`.
- No generative AI runs inside the dashboard or pipeline at runtime; a rerun from the
  runtime reproduces the same tables, scores, and figures through fixed code and seeded
  input hashes recorded in `manifest.json`.
- All interpretive prose is tied to numbers in the generated CSVs and is framed as
  decision support, not ground truth.
