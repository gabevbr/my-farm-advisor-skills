# Figure Specifications

All figures are built by `src/grower_dashboard/charts.py` from the assembled dataset and
rendered by `scripts/render_gallery.py` for the committed gallery. The app shows the same
figures plus additional tabs. The reviewer renders eight figures for each demo grower
into `examples/final-project/output/<grower>/` (Iowa `ia-grower`, Illinois `il-grower`,
Nebraska `ne-grower`; 24 PNGs total, all under 1 MB), each with a context subtitle
naming the grower, farm, location, reference year, and field count. Every figure follows
the repository's five-point gate in `CONTRIBUTING.md`:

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
peak NDVI `YlGn` 0–1. Every text element on every chart (titles, subtitles, axes, ticks,
legends, colorbars, annotations, hover labels, and map labels) is explicit `#000000` on
the white chart canvas; dashboard calls pass `theme=None` so Streamlit light/dark themes
cannot override chart text colours.

## Figures

### 1. Field map — `field_map_scouting_priority.png` (app also switches metric)

- **Question:** Where are the grower's fields and which high-priority ones sit together?
- **Encoding:** field polygons colored by the chosen metric with basemap context
  (OpenStreetMap), short field-suffix labels (`r1`…`r10`) when suffixes are unique, north
  arrow, and source attribution. Categorical crop map uses discrete legend; continuous
  maps use a titled 0–100/0–1 colorbar.
- **Extent:** auto-computed from field geometry with ~30 % padding so edge labels,
  north arrow, and attribution never clip. EPSG:4326 web map (OpenStreetMap basemap);
  attribution and north arrow are the map-frame contract for this web-basemap view.
- **Caveat:** basemap tiles are context only; boundaries are the source of truth. Full
  `field_id` is kept in hover and tables; short suffixes avoid MapLibre hiding colliding
  long IDs (observed on Nebraska `ne-r4`/`ne-r10`).

### 2. Scouting priority — `scouting_priority.png`

- **Question:** Which fields should be scouted first?
- **Encoding:** horizontal bars sorted by Scouting Priority Score (descending from top),
  bar color = reference-year crop (categorical), value labels at bar ends.
- **Caveat:** screening ranking, not a prescription.

### 3. Peak NDVI by field — `peak_ndvi_by_field.png`

- **Question:** How did peak canopy greenness compare in the reference year?
- **Encoding:** horizontal bars per field sorted descending, fixed 0–1 scale, dashed
  grower-mean line with label above, black value labels outside bar ends, covariance hover.
- **Caveat:** peak NDVI is the maximum scene mean; it hides timing and in-field spread.

### 4. Soil condition pH vs organic matter — `soil_condition_ph_om.png`

- **Question:** Where do fields sit on the pH/OM plane relative to the 6.0–7.0 optimum?
- **Encoding:** bubble position pH vs OM %, size = acres, color = Soil Health Score
  (0–100 `RdYlGn`), green band = pH optimum, field labels placed by greedy pixel-space
  collision avoidance with leader lines; the optimum-band annotation is centred in the
  visible portion of the band.
- **Caveat:** source label in hover (SSURGO primary vs SoilGrids fallback). Where two
  bubbles overlap physically (Illinois `il-r6`/`il-r2`), the data overlap is truthful;
  labels remain legible via leader lines. When the axis shows only part of 6.0–7.0
  (Nebraska pH 5.72–6.47), the annotation centres on the visible segment.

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

Re-review performed after the three-grower regeneration and the black-chart-text pass on
the final rendered PNGs at full size and README width. Every one of the 24 committed
figures passes all five gate items. All titles, subtitles, axis titles, tick labels,
legends, colorbar titles/ticks, annotations, and map labels are black and legible on the
white canvas; no light/grey chart text remains, including in dark Streamlit mode.
Gate columns: **A** no empty/under-covered panels; **B** legible labels at README
size; **C** annotations/legends do not cover data; **D** colour semantics match
continuous vs categorical; **E** title + context stand alone (including map frame
contract: local framing, north arrow, attribution, basemap under polygons).

### Iowa Grower — `output/ia-grower/` (8 PNGs)

