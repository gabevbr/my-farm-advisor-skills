# Grower Intelligence Dashboard Agent Notes

Working rules for agents editing or running this subtree.

## Read order

1. [SKILL.md](SKILL.md) — when to invoke and where to start.
2. [README.md](README.md) — scope, run commands, outputs, limits.
3. [DASHBOARD_INFO.md](DASHBOARD_INFO.md) — project writeup, interpretation, AI usage.
4. [references/data-contract.md](references/data-contract.md) — before touching loaders
   or column assumptions.
5. [references/figure-specs.md](references/figure-specs.md) — before changing any figure.
6. [PROVENANCE.md](PROVENANCE.md) — before changing sources or methods.

## Hard rules

- **Formulas live in one place.** Score formulas, thresholds, and shared season
  conventions live in `src/grower_dashboard/metrics.py`. The app, pipeline, summary
  metric definitions, tests, and docs must read/restate the same constants.
- **SSURGO is primary; SoilGrids is second/fallback.** Never hide which source scored a
  field: keep `soil_source` and `soil_source_label` on every row and surfaced in tables
  and figures. Missing SSURGO attributes stay missing; never fabricate horizons or
  attributes.
- **SoilGrids fallback renormalizes weights** over organic matter, pH, and CEC (no
  drainage or AWC bands exist in SoilGrids here). Do not imply full five-component
  parity.
- **Weather is shared-grid context**, not a field ranking. Do not present small
  field-to-field weather differences as performance signals.
- **Never interpolate daily NDVI.** Missing scenes stay missing; connectors wider than
  35 days break rather than smoothing across the gap.
- **CDL cutoff is 2023.** Do not join 2024–2025 weather to crop/NDVI claims.
- **Grower level by default.** The loader and CLI include every farm under the grower
  unless `--farm` narrows it; no hard-coded field lists or farm prefixes.
- **Runtime data stays out of Git.** Never commit generated tables, GeoJSON outputs,
  manifests, or downloaded SSURGO/SoilGrids/NDVI payloads. Commit only reviewed gallery
  images under `examples/**/output/`.
- **Report failures before workarounds.** If an ingest route fails (e.g. USDA SDA
  timeout), report it; alternate official routes require approval and must be recorded in
  `PROVENANCE.md` and the runtime provenance manifest.

## When changing a figure

- Re-render and inspect every affected figure from the gallery script.
- Apply the five-point gate from `CONTRIBUTING.md`: no empty/under-covered panels,
  legible labels at README size, annotations/legends do not cover data, colors match
  continuous vs categorical semantics, map frame contract (north arrow, attribution,
  clear axes/labels), title and labels stand alone.
- Record the review verdict in `references/figure-specs.md` and the commit message.
- Keep plotly 7 API names (`choropleth_map`, `Scattermap`, `map_style`/`map=dict`).

## When changing a formula or input contract

- Update `src/grower_dashboard/metrics.py`, its tests, `grower_summary.json` metric
  definitions, `PROVENANCE.md`, and this subtree's docs in the same change.
- Update `references/data-contract.md` if any input column, unit, or output schema
  changes.
- If a published number in `DASHBOARD_INFO.md` or the example README moves, update the
  snapshot and say why.

## Validation

From the repository root:

```bash
./scripts/validate.sh
P="$HOME/my-farm-advisor-runtime/data-pipeline/.venv/bin/python"
for t in my-farm-advisor/eda/grower-intelligence-dashboard/src/grower_dashboard/tests/test_*.py; do
  "$P" "$t"
done
```

Headless app smoke test (when modifying `app.py`):

```bash
export DATA_PIPELINE_DATA_ROOT="$HOME/my-farm-advisor-runtime"
"$P" - <<'PY'
from streamlit.testing.v1 import AppTest
at = AppTest.from_file("my-farm-advisor/eda/grower-intelligence-dashboard/app.py", default_timeout=180)
at.run()
assert not at.exception, [e.value for e in at.exception]
print("tabs:", len(at.tabs), "plotly:", len(at.get("plotly_chart")))
PY
```
