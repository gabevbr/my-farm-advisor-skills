# Grower Intelligence Dashboard Index

File-level navigation for the `grower-intelligence-dashboard` subskill. Start with
[SKILL.md](SKILL.md) for routing and [README.md](README.md) for the human overview.

## Entry points

- [`app.py`](app.py) — Streamlit + Plotly dashboard (six tabs, sidebar controls).
- [`run_grower_dashboard.py`](run_grower_dashboard.py) — CLI wrapper; adds `src/` to the
  path and calls `cli.main`.
- [`src/grower_dashboard/cli.py`](src/grower_dashboard/cli.py) — argument parsing,
  dry-run/print summary, runtime output writing.
- [`src/grower_dashboard/__main__.py`](src/grower_dashboard/__main__.py) — `python -m
  grower_dashboard` entry.

## Pipeline modules

- [`src/grower_dashboard/loaders.py`](src/grower_dashboard/loaders.py) — runtime root
  resolution, grower/farm discovery, boundaries, weather, CDL, SSURGO, SoilGrids, and
  provenance loading.
- [`src/grower_dashboard/ndvi.py`](src/grower_dashboard/ndvi.py) — Sentinel manifest
  reading and NDVI raster sampling inside field polygons.
- [`src/grower_dashboard/metrics.py`](src/grower_dashboard/metrics.py) — season
  conventions, GDD/heat/dry-run metrics, soil topsoil extraction and sub-scores, Soil
  Health Score, Variability Rating, Crop Stress Indicator, Scouting Priority Score.
- [`src/grower_dashboard/pipeline.py`](src/grower_dashboard/pipeline.py) — assembles
  field/year/scene/weather/crop/soil comparison tables, applies SSURGO-primary /
  SoilGrids-fallback labeling, writes runtime outputs, summary, and manifest.
- [`src/grower_dashboard/charts.py`](src/grower_dashboard/charts.py) — pure data →
  Plotly figures used by both the app and static gallery renderer (optional context
  subtitles, short map labels, collision-aware soil pH/OM label placement).
- [`src/grower_dashboard/naming.py`](src/grower_dashboard/naming.py) — friendly
  grower/farm labels from runtime metadata (`display_name`) with slug prettifier
  fallback, shared by the app and report.
- [`src/grower_dashboard/manifest.py`](src/grower_dashboard/manifest.py) — hashed
  inputs/outputs, environment versions, warnings.

## Scripts

- [`scripts/ingest_ssurgo_county.py`](scripts/ingest_ssurgo_county.py) — builds
  canonical `area_share`-weighted SSURGO field tables from an official NRCS SSURGO
  distribution when USDA Soil Data Access is unreachable: a county package
  (`--zip-url`, used for Iowa `IA109`) or the official state SQLite SSURGO GeoPackage
  (`--sqlite-gpkg`, used for Illinois `IL075` and Nebraska `NE185`).
- [`scripts/render_gallery.py`](scripts/render_gallery.py) — renders reviewed static
  gallery PNGs with Kaleido/Chrome for one grower or all three (`--grower all` default,
  writing `<out>/<grower>/*.png`).
- [`scripts/export_runtime_snapshot.py`](scripts/export_runtime_snapshot.py) — builds the
  minimal runtime snapshot (metadata, derived tables, NDVI rasters, shared SoilGrids
  stats) used by the hosted deployment.
- [`deploy/`](deploy/README.md) — Dockerfile, entrypoint, Compose/Traefik bundle, runtime
  snapshot download, and Dokploy runbook for
  <https://my-farm-advisor.world-building-advisor.com/>.

## Tests

Run directly with the runtime interpreter (offline; no network and synthetic fixtures):

- [`src/grower_dashboard/tests/test_metrics.py`](src/grower_dashboard/tests/test_metrics.py)
  — scoring formulas, soil weighting/fallback renormalization, clipping, edge cases.
- [`src/grower_dashboard/tests/test_pipeline.py`](src/grower_dashboard/tests/test_pipeline.py)
  — both/SSURGO/SoilGrids/mixed soil source priority, labels, comparison, runtime
  writer round trip.
- [`src/grower_dashboard/tests/test_charts.py`](src/grower_dashboard/tests/test_charts.py)
  — figure builders return data, labels, map contract, placeholders on empty input.
- [`src/grower_dashboard/tests/test_naming.py`](src/grower_dashboard/tests/test_naming.py)
  — friendly grower/farm name resolution and slug prettifier fallback.

```bash
P="$HOME/my-farm-advisor-runtime/data-pipeline/.venv/bin/python"
for t in my-farm-advisor/eda/grower-intelligence-dashboard/src/grower_dashboard/tests/test_*.py; do
  "$P" "$t"
done
```

## References and docs

- [DASHBOARD_INFO.md](DASHBOARD_INFO.md) — supplementary dashboard writeup (overview,
  data, dashboard, interpretation, AI usage).
- [references/data-contract.md](references/data-contract.md) — runtime inputs, column
  assumptions, output schemas, warnings.
- [references/figure-specs.md](references/figure-specs.md) — what each figure encodes and
  the five-point review verdict for the gallery.
- [examples/final-project/README.md](examples/final-project/README.md) — reproduce and
  verify the reviewed gallery.
- [PROVENANCE.md](PROVENANCE.md) — data and method provenance.
- [AGENTS.md](AGENTS.md) — agent working rules for this subtree.
