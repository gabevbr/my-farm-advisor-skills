# Assignment 3 — Field-Season Storyline Example

One field, three years, one aligned dashboard per year. The field is `ia-r3` on
`ia-grower` / `iowa-demo-farm` (Kossuth County, Iowa; 267.9 ha). The years are 2021, 2022,
and 2023 — the CDL window available under the data pipeline's 2026-02 external-data
cutoff.

## Gallery

| Year | Crop (CDL purity) | Dashboard |
| --- | --- | --- |
| 2021 | Soybeans, 98.6 % | [`output/ia-r3_2021_dashboard.png`](output/ia-r3_2021_dashboard.png) |
| 2022 | Corn, 98.4 % | [`output/ia-r3_2022_dashboard.png`](output/ia-r3_2022_dashboard.png) |
| 2023 | Soybeans, 98.4 % | [`output/ia-r3_2023_dashboard.png`](output/ia-r3_2023_dashboard.png) |

The three figures are deterministic renderings of the runtime data and are reviewed
against the five-point figure gate; verdicts are in
[`../../references/figure-specs.md`](../../references/figure-specs.md).

## Why this field and these years

- `ia-r3` has nine NDVI scenes in every year, all four core months (June–September) at
  100 % valid pixels inside the field, and a single dominant CDL class each year.
- Several other fields had a missing month or a partly masked summer scene. The brief
  prefers cleaner coverage over a more dramatic year, so those were not submitted.
- 2024 and 2025 have NDVI and weather but no CDL label inside the pipeline's cutoff, so
  the crop-year story cannot be told for them.

## Prerequisites

A runtime at `~/my-farm-advisor-runtime` built by the data pipeline, containing `ia-r3`
with:

- `boundary/field_boundaries.geojson`
- `derived/tables/iowa_weather_2021_2025.csv`
- `derived/tables/iowa_2021_cdl.csv`, `iowa_2022_cdl.csv`, `iowa_2023_cdl.csv`
- `fields/ia-r3/satellite/sentinel/manifest.json` with 2021–2023 scenes, produced with
  the BOA-offset fix (see [PROVENANCE.md](../../PROVENANCE.md))

Sentinel NDVI is the only imagery source. Landsat is not used.

## Reproduce

```bash
cd /path/to/my-farm-advisor-skills
export DATA_PIPELINE_DATA_ROOT="$HOME/my-farm-advisor-runtime"
P="$HOME/my-farm-advisor-runtime/data-pipeline/.venv/bin/python"

$P my-farm-advisor/eda/field-season-storyline/run_field_season_storyline.py \
    --grower ia-grower --farm iowa-demo-farm --field ia-r3 \
    --years 2021 2022 2023 --dry-run

$P my-farm-advisor/eda/field-season-storyline/run_field_season_storyline.py \
    --grower ia-grower --farm iowa-demo-farm --field ia-r3 \
    --years 2021 2022 2023
```

## Expected dry-run output

```text
run <run-id>: ia-r3 [2021, 2022, 2023] -> <data-root>/eda/field-season-storyline/<run-id>
  2021 Soybeans   precip    560 mm  GDD   1860  scenes  9  events 3
  2022 Corn       precip    455 mm  GDD   1788  scenes  9  events 5
  2023 Soybeans   precip    500 mm  GDD   1896  scenes  9  events 4
```

Totals are April 1 – October 31. Precipitation is the seasonal sum; GDD is base 10 °C
with both extremes capped at 30 °C.

## Expected figures and tables

```text
<data-root>/eda/field-season-storyline/<run-id>/
├── figures/ia-r3_2021_dashboard.png
├── figures/ia-r3_2022_dashboard.png
├── figures/ia-r3_2023_dashboard.png
├── tables/season_metrics.csv
├── tables/events.csv
├── tables/ndvi_observations.csv
├── captions.json
└── manifest.json
```

## Verify a run

```bash
run="$HOME/my-farm-advisor-runtime/data-pipeline/eda/field-season-storyline/<run-id>"
$P - "$run" <<'PY'
import json, sys
from pathlib import Path

root = Path(sys.argv[1])
manifest = json.loads((root / "manifest.json").read_text())
assert len(manifest["field_years"]) == 3
assert {entry["year"] for entry in manifest["field_years"]} == {2021, 2022, 2023}
assert len(manifest["outputs"]["figures"]) == 3

by_year = {entry["year"]: entry for entry in manifest["field_years"]}
assert by_year[2021]["crop"] == "Soybeans"
assert by_year[2022]["crop"] == "Corn"
assert by_year[2023]["crop"] == "Soybeans"
assert round(by_year[2022]["metrics"]["precip_mm"]) == 455
assert round(by_year[2022]["metrics"]["gdd_c"]) == 1788
# Peaks must line up across years once the BOA offset is applied.
for entry in by_year.values():
    peak = max(scene["mean"] for scene in entry["ndvi_scenes"])
    assert peak >= 0.85, (entry["year"], peak)

for name in manifest["outputs"]["figures"]:
    assert (root / "figures" / name).stat().st_size > 0, name
print("ok")
PY
```

## What the three years say

| | 2021 Soybeans | 2022 Corn | 2023 Soybeans |
| --- | --- | --- | --- |
| Season precipitation | 560 mm | 455 mm | 500 mm |
| Season GDD | 1,860 | 1,788 | 1,896 |
| Days ≥32 °C | 37 | 36 | 37 |
| Peak NDVI | 0.89 (Aug 22) | 0.88 (Aug 4) | 0.89 (Aug 22) |
| Earliest peak | late August | early August | mid-August |
| Notable | 45-day June–July scene gap | wettest single day 34 mm (Aug 6) | 40 °C peak (Aug 25) |

Corn (2022) closes canopy in early July and holds it through early September; soybeans
start slower and peak later. The drier 2022 season still accumulates roughly the same
heat, which is the kind of comparison the shared axis is for. None of these statements is
typed into the figure — they are read from the panels and the tables.
