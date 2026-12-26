# Final-Project Example — Integrated Field Intelligence & Scouting Priority

This example reproduces the final-project dashboard over three grower/farm portfolios in
the demo runtime — 10 fields each, 30 fields total — for reference year 2023:

| Grower | Farm | Location | Fields |
| --- | --- | --- | --- |
| `ia-grower` (Iowa Grower) | `iowa-demo-farm` (Kossuth County Demo Farm) | Kossuth County, Iowa | `ia-r1`–`ia-r10` |
| `il-grower` (Illinois Grower) | `illinois-demo-farm` (Iroquois County Demo Farm) | Iroquois County, Illinois | `il-r1`–`il-r10` |
| `ne-grower` (Nebraska Grower) | `nebraska-demo-farm` (York County Demo Farm) | York County, Nebraska | `ne-r1`–`ne-r10` |

The interactive product is the Streamlit app at
[`../../app.py`](../../app.py), also hosted at
<https://my-farm-advisor.world-building-advisor.com/> (see
[`../../deploy/README.md`](../../deploy/README.md)), whose sidebar switches between all
growers, farms, reference years, and fields found in the runtime. The committed PNGs under
[`output/`](output/) are the reviewed static gallery for all three portfolios — eight
figures per grower in `output/<grower>/`, 24 PNGs total — kept small enough for the
repository's `examples/**/output/` fixture exception. The same builders are rendered for
every grower; only the context subtitle, data, and top-ranked storyline field change.

## Prerequisites

A built runtime at `~/my-farm-advisor-runtime` (or passed via `--data-root`) with:

- field boundaries for each grower in
  `growers/<grower>/farms/<farm>/boundary/field_boundaries.geojson`
  containing `area_ha_est`, `area_acres`, `crop` (10 fields per farm);
- daily weather 2021–2025 in `derived/tables/*_weather_*.csv`;
- CDL tables 2019–2023 in `derived/tables/*_<year>_cdl.csv`;
- SSURGO `derived/tables/*_full_ssurgo.csv` with `area_share` and
  `manifests/ssurgo_provenance.json` — Iowa `IA109` from the official county package,
  Illinois `IL075` and Nebraska `NE185` from official NRCS state SQLite SSURGO
  GeoPackages (see
  [`../../scripts/ingest_ssurgo_county.py`](../../scripts/ingest_ssurgo_county.py));
- SoilGrids 250 m zonal stats for all 30 fields at
  `shared/soilgrids/tables/soilgrids_field_stats.parquet` and per-farm
  `manifests/soilgrids_provenance.json`;
- Sentinel-2 NDVI manifests/rasters for 2023 on all 30 fields and 2021–2022 on `ia-r3`.

The runtime interpreter must include the packages in [`../../requirements.txt`](../../requirements.txt);
`kaleido` and Chrome (`plotly_get_chrome`) are needed only for the static gallery step.

## Reproduce

```bash
cd /path/to/my-farm-advisor-skills
export DATA_PIPELINE_DATA_ROOT="$HOME/my-farm-advisor-runtime"
P="$HOME/my-farm-advisor-runtime/data-pipeline/.venv/bin/python"

# 1. Fast scored summary without writing (sanity check).
$P my-farm-advisor/eda/grower-intelligence-dashboard/run_grower_dashboard.py \
    --grower ia-grower --farm iowa-demo-farm --reference-year 2023 --dry-run

# 2. Write the runtime tables, boundaries, summary, and manifest for all three growers.
for grower in ia-grower il-grower ne-grower; do
  $P my-farm-advisor/eda/grower-intelligence-dashboard/run_grower_dashboard.py \
      --grower "$grower" --reference-year 2023
done

# 3. Launch the interactive dashboard (sidebar switches grower/farm/year/field).
$P -m streamlit run my-farm-advisor/eda/grower-intelligence-dashboard/app.py

# 4. Optional: re-render the reviewed static gallery for all three growers
#    (default --grower all; writes output/<grower>/ and uses each grower's
#    top-ranked scouting field for the storyline figure).
$P my-farm-advisor/eda/grower-intelligence-dashboard/scripts/render_gallery.py \
    --out my-farm-advisor/eda/grower-intelligence-dashboard/examples/final-project/output
# Narrow to one grower/farm/field if needed:
#   ... scripts/render_gallery.py --grower il-grower --farm illinois-demo-farm \
#       --field il-r10 --out .../examples/final-project/output
```

## Expected output

Runtime outputs under
`${DATA_PIPELINE_DATA_ROOT}/data-pipeline/growers/<grower>/derived/dashboards/<grower>_intelligence/`:

```text
field_intelligence.csv
field_year_metrics.csv
ndvi_scenes.csv
weather_daily.csv
crop_history.csv
soil_source_comparison.csv
field_boundaries.geojson
grower_summary.json
manifest.json
```

Verified reference-run snapshots (all 10 fields, 0 warnings):

- **Iowa (`ia-grower`):** 50 field-year rows, 99 NDVI scenes, 122 hashed inputs.
  2023 KPI summary: precipitation 509.24 mm, GDD 1,869.25 °C-days, mean peak NDVI 0.890,
  mean Soil Health Score 85.26, mean Variability Rating 52.94, mean Crop Stress 19.78,
  mean Scouting Priority 26.70. Top three scouting fields: `ia-r2` (33.61), `ia-r5`
  (31.13), `ia-r9` (31.03).
