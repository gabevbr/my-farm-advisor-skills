---
name: field-season-storyline
description: >
  Field-season weather and NDVI storylines for My Farm Advisor runtimes. Use when
  turning one field-year of Sentinel-2 NDVI, daily weather, and CDL crop labels into
  a single aligned dashboard with generated callouts, or when comparing several years
  of the same field on a shared time axis.
license: Apache-2.0
metadata:
  author: Clayton Young / Superior Byte Works, LLC (@borealBytes)
  version: "0.1.0"
  skill-author: Clayton Young / Superior Byte Works, LLC (@borealBytes)
  skill-version: "0.1.0"
---

# Field-Season Storyline

Use this nested skill when the question is *"what happened in this field this season?"*
It joins the three layers a built runtime already holds — Sentinel-2 NDVI, daily NASA
POWER weather, and the CDL crop label — onto one time axis and writes one dashboard per
field-year plus the tables behind it.

It is a storytelling layer, not an analysis layer. Crop-rotation composition, cross-field
comparison, and statistics live in the sibling [field-eda](../field-eda/SKILL.md) skill.

## Start Here

- Read [README.md](README.md) for scope, run command, output layout, and limits.
- Read [INDEX.md](INDEX.md) for file-level navigation.
- Read [references/data-contract.md](references/data-contract.md) before pointing the
  tool at a new runtime or changing a loader.
- Read [references/figure-specs.md](references/figure-specs.md) before changing a panel.
- Read [references/events.md](references/events.md) before changing a threshold or a
  suppression guard.
- Read [examples/assignment-3/README.md](examples/assignment-3/README.md) to reproduce
  the three-year `ia-r3` gallery.
- Read [PROVENANCE.md](PROVENANCE.md) before changing sources, defaults, or methods.

## Quick Run

From the repository root, with a runtime already built:

```bash
export DATA_PIPELINE_DATA_ROOT="$HOME/my-farm-advisor-runtime"
P="$HOME/my-farm-advisor-runtime/data-pipeline/.venv/bin/python"

$P my-farm-advisor/eda/field-season-storyline/run_field_season_storyline.py \
    --grower ia-grower --farm iowa-demo-farm --field ia-r3 --dry-run

$P my-farm-advisor/eda/field-season-storyline/run_field_season_storyline.py \
    --grower ia-grower --farm iowa-demo-farm --field ia-r3 --years 2021 2022 2023
```

Outputs land under
`${DATA_PIPELINE_DATA_ROOT}/data-pipeline/eda/field-season-storyline/<run-id>/`.

## Routing Notes

- Invoke this skill for one field across one or more years, where the deliverable is a
  figure a person reads left to right.
- Do not use it for cross-field comparison, rotation statistics, or soil; route those to
  `field-eda` or the soil subtree.
- Do not use it to interpolate NDVI to daily values. Scenes are observations; the line
  between them is a connector, and gaps wider than 35 days are drawn dashed.
- One field across several years is a stronger story than one dramatic year. Prefer
  complete coverage over drama, and say which years were skipped and why.
- Generated figures stay in the runtime. Commit only reviewed gallery figures under
  `examples/**/output/`, per the repository asset policy.
