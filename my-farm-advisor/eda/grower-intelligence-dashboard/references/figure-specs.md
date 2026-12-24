# Figure Specifications

All figures are built by `src/grower_dashboard/charts.py` from the assembled dataset and
rendered by `scripts/render_gallery.py` for the committed gallery. The interactive app
shows the same figures plus additional tabs. Every figure follows the repository's
five-point gate in `CONTRIBUTING.md`:

1. no empty or under-covered panels;
2. legible labels at README size;
3. annotations/legends do not cover data;
4. colourbar/legend semantics match continuous vs categorical data;
5. title, units, and framing stand alone (and map frame contract: north arrow,
   attribution, clear spatial context).

## Palette

Okabe–Ito colorblind-safe categorical palette: Corn `#D55E00`, Soybeans `#0072B2`,
Grass/Pasture `#009E73`, Other `#8C8C8C`. Continuous metrics use bounded Plotly scales:
scouting priority / crop stress `YlOrRd` 0–100, soil health / variability `RdYlGn` 0–100,
peak NDVI `YlGn` 0–1.

## Figures

### 1. Field map — `field_map_scouting_priority.png` (app also switches metric)

- **Question:** Where are the grower's fields and which high-priority ones sit together?
- **Encoding:** field polygons colored by the chosen metric with basemap context
  (OpenStreetMap), field-id labels, north arrow, and source attribution. Categorical
  crop map uses discrete legend; continuous maps use a titled 0–100/0–1 colorbar.
- **Extent:** auto-computed from field geometry with ~30 % padding so edge labels,
  north arrow, and attribution never clip. EPSG:4326 web map (OpenStreetMap basemap);
  attribution and north arrow are the map-frame contract for this web-basemap view.
- **Caveat:** basemap tiles are context only; boundaries are the source of truth.

### 2. Scouting priority — `scouting_priority.png`

- **Question:** Which fields should be scouted first?
- **Encoding:** horizontal bars sorted by Scouting Priority Score (descending from top),
  bar color = reference-year crop (categorical), value labels at bar ends.
- **Caveat:** screening ranking, not a prescription.

### 3. Peak NDVI by field — `peak_ndvi_by_field.png`

- **Question:** How did peak canopy greenness compare in the reference year?
- **Encoding:** horizontal bars per field sorted descending, fixed 0–1 scale, dashed
  grower-mean line with label above, values inside bars, covariance hover.
- **Caveat:** peak NDVI is the maximum scene mean; it hides timing and in-field spread.

### 4. Soil condition pH vs organic matter — `soil_condition_ph_om.png`

- **Question:** Where do fields sit on the pH/OM plane relative to the 6.0–7.0 optimum?
- **Encoding:** bubble position pH vs OM %, size = acres, color = Soil Health Score
  (0–100 `RdYlGn`), green band = pH optimum, explicit non-overlapping field labels.
- **Caveat:** source label in hover (SSURGO primary vs SoilGrids fallback).

### 5. Soil source comparison — `soil_health_source_comparison.png`

- **Question:** Do SSURGO and SoilGrids agree on relative soil health?
- **Encoding:** per-field dumbbell lines connecting SSURGO (primary) and SoilGrids 250 m
  scores, legend above plot, gap annotated. App also shows pH and OM property comparison
  bars for the same pairs.
- **Caveat:** SoilGrids lacks drainage/AWC and runs systematically higher; gap is method
  difference, not ground truth.

### 6. Weather by year — `weather_by_year.png`

- **Question:** How did seasonal rainfall and heat accumulation vary across years?
- **Encoding:** two stacked panels for 2021–2025: season precipitation bars with
  value labels and selected year highlighted orange + shaded band; GDD line with point
  labels. Grower-wide NASA POWER series.
- **Caveat:** 2024–2025 are climate context only (no crop/NDVI join past 2023 cutoff).

### 7. Field season storyline — `field_storyline.png`

- **Question:** When did NDVI rise/peak and how did precipitation line up for the detail
  field-year?
- **Encoding:** two stacked panels on a shared date axis: Sentinel-2 NDVI scene points
  with segment breaks over gaps >35 days; daily precipitation bars. Selected field and
  crop in title.
- **Caveat:** scenes only; gaps stay unconnected, never interpolated.

### 8. Crop rotation history — `crop_rotation_history.png`

- **Question:** What rotation is each field running?
- **Encoding:** field × CDL-year heatmap cells labelled with dominant crop (2019–2023),
  discrete crop colour legend.
- **Caveat:** CDL class label, not a management record.

Additional interactive figures in `app.py` (soil score composition, crop acreage,
correlation heatmap, daily weather detail, soil property comparison) follow the same
encoding rules.

## Five-point review verdict

Rendered PNGs from `scripts/render_gallery.py` were inspected at full size and README
width after the final chart edits. Verdict for all eight committed gallery figures:

| Gate item | Map | Scouting | Peak NDVI | Soil pH/OM | Soil compare | Weather | Storyline | Rotation |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| No empty/under-covered panel | pass | pass | pass | pass | pass | pass | pass | pass |
| Legible labels at README size | pass | pass | pass | pass | pass | pass | pass | pass |
| Annotations/legends do not cover data | pass | pass | pass | pass | pass | pass | pass | pass |
| Colour semantics match data type | pass | pass | pass | pass | pass | pass | pass | pass |
| Title + context stand alone / map contract | pass | pass | pass | pass | pass | pass | pass | pass |

Fixes made during review:

- Map view auto-fit now uses Plotly's 512 px tile math on both axes with padding so the
  northern and southern fields and their labels stay inside the frame; north arrow and
  attribution are pinned in opposite corners.
- Scouting bars were reordered descending from top with crop colour instead of a
  redundant continuous colorbar; NDVI bars now place value labels inside bars so the
  grower-mean line does not collide with them.
- Weather panel background shading was confined to the selected year and the GDD label
  headroom was raised.
- Soil comparison scatter was replaced with a per-field dumbbell plus above-plot legend;
  soil pH/OM bubble labels were converted to explicit offset annotations to avoid
  overlap.
- Rotation heatmap cell text was fixed (no literal `True` text) and categorical legend
  retained.

Re-review is required whenever `charts.py` or `render_gallery.py` changes.
