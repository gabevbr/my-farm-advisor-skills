# Final-Project Example — Integrated Field Intelligence & Scouting Priority

This example reproduces the final-project dashboard over the `ia-grower` /
`iowa-demo-farm` runtime (10 fields, Kossuth County, Iowa) for reference year 2023.

The interactive product is the Streamlit app at
[`../../app.py`](../../app.py). The committed PNGs in [`output/`](output/) are the
reviewed static rendering of the same figures, kept small enough for the repository's
`examples/**/output/` fixture exception.

## Prerequisites

A built runtime at `~/my-farm-advisor-runtime` (or passed via `--data-root`) with:

- 10 field boundaries in `growers/ia-grower/farms/iowa-demo-farm/boundary/field_boundaries.geojson`
  containing `area_ha_est`, `area_acres`, `crop`;
- daily weather 2021–2025 in `derived/tables/*_weather_*.csv`;
- CDL tables 2019–2023 in `derived/tables/*_cdl.csv`;
- SSURGO `derived/tables/*_full_ssurgo.csv` with `area_share` (built from the official
  Kossuth `IA109` county package — see
  [`../../scripts/ingest_ssurgo_county.py`](../../scripts/ingest_ssurgo_county.py)) and
  `manifests/ssurgo_provenance.json`;
- SoilGrids 250 m zonal stats at
  `shared/soilgrids/tables/soilgrids_field_stats.parquet` and
  `manifests/soilgrids_provenance.json`;
- Sentinel-2 NDVI manifests/rasters for 2023 on all 10 fields and 2021–2022 on `ia-r3`.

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

# 2. Write the runtime tables, boundaries, summary, and manifest.
$P my-farm-advisor/eda/grower-intelligence-dashboard/run_grower_dashboard.py \
    --grower ia-grower --farm iowa-demo-farm --reference-year 2023

# 3. Launch the interactive dashboard.
$P -m streamlit run my-farm-advisor/eda/grower-intelligence-dashboard/app.py

# 4. Optional: re-render the reviewed static gallery.
$P my-farm-advisor/eda/grower-intelligence-dashboard/scripts/render_gallery.py \
    --grower ia-grower --farm iowa-demo-farm \
    --out my-farm-advisor/eda/grower-intelligence-dashboard/examples/final-project/output
```

## Expected output

Runtime outputs under
`${DATA_PIPELINE_DATA_ROOT}/data-pipeline/growers/ia-grower/derived/dashboards/ia-grower_intelligence/`:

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

Verified reference-run snapshot: 10 fields, 50 field-year rows, 99 NDVI scenes, 122
hashed inputs, 0 warnings.

KPI summary (2023): precipitation 509.24 mm, GDD 1,869.25 °C-days, mean peak NDVI 0.890,
mean Soil Health Score 85.26, mean Variability Rating 52.94, mean Crop Stress 19.78,
mean Scouting Priority 26.70.

Top three scouting fields: `ia-r2` (33.61), `ia-r5` (31.13), `ia-r9` (31.03).

Gallery figures written to `output/`:

```text
field_map_scouting_priority.png
scouting_priority.png
peak_ndvi_by_field.png
soil_condition_ph_om.png
soil_health_source_comparison.png
weather_by_year.png
field_storyline.png
crop_rotation_history.png
```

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

## Tests

```bash
for t in my-farm-advisor/eda/grower-intelligence-dashboard/src/grower_dashboard/tests/test_*.py; do
  "$P" "$t"
done
```

## Figure review

The eight committed figures passed the repository's five-point figure gate after visual
inspection; the verdict and the fixes made during review are recorded in
[`../../references/figure-specs.md`](../../references/figure-specs.md).