- **Illinois (`il-grower`):** 99 hashed inputs, 76 2023 NDVI scenes.
  2023 KPI summary: precipitation 544.68 mm, GDD 1,893.49 °C-days, mean peak NDVI 0.862,
  mean Soil Health Score 79.50, mean Variability Rating 70.72, mean Crop Stress 10.02,
  mean Scouting Priority 18.42. Top three scouting fields: `il-r10` (24.27), `il-r4`
  (23.81), `il-r3` (20.74).
- **Nebraska (`ne-grower`):** 103 hashed inputs, 80 2023 NDVI scenes.
  2023 KPI summary: precipitation 381.99 mm, GDD 2,175.12 °C-days, mean peak NDVI 0.870,
  mean Soil Health Score 82.79, mean Variability Rating 39.08, mean Crop Stress 30.92,
  mean Scouting Priority 36.49. Top three scouting fields: `ne-r6` (47.97), `ne-r10`
  (44.45), `ne-r2` (40.77).

Gallery figures written to `output/<grower>/` (eight per grower, 24 total):

```text
output/
├── ia-grower/
│   ├── field_map_scouting_priority.png
│   ├── scouting_priority.png
│   ├── peak_ndvi_by_field.png
│   ├── soil_condition_ph_om.png
│   ├── soil_health_source_comparison.png
│   ├── weather_by_year.png
│   ├── field_storyline.png
│   └── crop_rotation_history.png
├── il-grower/   (same eight figures)
└── ne-grower/   (same eight figures)
```

The reviewed gallery is linked by grower:

| Figure | Iowa (`ia-grower`) | Illinois (`il-grower`) | Nebraska (`ne-grower`) |
| --- | --- | --- | --- |
| Field map | [map](output/ia-grower/field_map_scouting_priority.png) | [map](output/il-grower/field_map_scouting_priority.png) | [map](output/ne-grower/field_map_scouting_priority.png) |
| Scouting priority | [scouting](output/ia-grower/scouting_priority.png) | [scouting](output/il-grower/scouting_priority.png) | [scouting](output/ne-grower/scouting_priority.png) |
| Peak NDVI | [NDVI](output/ia-grower/peak_ndvi_by_field.png) | [NDVI](output/il-grower/peak_ndvi_by_field.png) | [NDVI](output/ne-grower/peak_ndvi_by_field.png) |
| Soil pH vs OM | [soil](output/ia-grower/soil_condition_ph_om.png) | [soil](output/il-grower/soil_condition_ph_om.png) | [soil](output/ne-grower/soil_condition_ph_om.png) |
| Soil source comparison | [compare](output/ia-grower/soil_health_source_comparison.png) | [compare](output/il-grower/soil_health_source_comparison.png) | [compare](output/ne-grower/soil_health_source_comparison.png) |
| Weather by year | [weather](output/ia-grower/weather_by_year.png) | [weather](output/il-grower/weather_by_year.png) | [weather](output/ne-grower/weather_by_year.png) |
| Field storyline | [story](output/ia-grower/field_storyline.png) | [story](output/il-grower/field_storyline.png) | [story](output/ne-grower/field_storyline.png) |
| Rotation history | [rotation](output/ia-grower/crop_rotation_history.png) | [rotation](output/il-grower/crop_rotation_history.png) | [rotation](output/ne-grower/crop_rotation_history.png) |

The storyline figure uses the top-ranked scouting field for each grower (`ia-r2`,
`il-r10`, `ne-r6`); the Field detail tab can show any field.

## Verify a run

```bash
run="$HOME/my-farm-advisor-runtime/data-pipeline/growers/ia-grower/derived/dashboards/ia-grower_intelligence"
$P - "$run" <<'PY'
import json, sys
from pathlib import Path
import pandas as pd

root = Path(sys.argv[1])
manifest = json.loads((root / "manifest.json").read_text())
summary = json.loads((root / "grower_summary.json").read_text())
fields = pd.read_csv(root / "field_intelligence.csv")

assert len(fields) == 10
assert fields["field_id"].is_unique
assert set(fields["soil_source"]) == {"ssurgo"}
assert fields["soil_health_score"].between(80, 90).all()
assert fields.sort_values("scouting_rank").iloc[0]["field_id"] == "ia-r2"
assert summary["coverage"]["fields_with_ndvi_reference_year"] == 10
assert manifest["warnings"] == []
print("ok: 10 fields, SSURGO primary, ia-r2 ranked first, no warnings")
PY
```

The same check works for `il-grower_intelligence` and `ne-grower_intelligence` with
their own top-ranked field and KPI expectations.

## Tests

```bash
for t in my-farm-advisor/eda/grower-intelligence-dashboard/src/grower_dashboard/tests/test_*.py; do
  "$P" "$t"
done
```

## Figure review

All 24 committed figures (eight per grower across Iowa, Illinois, and Nebraska) passed
the repository's five-point figure gate after visual inspection of the final renders;
the verdict, per-grower notes, and the fixes made during review (context subtitles,
short map labels that MapLibre does not hide, collision-aware soil pH/OM labels with
leader lines, and the pH optimum-band annotation) are recorded in
[`../../references/figure-specs.md`](../../references/figure-specs.md).
