# Final project intelligence-dashboard report

One-time report artifact for the final project (**Row Crop Intelligence Data
Dashboard** — story: *Integrated Field Intelligence & Scouting Priority*). Like the
Assignment 2 report, it sits outside the reusable subskill: it consumes the dashboard
run tables for the three demo growers and the reviewed static gallery, and explains them
to a reader who does not have the runtime open. The interactive dashboard is also hosted
at <https://my-farm-advisor.world-building-advisor.com/> (deployment bundle:
[`../../my-farm-advisor/eda/grower-intelligence-dashboard/deploy/README.md`](../../my-farm-advisor/eda/grower-intelligence-dashboard/deploy/README.md)).

- `final-project-intelligence-dashboard.pdf` — the report (35 pages, 959 KB, no
  external assets).
- `build_report.py` — rebuilds the PDF from the three dashboard run directories and the
  reviewed gallery PNGs under
  `my-farm-advisor/eda/grower-intelligence-dashboard/examples/final-project/output/<grower>/`:

  ```bash
  export DATA_PIPELINE_DATA_ROOT="$HOME/my-farm-advisor-runtime"
  P="$HOME/my-farm-advisor-runtime/data-pipeline/.venv/bin/python"
  "$P" reports/final-project-intelligence-dashboard/build_report.py \
      --runs-root "$DATA_PIPELINE_DATA_ROOT/data-pipeline/growers"
  ```

  `--runs-root` defaults to that location and `--growers` defaults to
  `ia-grower,il-grower,ne-grower`; pass `--run-dir` (repeatable) or `--figures-dir` /
  `--out` to override.
- `report_lib.py` — PDF layout helpers (headings, paragraphs, bullets, tables, code
  blocks, figure embedding, downscaling) shared by the builder.

The PDF embeds downscaled JPEG copies of all 24 reviewed gallery figures (eight per
grower: Iowa, Illinois, Nebraska) and quotes only numbers read from each run's
`field_intelligence.csv`, `field_year_metrics.csv`, `soil_source_comparison.csv`,
`crop_history.csv`, `ndvi_scenes.csv`, `grower_summary.json`, and `manifest.json`, so
the text cannot drift from the runs it documents. Friendly grower and farm names come
from runtime metadata (`grower.json` / `farm.json` display names). The builder needs
`fpdf2`, `pandas`, `Pillow`, and `matplotlib` (the last for its bundled DejaVu fonts).

Source runs (reference year 2023, 10 fields each, 30 fields / 17,873.4 acres total,
0 warnings): `ia-grower` generated `2026-12-24T05:41:57Z` (122 hashed inputs, 99 NDVI
scenes), `il-grower` `2026-12-25T19:54:21Z` (99 inputs, 76 scenes), `ne-grower`
`2026-12-25T20:06:56Z` (103 inputs, 80 scenes).

The report covers: executive summary; project context and assignment integration;
data foundation and SSURGO/SoilGrids provenance across the three states (IA109 county
package plus IL075/NE185 official NRCS state SQLite GeoPackages); metric definitions and
soil source policy; dashboard architecture, tabs, friendly labels, controls, run
commands, and runtime outputs; results and interpretation (three-grower KPI snapshot,
one grower profile each with the eight figures, ranking, score decomposition, soil
cross-check, weather, rotation, storyline, and recommended actions; cross-grower
synthesis and decision support); limitations; reproducibility and verification; AI usage
documentation; and per-grower appendix tables for SSURGO vs SoilGrids and 2023 NDVI
scene coverage.