| Figure file | A | B | C | D | E | Review note |
| --- | --- | --- | --- | --- | --- | --- |
| `field_map_scouting_priority.png` | pass | pass | pass | pass | pass | All 10 short labels (`r1`–`r10`) visible; context subtitle names grower/farm/year/10 fields; north arrow and attribution intact. |
| `scouting_priority.png` | pass | pass | pass | pass | pass | Descending order, crop colours, value labels clear of bars, subtitle present. |
| `peak_ndvi_by_field.png` | pass | pass | pass | pass | pass | Black values outside bar ends, mean line/label above bars, 0–1 axis. |
| `soil_condition_ph_om.png` | pass | pass | pass | pass | pass | Labels placed without collisions using leader lines; pH 6–7 optimum band annotation visible; bubbles legible. |
| `soil_health_source_comparison.png` | pass | pass | pass | pass | pass | Dumbbells separated, legend above plot, gaps annotated, continuous 0–100 scale. |
| `weather_by_year.png` | pass | pass | pass | pass | pass | 2023 highlight confined to 2023; GDD labels have headroom; subtitle states context-only years. |
| `field_storyline.png` | pass | pass | pass | pass | pass | Top-ranked `ia-r2` 2023 storyline; NDVI gap breaks preserved, precipitation on shared axis. |
| `crop_rotation_history.png` | pass | pass | pass | pass | pass | 10×5 labelled cells, discrete crop legend, no stray text. |

### Illinois Grower — `output/il-grower/` (8 PNGs)

| Figure file | A | B | C | D | E | Review note |
| --- | --- | --- | --- | --- | --- | --- |
| `field_map_scouting_priority.png` | pass | pass | pass | pass | pass | All 10 short labels visible in the Iroquois County frame; context subtitle and map contract present. |
| `scouting_priority.png` | pass | pass | pass | pass | pass | Top field `il-r10` first; crop colours and value labels clear. |
| `peak_ndvi_by_field.png` | pass | pass | pass | pass | pass | Fixed 0–1 scale, mean line clear of black value labels outside bar ends. |
| `soil_condition_ph_om.png` | pass | pass | pass | pass | pass | Collision-free labels/leader lines; `il-r6`/`il-r2` bubbles overlap physically but labels stay readable; optimum band annotation visible. |
| `soil_health_source_comparison.png` | pass | pass | pass | pass | pass | Wide SSURGO–SoilGrids gaps visible without label collisions; legend above. |
| `weather_by_year.png` | pass | pass | pass | pass | pass | 2023 reference highlight and five-year context legible. |
| `field_storyline.png` | pass | pass | pass | pass | pass | Top-ranked `il-r10` 2023 storyline; gaps unconnected. |
| `crop_rotation_history.png` | pass | pass | pass | pass | pass | Labelled rotation cells and discrete legend legible. |

### Nebraska Grower — `output/ne-grower/` (8 PNGs)

| Figure file | A | B | C | D | E | Review note |
| --- | --- | --- | --- | --- | --- | --- |
| `field_map_scouting_priority.png` | pass | pass | pass | pass | pass | All 10 short labels present after the suffix change (restores `r4`/`r10` that MapLibre hid as long IDs); `r4` and `r1` sit adjacent but are readable; map contract intact. |
| `scouting_priority.png` | pass | pass | pass | pass | pass | Top field `ne-r6` first; labels clear. |
| `peak_ndvi_by_field.png` | pass | pass | pass | pass | pass | Black value labels outside bar ends, mean line clear. |
| `soil_condition_ph_om.png` | pass | pass | pass | pass | pass | Labels collision-free with leader lines; pH axis ends at ~6.47 so the optimum band annotation is centred in the visible 6.0–6.47 segment. |
| `soil_health_source_comparison.png` | pass | pass | pass | pass | pass | Small well-drained gaps visible with negative `ne-r8` gap readable; legend above. |
| `weather_by_year.png` | pass | pass | pass | pass | pass | 2023 highlight and labels clear; context-only 2024–2025 noted. |
| `field_storyline.png` | pass | pass | pass | pass | pass | Top-ranked `ne-r6` 2023 storyline; scenes and precipitation aligned. |
| `crop_rotation_history.png` | pass | pass | pass | pass | pass | Repeated-corn fields readable; discrete legend present. |

Fixes made during this review cycle (re-review re-triggered by `charts.py` and
`render_gallery.py` edits):

- Replaced all chart text colours with explicit `#000000` through a shared
  `_force_black_chart_text` helper and passed `theme=None` to every `st.plotly_chart`
  call, fixing dark-mode Streamlit theme override that rendered light grey/white text on
  white chart canvases. Moved NDVI value labels outside bars in black for contrast.
- Added per-grower context subtitles (`title.subtitle`) with adjusted margins/height so
  every figure stands alone without the README context.
- Switched map labels to short unique field suffixes (`r1`…`r10`) after MapLibre hid
  colliding long labels (`ne-r4`/`ne-r10`); full IDs remain in hover and tables.
- Replaced fixed soil pH/OM label offsets with greedy pixel-space collision avoidance,
  leader lines, and an optimum-band annotation centred on the visible band.
- Generalised `render_gallery.py` to render all three growers into `output/<grower>/`
  using each grower's top-ranked scouting field for the storyline figure.

Re-review is required whenever `charts.py` or `render_gallery.py` changes.
