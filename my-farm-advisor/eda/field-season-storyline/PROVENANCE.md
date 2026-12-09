# Field-Season Storyline Provenance

This file records where the subskill's data, defaults, and methods come from, and what is
intentionally not part of it. It documents a repo-local analysis package; it does not
vendor any external skill.

## Origin

- Created for the Assignment 3 field-season weather and NDVI storyline inside the My Farm
  Advisor skill catalog.
- Subskill path: `my-farm-advisor/eda/field-season-storyline/`; frontmatter name
  `field-season-storyline`.
- The analysis consumes a runtime already built by the My Farm Advisor data pipeline. It
  does not download boundaries, weather, CDL, or imagery itself.

## Input provenance

- **Field boundaries** — USDA Common Spatial Boundary polygons selected by county, as
  built by the Assignment 2 dataset expansion. CRS is EPSG:4326; `area_ha_est` ships as a
  property.
- **Weather** — NASA POWER daily point series per field (`T2M`, `T2M_MAX`, `T2M_MIN`,
  `PRECTOTCORR`, `ALLSKY_SFC_SW_DWN`, `RH2M`, `WS10M`). Provider defaults are treated as
  °C, mm/day, MJ/m²/day, %, and m/s.
- **CDL** — USDA NASS Cropland Data Layer per-year class shares, produced by the data
  pipeline as long tables (`crop_code`, `crop_name`, `pixel_count`, `pct`,
  `crop_source`). The pipeline's external-data cutoff caps the usable years at 2023; this
  subskill does not extend it.
- **NDVI** — Sentinel-2 L2A surface reflectance from the Planetary Computer STAC API,
  clipped to the field and reduced to NDVI by `data-pipeline/src/scripts/lib/satellite_imagery.py`.
  Scene selection is the per-month least-cloudy scene at ≤20 % cloud cover, capped at nine
  scenes per year.

The run manifest records SHA-256, byte size, and UTC mtime for every file read, so a
reviewed figure can be tied back to exact source tables.

## The BOA offset dependency

Sentinel processing baseline 04.00 (live 2022-01-25) added `BOA_ADD_OFFSET = -1000` to
every L2A reflectance band. The data pipeline applies it from the item's
`s2:processing_baseline` and stamps `BOA_ADD_OFFSET` / `PROCESSING_BASELINE` on the clipped
bands. Ignoring it compresses NDVI by roughly 0.2 for 2022+ scenes, which reads as crop
stress in newer years of a multi-year series.

This subskill consumes the corrected rasters and does not re-apply the offset. If a
runtime predates the fix, rerun the imagery ingest rather than correcting inside this
package. The regression test for the pipeline fix lives at
`data-pipeline/src/scripts/tests/test_sentinel_ndvi_offset.py`.

## Method provenance

- **Season window** — April 1 – October 31 for totals, March 1 – November 30 for panels.
  Shared with the Assignment 2 field EDA so numbers are comparable across skills.
- **GDD** — base 10 °C, both extremes capped at 30 °C, mean method:
  `max(0, (min(TMAX,30) + min(TMIN,30))/2 − 10)`. A project convention, not a universal
  agronomic standard.
- **Event thresholds** — project choices, documented with their guards in
  [references/events.md](references/events.md). They are tuned for a single field-season
  narrative, not for statistical detection.
- **Palette** — Okabe–Ito colorblind-safe colors, aligned with the repository's colormap
  guidance. Continuous quantities are encoded as position, not as a color ramp.
- **Caption text** — deterministic templates in `captions.py`. No language model and no
  sentence that is not tied to a number in the tables.

## Explicit non-sources

- No Landsat, soil, terrain, or management records.
- No vendored or copied Superior Byte Works skill content.
- No third-party dashboard framework, report template, or plotting theme.
- No generated runtime tables, figures, or downloaded bundles are committed with this
  package.

## Change rules

- Keep thresholds in `metrics.py` and `events.py`; the caption, manifest, and tests read
  the same constants.
- A change to a figure renderer re-triggers review of every figure it draws; record the
  verdict in the commit message.
- If an input column or unit assumption changes, update
  [references/data-contract.md](references/data-contract.md) in the same change.
