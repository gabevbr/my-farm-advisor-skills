# Final project intelligence-dashboard report

One-time report artifact for the final project (**Row Crop Intelligence Data
Dashboard** — story: *Integrated Field Intelligence & Scouting Priority*). Like the
Assignment 2 report, it sits outside the reusable subskill: it consumes one dashboard
run's tables and the reviewed static gallery, and explains them to a reader who does
not have the runtime open.

- `final-project-intelligence-dashboard.pdf` — the report (19 pages, under 1 MB, no
  external assets).
- `build_report.py` — rebuilds the PDF from a dashboard run directory and the
  reviewed gallery PNGs:

  ```bash
  export DATA_PIPELINE_DATA_ROOT="$HOME/my-farm-advisor-runtime"
  P="$HOME/my-farm-advisor-runtime/data-pipeline/.venv/bin/python"
  "$P" reports/final-project-intelligence-dashboard/build_report.py \
      --run-dir "$DATA_PIPELINE_DATA_ROOT/data-pipeline/growers/ia-grower/derived/dashboards/ia-grower_intelligence"
  ```

The PDF embeds downscaled JPEG copies of the eight reviewed gallery figures and quotes
only numbers read from `field_intelligence.csv`, `field_year_metrics.csv`,
`soil_source_comparison.csv`, `crop_history.csv`, `ndvi_scenes.csv`,
`grower_summary.json`, and `manifest.json`, so the text cannot drift from the run it
documents. The builder needs `fpdf2`, `pandas`, `Pillow`, and `matplotlib` (the last
for its bundled DejaVu fonts). Source run: `2026-12-24T05:41:57Z` (reference year
2023, 10 fields, 6,409.2 acres, 0 warnings).

The report covers: executive summary; project context and assignment integration;
data foundation and SSURGO/SoilGrids provenance; metric definitions and soil source
policy; dashboard architecture, tabs, controls, run commands, and runtime outputs;
results and interpretation (ranking, score decomposition, soil cross-check, weather,
rotation, `ia-r3` storyline, recommended actions); limitations; reproducibility and
verification; AI usage documentation; and per-field appendix tables.
