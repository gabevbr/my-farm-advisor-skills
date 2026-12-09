# Field-Season Storyline Agent Notes

Working rules for agents editing or running this subtree.

## Read order

1. [SKILL.md](SKILL.md) — when to invoke and where to start.
2. [README.md](README.md) — scope, run command, outputs, limits.
3. [references/data-contract.md](references/data-contract.md) — before touching loaders
   or column assumptions.
4. [references/events.md](references/events.md) — before changing any threshold or guard.
5. [references/figure-specs.md](references/figure-specs.md) — before changing a panel.

## Hard rules

- **Never invent daily NDVI.** Scenes are plotted where observed. A connector wider than
  35 days is dashed and must not be smoothed, resampled, or labelled as a trend.
- **Never loosen a guard to make a year look better.** If a dip disappears when cloud
  masking improves, the dip was the artifact.
- **Keep thresholds in one place.** They live in `metrics.py` and `events.py`; the
  caption and the manifest read the same constants. Do not restate a threshold in prose
  code.
- **Crop purity travels with the crop name.** A CDL label at 82 % is not the same claim
  as 98 %.
- **Runtime data stays out of Git.** Never commit generated `figures/`, `tables/`,
  `manifest.json`, `captions.json`, or the runtime itself. Commit only reviewed gallery
  figures under `examples/**/output/`.
- **No hard-coded farm prefixes.** Weather and CDL tables are discovered by glob; keep it
  that way.
- **One field, several years.** If a year lacks CDL, NDVI, or weather, exclude it and say
  why. Do not silently render a partial year.

## When changing a figure

- Re-render and inspect every year the changed renderer draws, not just the one you meant
  to change.
- Re-check the five-point gate from `CONTRIBUTING.md`: no empty or under-covered panels,
  legible labels at README size, annotation placement that does not cover data,
  colour/encoding semantics that match the data type, and a title plus summary box that
  stand alone.
- Confirm the caption numbers against the generated CSVs, not against the previous
  figure.
- Record the review verdict in the commit message.

## When changing an event rule

- Add or update the corresponding case in `tests/test_events.py`, including the
  suppression path.
- Update [references/events.md](references/events.md) in the same commit.
- If the change alters a published number in
  [examples/assignment-3/README.md](examples/assignment-3/README.md), update that snapshot
  and say why it moved.

## Validation

From the repository root:

```bash
./scripts/validate.sh

P="$HOME/my-farm-advisor-runtime/data-pipeline/.venv/bin/python"
for t in my-farm-advisor/eda/field-season-storyline/src/field_season/tests/test_*.py; do
  "$P" "$t"
done
```
