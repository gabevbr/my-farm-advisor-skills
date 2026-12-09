# Field-Season Storyline Index

File-level navigation for the `field-season-storyline` subskill. Start with
[SKILL.md](SKILL.md) for routing and [README.md](README.md) for the human overview.

## Entry points

- [`run_field_season_storyline.py`](run_field_season_storyline.py) — checkout runner;
  adds `src/` to the path and calls the CLI.
- [`src/field_season/cli.py`](src/field_season/cli.py) — argument parsing, year
  selection, output layout, and the run summary.
- [`src/field_season/__main__.py`](src/field_season/__main__.py) — `python -m
  field_season` from the `src` directory.

## Pipeline modules

- [`src/field_season/loaders.py`](src/field_season/loaders.py) — runtime root
  resolution, boundary, weather table discovery, CDL per year, Sentinel manifest, and
  per-scene NDVI sampling inside the field polygon.
- [`src/field_season/metrics.py`](src/field_season/metrics.py) — daily GDD, season mask,
  season totals, cumulative curve, 50 % accumulation date.
- [`src/field_season/events.py`](src/field_season/events.py) — rain, dry-spell, heat,
  cool-spell, and NDVI rise/dip rules with their suppression guards.
- [`src/field_season/captions.py`](src/field_season/captions.py) — deterministic caption
  assembly and the per-kind event selection for the summary box.
- [`src/field_season/figures.py`](src/field_season/figures.py) — the four-panel
  dashboard, shared axis, callouts, and caption box.
- [`src/field_season/storyline.py`](src/field_season/storyline.py) — assembles a
  field-year into loaders + metrics + events + caption; builds the CSV tables.
- [`src/field_season/manifest.py`](src/field_season/manifest.py) — input hashes, scene
  inventory, thresholds, environment versions, warnings.

## Tests

Each file runs directly with the runtime interpreter; no network and no on-disk fixtures
except the synthetic runtime that `test_loaders.py` builds in a temp directory.

- [`src/field_season/tests/test_metrics.py`](src/field_season/tests/test_metrics.py) —
  GDD cap/floor, mean method, season window across years, leap year, totals, half-date.
- [`src/field_season/tests/test_events.py`](src/field_season/tests/test_events.py) —
  every rule plus each suppression guard (wide NDVI gap, cloudy scene, winter dryness,
  short runs, storm reset).
- [`src/field_season/tests/test_captions.py`](src/field_season/tests/test_captions.py) —
  determinism, percentage units, event cap, empty-event fallback.
- [`src/field_season/tests/test_loaders.py`](src/field_season/tests/test_loaders.py) —
  synthetic runtime round trip: boundary, weather, CDL, manifest, NDVI statistics.
- [`src/field_season/tests/test_manifest.py`](src/field_season/tests/test_manifest.py) —
  thresholds, input hashing, scene inventory, warning round trip.

```bash
P="$HOME/my-farm-advisor-runtime/data-pipeline/.venv/bin/python"
for t in my-farm-advisor/eda/field-season-storyline/src/field_season/tests/test_*.py; do
  "$P" "$t"
done
```

## References

- [references/data-contract.md](references/data-contract.md) — runtime inputs, columns,
  discovery rules, output schemas, warning semantics.
- [references/figure-specs.md](references/figure-specs.md) — panel encodings, annotation
  placement, and the review verdict for each gallery figure.
- [references/events.md](references/events.md) — every threshold and guard, with the
  reason it exists and a worked example.
- [examples/assignment-3/README.md](examples/assignment-3/README.md) — reproduce the
  `ia-r3` 2021–2023 gallery and verify its numbers.
- [PROVENANCE.md](PROVENANCE.md) — source and method provenance.
- [AGENTS.md](AGENTS.md) — agent-facing working rules for this subtree.
