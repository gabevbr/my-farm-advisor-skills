---
name: grower-intelligence-dashboard
description: >
  Grower-level Row Crop Intelligence Data Dashboard for My Farm Advisor runtimes.
  Use to assemble integrated field boundaries, SSURGO + SoilGrids soil evidence,
  Sentinel-2 NDVI, NASA POWER weather, and CDL crop history into scored field
  intelligence tables and an interactive Streamlit + Plotly dashboard.
license: Apache-2.0
metadata:
  author: Clayton Young / Superior Byte Works, LLC (@borealBytes)
  version: "0.1.0"
  skill-author: Clayton Young / Superior Byte Works, LLC (@borealBytes)
  skill-version: "0.1.0"
---

# Grower Intelligence Dashboard

Use this subskill when the request is a **grower-level** portfolio of fields that needs
an integrated, decision-support dashboard: all farms and fields under one grower scored
with the same formulas, shown on a map, compared across fields, and traced back to source
provenance. It is the final-project product skill built on the Assignment 1–3 datasets.

It is not a single-field storyline (`field-season-storyline`) or a static EDA figure pack
(`field-eda`). It writes scored tables plus a runnable app.

## Start Here

- Read [README.md](README.md) for scope, run commands, outputs, and limits.
- Read [DASHBOARD_INFO.md](DASHBOARD_INFO.md) for the project overview, dataset
  description, dashboard explanation, interpretation, and AI usage documentation.
- Read [INDEX.md](INDEX.md) for file-level navigation.
- Read [references/data-contract.md](references/data-contract.md) before changing a
  loader, schema, provenance rule, or scoring input.
- Read [references/figure-specs.md](references/figure-specs.md) before changing any
  figure; the five-point review verdict for the gallery is recorded there.
- Read [PROVENANCE.md](PROVENANCE.md) before changing sources or methods.
- Open [examples/final-project/README.md](examples/final-project/README.md) to reproduce
  and verify the reviewed gallery.
- Read [deploy/README.md](deploy/README.md) for the container bundle, minimal runtime
  snapshot export, and hosted Dashboard at
  <https://my-farm-advisor.world-building-advisor.com/>.

## Quick Run

From the repository root, with a My Farm Advisor runtime already built:

```bash
export DATA_PIPELINE_DATA_ROOT="$HOME/my-farm-advisor-runtime"
P="$HOME/my-farm-advisor-runtime/data-pipeline/.venv/bin/python"

# Build the scored tables, map GeoJSON, summary, and manifest for a grower.
# The demo runtime ships ia-grower / iowa-demo-farm, il-grower / illinois-demo-farm,
# and ne-grower / nebraska-demo-farm (10 fields each).
$P my-farm-advisor/eda/grower-intelligence-dashboard/run_grower_dashboard.py \
    --grower ia-grower --farm iowa-demo-farm --reference-year 2023

# Launch the interactive dashboard.
$P -m streamlit run my-farm-advisor/eda/grower-intelligence-dashboard/app.py
```

The CLI defaults to every farm under the grower; `--farm` narrows it. Use `--dry-run`
for a scored summary without writing, `--no-pixels` for a fast pass using manifest scene
statistics, and `--out` to override the runtime output directory. The app sidebar
switches between all growers/farms present in the runtime.

Derived outputs land under
`${DATA_PIPELINE_DATA_ROOT}/data-pipeline/growers/<grower_slug>/derived/dashboards/<grower_slug>_intelligence/`.

## Routing Notes

- Invoke this skill for a grower-wide scouting/field-intelligence dashboard across all
  fields, with KPIs, map, soil health, weather context, crop rotation, and a priority
  ranking.
- For one field across several years use
  [field-season-storyline](../field-season-storyline/SKILL.md).
- For static cross-field EDA tables and figures without a dashboard, use
  [field-eda](../field-eda/SKILL.md).
- Soil source order is explicit: SSURGO topsoil is the primary score; SoilGrids 250 m
  is a second source and per-field fallback. Never hide which source scored a field.
- Generated tables and images stay in the runtime. Commit only reviewed gallery images
  under `examples/**/output/`.
