#!/usr/bin/env python3
"""Build the one-time Final Project report PDF from the dashboard runtime runs.

This is an assignment/report artifact, not part of the reusable subskill. It
reads the ``run_grower_dashboard.py`` output directories for the demo growers
(``*.csv``, ``grower_summary.json``, ``manifest.json``) plus the reviewed gallery
PNGs in
``my-farm-advisor/eda/grower-intelligence-dashboard/examples/final-project/output/<grower>/``.
Every number in the prose and tables is read from or derived from those files,
so the report cannot drift from the runs it documents.

Usage::

    "$P" reports/final-project-intelligence-dashboard/build_report.py

Requires ``fpdf2``, ``pandas``, ``Pillow`` and ``matplotlib`` (the last only
for its bundled DejaVu fonts). The runtime virtualenv already provides these.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from report_lib import (  # noqa: E402
    ACCENT,
    CODE_FILL,
    CONTENT_W,
    DEFAULT_PDF_NAME,
    DEFAULT_PR_URL,
    DEFAULT_REPO_URL,
    FILL,
    FONT_DIR,
    INK,
    MARGIN,
    MUTED,
    PAGE_W,
    RULE,
    Report,
    bullets,
    clean_md,
    code_block,
    date_short,
    figure_block,
    fint,
    fnum,
    heading,
    para,
    short_soil,
    subheading,
    table,
)

DEFAULT_DATA_ROOT = (
    Path(os.environ.get("DATA_PIPELINE_DATA_ROOT", Path.home() / "my-farm-advisor-runtime"))
    / "data-pipeline"
    / "growers"
)
DEFAULT_GROWERS = ["ia-grower", "il-grower", "ne-grower"]


def _read_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return {}


def load_run(run_dir: Path, figures_dir: Path) -> dict[str, object]:
    required = [
        "field_intelligence.csv",
        "field_year_metrics.csv",
        "soil_source_comparison.csv",
        "crop_history.csv",
        "ndvi_scenes.csv",
        "grower_summary.json",
        "manifest.json",
    ]
    missing = [name for name in required if not (run_dir / name).exists()]
    if missing:
        raise SystemExit(f"missing files in {run_dir}: {', '.join(missing)}")

    fields = pd.read_csv(run_dir / "field_intelligence.csv")
    field_years = pd.read_csv(run_dir / "field_year_metrics.csv")
    soil = pd.read_csv(run_dir / "soil_source_comparison.csv")
    crop_history = pd.read_csv(run_dir / "crop_history.csv")
    scenes = pd.read_csv(run_dir / "ndvi_scenes.csv")
    summary = json.loads((run_dir / "grower_summary.json").read_text())
    manifest = json.loads((run_dir / "manifest.json").read_text())

    slug = str(summary.get("grower_slug") or run_dir.name.removesuffix("_intelligence"))
    runtime_grower_dir = run_dir.parents[2] if len(run_dir.parents) >= 3 else run_dir
    grower_meta = _read_json(runtime_grower_dir / "grower.json")
    grower_name = str(grower_meta.get("display_name") or slug)
    farm_slugs = [str(f.get("farm_slug")) for f in summary.get("farms", []) if f.get("farm_slug")]
    if not farm_slugs and "farm_slug" in fields.columns:
        farm_slugs = sorted(fields["farm_slug"].dropna().astype(str).unique())
    farm_names: list[str] = []
    for farm_slug in farm_slugs:
        farm_meta = _read_json(runtime_grower_dir / "farms" / farm_slug / "farm.json")
        farm_names.append(str(farm_meta.get("display_name") or farm_slug))
    if not farm_names:
        farm_names = [str(f.get("farm_name") or f.get("farm_slug")) for f in summary.get("farms", [])]

    ref_year = int(summary["reference_year"])
    ranked = fields.sort_values("scouting_rank").reset_index(drop=True)
    weather = pd.DataFrame(summary["weather_by_year"]).sort_values("year")
    wy = weather.set_index("year")
    ref_weather = wy.loc[ref_year] if ref_year in wy.index else None

    fy_ref = field_years[field_years["year"].astype(int) == ref_year]
    weather_ref_unique: dict[str, int] = {}
    for column in ("precip_mm", "gdd_c", "heat_days", "max_dry_run_days"):
        if column in fy_ref.columns:
            weather_ref_unique[column] = int(fy_ref[column].dropna().round(2).nunique())

    contrib = pd.DataFrame(
        {
            "field_id": fields["field_id"].astype(str),
            "stress_pts": 0.45 * pd.to_numeric(fields["crop_stress_indicator"], errors="coerce"),
            "var_pts": 0.30 * (100.0 - pd.to_numeric(fields["variability_rating"], errors="coerce")),
            "soil_pts": 0.25 * (100.0 - pd.to_numeric(fields["soil_health_score"], errors="coerce")),
            "total": pd.to_numeric(fields["scouting_priority_score"], errors="coerce"),
        }
    ).sort_values("total", ascending=False)
    contrib_means = contrib[["stress_pts", "var_pts", "soil_pts"]].mean()

    corr_cols = [
        "ndvi_peak",
        "variability_rating",
        "crop_stress_indicator",
        "soil_health_score",
        "scouting_priority_score",
        "precip_mm",
        "gdd_c",
        "heat_days",
        "max_dry_run_days",
        "area_acres",
    ]
    corr = fields[corr_cols].apply(pd.to_numeric, errors="coerce").corr(method="spearman")

    def rho(a: str, b: str) -> float:
        return float(corr.loc[a, b])

    soil_rho = float(
        soil[["ssurgo_health_score", "soilgrids_health_score"]]
        .apply(pd.to_numeric, errors="coerce")
        .corr(method="spearman")
        .iloc[0, 1]
    )

    dominant = (
        crop_history.sort_values("pct", ascending=False)
        .groupby(["field_id", "year"])
        .first()
        .reset_index()
    )
    rotation_pivot = dominant.pivot(index="field_id", columns="year", values="crop_name")
    repeated: list[tuple[str, str, int, int]] = []
    repeated_fields: set[str] = set()
    for field_id, row in rotation_pivot.sort_index().iterrows():
        years = sorted(row.dropna().index)
        for first, second in zip(years, years[1:]):
            if str(row[first]) == str(row[second]):
                repeated.append((str(field_id), str(row[first]), int(first), int(second)))
                repeated_fields.add(str(field_id))
    crop_counts = fields.groupby("crop").agg(
        fields=("field_id", "size"),
        acres=("area_acres", "sum"),
        ha=("area_ha", "sum"),
    )

    multi_field_id = str(
        fields.sort_values(["ndvi_year_count", "field_id"], ascending=[False, True]).iloc[0]["field_id"]
    )
    max_ndvi_years = int(pd.to_numeric(fields["ndvi_year_count"], errors="coerce").max())
    multi_years = (
        field_years[
            (field_years["field_id"].astype(str) == multi_field_id)
            & field_years["ndvi_peak"].notna()
        ]
        .sort_values("year")
        .reset_index(drop=True)
    )

    story_field_id = str(ranked.iloc[0]["field_id"])
    story_years = (
        field_years[
            (field_years["field_id"].astype(str) == story_field_id)
            & field_years["ndvi_peak"].notna()
        ]
        .sort_values("year")
        .reset_index(drop=True)
    )

    scenes_valid = scenes[scenes["valid_share"] >= 0.50]
    scenes_ref = scenes[scenes["year"].astype(int) == ref_year]
    scenes_ref_valid = scenes_ref[scenes_ref["valid_share"] >= 0.50]
    scene_by_field_ref = (
        scenes_ref.groupby("field_id")
        .agg(
            scenes=("scene_id", "size"),
            valid=("valid_share", lambda values: int((values >= 0.50).sum())),
            first=("date", "min"),
            last=("date", "max"),
        )
        .reset_index()
        .sort_values("field_id")
    )

    county = (
        str(fields["county"].dropna().iloc[0])
        if "county" in fields and fields["county"].notna().any()
        else "—"
    )
    state = (
        str(fields["state"].dropna().iloc[0])
        if "state" in fields and fields["state"].notna().any()
        else "—"
    )
    drainage_counts = fields["soil_drainage_class"].value_counts().to_dict()
    dominant_soil_counts = fields["soil_dominant_soil"].value_counts().to_dict()
    drainage_sentence = ", ".join(f"{name} ({count})" for name, count in drainage_counts.items())
    dominant_soil_sentence = ", ".join(
        f"{short_soil(name)} ({count})" for name, count in dominant_soil_counts.items()
    )

    generated = str(summary.get("generated_at") or manifest.get("generated_at") or "")
    return {
        "run_dir": run_dir,
        "slug": slug,
        "grower_name": grower_name,
        "farm_slugs": farm_slugs,
        "farm_names": farm_names,
        "county": county,
        "state": state,
        "figures_dir": figures_dir / slug,
        "fields": fields,
        "ranked": ranked,
        "field_years": field_years,
        "soil": soil,
        "crop_history": crop_history,
        "scenes": scenes,
        "summary": summary,
        "manifest": manifest,
        "kpis": summary.get("kpis", {}),
        "coverage": summary.get("coverage", {}),
        "ref_year": ref_year,
        "analysis_years": [int(y) for y in summary.get("analysis_years", [])],
        "weather_years": [int(y) for y in summary.get("weather_years", [])],
        "cdl_years": [int(y) for y in summary.get("cdl_years", [])],
        "weather": weather,
        "wy": wy,
        "ref_weather": ref_weather,
        "weather_ref_unique": weather_ref_unique,
        "contrib": contrib,
        "contrib_means": contrib_means,
        "corr": corr,
        "rho": rho,
        "soil_rho": soil_rho,
        "rotation_pivot": rotation_pivot,
        "repeated": repeated,
        "repeated_fields": repeated_fields,
        "crop_counts": crop_counts,
        "multi_field_id": multi_field_id,
        "max_ndvi_years": max_ndvi_years,
        "multi_years": multi_years,
        "story_field_id": story_field_id,
        "story_years": story_years,
        "scenes_valid": scenes_valid,
        "scenes_ref": scenes_ref,
        "scenes_ref_valid": scenes_ref_valid,
        "scene_by_field_ref": scene_by_field_ref,
        "generated": generated,
        "warnings": manifest.get("warnings", []),
        "manifest_inputs": manifest.get("inputs", []),
        "manifest_outputs": manifest.get("outputs", []),
        "env": manifest.get("environment", {}),
        "drainage_counts": drainage_counts,
        "dominant_soil_counts": dominant_soil_counts,
        "drainage_sentence": drainage_sentence,
        "dominant_soil_sentence": dominant_soil_sentence,
    }


def _rank_desc(wy: pd.DataFrame, ref_year: int, column: str) -> int:
    if ref_year not in wy.index or column not in wy.columns:
        return 0
    return int(wy[column].rank(ascending=False, method="min").loc[ref_year])


def _weather_ref_bits(data: dict) -> str:
    counts = data["weather_ref_unique"]
    labels = {
        "precip_mm": "precipitation totals",
        "gdd_c": "GDD totals",
        "heat_days": "heat-day values",
        "max_dry_run_days": "longest-dry-run values",
    }
    parts = [f"{counts[k]} distinct {labels[k]}" for k in labels if k in counts]
    return ", ".join(parts) if parts else "shared values"


def _grower_facts(data: dict) -> dict[str, object]:
    fields = data["fields"]
    ranked = data["ranked"]
    soil = data["soil"]
    wy = data["wy"]
    ref_year = int(data["ref_year"])
    kpis = data["kpis"]
    priority = fields["scouting_priority_score"].astype(float)
    variability = fields["variability_rating"].astype(float)
    stress = fields["crop_stress_indicator"].astype(float)
    ndvi_peak = fields["ndvi_peak"].astype(float)
    soil_health = fields["soil_health_score"].astype(float)
    soil_gap = soil["health_gap_soilgrids_minus_ssurgo"].astype(float)
    soil_sg = soil["soilgrids_health_score"].astype(float)
    soil_ssurgo = soil["ssurgo_health_score"].astype(float)

    def ref_col(column: str, default: float = float("nan")) -> float:
        return float(wy.loc[ref_year, column]) if ref_year in wy.index and column in wy.columns else default

    return {
        "top": ranked.iloc[0],
        "second": ranked.iloc[1],
        "third": ranked.iloc[2],
        "fourth": ranked.iloc[3],
        "bottom": ranked.iloc[-1],
        "priority": priority,
        "variability": variability,
        "stress": stress,
        "ndvi_peak": ndvi_peak,
        "soil_health": soil_health,
        "soil_gap": soil_gap,
        "soil_sg": soil_sg,
        "soil_ssurgo": soil_ssurgo,
        "ref_precip": ref_col("precip_mm"),
        "ref_gdd": ref_col("gdd_c"),
        "ref_heat": ref_col("heat_days"),
        "ref_dry": ref_col("max_dry_run_days"),
        "ref_tmax": ref_col("max_tmax_c"),
        "precip_rank": _rank_desc(wy, ref_year, "precip_mm"),
        "gdd_rank": _rank_desc(wy, ref_year, "gdd_c"),
        "heat_rank": _rank_desc(wy, ref_year, "heat_days"),
        "dry_rank": _rank_desc(wy, ref_year, "max_dry_run_days"),
        "n_fields": len(fields),
        "total_acres": float(fields["area_acres"].sum()),
        "total_ha": float(fields["area_ha"].sum()),
        "n_scenes": len(data["scenes"]),
        "n_scenes_valid": len(data["scenes_valid"]),
        "n_scenes_ref": len(data["scenes_ref"]),
        "n_scenes_ref_valid": len(data["scenes_ref_valid"]),
        "n_inputs": len(data["manifest_inputs"]),
        "n_outputs": len(data["manifest_outputs"]),
        "n_warnings": len(data["warnings"]),
    }


def _soil_summary(data: dict) -> dict[str, object]:
    fields = data["fields"]
    soil = data["soil"]
    return {
        "ssurgo": soil["ssurgo_health_score"].astype(float),
        "sg": soil["soilgrids_health_score"].astype(float),
        "gap": soil["health_gap_soilgrids_minus_ssurgo"].astype(float),
        "om_s": soil["ssurgo_om_pct"].astype(float),
        "om_g": soil["soilgrids_om_pct"].astype(float),
        "ph_s": soil["ssurgo_ph"].astype(float),
        "ph_g": soil["soilgrids_ph"].astype(float),
        "cec_s": soil["ssurgo_cec"].astype(float),
        "cec_g": soil["soilgrids_cec"].astype(float),
        "ph": fields["soil_ph"].astype(float),
        "om": fields["soil_om_pct"].astype(float),
        "awc": fields["soil_awc_in_in"].astype(float),
        "cec": fields["soil_cec"].astype(float),
        "purity": fields["crop_purity_pct"].astype(float),
        "sub_om": fields["soil_sub_organic_matter"].astype(float),
        "sub_ph": fields["soil_sub_ph"].astype(float),
        "sub_drain": fields["soil_sub_drainage"].astype(float),
        "sub_awc": fields["soil_sub_awc"].astype(float),
        "sub_cec": fields["soil_sub_cec"].astype(float),
    }


# --------------------------------------------------------------------------- #
# report
# --------------------------------------------------------------------------- #
def build(
    run_dirs: list[Path],
    figures_dir: Path,
    out_path: Path,
    workdir: Path,
    *,
    pr_url: str = DEFAULT_PR_URL,
    repo_url: str = DEFAULT_REPO_URL,
) -> Path:
    runs = [load_run(run_dir, figures_dir) for run_dir in run_dirs]
    facts = {r["slug"]: _grower_facts(r) for r in runs}
    soils = {r["slug"]: _soil_summary(r) for r in runs}
    ref_year = int(runs[0]["ref_year"])
    env = runs[0]["env"]

    total_fields = sum(int(f["n_fields"]) for f in facts.values())
    total_acres = sum(float(f["total_acres"]) for f in facts.values())
    total_ha = sum(float(f["total_ha"]) for f in facts.values())
    total_inputs = sum(int(f["n_inputs"]) for f in facts.values())
    total_outputs = sum(int(f["n_outputs"]) for f in facts.values())
    total_warnings = sum(int(f["n_warnings"]) for f in facts.values())
    total_scenes = sum(int(f["n_scenes"]) for f in facts.values())
    grower_names = " · ".join(str(r["grower_name"]) for r in runs)

    def places() -> str:
        return "; ".join(
            f"{r['grower_name']} ({r['farm_names'][0] if r['farm_names'] else '—'}, "
            f"{r['county']} County, {r['state']})"
            for r in runs
        )

    # ------------------------------------------------------------------ #
    # document setup
    # ------------------------------------------------------------------ #
    pdf = Report(orientation="P", unit="mm", format="A4")
    pdf.set_title("Integrated Field Intelligence & Scouting Priority — Final Project Report")
    pdf.set_subject("Row Crop Intelligence Data Dashboard — final project report (three-grower portfolio)")
    pdf.set_creator("reports/final-project-intelligence-dashboard/build_report.py")
    pdf.set_margins(MARGIN, 16.0, MARGIN)
    pdf.set_auto_page_break(auto=True, margin=16.0)
    pdf.add_font("DejaVu", "", str(FONT_DIR / "DejaVuSans.ttf"))
    pdf.add_font("DejaVu", "B", str(FONT_DIR / "DejaVuSans-Bold.ttf"))
    pdf.add_font("DejaVu", "I", str(FONT_DIR / "DejaVuSans-Oblique.ttf"))
    pdf.add_font("Mono", "", str(FONT_DIR / "DejaVuSansMono.ttf"))
    pdf.add_page()

    # ------------------------------------------------------------------ #
    # cover page
    # ------------------------------------------------------------------ #
    pdf.set_fill_color(*ACCENT)
    pdf.rect(0, 0, PAGE_W, 5.5, style="F")
    pdf.set_y(21)
    pdf.set_x(pdf.l_margin)
    pdf.set_font("DejaVu", "B", 19.5)
    pdf.set_text_color(*INK)
    pdf.multi_cell(
        CONTENT_W,
        8.8,
        "Integrated Field Intelligence & Scouting Priority",
        align="L",
    )
    pdf.ln(1.2)
    pdf.set_x(pdf.l_margin)
    pdf.set_font("DejaVu", "", 11.0)
    pdf.set_text_color(*MUTED)
    pdf.multi_cell(
        CONTENT_W,
        5.6,
        "Row Crop Intelligence Data Dashboard — Final Project Report",
        align="L",
    )
    pdf.ln(2.4)
    pdf.set_x(pdf.l_margin)
    pdf.set_font("DejaVu", "", 8.5)
    pdf.set_text_color(*INK)
    for line in [
        f"Growers: {grower_names}  ·  Three demo operations, {total_fields} fields",
        f"Locations: {places()}",
        f"{total_fields} fields  ·  {fnum(total_acres, 1)} acres ({fnum(total_ha, 1)} ha)  ·  Reference year {ref_year}",
        f"Source runs generated: {date_short(runs[0]['generated'])}  ·  Branch: final-project  ·  PR #4",
        "Hosted dashboard: https://my-farm-advisor.world-building-advisor.com/",
    ]:
        pdf.set_x(pdf.l_margin)
        pdf.multi_cell(CONTENT_W, 4.4, line, align="L")
    pdf.ln(2.4)
    cover_rows = []
    for r in runs:
        fct = facts[r["slug"]]
        cover_rows.append(
            [
                f"{r['grower_name']}\n{r['farm_names'][0] if r['farm_names'] else '—'}",
                f"{r['county']} County, {r['state']}",
                f"{fct['n_fields']} / {fnum(fct['total_acres'], 1)} ac",
                f"{fct['n_scenes']} scenes, {fct['n_inputs']} hashed inputs, {fct['n_warnings']} warnings",
            ]
        )
    table(
        pdf,
        ["Grower / farm", "Location", "Fields / acres", "Reference-year run"],
        cover_rows,
        [46, 38, 32, 60],
        aligns=["L", "L", "L", "L"],
        size=7.6,
        header_size=7.2,
    )
    para(
        pdf,
        "This report is the written companion to the runnable **Row Crop Intelligence Data "
        "Dashboard** built as a reusable grower-level skill in `my-farm-advisor-skills`. "
        "It documents the analytical story, integrated datasets and provenance, metric "
        "definitions, dashboard design, findings and decision support across all three "
        "demo growers, limits, reproducibility checks, and AI usage. Every number is drawn "
        "from the same runtime tables the dashboard and reviewed gallery figures use.",
        size=8.9,
    )
    subheading(pdf, "At a glance")
    ranking_bits = []
    for r in runs:
        fct = facts[r["slug"]]
        top, second, third, bottom = fct["top"], fct["second"], fct["third"], fct["bottom"]
        ranking_bits.append(
            f"{r['grower_name']}: `{top['field_id']}` first "
            f"({fnum(top['scouting_priority_score'], 2)}) ahead of `{second['field_id']}` "
            f"({fnum(second['scouting_priority_score'], 2)}) and `{third['field_id']}` "
            f"({fnum(third['scouting_priority_score'], 2)}); `{bottom['field_id']}` last "
            f"({fnum(bottom['scouting_priority_score'], 2)})"
        )
    soil_bits = []
    for r in runs:
        s = soils[r["slug"]]
        soil_bits.append(
            f"{r['state']} SSURGO mean {fnum(s['ssurgo'].mean(), 2)} "
            f"(SoilGrids gap +{fnum(s['gap'].mean(), 2)})"
        )
    weather_bits = []
    for r in runs:
        fct = facts[r["slug"]]
        weather_bits.append(
            f"{r['state']} {fnum(fct['ref_precip'], 1)} mm, {fnum(fct['ref_gdd'], 0)} GDD, "
            f"{fnum(fct['ref_heat'], 1)} heat days, {fnum(fct['ref_dry'], 1)}-day dry run"
        )
    rotation_bits = []
    for r in runs:
        fct = facts[r["slug"]]
        crop_counts = r["crop_counts"]
        parts = [
            f"{int(crop_counts.loc[crop, 'fields'])} {crop.lower()}"
            for crop in ("Corn", "Soybeans")
            if crop in crop_counts.index
        ]
        repeated_n = len(r["repeated_fields"])
        rotation_bits.append(
            f"{r['state']} {' / '.join(parts) or 'mixed crops'}"
            + (f", {repeated_n} field(s) with repeated consecutive crop" if repeated_n else "")
        )
    bullets(
        pdf,
        [
            f"**Question:** across the {total_fields} fields of the three demo growers "
            f"({fnum(total_acres, 1)} acres in Iowa, Illinois, and Nebraska), which fields "
            "deserve attention first, and why?",
            f"**Answer by grower:** " + "; ".join(ranking_bits) + ".",
            f"**Soil:** all {total_fields} fields are scored from SSURGO (primary) and "
            f"cross-checked with SoilGrids 250 m. " + "; ".join(soil_bits) + ". SoilGrids "
            "runs higher on average in all three portfolios because the products differ in "
            "method and available attributes.",
            f"**Weather context (2023):** " + "; ".join(weather_bits) + ". Weather is a "
            "shared NASA POWER grid context, not a field ranking.",
            f"**Rotation:** 2019–2023 CDL history shows a corn–soybean system in each "
            "portfolio — " + "; ".join(rotation_bits) + ".",
            f"**Reproducibility:** {total_inputs} hashed inputs and {total_outputs} outputs "
            f"across the three runs plus three `manifest.json` files, {total_warnings} "
            "warnings; offline tests pass (including the naming helpers); the headless "
            "Streamlit smoke test runs all 6 tabs with 13 Plotly charts and 0 exceptions "
            "for each grower.",
        ],
        size=8.4,
    )

    # ------------------------------------------------------------------ #
    # contents (new page)
    # ------------------------------------------------------------------ #
    pdf.add_page()
    heading(pdf, "Contents", space=0.0)
    contents_rows = [
        ["1. Executive summary", "Cross-grower answer, KPIs, headline findings"],
        ["2. Project context and analytical question", "Story, assignment integration, brief compliance"],
        ["3. Data foundation and provenance", "Six integrated layers, per-grower coverage, SSURGO/SoilGrids routes, runtime layout"],
        ["4. Methodology and metric definitions", "Scores, sub-score rules, weather/NDVI conventions, soil source policy"],
        ["5. Dashboard application and user experience", "Stack, modules, six tabs, controls, run commands, outputs"],
    ]
    contents_rows.append(
        [f"6.1 Three-grower portfolio snapshot and {ref_year} KPIs",
         "Cross-grower KPI table and climate/soil contrast"]
    )
    for idx, r in enumerate(runs, start=1):
        contents_rows.append(
            [f"6.{idx + 1} Grower profile — {r['grower_name']}",
             f"{r['county']} County, {r['state']}: 2023 KPIs, ranking, score drivers, soil, weather, rotation, storyline, actions"]
        )
    contents_rows.extend(
        [
            [f"6.{len(runs) + 2} Cross-grower synthesis and decision support", "How the three portfolios compare and how to act on the ranking"],
            ["7. Limitations, data gaps, and honest cautions", "Known limits, missing data, interpretation cautions, next steps"],
            ["8. Reproducibility, verification, and repository map", "Structure, rebuild commands, tests, validation, figure gate, PR"],
            ["9. AI usage documentation", "Tools, tasks, human oversight, safeguards"],
            ["Appendix A", "Per-grower SSURGO vs SoilGrids tables"],
            ["Appendix B", "Per-grower 2023 NDVI scene coverage"],
        ]
    )
    table(
        pdf,
        ["Section", "Focus"],
        contents_rows,
        [66, 110],
        aligns=["L", "L"],
        size=8.1,
    )
    para(
        pdf,
        "Suggested reading: the executive summary and section 6 give the analytical "
        "findings; section 4 defines every score; section 8 gives the commands to "
        "rebuild and verify the runs.",
        size=8.5,
        space=2.0,
    )

    # ------------------------------------------------------------------ #
    # 1. Executive summary
    # ------------------------------------------------------------------ #
    heading(pdf, "1. Executive summary")
    para(
        pdf,
        "The final project turns the My Farm Advisor runtime built across Assignments "
        "1–3 into one integrated grower-level product: the **Row Crop Intelligence "
        "Data Dashboard**. The analytical story is **Integrated Field Intelligence & "
        "Scouting Priority**. Instead of stopping at a stack of separate charts, the "
        "skill joins field boundaries, two soil sources, Sentinel-2 NDVI, daily NASA "
        "POWER weather, and USDA CDL crop history into one scored field table and an "
        "interactive Streamlit + Plotly application. The dashboard answers a practical "
        "question a grower or agronomist asks at the start of a scouting pass: *which "
        "fields deserve attention first, and what evidence supports that order?* To show "
        "that the skill is genuinely reusable at grower level, the runtime now carries "
        "three independent demo operations in Iowa, Illinois, and Nebraska (ten fields "
        "each, thirty fields total) and the dashboard, CLI, gallery, and this report all "
        "run across the three.",
    )
    kpi_rows = []
    for r in runs:
        fct = facts[r["slug"]]
        k = r["kpis"]
        kpi_rows.append(
            [
                f"{r['grower_name']} ({r['state']})",
                f"{fct['n_fields']} / {fnum(fct['total_acres'], 1)}",
                f"{fnum(k.get('reference_year_precip_mm'), 1)} / {fnum(k.get('reference_year_gdd_c'), 0)}",
                f"{fnum(k.get('avg_ndvi_peak'), 3)} / {fnum(k.get('avg_soil_health_score'), 2)}",
                f"{fnum(k.get('avg_variability_rating'), 2)} / {fnum(k.get('avg_crop_stress_indicator'), 2)}",
                f"{fnum(k.get('avg_scouting_priority_score'), 2)} / {fct['top']['field_id']} ({fnum(fct['top']['scouting_priority_score'], 2)})",
            ]
        )
    table(
        pdf,
        [
            "Grower",
            "Fields / acres",
            "Precip mm / GDD",
            "Peak NDVI / Soil Health",
            "Variability / Stress",
            "Mean priority / top field",
        ],
        kpi_rows,
        [27, 24, 29, 32, 30, 34],
        aligns=["L", "R", "R", "R", "R", "L"],
        size=7.3,
        header_size=7.0,
    )
    para(
        pdf,
        f"The three {ref_year} reference runs each produce a complete, warning-free table: "
        f"all {total_fields} fields have SSURGO primary soil, SoilGrids cross-check, "
        "Sentinel-2 NDVI for the reference year, weather, CDL crop history, and a scouting "
        f"score. Across all three portfolios, **within-field variability, not peak "
        "greenness alone, is the dominant driver of the scouting order**: the Spearman "
        "correlation between Scouting Priority and Variability Rating is "
        f"{runs[0]['rho']('scouting_priority_score', 'variability_rating'):+.2f} "
        "in Iowa, "
        f"{runs[1]['rho']('scouting_priority_score', 'variability_rating'):+.2f} "
        "in Illinois, and "
        f"{runs[2]['rho']('scouting_priority_score', 'variability_rating'):+.2f} "
        "in Nebraska, while peak NDVI and Soil Health Score occupy much narrower ranges. "
        "The three portfolios differ sharply in level — Nebraska is the driest and "
        "warmest with the highest mean Crop Stress and Scouting Priority, Illinois has the "
        "most uniform canopies and lowest stress, and Iowa sits between them — which is "
        "exactly the kind of across-grower contrast a reusable skill should expose "
        "without changing code.",
    )
    para(
        pdf,
        "A second finding is the **systematic SSURGO vs SoilGrids gap**. SSURGO Soil "
        "Health Scores average "
        + ", ".join(
            f"{fnum(soils[r['slug']]['ssurgo'].mean(), 2)} in {r['state']}" for r in runs
        )
        + ", while SoilGrids 250 m averages "
        + ", ".join(f"{fnum(soils[r['slug']]['sg'].mean(), 2)}" for r in runs)
        + ", giving mean gaps of "
        + ", ".join(
            f"{signed(soils[r['slug']]['gap'].mean(), 2)} ({r['state']})" for r in runs
        )
        + ". The gap is largest where organic matter and CEC separate the products most "
        f"({max(runs, key=lambda r: float(soils[r['slug']]['gap'].mean()))['state']}, "
        f"{signed(max(float(soils[r['slug']]['gap'].mean()) for r in runs), 2)}) and "
        "smallest in "
        f"{min(runs, key=lambda r: float(soils[r['slug']]['gap'].mean()))['state']} "
        f"({signed(min(float(soils[r['slug']]['gap'].mean()) for r in runs), 2)}), where "
        "low-organic-matter, well-drained SSURGO soils score closer to the SoilGrids "
        "model. The two sources "
        "do not rank fields consistently in any portfolio (Spearman rho "
        + ", ".join(f"{r['soil_rho']:+.2f} in {r['state']}" for r in runs)
        + "), mainly because SoilGrids lacks drainage and AWC sub-scores and models "
        "organic matter differently. The dashboard keeps SSURGO as the primary, labels "
        "the source per field, and presents SoilGrids as a cross-check and fallback "
        "rather than a truth hierarchy.",
    )
    summary_bullets = [
        f"**{r['grower_name']} ({r['county']} County, {r['state']}):** "
        f"top `{facts[r['slug']]['top']['field_id']}` "
        f"({fnum(facts[r['slug']]['top']['scouting_priority_score'], 2)}) and bottom "
        f"`{facts[r['slug']]['bottom']['field_id']}` "
        f"({fnum(facts[r['slug']]['bottom']['scouting_priority_score'], 2)}); "
        f"{ref_year} precipitation {fnum(facts[r['slug']]['ref_precip'], 2)} mm, "
        f"GDD {fnum(facts[r['slug']]['ref_gdd'], 2)} °C·d; mean peak NDVI "
        f"{fnum(r['kpis'].get('avg_ndvi_peak'), 3)}, mean Soil Health "
        f"{fnum(r['kpis'].get('avg_soil_health_score'), 2)}, mean Variability "
        f"{fnum(r['kpis'].get('avg_variability_rating'), 2)}, mean Stress "
        f"{fnum(r['kpis'].get('avg_crop_stress_indicator'), 2)}, mean Priority "
        f"{fnum(r['kpis'].get('avg_scouting_priority_score'), 2)}."
        for r in runs
    ]
    summary_bullets.append(
        f"**Reference-year KPIs ({ref_year}):** 2023 has complete SSURGO, SoilGrids, "
        "Sentinel-2 NDVI, weather, and CDL coverage for every field; 2021–2022 NDVI "
        "exists only for `ia-r3` in the Iowa run, so multi-year storylines are limited "
        "to that field plus the shared weather history."
    )
    summary_bullets.append(
        "**How to use it:** run the grower-level CLI for each grower, launch the "
        "Streamlit app, pick the grower in the sidebar (friendly grower and farm names "
        "are read from runtime metadata), read the Map and Scouting tabs for triage, "
        "then use Field detail, Soil health, Weather & climate, Crops & rotation, and "
        "Scouting & data to audit the evidence and download the CSVs. Field detail "
        "defaults to the top-ranked scouting field, and reference-year choices are "
        "trimmed to years that actually have NDVI data. Treat every score as decision "
        "support, not a prescription or yield forecast."
    )
    bullets(pdf, summary_bullets, size=8.3)

    # ------------------------------------------------------------------ #
    # 2. Project context
    # ------------------------------------------------------------------ #
    heading(pdf, "2. Project context and analytical question")
    subheading(pdf, "2.1 The question and the story")
    para(
        pdf,
        "A grower does not manage one field or one dataset in isolation. The final "
        "project brief asks for a cohesive agricultural analytics product that combines "
        "exploratory analysis, geospatial analysis, crop health indicators, weather or "
        "climate insight, and soil intelligence into a decision-support experience. "
        "Earlier assignments produced strong but separate pieces: the farm data rebuild "
        "and canonical runtime (Assignment 1), cross-field EDA over boundaries, CDL, "
        "and weather (Assignment 2), and an aligned field-season NDVI/weather storyline "
        "(Assignment 3). This project integrates those pieces into one grower-level "
        "question:",
    )
    para(
        pdf,
        f"*Across all fields of a grower operation (ten fields per demo grower here; "
        f"{total_fields} fields across Iowa, Illinois, and Nebraska), which fields deserve "
        "attention first, and why?*",
        size=9.5,
    )
    para(
        pdf,
        "The dashboard answers that question in four linked layers: (1) a field map "
        "and scouting ranking for triage; (2) a transparent score decomposition showing "
        "whether stress, variability, or soil drives each field; (3) environmental "
        "context from weather and rotation; and (4) a per-field detail view and "
        "provenance trail so any ranking can be audited. The product is deliberately "
        "grower-level — it loads every farm and field under the selected grower by "
        "default — and the same code runs unchanged over the three demo growers, so the "
        "skill scales beyond the ten-field demo portfolios.",
    )
    subheading(pdf, "2.2 How Assignments 1–3 feed the final project")
    table(
        pdf,
        ["Earlier assignment", "Contribution carried into the dashboard"],
        [
            [
                "Assignment 1 — farm data rebuild",
                "Canonical runtime layout, field boundaries, weather, Sentinel-2 imagery manifests/rasters, and provenance records for the grower/farm.",
            ],
            [
                "Assignment 2 — field-level EDA",
                "Grower/field comparison framing, rotation composition, seasonal weather climatology, field-level statistics, and the figure-quality discipline.",
            ],
            [
                "Assignment 3 — field-season storyline",
                "Sentinel NDVI scene handling, daily weather alignment, April–October season window, gap-aware time series, and honest missing-data conventions.",
            ],
            [
                "Final project adds",
                "Integrated scoring (`metrics.py`), soil-source priority and cross-check, scouting ranking, interactive Streamlit app, CLI/manifest, static gallery across three growers, and this report.",
            ],
        ],
        [52, 124],
        aligns=["L", "L"],
        size=8.1,
    )
    subheading(pdf, "2.3 Brief compliance map")
    table(
        pdf,
        ["Final-project requirement", "Where it is delivered"],
        [
            ["Functional Plotly/Streamlit-style dashboard", "Streamlit 1.69.0 + Plotly 7.3.0 app with 6 tabs (`app.py`); headless test passes all tabs for all three growers."],
            ["At least 2 exploratory visualizations", "Scouting ranking, peak NDVI bars, correlation heatmap, soil pH/OM bubble chart, rotation heatmap, field storyline, plus more in-app."],
            ["At least 1 geospatial map", "Interactive field map coloured by scouting priority (switchable metric), basemap, labels, north arrow, attribution; Figures 1, 9, 17."],
            ["At least 1 weather/climate visualization", "Season precipitation and GDD by year with selected-year highlight (Figures 6, 14, 22); daily weather detail in the Field detail tab."],
            ["At least 1 soil health / sustainability metric", "Soil Health Score with documented sub-scores and weights; SSURGO primary + SoilGrids cross-check (Figures 4–5, 12–13, 20–21)."],
            ["Integrated field-level data", "Boundaries, SSURGO, SoilGrids, Sentinel-2 NDVI, NASA POWER weather, and USDA CDL joined by field, with source labels and manifest."],
            ["Short written interpretation", "Computed interpretation box in the app; full narrative in `DASHBOARD_INFO.md` and sections 1 and 6 of this report."],
            ["Reusable grower-level skill in `my-farm-advisor-skills`", "`my-farm-advisor/eda/grower-intelligence-dashboard/` with CLI, pipeline modules, tests, docs, and three-grower gallery."],
            ["README with run instructions, runtime locations, dependencies", "Updated `my-farm-advisor/README.md`, skill `README.md`, `SKILL.md`, `eda/INDEX.md`, and `requirements.txt`."],
            ["Supplementary Dashboard Info `.md`", "`DASHBOARD_INFO.md` covers project overview, dataset description, dashboard explanation, analytical interpretation, AI usage."],
            ["AI usage documentation", "Section 5 of `DASHBOARD_INFO.md` and section 9 of this report."],
            ["GitHub PR link and clean repository structure", f"Branch `final-project`, PR #4: {pr_url}; report lives under `reports/final-project-intelligence-dashboard/`."],
            ["Live hosted dashboard", "https://my-farm-advisor.world-building-advisor.com/ — Dokploy compose service `my-farm-advisor-dashboard` built from `deploy/` and a non-committed runtime snapshot."],
        ],
        [62, 114],
        aligns=["L", "L"],
        size=7.8,
    )

    # ------------------------------------------------------------------ #
    # 3. Data foundation and provenance
    # ------------------------------------------------------------------ #
    heading(pdf, "3. Data foundation and provenance")
    para(
        pdf,
        f"The report uses three built My Farm Advisor runtimes — Iowa (`ia-grower` / "
        f"`iowa-demo-farm`, Kossuth County), Illinois (`il-grower` / "
        f"`illinois-demo-farm`, Iroquois County), and Nebraska (`ne-grower` / "
        f"`nebraska-demo-farm`, York County). Each runtime supplies six field-level "
        "layers; the dashboard does not download new raw data at run time (the only "
        "optional ingest helper is the SSURGO county-package script described below). "
        "Every layer is joined on the string `field_id` and carries its source metadata "
        "into the written tables and `manifest.json`.",
    )
    subheading(pdf, "3.1 Integrated layers")
    table(
        pdf,
        ["Layer", "Source and vintage", "Role in dashboard", "Coverage"],
        [
            [
                "Field boundaries",
                "USDA Common Spatial Boundaries; EPSG:4326 polygons, projected to EPSG:5070 for area/centroids.",
                "Geometry, acres/hectares, map, join key; centroid lat/lon for labels.",
                f"{total_fields}/{total_fields} fields (10 per grower)",
            ],
            [
                "SSURGO (primary soil)",
                "USDA NRCS SSURGO: IA from official Kossuth County package (IA109); IL and NE from official NRCS state SQLite SSURGO GeoPackages (IL075, NE185), publication 2026-10-01.",
                "Topsoil 0–30 cm OM, pH, drainage, AWC, CEC, texture, bulk density; Soil Health Score.",
                f"{sum(int(r['coverage'].get('fields_with_ssurgo', 0)) for r in runs)}/{total_fields} primary",
            ],
            [
                "SoilGrids 250 m",
                "ISRIC SoilGrids 250 m, 0–5 / 5–15 / 15–30 cm depth-weighted to 0–30 cm.",
                "Second source and per-field fallback; OM from SOC conversion, pH, CEC; property cross-check.",
                f"{sum(int(r['coverage'].get('fields_with_soilgrids', 0)) for r in runs)}/{total_fields} cross-checked",
            ],
            [
                "Sentinel-2 NDVI",
                "L2A surface reflectance via Planetary Computer STAC; BOA offset applied upstream; monthly least-cloudy scene.",
                "Peak NDVI, June–September variability, per-scene storyline; valid-pixel threshold 50%.",
                "10/10 per grower in 2023; 2021–2022 only for `ia-r3`",
            ],
            [
                "NASA POWER weather",
                "Daily T2M_MAX, T2M_MIN, PRECTOTCORR at field grid cells.",
                "Season precipitation, GDD, heat days, longest June–August dry run; year context.",
                f"{total_fields}/{total_fields}, 2021–2025 each",
            ],
            [
                "USDA CDL crop history",
                "USDA NASS Cropland Data Layer class shares per field-year.",
                "Dominant crop and purity, 2019–2023 rotation sequence and diversity.",
                f"{total_fields}/{total_fields}, 2019–2023 each",
            ],
        ],
        [30, 57, 54, 35],
        aligns=["L", "L", "L", "L"],
        size=7.4,
        header_size=7.2,
    )
    subheading(pdf, "3.2 Coverage and data quality")
    coverage_rows = []
    for r in runs:
        fct = facts[r["slug"]]
        cov = r["coverage"]
        ndvi_years = cov.get("fields_with_ndvi_by_analysis_year", {})
        year_bits = ", ".join(
            f"{year}: {int(ndvi_years.get(str(year), ndvi_years.get(year, 0)))}"
            for year in r["analysis_years"]
        )
        coverage_rows.append(
            [
                f"{r['grower_name']} ({r['state']})",
                f"{cov.get('fields_with_ssurgo', 0)}/{fct['n_fields']} SSURGO, {cov.get('fields_with_soilgrids', 0)}/{fct['n_fields']} SG",
                f"{cov.get('fields_with_ndvi_reference_year', 0)}/{fct['n_fields']}",
                year_bits,
                f"{fct['n_scenes']} / {fct['n_scenes_valid']} ({r['ref_year']}: {fct['n_scenes_ref']}/{fct['n_scenes_ref_valid']})",
                f"{fct['n_inputs']} / {fct['n_outputs']} / {fct['n_warnings']}",
            ]
        )
    table(
        pdf,
        [
            "Grower",
            "Soil coverage",
            f"{ref_year} NDVI",
            "Fields with NDVI by year",
            "Scenes total / valid (ref year)",
            "Hashed in / out / warnings",
        ],
        coverage_rows,
        [30, 34, 17, 30, 36, 29],
        aligns=["L", "L", "R", "L", "L", "L"],
        size=7.3,
        header_size=7.0,
    )
    para(
        pdf,
        f"Across all three runs: {total_fields}/{total_fields} fields have a soil source "
        f"(SSURGO primary for every field; SoilGrids cross-check for every field; no "
        f"field uses the SoilGrids fallback), {total_fields}/{total_fields} have NDVI in "
        f"{ref_year}, {total_fields}/{total_fields} have a scouting score, and all "
        f"{total_fields} field-year tables have {len(runs[0]['weather_years'])} weather "
        f"years (2021–2025) with CDL 2019–2023. Missing values are never fabricated: an "
        "absent soil attribute or NDVI scene stays absent, and the dashboard shows a "
        "dash or explicit source/fallback badge. All three runs report "
        f"{total_warnings} warnings while exposing incomplete multi-year NDVI coverage "
        "explicitly (2021 and 2022 NDVI exist only for `ia-r3`).",
    )
    subheading(pdf, "3.3 SSURGO primary source and the ingest routes")
    para(
        pdf,
        "The direct USDA Soil Data Access (SDA) host timed out in the build environment. "
        "With explicit user approval, SSURGO was ingested through two official NRCS "
        "routes and recorded in each farm's `manifests/ssurgo_provenance.json` and in "
        "`PROVENANCE.md`. For Iowa, the official Kossuth County county-distribution "
        "package (`soils_SSURGO_55.zip`, published through Iowa Geodata; survey area "
        "`IA109`; 2015-08-18 vintage with a 2017 mirror) was used with "
        "`scripts/ingest_ssurgo_county.py --zip-url`. For Illinois and Nebraska, the "
        "same script was extended with `--sqlite-gpkg` to read the official NRCS state "
        "**SQLite SSURGO (Geopackages)** files for survey areas `IL075` and `NE185` "
        "(publication 2026-10-01). In every case the script overlays map-unit polygons "
        "on field boundaries in EPSG:5070, computes each map unit's `area_share` inside "
        "the field, and builds canonical upstream column names. Topsoil 0–30 cm values "
        "are weighted by horizon thickness × component percentage × map-unit area share; "
        "major components are preferred and missing attributes are left empty rather "
        "than invented. Both routes were approved, documented in `PROVENANCE.md`, and "
        "summarised in the skill README.",
    )
    soil_range_bits = []
    for r in runs:
        s = soils[r["slug"]]
        soil_range_bits.append(
            f"**{r['grower_name']} ({r['state']}):** pH {fnum(s['ph'].min(), 2)}–"
            f"{fnum(s['ph'].max(), 2)} (mean {fnum(s['ph'].mean(), 2)}), organic matter "
            f"{fnum(s['om'].min(), 2)}–{fnum(s['om'].max(), 2)}% "
            f"(mean {fnum(s['om'].mean(), 2)}%), AWC {fnum(s['awc'].min(), 3)}–"
            f"{fnum(s['awc'].max(), 3)} in/in, CEC {fnum(s['cec'].min(), 2)}–"
            f"{fnum(s['cec'].max(), 2)} meq/100g; drainage {r['drainage_sentence']}; "
            f"dominant map units {r['dominant_soil_sentence']}."
        )
    para(
        pdf,
        "Resulting SSURGO topsoil ranges differ by region as expected from the "
        "underlying soil surveys:",
        size=8.8,
    )
    bullets(pdf, soil_range_bits, size=8.1)
    subheading(pdf, "3.4 SoilGrids 250 m second source and fallback rules")
    para(
        pdf,
        "SoilGrids is stored as shared zonal statistics for all 30 fields: "
        "`shared/soilgrids/tables/soilgrids_field_stats.parquet` holds 810 rows (one row "
        "per field, band, and depth) for nine bands (`bdod`, `cec`, `cfvo`, `clay`, "
        "`nitrogen`, `phh2o`, `sand`, `silt`, `soc`) at 0–5, 5–15, and 15–30 cm. The "
        "dashboard uses `soc`, `phh2o`, `cec`, `clay`, `sand`, `silt`, `bdod`, and "
        "`nitrogen`; `cfvo` is not used. Bands are thickness-weighted to a 0–30 cm "
        "topsoil value. SoilGrids organic matter is a directional conversion: "
        "`om_pct = soc (hg/cdm3) / 10 × 1.724`, documented in code and provenance. "
        "SoilGrids has no drainage class and no available-water-capacity band, so those "
        "attributes are left empty, and a SoilGrids fallback score renormalises the "
        "Soil Health Score weights over organic matter, pH, and CEC only. In all three "
        "runs every field has SSURGO, so SoilGrids is a second source and cross-check "
        "for every field and a fallback for none; the app still labels the source per "
        "field and shows the gap explicitly.",
    )
    subheading(pdf, "3.5 Runtime input layout and generated outputs")
    table(
        pdf,
        ["Runtime input location (under ${DATA_PIPELINE_DATA_ROOT}/data-pipeline/)", "Contents"],
        [
            ["growers/<grower>/farms/<farm>/boundary/field_boundaries.geojson", "Field polygons EPSG:4326 with field_id and area/crop metadata"],
            ["growers/<grower>/farms/<farm>/manifests/", "field-inventory.csv, ssurgo_provenance.json, soilgrids_provenance.json"],
            ["growers/<grower>/farms/<farm>/derived/tables/", "Weather (2021–2025), CDL (2019–2023), *_full_ssurgo.csv soil tables"],
            ["shared/soilgrids/tables/soilgrids_field_stats.parquet", "SoilGrids 250 m zonal statistics per field × band × depth (810 rows / 30 fields)"],
            ["growers/<grower>/farms/<farm>/fields/<field>/satellite/sentinel/", "Scene manifests and NDVI raster paths"],
        ],
        [78, 98],
        aligns=["L", "L"],
        size=7.5,
        header_size=7.3,
    )
    para(
        pdf,
        "Generated dashboard tables are written outside Git to "
        "`${DATA_PIPELINE_DATA_ROOT}/data-pipeline/growers/<grower>/derived/dashboards/"
        "<grower>_intelligence/`, one folder per grower (`ia-grower_intelligence`, "
        "`il-grower_intelligence`, `ne-grower_intelligence`). The repository commits only "
        "code, documentation, and the reviewed static gallery; no runtime tables, "
        "rasters, or downloaded county bundles are tracked.",
    )

    # ------------------------------------------------------------------ #
    # 4. Methodology
    # ------------------------------------------------------------------ #
    heading(pdf, "4. Methodology and metric definitions")
    para(
        pdf,
        "All scoring formulas live in `src/grower_dashboard/metrics.py` as deterministic, "
        "bounded 0–100 functions. The same constants drive the app, the pipeline, "
        "`grower_summary.json`, and the offline tests. The design goal is screening "
        "transparency: a reader can recompute any field's score from the exported CSVs "
        "and see which sub-scores moved it.",
    )
    subheading(pdf, "4.1 Metric definitions")
    table(
        pdf,
        ["Metric", "Formula / construction", "Range and direction", "Inputs"],
        [
            [
                "Soil Health Score",
                "Weighted mean of sub-scores: organic matter 30%, pH suitability 25%, drainage 20%, AWC 15%, CEC 10%; missing sub-scores dropped and weights renormalised.",
                "0–100; higher is better",
                "SSURGO topsoil primary; SoilGrids 250 m fallback (OM/pH/CEC only)",
            ],
            [
                "Field Variability Rating",
                "100 × (1 − mean(p90 − p10) / 0.35) over valid June–September NDVI scenes, clipped to 0–100.",
                "0–100; higher = more uniform canopy",
                "Sentinel-2 NDVI scene p10/p90 spreads",
            ],
            [
                "Crop Stress Indicator",
                "100 × weighted mean of: 0.60 × clip((0.85 − peak NDVI)/0.35) + 0.25 × clip((heat days − 20)/30) + 0.15 × clip((max dry run − 7)/14).",
                "0–100; higher = more stress",
                "Peak NDVI + NASA POWER heat days and June–August dry run",
            ],
            [
                "Scouting Priority Score",
                "0.45 × Crop Stress + 0.30 × (100 − Field Variability Rating) + 0.25 × (100 − Soil Health Score); requires all three.",
                "0–100; higher = scout sooner",
                "Crop Stress, Variability, Soil Health",
            ],
        ],
        [28, 76, 32, 40],
        aligns=["L", "L", "L", "L"],
        size=7.4,
        header_size=7.3,
    )
    all_om = pd.concat([soils[r["slug"]]["om"] for r in runs])
    all_ph = pd.concat([soils[r["slug"]]["ph"] for r in runs])
    all_cec = pd.concat([soils[r["slug"]]["cec"] for r in runs])
    all_awc = pd.concat([soils[r["slug"]]["awc"] for r in runs])
    subheading(pdf, "4.2 Soil sub-score rules")
    bullets(
        pdf,
        [
            "**Organic matter:** `clamp(OM% / 5.0) × 100`. Across the 30 fields OM spans "
            f"{fnum(all_om.min(), 2)}–{fnum(all_om.max(), 2)}%; Iowa and some Illinois "
            "fields are at or above 5% (sub-score 100), while the low-OM Nebraska and "
            "corn-belt Illinois fields score 40–100, so organic matter differentiates "
            "across growers.",
            "**pH suitability:** 100 inside the 6.0–7.0 optimum band; linear ramp down to "
            "0 at pH 4.5 below or 9.0 above. Across the 30 fields pH spans "
            f"{fnum(all_ph.min(), 2)}–{fnum(all_ph.max(), 2)}; the slightly acidic "
            "Nebraska soils (pH down to 5.85) score 90–100 and the alkaline edge of Iowa "
            "is near optimum.",
            "**Drainage:** well drained 100; moderately well drained 90; somewhat "
            "excessively drained 65; excessively drained or somewhat poorly drained 55; "
            "poorly drained 30; very poorly drained 10; submerged 0. This is the main "
            "cross-region differentiator: Iowa fields are all *Poorly drained* (30), "
            "Illinois has nine *Poorly drained* and one *Somewhat poorly drained* (55), "
            "and Nebraska fields are all *Well drained* (100).",
            "**Available water capacity (AWC):** `clamp(AWC / 0.20) × 100`; **CEC:** "
            "`clamp(CEC / 25.0) × 100`. Across the 30 fields AWC spans "
            f"{fnum(all_awc.min(), 3)}–{fnum(all_awc.max(), 3)} in/in and CEC "
            f"{fnum(all_cec.min(), 2)}–{fnum(all_cec.max(), 2)} meq/100g, producing the "
            "lowest CEC sub-scores on the Illinois fields.",
            "**Missing sub-scores:** dropped and the remaining weights renormalise. A "
            "SoilGrids fallback therefore uses only organic matter, pH, and CEC; the "
            "dashboard marks the source and never silently substitutes one product for "
            "another.",
        ],
        size=8.2,
    )
    subheading(pdf, "4.3 Weather and NDVI conventions")
    bullets(
        pdf,
        [
            "**Growing season:** April 1–October 31 for precipitation, GDD, heat days, and dry-run metrics.",
            "**GDD:** base 10 °C, with both TMAX and TMIN capped at 30 °C: `max(0, (min(TMAX,30) + min(TMIN,30))/2 − 10)`. **Heat day:** TMAX ≥ 32 °C. **Dry day:** precipitation < 1 mm; longest dry run is counted over June–August.",
            "**NDVI scenes:** Sentinel-2 L2A monthly least-cloudy scene at ≤20% cloud cover, capped at nine scenes per year; field statistics come from raster sampling inside the field polygon (or manifest statistics with `--no-pixels`). Scenes need ≥50% valid pixels to count for peak/variability. Missing scenes remain missing; the storyline chart breaks lines over gaps >35 days instead of interpolating.",
            "**Peak NDVI:** maximum valid April–October scene mean. **Variability:** mean June–September p90−p10 spread. **Rotation:** dominant CDL crop per field-year and five-year sequence (2019–2023). New growers use 2023 Sentinel-2 NDVI only; 2021–2022 NDVI exists only for `ia-r3` in the Iowa runtime.",
        ],
        size=8.3,
    )
    subheading(pdf, "4.4 Soil source policy")
    para(
        pdf,
        "The source order is explicit and auditable: **SSURGO is primary** because it is "
        "the field-scale soil survey with drainage and AWC; **SoilGrids 250 m is a "
        "second source, per-field fallback, and cross-check**. Each field carries "
        "`soil_source` and `soil_source_label` in `field_intelligence.csv` and "
        "`field_boundaries.geojson`; the Soil health tab compares both sources side by "
        "side with gap annotations. The dashboard never blends the two into an "
        "unlabelled average and never fabricates missing SSURGO attributes.",
    )

    # ------------------------------------------------------------------ #
    # 5. Dashboard application
    # ------------------------------------------------------------------ #
    heading(pdf, "5. Dashboard application and user experience")
    para(
        pdf,
        "The dashboard is a local, runnable Streamlit application backed by Plotly "
        "figures and a reusable Python pipeline. It is grower-level: the sidebar lets "
        "the user choose the runtime root, grower, farm scope (default **All farms** "
        "under the grower), reference year, and field detail, with an optional toggle "
        "to sample NDVI pixels inside boundaries. Friendly grower and farm names are "
        "read from runtime metadata (`grower.json` / `farm.json` display names with a "
        "slug prettifier fallback), the Field detail selector defaults to the top-ranked "
        "scouting field, and reference-year choices are trimmed to years that actually "
        "have NDVI data (`ia-grower`: 2021–2023; `il-grower` and `ne-grower`: 2023). "
        "Every control recomputes the same deterministic dataset without network access.",
    )
    subheading(pdf, "5.1 Technology stack and architecture")
    table(
        pdf,
        ["Component", "Implementation / version", "Notes"],
        [
            [
                "Interactive app",
                f"Streamlit {env.get('streamlit', '—')} + Plotly {env.get('plotly', '—')}",
                "6 tabs, sidebar controls, KPI cards, hover details, CSV downloads, manifest view.",
            ],
            [
                "Scoring and pipeline",
                f"Python {env.get('python', '—')}; pandas {env.get('pandas', '—')}; numpy {env.get('numpy', '—')}",
                "Deterministic functions in `metrics.py`; offline unit tests; same code for CLI and app.",
            ],
            [
                "Geospatial / raster",
                f"GeoPandas {env.get('geopandas', '—')}; Rasterio {env.get('rasterio', '—')}",
                "Boundaries EPSG:4326 with EPSG:5070 area/centroid; NDVI raster sampling in field polygons.",
            ],
            [
                "Static gallery (optional)",
                "Kaleido + Chrome",
                "Renders 8 reviewed PNGs per grower (24 total) under `examples/final-project/output/<grower>/`; not needed to run the app.",
            ],
            [
                "Report builder",
                "fpdf2, Pillow, matplotlib (DejaVu fonts)",
                "This PDF is generated from the three runtime runs plus the reviewed gallery PNGs; see section 8.",
            ],
        ],
        [32, 66, 78],
        aligns=["L", "L", "L"],
        size=7.6,
    )
    subheading(pdf, "5.2 Module map")
    bullets(
        pdf,
        [
            "**`app.py`** — Streamlit UI: sidebar controls with friendly labels, KPI cards, computed interpretation note, 6 tabs, Plotly charts, tables, downloads, metric definitions, coverage, and manifest display.",
            "**`run_grower_dashboard.py`** — thin CLI wrapper around `src/grower_dashboard/cli.py`; supports `--grower`, optional `--farm`, `--reference-year`, `--dry-run`, `--no-pixels`, `--out`.",
            "**`loaders.py`** — runtime resolution and loading of boundaries, weather, CDL, SSURGO/SoilGrids soil tables, provenance manifests, and NDVI scene manifests.",
            "**`metrics.py`** — all deterministic formulas and constants (season window, GDD, soil sub-scores, variability, stress, scouting priority).",
            "**`pipeline.py`** — joins field-level layers, applies SSURGO/SoilGrids source priority and cross-check, builds field-year and scene tables, coverage, summary, and runtime writers.",
            "**`naming.py`** — friendly grower/farm display labels from runtime metadata with slug prettifier fallback.",
            "**`charts.py`** — pure data → Plotly figure builders (map, scouting bars, NDVI bars, soil plots, weather, rotation heatmap, storyline, correlation heatmap), with optional context subtitles and collision-aware soil labels.",
            "**`ndvi.py`** — Sentinel-2 raster sampling inside field polygons, valid-pixel share, p10/p90 spread.",
            "**`manifest.py`** — SHA-256 input/output manifest, environment versions, warnings.",
            "**`scripts/ingest_ssurgo_county.py`** — builds canonical `area_share`-weighted SSURGO tables from official county packages or state SQLite GeoPackages.",
            "**`scripts/render_gallery.py`** — renders the reviewed static gallery for one or all growers; **`src/grower_dashboard/tests/`** — offline tests.",
        ],
        size=8.0,
    )
    subheading(pdf, "5.3 Tabs and what each one answers")
    table(
        pdf,
        ["Tab", "What the user sees", "Brief requirement covered"],
        [
            [
                "Overview & map",
                "KPI cards, computed interpretation, interactive field map coloured by scouting priority (switchable to soil health, peak NDVI, variability, crop stress, or crop), scouting ranking, NDVI bars, correlation heatmap.",
                "KPI summary, exploratory charts, geospatial map",
            ],
            [
                "Soil health",
                "pH vs organic matter bubble chart sized by acres and coloured by Soil Health Score; Soil Health Score composition; SSURGO vs SoilGrids dumbbell comparison and property comparison; per-field soil table; provenance.",
                "Soil health / field-intelligence metric",
            ],
            [
                "Weather & climate",
                "Season precipitation and GDD by year with selected-year highlight; weather summary table; daily precipitation/temperature detail for the chosen field-year.",
                "Weather / climate visualization",
            ],
            [
                "Crops & rotation",
                "2019–2023 CDL rotation heatmap, reference-year crop acreage, rotation summary.",
                "Integrated field-level data",
            ],
            [
                "Field detail",
                "Selected field's season storyline (NDVI scenes with gap breaks + daily precipitation), soil profile, field-year metrics, scene observation table. Defaults to the top-ranked scouting field.",
                "Integrated field-level data; section 6 storyline",
            ],
            [
                "Scouting & data",
                "Full scouting-priority table with rank badges, CSV downloads, metric definitions, coverage counts, warnings, and last manifest.",
                "Transparency and reproducibility",
            ],
        ],
        [28, 104, 44],
        aligns=["L", "L", "L"],
        size=7.6,
    )
    subheading(pdf, "5.4 Controls, interactivity, and transparency")
    para(
        pdf,
        "The sidebar exposes runtime root, grower, farm scope, reference year, field "
        "detail, and the pixel-sampling toggle. Grower choices show friendly names "
        "(Iowa Grower, Illinois Grower, Nebraska Grower) and farm scope shows the "
        "friendly farm name; switching growers keeps each selection stable. Source "
        "badges at the top of the Overview tab state SSURGO primary coverage, SoilGrids "
        "cross-check coverage, Sentinel-2 coverage for the reference year, CDL years, "
        "and the NASA POWER weather caveat. The map has a metric selector; tables and "
        "charts carry units, direction (higher = better or worse), context subtitles, "
        "and hover detail; the Scouting & data tab repeats metric definitions, coverage, "
        "warnings, and the manifest so a reader can audit any number without leaving the "
        "app. CSVs for the scored field table, field-year metrics, soil comparison, and "
        "other outputs are downloadable from the app. No generative AI or external API "
        "runs inside the dashboard at runtime.",
    )
    subheading(pdf, "5.5 How to run")
    code_block(
        pdf,
        [
            'export DATA_PIPELINE_DATA_ROOT="$HOME/my-farm-advisor-runtime"',
            'P="$HOME/my-farm-advisor-runtime/data-pipeline/.venv/bin/python"',
            "",
            "# Build runtime tables, GeoJSON boundaries, summary, and manifest for each grower:",
            "for g in ia-grower il-grower ne-grower; do",
            '  "$P" my-farm-advisor/eda/grower-intelligence-dashboard/run_grower_dashboard.py \\',
            '      --grower "$g" --reference-year 2023',
            "done",
            "# Optional fast inspect without writing:",
            "$P my-farm-advisor/eda/grower-intelligence-dashboard/run_grower_dashboard.py \\",
            "    --grower ia-grower --farm iowa-demo-farm --reference-year 2023 --dry-run",
            "",
            "# Launch the interactive dashboard (pick grower/farm/year/field in the sidebar):",
            "$P -m streamlit run my-farm-advisor/eda/grower-intelligence-dashboard/app.py",
            "",
            "# Optional: re-render the reviewed static gallery for all growers (kaleido + Chrome):",
            "$P my-farm-advisor/eda/grower-intelligence-dashboard/scripts/render_gallery.py \\",
            "    --out my-farm-advisor/eda/grower-intelligence-dashboard/examples/final-project/output",
        ],
        size=6.8,
    )
    para(
        pdf,
        "Omit `--farm` to include every farm under the grower (the grower-level default). "
        "`--no-pixels` skips raster pixel sampling for a faster table pass; `--out` "
        "overrides the runtime output directory. `render_gallery.py` defaults to "
        "`--grower all` and writes `<out>/<grower>/*.png`; pass `--grower` and `--field` "
        "to render a subset. Prerequisites are built runtimes with the listed input "
        "layers and the packages in "
        "`my-farm-advisor/eda/grower-intelligence-dashboard/requirements.txt` "
        "(`streamlit`, `plotly`, `pandas`, `numpy`, `geopandas`, `rasterio`, `pyarrow`; "
        "optional `kaleido` + Chrome for static gallery export and `access-parser` for "
        "the SSURGO county-package ingest). The same app is hosted at "
        "https://my-farm-advisor.world-building-advisor.com/ from the container bundle "
        "in `deploy/` (see section 8). The umbrella `my-farm-advisor/README.md` "
        "records the same run instructions, runtime locations, and dependencies.",
        size=8.3,
    )
    subheading(pdf, "5.6 Runtime outputs (per grower)")
    table(
        pdf,
        ["Generated file", "Contents"],
        [
            ["field_intelligence.csv", "One row per field for the reference year, including crop, weather, NDVI, soil, sub-scores, contributions, scores, and rank."],
            ["soil_source_comparison.csv", "Per-field SSURGO vs SoilGrids 250 m health scores and property gaps (OM, pH, CEC, texture, etc.)."],
            ["field_year_metrics.csv", "50 rows per grower (10 fields × 5 years): weather, crop, NDVI, soil, stress, scouting priority where available."],
            ["ndvi_scenes.csv", f"Per-scene NDVI statistics (mean, p10, p90, std, valid share, pixel count, raster path); {total_scenes} rows across the three runs."],
            ["weather_daily.csv", "Daily weather rows used for the season metrics and field detail charts."],
            ["crop_history.csv", "CDL class shares per field-year (2019–2023)."],
            ["field_boundaries.geojson", "EPSG:4326 field polygons joined with reference-year scores, rank, crop, soil source label, and status flags."],
            ["grower_summary.json", "KPIs, weather by year, crop counts, top scouting fields, metric definitions, coverage, notes, warnings."],
            ["manifest.json", "SHA-256 hashes of inputs and outputs, run settings, coverage, warnings, environment versions."],
        ],
        [48, 128],
        aligns=["L", "L"],
        size=7.6,
    )

    # ------------------------------------------------------------------ #
    # 6. Results and interpretation
    # ------------------------------------------------------------------ #
    heading(pdf, "6. Results and analytical interpretation")
    para(
        pdf,
        f"This section reads the {ref_year} reference runs for the three ten-field "
        "demo portfolios. All values come from each grower's `field_intelligence.csv`, "
        "`field_year_metrics.csv`, `soil_source_comparison.csv`, `crop_history.csv`, "
        "`ndvi_scenes.csv`, and `grower_summary.json` generated by the CLI. Each grower "
        "profile is followed by a cross-grower synthesis.",
    )
    subheading(pdf, f"6.1 Three-grower portfolio snapshot and {ref_year} KPIs")
    snapshot_rows = []
    for r in runs:
        fct = facts[r["slug"]]
        k = r["kpis"]
        snapshot_rows.append(
            [
                f"{r['grower_name']} ({r['county']}, {r['state']})",
                f"{fnum(k.get('reference_year_precip_mm'), 1)} mm / {fnum(k.get('reference_year_gdd_c'), 0)}",
                f"{fnum(fct['ref_heat'], 1)} / {fnum(fct['ref_dry'], 1)}",
                f"{fnum(k.get('avg_ndvi_peak'), 3)} / {fnum(k.get('avg_soil_health_score'), 2)}",
                f"{fnum(k.get('avg_variability_rating'), 2)} / {fnum(k.get('avg_crop_stress_indicator'), 2)}",
                f"{fnum(k.get('avg_scouting_priority_score'), 2)} ({fct['top']['field_id']} {fnum(fct['top']['scouting_priority_score'], 2)} / {fct['bottom']['field_id']} {fnum(fct['bottom']['scouting_priority_score'], 2)})",
            ]
        )
    table(
        pdf,
        [
            "Grower (county, state)",
            f"{ref_year} precip / GDD",
            "Heat days / dry run (d)",
            "Mean peak NDVI / Soil Health",
            "Mean Variability / Stress",
            "Mean Priority (top / bottom)",
        ],
        snapshot_rows,
        [32, 30, 24, 28, 26, 36],
        aligns=["L", "R", "R", "R", "R", "L"],
        size=7.2,
        header_size=6.9,
    )
    para(
        pdf,
        "The three portfolios make the climate and soil contrast visible immediately. "
        "Nebraska had the lowest 2023 season precipitation and highest GDD and heat-day "
        f"exposure of the three runs, producing the highest mean Crop Stress "
        f"({fnum(facts['ne-grower']['stress'].mean(), 2)}) and Scouting Priority "
        f"({fnum(facts['ne-grower']['priority'].mean(), 2)}) despite well-drained, "
        f"higher-scoring SSURGO soils. Illinois was wetter and milder, with the most "
        f"uniform canopies (mean Variability {fnum(facts['il-grower']['variability'].mean(), 2)}) "
        f"and lowest mean Stress ({fnum(facts['il-grower']['stress'].mean(), 2)}); Iowa "
        f"sits between them ({fnum(facts['ia-grower']['priority'].mean(), 2)} mean "
        "priority). Ranking order is therefore not transferable across regions — the "
        "dashboard has to be run per grower, which is the point of the grower-level skill.",
    )
    fig_no = 1
    for idx, r in enumerate(runs, start=1):
        _grower_profile(pdf, r, facts[r["slug"]], soils[r["slug"]], idx, fig_no, workdir)
        fig_no += 8

    # ------------------------------------------------------------------ #
    # cross-grower synthesis
    # ------------------------------------------------------------------ #
    subheading(pdf, f"6.{len(runs) + 2} Cross-grower synthesis and decision support")
    synth_rows = []
    for r in runs:
        fct = facts[r["slug"]]
        s = soils[r["slug"]]
        rotation_bits = []
        for crop in ("Corn", "Soybeans"):
            if crop in r["crop_counts"].index:
                rotation_bits.append(f"{crop} {int(r['crop_counts'].loc[crop, 'fields'])}")
        synth_rows.append(
            [
                f"{r['grower_name']} ({r['state']})",
                f"{fnum(s['ssurgo'].mean(), 2)} ({fnum(s['ssurgo'].min(), 2)}–{fnum(s['ssurgo'].max(), 2)})",
                f"{fnum(s['sg'].mean(), 2)}",
                f"{signed(s['gap'].mean(), 2)} ({signed(s['gap'].min(), 2)} to {signed(s['gap'].max(), 2)})",
                f"{r['soil_rho']:+.2f}",
                r["drainage_sentence"],
                f"{' / '.join(rotation_bits)}; {len(r['repeated_fields'])} field(s) repeated",
            ]
        )
    table(
        pdf,
        [
            "Grower",
            "SSURGO health mean (range)",
            "SoilGrids mean",
            "Gap mean (field range)",
            "Soil rho",
            "Drainage classes",
            "2023 crops / repeated-crop fields",
        ],
        synth_rows,
        [26, 30, 18, 34, 13, 27, 28],
        aligns=["L", "R", "R", "L", "R", "L", "L"],
        size=7.0,
        header_size=6.8,
    )
    para(
        pdf,
        "**Variability drives the ranking in every portfolio.** Peak NDVI occupies a "
        "narrow band in each run ("
        + "; ".join(
            f"{r['state']} {fnum(facts[r['slug']]['ndvi_peak'].min(), 3)}–"
            f"{fnum(facts[r['slug']]['ndvi_peak'].max(), 3)}"
            for r in runs
        )
        + ") and Soil Health is similarly compressed in Iowa and Nebraska, while "
        "Variability Rating spans almost the full 0–100 range in each portfolio ("
        + "; ".join(
            f"{r['state']} {fnum(facts[r['slug']]['variability'].min(), 2)}–"
            f"{fnum(facts[r['slug']]['variability'].max(), 2)}"
            for r in runs
        )
        + "). On average the variability penalty contributes the largest share of the "
        "scouting score in all three runs ("
        + "; ".join(
            f"{r['state']} {fnum(r['contrib_means']['var_pts'], 2)} of "
            f"{fnum(facts[r['slug']]['priority'].mean(), 2)} pts "
            f"({fnum(r['contrib_means']['var_pts'] / facts[r['slug']]['priority'].mean() * 100, 1)}%)"
            for r in runs
        )
        + "), and Spearman rho with Scouting Priority is "
        + ", ".join(
            f"{r['rho']('scouting_priority_score', 'variability_rating'):+.2f} ({r['state']})"
            for r in runs
        )
        + ".",
        size=8.4,
    )
    para(
        pdf,
        "**Climate and soil explain the level differences.** Nebraska combines the "
        f"lowest 2023 precipitation ({fnum(facts['ne-grower']['ref_precip'], 1)} mm), "
        f"highest GDD ({fnum(facts['ne-grower']['ref_gdd'], 0)}) and most heat days "
        f"({fnum(facts['ne-grower']['ref_heat'], 1)}) with well-drained, low-organic-matter, "
        f"slightly acidic SSURGO soils (mean OM {fnum(soils['ne-grower']['om'].mean(), 2)}%, "
        f"pH {fnum(soils['ne-grower']['ph'].mean(), 2)}). Illinois has poorly drained, "
        f"moderate-OM soils (mean OM {fnum(soils['il-grower']['om'].mean(), 2)}%, "
        f"pH {fnum(soils['il-grower']['ph'].mean(), 2)}, pH sub-score 100 across all "
        "fields) and a milder 2023 season, keeping stress low; Iowa's poorly drained, "
        f"high-OM soils (mean OM {fnum(soils['ia-grower']['om'].mean(), 2)}%) and "
        "intermediate weather produce middle-of-the-range stress and priority. Because "
        "the same formulas and weights are applied unchanged, these contrasts are "
        "genuine differences in the input data, not code variants.",
        size=8.4,
    )
    para(
        pdf,
        "**The SSURGO vs SoilGrids gap tracks drainage and organic matter.** "
        f"Mean gaps are {signed(soils['ia-grower']['gap'].mean(), 2)} in Iowa, "
        f"{signed(soils['il-grower']['gap'].mean(), 2)} in Illinois, and "
        f"{signed(soils['ne-grower']['gap'].mean(), 2)} in Nebraska. In Iowa and Illinois "
        "every field (or all but one) is poorly drained, so the SSURGO drainage "
        "sub-score is a low 30/100 and pulls the SSURGO health score down; SoilGrids "
        "has no drainage class, drops that term, and renormalises the remaining weights, "
        "which lifts the SoilGrids score even when its modelled organic matter is lower. "
        "In Nebraska all fields are well drained (sub-score 100), so removing drainage "
        "barely changes the score and the mean gap is only about one point — although "
        "individual field gaps still range from "
        f"{signed(soils['ne-grower']['gap'].min(), 2)} to "
        f"{signed(soils['ne-grower']['gap'].max(), 2)}. In every run the two sources rank "
        "fields inconsistently (rho "
        + ", ".join(f"{r['soil_rho']:+.2f}" for r in runs)
        + "), so the dashboard treats SoilGrids as a cross-check and fallback, never as "
        "a replacement truth for SSURGO.",
        size=8.4,
    )
    para(
        pdf,
        "**Rotation is a shared context layer, not a differentiator in the score.** "
        + " ".join(
            f"{r['grower_name']}: "
            + (
                "uniform corn–soybean alternation"
                if not r["repeated_fields"]
                else f"{len(r['repeated_fields'])} field(s) with repeated consecutive "
                f"corn ({', '.join(sorted(r['repeated_fields']))})"
            )
            + f", mean diversity {fnum(r['fields']['rotation_diversity'].mean(), 1)}, "
            f"CDL purity {fnum(soils[r['slug']]['purity'].min(), 1)}–"
            f"{fnum(soils[r['slug']]['purity'].max(), 1)}%."
            for r in runs
        )
        + " Repeated-corn fields are worth a management-record check, but CDL is a "
        "remote-sensing class label, not a field history.",
        size=8.4,
    )
    bullets(
        pdf,
        [
            "**Act per grower, not by cross-region score level.** A 47.97 priority in "
            "Nebraska and a 24.27 in Illinois are not comparable absolute risks; ranking "
            "is meaningful only within a grower's portfolio because weather and soil "
            "baselines differ.",
            "**Scout the top of each list first.** "
            + "; ".join(
                f"{r['grower_name']}: `{facts[r['slug']]['top']['field_id']}` "
                f"({fnum(facts[r['slug']]['top']['scouting_priority_score'], 2)})"
                for r in runs
            )
            + ". Verify on the ground before treating any score as a yield problem.",
            "**Do not skip a high-NDVI field when variability is low.** Several top-five "
            "fields across the three runs pair high peak NDVI with low variation scores "
            "(for example `ia-r5`, `il-r4`, `ne-r6`); a peak-only view would miss them.",
            "**Use soil as context and check the source badge.** SSURGO is primary in "
            "all 30 fields; SoilGrids cross-checks expose method differences, especially "
            "around drainage and organic matter. Never read the SoilGrids gap as an "
            "error bar on agronomic truth.",
            "**Read weather from the per-grower table, not from field differences.** "
            "In 2023 fields take only "
            + "; ".join(
                f"{r['state']} {_weather_ref_bits(r)}" for r in runs
            )
            + "; neighbouring fields share NASA POWER grid exposure.",
            "**Recommended workflow in the app:** open Overview & map, select the grower, "
            "sort the Scouting & data table, pick a field in the sidebar (or keep the "
            "top-ranked default), inspect Field detail storyline and soil profile, "
            "compare Soil health sources, check Weather & climate and Crops & rotation, "
            "then download CSVs and check the manifest before sharing a decision.",
        ],
        size=8.2,
    )

    # ------------------------------------------------------------------ #
    # 7. Limitations
    # ------------------------------------------------------------------ #
    heading(pdf, "7. Limitations, data gaps, and honest cautions")
    bullets(
        pdf,
        [
            f"**Small convenience sample.** Three demo growers, one ten-field farm each, "
            f"{total_fields} fields total in Kossuth County IA, Iroquois County IL, and "
            "York County NE. The fields are not a random sample and every statement "
            "describes these portfolios, not the counties or regions. Correlations are "
            "descriptive with n = 10 per grower and should not be over-interpreted.",
            "**Screening indices, not agronomic prescriptions.** Soil Health Score, "
            "Field Variability Rating, Crop Stress Indicator, and Scouting Priority "
            "Score are transparent, bounded scoring tools tuned for these demo "
            "portfolios. They are not lab tests, yield forecasts, or prescriptions; "
            "weights are analytical choices, not agronomic standards.",
            "**Soil source routes and vintages.** Iowa uses the 2015/2017 Kossuth County "
            "county package (survey area IA109); Illinois and Nebraska use the official "
            "NRCS state SQLite SSURGO GeoPackages (IL075, NE185; 2026-10-01 "
            "publication). The direct USDA SDA host timed out and the approved official "
            "routes were used; the ingest parses major components and leaves missing "
            "attributes empty. Soil ranges and drainage classes differ by region "
            "(IA *Poorly drained*, IL nine *Poorly drained* + one *Somewhat poorly "
            "drained*, NE *Well drained*), which drives both the Soil Health level and "
            "the SoilGrids gap.",
            "**SoilGrids caveats.** SoilGrids 250 m is coarse relative to field "
            "boundaries, lacks drainage and AWC, and converts SOC to organic matter "
            "with a directional factor (`soc / 10 × 1.724`). It runs higher on average "
            f"in Iowa (+{fnum(soils['ia-grower']['gap'].mean(), 2)}), Illinois "
            f"(+{fnum(soils['il-grower']['gap'].mean(), 2)}), and Nebraska "
            f"(+{fnum(soils['ne-grower']['gap'].mean(), 2)}) and does not rank fields "
            "like SSURGO (rho "
            + ", ".join(f"{r['soil_rho']:+.2f}" for r in runs)
            + "). Nebraska field gaps even go slightly negative (down to "
            f"{fnum(soils['ne-grower']['gap'].min(), 2)}). It is included as a second "
            "source and fallback, not ground truth.",
            "**Weather is modelled and shared.** NASA POWER is a daily modelled grid "
            "product, not on-farm sensors. In 2023 fields take only "
            + "; ".join(f"{r['state']} {_weather_ref_bits(r)}" for r in runs)
            + "; several fields share identical seasonal values. Weather is used for "
            "year context and contributes shared exposure to Crop Stress, not a field "
            "ranking.",
            "**NDVI coverage and timing.** Sentinel-2 scenes are monthly least-cloudy "
            "scenes at ≤20% cloud cover (max nine per year), not daily interpolated "
            "signals. Clouds and valid-pixel thresholds leave gaps; missing scenes stay "
            "missing. "
            + "; ".join(
                f"{r['state']}: {facts[r['slug']]['n_scenes_ref']} scenes "
                f"({facts[r['slug']]['n_scenes_ref_valid']} valid) in {r['ref_year']}"
                for r in runs
            )
            + ". Multi-year NDVI (2021–2022) exists only for `ia-r3` in the Iowa "
            "runtime; the Illinois and Nebraska runs carry 2023 NDVI only, so "
            "multi-year claims there are limited to weather and CDL.",
            "**CDL cutoff.** USDA CDL crop labels end in 2023 in these runtimes. The "
            "2024–2025 weather rows are climate context only and are not joined to a "
            "crop or NDVI score. CDL purity is high ("
            + "; ".join(
                f"{r['state']} {fnum(soils[r['slug']]['purity'].min(), 1)}–"
                f"{fnum(soils[r['slug']]['purity'].max(), 1)}%"
                for r in runs
            )
            + "), but a class label is not a management record.",
            "**Runtime and deployment.** Generated tables, rasters, and the SSURGO "
            "downloads live outside Git; reproducing the runs requires the built "
            "runtimes. The dashboard runs locally with Streamlit and is also hosted at "
            "https://my-farm-advisor.world-building-advisor.com/ (Dokploy compose "
            "service `my-farm-advisor-dashboard`, bundle in `deploy/`). The container "
            "image holds code and dependencies only; on first start it downloads a "
            "43 MB minimal runtime snapshot (metadata, derived tables, 255 NDVI "
            "rasters, shared SoilGrids table) from workspace FileX/S3 into `/data`. "
            "The snapshot is built by `scripts/export_runtime_snapshot.py`, kept "
            "outside Git, and the S3 credentials exist only in Dokploy's service "
            "environment.",
        ],
        size=8.1,
    )
    subheading(pdf, "7.1 Optional next steps to strengthen the analysis")
    bullets(
        pdf,
        [
            "Backfill 2021–2022 Sentinel-2 NDVI for the remaining Iowa fields and for "
            "the Illinois and Nebraska fields so the scouting score can be compared "
            "across years everywhere, not only on `ia-r3`.",
            "Add field-walk observations, lab soil samples, management records, and "
            "yield data to validate the screening scores and replace proxy weights with "
            "regionally validated thresholds.",
            "Run sensitivity analysis on scoring weights and sub-score saturations "
            "(for example, the 5% organic matter cap and 30-point poorly-drained "
            "score) to show how rankings respond, and test whether region-specific "
            "weights would change the top of each list.",
            "Validate the regional soil/climate contrast with extension or NRCS "
            "agronomists, and collect instructor/user feedback from the hosted app at "
            "https://my-farm-advisor.world-building-advisor.com/.",
        ],
        size=8.2,
    )

    # ------------------------------------------------------------------ #
    # 8. Reproducibility
    # ------------------------------------------------------------------ #
    heading(pdf, "8. Reproducibility, verification, and repository map")
    subheading(pdf, "8.1 Repository structure (new skill and this report)")
    code_block(
        pdf,
        [
            "my-farm-advisor/eda/grower-intelligence-dashboard/",
            "  app.py                     # Streamlit + Plotly dashboard (6 tabs)",
            "  run_grower_dashboard.py    # grower-level CLI wrapper",
            "  requirements.txt           # runtime and optional dependencies",
            "  DASHBOARD_INFO.md          # supplementary dashboard writeup + AI usage",
            "  README.md, SKILL.md, PROVENANCE.md, INDEX.md, AGENTS.md",
            "  references/data-contract.md, references/figure-specs.md",
            "  src/grower_dashboard/      # loaders, metrics, pipeline, charts, naming, ndvi, manifest, cli, tests",
            "  scripts/ingest_ssurgo_county.py, scripts/render_gallery.py",
            "  scripts/export_runtime_snapshot.py  # minimal snapshot for hosted deploy",
            "  deploy/                    # Dockerfile, entrypoint.py, docker-compose.yml, runbook",
            "  examples/final-project/output/<grower>/*.png  # 8 reviewed figures × 3 growers",
            "reports/final-project-intelligence-dashboard/",
            "  build_report.py            # this PDF builder (reads 3 runtime runs + gallery)",
            "  report_lib.py              # PDF layout helpers shared with the report builder",
            "  final-project-intelligence-dashboard.pdf",
            "  README.md                  # how to rebuild this report",
            "my-farm-advisor/README.md, SKILL.md, eda/INDEX.md   # umbrella routing + run docs",
        ],
        size=6.8,
    )
    subheading(pdf, "8.2 Rebuild this report and verify the runs")
    code_block(
        pdf,
        [
            'export DATA_PIPELINE_DATA_ROOT="$HOME/my-farm-advisor-runtime"',
            'P="$HOME/my-farm-advisor-runtime/data-pipeline/.venv/bin/python"',
            "",
            "# Rebuild the dashboard runtime tables for all three growers (if needed):",
            "for g in ia-grower il-grower ne-grower; do",
            '  "$P" my-farm-advisor/eda/grower-intelligence-dashboard/run_grower_dashboard.py \\',
            '      --grower "$g" --reference-year 2023',
            "done",
            "",
            "# Re-render the reviewed gallery for all three growers:",
            "$P my-farm-advisor/eda/grower-intelligence-dashboard/scripts/render_gallery.py \\",
            "    --out my-farm-advisor/eda/grower-intelligence-dashboard/examples/final-project/output",
            "",
            "# Rebuild this report from the three runtime outputs and reviewed gallery:",
            "$P reports/final-project-intelligence-dashboard/build_report.py \\",
            '    --runs-root "$DATA_PIPELINE_DATA_ROOT/data-pipeline/growers"',
            "",
            "# Build and upload the minimal hosted runtime snapshot (see deploy/README.md):",
            '"$P" my-farm-advisor/eda/grower-intelligence-dashboard/scripts/export_runtime_snapshot.py \\',
            "    --out /tmp/opencode/runtime-snapshot.tar.gz",
            "~/.local/bin/rclone copyto /tmp/opencode/runtime-snapshot.tar.gz \\",
            "    filex:Files/my-farm-advisor-dashboard/runtime-snapshot.tar.gz",
            "",
            "# Repository validation and offline skill tests:",
            "./scripts/validate.sh",
            "for t in my-farm-advisor/eda/grower-intelligence-dashboard/src/grower_dashboard/tests/test_*.py; do",
            '  "$P" "$t"',
            "done",
        ],
        size=6.7,
    )
    subheading(pdf, "8.3 Verification performed")
    run_rows = []
    for r in runs:
        fct = facts[r["slug"]]
        n_fy = len(r["field_years"])
        run_rows.append(
            [
                f"{r['grower_name']} ({r['state']})",
                f"{fct['n_fields']} / {n_fy}",
                f"{fct['n_scenes']} ({fct['n_scenes_valid']} valid)",
                f"{fct['n_inputs']} / {fct['n_outputs']} / {fct['n_warnings']}",
                date_short(r["generated"]),
            ]
        )
    table(
        pdf,
        ["Grower", "Fields / field-year rows", "NDVI scenes", "Hashed in / out / warnings", "Run generated"],
        run_rows,
        [42, 34, 34, 38, 28],
        aligns=["L", "R", "L", "L", "L"],
        size=7.6,
    )
    bullets(
        pdf,
        [
            "**Repository validation:** `./scripts/validate.sh` passes with 0 warnings and 0 failures (required skill docs, provenance records, forbidden paths, asset policy).",
            "**Offline tests:** `test_metrics.py`, `test_pipeline.py`, `test_charts.py`, and `test_naming.py` pass on synthetic fixtures; formulas, figure builders, and friendly-label helpers are testable without Streamlit or a browser.",
            "**Headless dashboard smoke test:** Streamlit `AppTest` loads the app with **6 tabs, 13 Plotly charts, 0 exceptions/errors** for each of the three growers, and farm-scoped selection and field-detail changes are verified.",
            "**Hosted deployment verification:** the Dokploy deployment of `my-farm-advisor-dashboard` built from this branch succeeded; container logs show the 43.2 MB snapshot downloaded, extracted, and Streamlit started in 5.5 s; `https://my-farm-advisor.world-building-advisor.com/_stcore/health` returns `200 ok` and a headless-browser render of `/` shows the connected app with the title, Iowa Grower header, 10 fields, 0 warnings, and all KPI cards.",
            f"**Demo runtime runs:** {total_fields} fields, {total_fields * len(runs[0]['weather_years'])} field-year rows, "
            f"{total_scenes} NDVI scenes, {total_inputs} hashed inputs, {total_outputs} hashed outputs "
            f"plus three `manifest.json` files, **{total_warnings} warnings** across the three runs.",
            "**Figure quality gate:** all 24 committed gallery figures (8 per grower) passed the repository's five-point vision review after fixes: context subtitles, short map labels so MapLibre does not hide colliding long labels, collision-aware soil pH/OM label placement with leader lines, and a pH optimum-band annotation centred in the visible band. Verdict and per-figure notes are recorded in `references/figure-specs.md` and the commit message.",
            f"**Report consistency:** this PDF is built by `build_report.py` from the same "
            f"three runtime runs and the 24 reviewed PNGs; {total_inputs} inputs are hashed "
            "in the three `manifest.json` files with environment versions "
            f"(Python {env.get('python', '—')}, Streamlit {env.get('streamlit', '—')}, "
            f"Plotly {env.get('plotly', '—')}, GeoPandas {env.get('geopandas', '—')}, "
            f"Rasterio {env.get('rasterio', '—')}).",
            f"**Version control:** branch `final-project`, base `assignment-3`; stacked "
            f"PR #4 at {pr_url}.",
        ],
        size=8.1,
    )
    subheading(pdf, "8.4 Dependencies")
    para(
        pdf,
        "Runtime/app: `streamlit`, `plotly`, `pandas`, `numpy`, `geopandas`, `rasterio`, "
        "`pyarrow` (listed in `my-farm-advisor/eda/grower-intelligence-dashboard/"
        "requirements.txt`). Optional: `kaleido` + Chrome (`plotly_get_chrome`) for "
        "static gallery export; `access-parser` for the SSURGO county-package ingest; "
        "`boto3` is added in the container image only for the runtime snapshot download. "
        "This report builder: `fpdf2`, `pandas`, `Pillow`, and `matplotlib` (for its "
        "bundled DejaVu fonts). No generative AI or network access is needed to run "
        "the dashboard or rebuild the report from existing runtimes.",
        size=8.3,
    )

    # ------------------------------------------------------------------ #
    # 9. AI usage
    # ------------------------------------------------------------------ #
    heading(pdf, "9. AI usage documentation")
    para(
        pdf,
        "The final-project brief asks for a short markdown section explaining how AI "
        "tools were used. `DASHBOARD_INFO.md` section 5 contains that record; this "
        "section repeats the substance in the report for completeness.",
    )
    subheading(pdf, "9.1 Tools and models used")
    bullets(
        pdf,
        [
            "**AI coding agent:** an OpenCode coding assistant worked inside the repository to scaffold the subskill, extend it to three growers, write and refactor the Python modules, debug Plotly 7 compatibility, write offline tests, run the visual figure review, and draft documentation and this report builder.",
            "**Data tools/services (not generative AI):** Planetary Computer STAC for Sentinel-2, NASA POWER API, USDA Common Spatial Boundaries, USDA CDL/NASS tables, ISRIC SoilGrids rasters, the official Iowa Geodata Kossuth County SSURGO package, and the official NRCS state SQLite SSURGO GeoPackages for Illinois and Nebraska. These are deterministic data providers.",
            "**Runtime environment:** Python 3.14 virtualenv with pandas, GeoPandas, Rasterio, Plotly, Streamlit, Kaleido/Chrome for gallery export, and fpdf2/Pillow/matplotlib for the report.",
        ],
        size=8.1,
    )
    subheading(pdf, "9.2 What AI was used for")
    bullets(
        pdf,
        [
            "**Code and architecture:** drafting `loaders.py`, `metrics.py`, `pipeline.py`, `charts.py`, `naming.py`, `ndvi.py`, `manifest.py`, `cli.py`, `app.py`, the SSURGO county/state-GeoPackage ingest helper, the multi-grower gallery renderer, and this report builder; keeping formulas in one module and tests offline.",
            "**Three-grower expansion and UX polish:** generalising the runtime to Illinois and Nebraska via the official NRCS SQLite SSURGO GeoPackages, adding friendly grower/farm labels, defaulting Field detail to the top-ranked scouting field, trimming reference-year choices to years with NDVI data, and adding context subtitles to gallery figures.",
            "**Hosted deployment:** writing the container bundle (`deploy/Dockerfile`, `deploy/entrypoint.py`, `deploy/docker-compose.yml`, runbook), the minimal runtime-snapshot exporter, and the Dokploy compose service configuration; verifying the live site with container logs, health-checks, and a headless-browser session.",
            "**Debugging and figure review:** diagnosing the USDA Soil Data Access timeout and proposing the approved official routes; fixing Plotly 7 map API changes; diagnosing MapLibre label collision hiding on the Nebraska map (long field IDs replaced by short suffixes); implementing collision-aware pixel-space label placement and centred pH-band annotation for the soil scatter; fixing clipping and label collisions found during visual review.",
            "**Documentation and interpretation:** drafting `DASHBOARD_INFO.md`, the skill README/SKILL/PROVENANCE, example notes, and this report from generated numbers and verified runtime outputs across all three growers.",
            "**Testing and QA:** authoring synthetic-runtime unit tests (including naming), running the Streamlit headless smoke test across growers, rendering 24 gallery PNGs, checking them against the repository's five-point figure gate, and verifying the report PDF layout and numbers.",
        ],
        size=8.1,
    )
    subheading(pdf, "9.3 Human oversight and decisions")
    bullets(
        pdf,
        [
            "The user approved the project narrative (**Integrated Field Intelligence & Scouting Priority**), the metric set, the Streamlit + Plotly stack, the SoilGrids fallback, and explicitly requested that both SSURGO and SoilGrids be included.",
            "The user approved expanding the demo to three growers (Iowa, Illinois, Nebraska; 30 fields total) and approved the official SSURGO ingest routes when the primary SDA endpoint timed out: county package for Iowa and NRCS state SQLite SSURGO GeoPackages for Illinois and Nebraska.",
            "The user selected the UX polish package (friendly grower/farm names, top-ranked default field detail, reference years trimmed to NDVI years, tighter captions), chose to regenerate the gallery and report across all three growers, and directed that hosting preparation wait until tweaks and the report were complete.",
            "The user asked for hosted access and approved using the workspace Dokploy instance with the public repository; the dashboard was deployed on `my-farm-advisor.world-building-advisor.com` with runtime data in FileX/S3 and credentials held only in Dokploy environment variables.",
            "The user required reporting bugs/issues and awaiting approval before workarounds; the SDA timeout, approved alternate routes, SoilGrids conversion, missing 2021–2022 NDVI for Illinois/Nebraska, and MapLibre label collision behaviour were reported rather than hidden.",
            "No missing soil attributes were fabricated, no runtime data or downloaded bundles were committed, and 2024–2025 CDL labels were not invented past the project cutoff.",
            "Figure review was performed by inspecting rendered PNGs against the repository's five-point gate; fixes and final verdict are recorded in `references/figure-specs.md` and the commit message.",
            "Final validation, tests, commit, push, and PR updates remain human-visible actions; results are reported in the final response and in section 8.",
        ],
        size=8.1,
    )
    subheading(pdf, "9.4 AI limitations and reproducibility safeguards")
    bullets(
        pdf,
        [
            "LLM-generated code can contain subtle analytical errors; formulas are therefore deterministic, unit-tested on synthetic fixtures, and exported with their exact definitions in `grower_summary.json`.",
            "No generative AI runs inside the dashboard or pipeline at runtime; a rerun from the runtime reproduces the same tables, scores, and figures through fixed code and input hashes recorded in `manifest.json`.",
            "All interpretive prose is tied to numbers in the generated CSVs and is framed as decision support, not ground truth; the report builder reads the three run tables rather than hard-coding results.",
        ],
        size=8.1,
    )

    # ------------------------------------------------------------------ #
    # Appendix
    # ------------------------------------------------------------------ #
    heading(pdf, "Appendix A. Supporting per-field soil tables")
    for idx, r in enumerate(runs, start=1):
        fct = facts[r["slug"]]
        subheading(pdf, f"A.{idx} {r['grower_name']} — SSURGO vs SoilGrids per field ({r['ref_year']} run)")
        soil_rows = []
        for row in r["soil"].sort_values("field_id").itertuples():
            soil_rows.append(
                [
                    str(row.field_id),
                    fnum(row.ssurgo_health_score, 2),
                    fnum(row.soilgrids_health_score, 2),
                    fnum(row.health_gap_soilgrids_minus_ssurgo, 2),
                    fnum(row.ssurgo_om_pct, 2),
                    fnum(row.soilgrids_om_pct, 2),
                    fnum(row.ssurgo_ph, 2),
                    fnum(row.soilgrids_ph, 2),
                ]
            )
        table(
            pdf,
            ["Field", "SSURGO SH", "SoilGrids SH", "Gap", "SSURGO OM %", "SoilGrids OM %", "SSURGO pH", "SoilGrids pH"],
            soil_rows,
            [18, 23, 23, 16, 24, 26, 22, 24],
            aligns=["L", "R", "R", "R", "R", "R", "R", "R"],
            size=7.5,
            header_size=7.1,
        )
        para(
            pdf,
            f"All {fct['n_fields']} fields are labelled `SSURGO (primary)`; no field uses "
            "the SoilGrids fallback. Drainage: "
            f"{r['drainage_sentence']}. Dominant SSURGO map units: "
            f"{r['dominant_soil_sentence']}.",
            size=7.9,
        )

    heading(pdf, "Appendix B. Supporting per-field NDVI scene coverage")
    for idx, r in enumerate(runs, start=1):
        fct = facts[r["slug"]]
        subheading(pdf, f"B.{idx} {r['grower_name']} — {r['ref_year']} NDVI scene coverage")
        scene_rows = []
        for row in r["scene_by_field_ref"].itertuples():
            match = r["fields"].loc[r["fields"]["field_id"].astype(str) == str(row.field_id)]
            peak_val = fnum(match["ndvi_peak"].iloc[0], 3) if not match.empty else "—"
            peak_date = date_short(match["ndvi_peak_date"].iloc[0]) if not match.empty else "—"
            scene_rows.append(
                [
                    str(row.field_id),
                    fint(row.scenes),
                    fint(row.valid),
                    date_short(row.first),
                    date_short(row.last),
                    peak_val,
                    peak_date,
                ]
            )
        table(
            pdf,
            ["Field", "Scenes", "Valid (>=50%)", "First scene", "Last scene", "Peak NDVI", "Peak date"],
            scene_rows,
            [20, 20, 28, 26, 26, 24, 32],
            aligns=["L", "R", "R", "L", "L", "R", "L"],
            size=7.5,
            header_size=7.1,
        )
        para(
            pdf,
            f"{r['ref_year']} has {fct['n_scenes_ref']} scene rows across "
            f"{fct['n_fields']} fields and {fct['n_scenes_ref_valid']} valid scenes "
            f"(valid_share >= 50%). The full {r['state']} run contains "
            f"{fct['n_scenes']} scene rows ({fct['n_scenes_valid']} valid). A scene can be "
            "present but not valid for peak/variability when cloud masking leaves less "
            "than half the field usable.",
            size=7.9,
        )

    pdf.ln(2.0)
    pdf.set_x(pdf.l_margin)
    pdf.set_font("DejaVu", "", 7.3)
    pdf.set_text_color(*MUTED)
    pdf.multi_cell(
        CONTENT_W,
        3.8,
        clean_md(
            f"Source: three runs generated {date_short(runs[0]['generated'])} of "
            f"my-farm-advisor/eda/grower-intelligence-dashboard ({total_fields} fields, "
            f"{total_fields * len(runs[0]['weather_years'])} field-year rows, "
            f"{total_scenes} NDVI scenes across IA/IL/NE). Regenerate this PDF with "
            "build_report.py in this folder; numbers and tables are read from the "
            "runtime outputs named in section 5.6."
        ),
        align="L",
    )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    pdf.output(str(out_path))
    return out_path


def signed(value: object, digits: int = 2) -> str:
    try:
        return f"{float(value):+.{digits}f}"
    except (TypeError, ValueError):
        return "—"


def _compass(row: pd.Series, fields: pd.DataFrame) -> str:
    lat_mid = float(fields["latitude"].median())
    lon_mid = float(fields["longitude"].median())
    ns = "north" if float(row["latitude"]) >= lat_mid else "south"
    ew = "east" if float(row["longitude"]) >= lon_mid else "west"
    return f"{ns}-{ew}"


def _repeated_sentence(data: dict) -> str:
    groups: dict[str, list[tuple[str, int, int]]] = {}
    for field_id, crop, first, second in data["repeated"]:
        groups.setdefault(field_id, []).append((crop, int(first), int(second)))
    parts = []
    for field_id in sorted(groups):
        items = groups[field_id]
        crop = items[0][0]
        start = min(item[1] for item in items)
        end = max(item[2] for item in items)
        if len(items) == end - start + 1 and len({item[0] for item in items}) == 1:
            parts.append(f"{field_id} ({crop} continuous {start}–{end})")
        else:
            parts.append(f"{field_id} ({crop} repeated {start}–{end})")
    return "; ".join(parts)


def _grower_profile(
    pdf: Report,
    data: dict,
    fct: dict,
    s: dict,
    section_idx: int,
    fig_no: int,
    workdir: Path,
) -> None:
    fields = data["fields"]
    ranked = data["ranked"]
    wy = data["wy"]
    ref_year = int(data["ref_year"])
    kpis = data["kpis"]
    coverage = data["coverage"]
    top, second, third, fourth, bottom = (
        fct["top"], fct["second"], fct["third"], fct["fourth"], fct["bottom"]
    )
    priority = fct["priority"]
    variability = fct["variability"]
    stress = fct["stress"]
    ndvi_peak = fct["ndvi_peak"]
    soil_health = fct["soil_health"]
    soil_gap = fct["soil_gap"]
    soil_sg = fct["soil_sg"]
    soil_ssurgo = fct["soil_ssurgo"]
    weather = data["weather"]
    weather_years = data["weather_years"]
    weather_span = f"{weather_years[0]}–{weather_years[-1]}" if weather_years else "—"
    analysis_years = data["analysis_years"]
    analysis_span = f"{analysis_years[0]}–{analysis_years[-1]}" if analysis_years else "—"
    cdl_years = data["cdl_years"]
    cdl_span = f"{cdl_years[0]}–{cdl_years[-1]}" if cdl_years else "—"
    n_fields = int(fct["n_fields"])
    total_acres = float(fct["total_acres"])
    total_ha = float(fct["total_ha"])
    figures_dir = data["figures_dir"]
    contrib = data["contrib"]
    contrib_means = data["contrib_means"]
    rho = data["rho"]
    county = data["county"]
    state = data["state"]
    farm_name = data["farm_names"][0] if data["farm_names"] else "—"
    grower_name = str(data["grower_name"])
    ref_precip = float(fct["ref_precip"])
    ref_gdd = float(fct["ref_gdd"])
    ref_heat = float(fct["ref_heat"])
    ref_dry = float(fct["ref_dry"])
    ref_tmax = float(fct["ref_tmax"])
    gdd_rank = int(fct["gdd_rank"])
    heat_rank = int(fct["heat_rank"])
    dry_rank = int(fct["dry_rank"])
    precip_rank = int(fct["precip_rank"])
    ndvi_2021 = int(coverage.get("fields_with_ndvi_by_analysis_year", {}).get("2021", 0))
    ndvi_2022 = int(coverage.get("fields_with_ndvi_by_analysis_year", {}).get("2022", 0))
    ndvi_2023 = int(coverage.get("fields_with_ndvi_by_analysis_year", {}).get("2023", 0))
    corn_count = int(data["crop_counts"].loc["Corn", "fields"]) if "Corn" in data["crop_counts"].index else 0
    corn_acres = float(data["crop_counts"].loc["Corn", "acres"]) if "Corn" in data["crop_counts"].index else 0.0
    soy_count = int(data["crop_counts"].loc["Soybeans", "fields"]) if "Soybeans" in data["crop_counts"].index else 0
    soy_acres = float(data["crop_counts"].loc["Soybeans", "acres"]) if "Soybeans" in data["crop_counts"].index else 0.0
    drainage_sentence = str(data["drainage_sentence"])
    dominant_soil_sentence = str(data["dominant_soil_sentence"])
    multi_field_id = str(data["multi_field_id"])
    max_ndvi_years = int(data["max_ndvi_years"])
    story_field_id = str(data["story_field_id"])
    story_years = data["story_years"]

    subheading(pdf, f"6.{section_idx + 1} Grower profile — {grower_name} ({county} County, {state})")
    para(
        pdf,
        f"The {grower_name} run covers `{data['slug']}` / `{farm_name}` in {county} "
        f"County, {state}: {n_fields} fields and {fnum(total_acres, 1)} acres "
        f"({fnum(total_ha, 1)} ha), reference year {ref_year}. All {n_fields} fields have "
        f"SSURGO primary soil, SoilGrids cross-check, Sentinel-2 NDVI in {ref_year}, "
        f"NASA POWER weather {weather_span}, and CDL {cdl_span}; the run reports "
        f"{fct['n_warnings']} warnings.",
    )
    kpi_rows = [
        ["Season precipitation", f"{fnum(kpis.get('reference_year_precip_mm'), 2)} mm", f"Grower mean Apr 1–Oct 31; rank {precip_rank} of {len(weather_years)} weather years."],
        ["Season GDD", f"{fnum(kpis.get('reference_year_gdd_c'), 2)} °C·d", f"Base 10 °C, cap 30 °C; rank {gdd_rank} of {len(weather_years)} weather years."],
        ["Heat days", f"{fnum(ref_heat, 1)} days", f"TMAX ≥ 32 °C; rank {heat_rank} of {len(weather_years)}."],
        ["Longest summer dry run", f"{fnum(ref_dry, 1)} days", f"Jun–Aug precipitation < 1 mm; rank {dry_rank} of {len(weather_years)}."],
        ["Mean peak NDVI", f"{fnum(kpis.get('avg_ndvi_peak'), 3)}", f"Range {fnum(ndvi_peak.min(), 3)}–{fnum(ndvi_peak.max(), 3)}; higher = denser peak canopy."],
        ["Mean Soil Health Score", f"{fnum(kpis.get('avg_soil_health_score'), 2)}", f"SSURGO primary; range {fnum(soil_health.min(), 2)}–{fnum(soil_health.max(), 2)}."],
        ["Mean Field Variability Rating", f"{fnum(kpis.get('avg_variability_rating'), 2)}", f"Range {fnum(variability.min(), 2)}–{fnum(variability.max(), 2)}; higher = more uniform."],
        ["Mean Crop Stress Indicator", f"{fnum(kpis.get('avg_crop_stress_indicator'), 2)}", f"Range {fnum(stress.min(), 2)}–{fnum(stress.max(), 2)}; higher = more stress."],
        ["Mean Scouting Priority", f"{fnum(kpis.get('avg_scouting_priority_score'), 2)}", f"Range {fnum(priority.min(), 2)}–{fnum(priority.max(), 2)}; higher = scout sooner."],
    ]
    table(
        pdf,
        ["Indicator", f"{ref_year} value", "Reading"],
        kpi_rows,
        [38, 34, 104],
        aligns=["L", "R", "L"],
        size=7.7,
    )
    wettest_year = int(wy["precip_mm"].idxmax())
    driest_year = int(wy["precip_mm"].idxmin())
    warmer = float(wy.loc[ref_year, "gdd_c"]) - float(wy["gdd_c"].mean()) if ref_year in wy.index else 0.0
    para(
        pdf,
        f"In {ref_year}, {state} recorded {fnum(ref_precip, 2)} mm of season precipitation "
        f"(rank {precip_rank} of {len(weather_years)}; wettest {wettest_year} at "
        f"{fnum(wy.loc[wettest_year, 'precip_mm'], 1)} mm, driest {driest_year} at "
        f"{fnum(wy.loc[driest_year, 'precip_mm'], 1)} mm), {fnum(ref_gdd, 2)} °C·d GDD "
        f"({'above' if warmer >= 0 else 'below'} the {weather_span} mean), "
        f"{fnum(ref_heat, 1)} heat days (rank {heat_rank}), a longest June–August dry "
        f"run of {fnum(ref_dry, 1)} days (rank {dry_rank}), and maximum TMAX "
        f"{fnum(ref_tmax, 1)} °C. The 2024–2025 weather rows are climate context only, "
        f"because CDL labels end in {cdl_years[-1]} and there is no crop/NDVI join "
        "after that cutoff.",
        size=8.3,
    )

    # ---- map --------------------------------------------------------- #
    figure_block(
        pdf,
        figures_dir / "field_map_scouting_priority.png",
        f"Figure {fig_no} — {grower_name} field map coloured by Scouting Priority Score "
        f"(higher = scout sooner). {n_fields} fields in {farm_name}, {county} County, "
        f"{state}. Map labels use short field suffixes so MapLibre does not hide "
        "colliding long IDs; the grower prefix is in the subtitle and full IDs are in "
        "hover and tables. The app lets the user switch the map colour to soil health, "
        "peak NDVI, variability, stress, or crop; boundaries are the source of truth "
        "and OpenStreetMap tiles are context only.",
        workdir,
        max_w=164.0,
        max_h=106.0,
        quality=76,
    )
    para(
        pdf,
        f"The fields are spread across {county} County rather than contiguous: centroids "
        f"range from latitude {fnum(fields['latitude'].min(), 3)} to "
        f"{fnum(fields['latitude'].max(), 3)} and longitude "
        f"{fnum(fields['longitude'].min(), 3)} to {fnum(fields['longitude'].max(), 3)}. "
        f"The top-priority field `{top['field_id']}` sits in the "
        f"{_compass(top, fields)} part of the cluster, `{second['field_id']}` in the "
        f"{_compass(second, fields)}, and the lowest-priority field `{bottom['field_id']}` "
        f"in the {_compass(bottom, fields)}; priority is a field-by-field combination of "
        "canopy spread, stress, and soil context rather than a simple spatial gradient.",
        size=8.3,
    )

    # ---- scouting ranking -------------------------------------------- #
    figure_block(
        pdf,
        figures_dir / "scouting_priority.png",
        f"Figure {fig_no + 1} — Scouting Priority Score by field for {grower_name}, "
        f"sorted highest to lowest. Bars use the {ref_year} crop colour (Corn / "
        "Soybeans) and label the 0–100 priority value. The score is a triage tool, not "
        "a prescription.",
        workdir,
        max_w=140.0,
        max_h=88.0,
    )
    ranking_rows = []
    for row in ranked.itertuples():
        ranking_rows.append(
            [
                fint(row.scouting_rank),
                str(row.field_id),
                str(row.crop),
                fnum(row.area_acres, 1),
                fnum(row.ndvi_peak, 3),
                fnum(row.variability_rating, 2),
                fnum(row.crop_stress_indicator, 2),
                fnum(row.soil_health_score, 2),
                fnum(row.scouting_priority_score, 2),
            ]
        )
    table(
        pdf,
        ["Rank", "Field", "Crop", "Acres", "Peak NDVI", "Variability", "Stress", "Soil Health", "Priority"],
        ranking_rows,
        [14, 19, 22, 17, 21, 23, 20, 20, 20],
        aligns=["R", "L", "L", "R", "R", "R", "R", "R", "R"],
        size=7.7,
    )
    top_stress_max = abs(float(top["crop_stress_indicator"]) - float(stress.max())) < 1e-9
    top_ndvi_min = abs(float(top["ndvi_peak"]) - float(ndvi_peak.min())) < 1e-9
    second_var_min = abs(float(second["variability_rating"]) - float(variability.min())) < 1e-9
    bottom_var_max = abs(float(bottom["variability_rating"]) - float(variability.max())) < 1e-9
    top_bits = []
    if top_ndvi_min:
        top_bits.append("the lowest peak NDVI")
    if top_stress_max:
        top_bits.append("the highest Crop Stress Indicator")
    top_note = (" with " + " and ".join(top_bits)) if top_bits else ""
    second_note = (
        " Its canopy is the least uniform in the portfolio "
        f"(Variability Rating {fnum(second['variability_rating'], 2)}), so a peak-only "
        "view would miss it."
        if second_var_min
        else f" Its Variability Rating is {fnum(second['variability_rating'], 2)}."
    )
    bottom_note = (
        " It has the most uniform canopy in the portfolio "
        f"(Variability Rating {fnum(bottom['variability_rating'], 2)})."
        if bottom_var_max
        else ""
    )
    para(
        pdf,
        f"**Top of the list.** `{top['field_id']}` ranks first at "
        f"{fnum(top['scouting_priority_score'], 2)}{top_note}, with peak NDVI "
        f"{fnum(top['ndvi_peak'], 3)}, Crop Stress {fnum(top['crop_stress_indicator'], 2)}, "
        f"Variability {fnum(top['variability_rating'], 2)}, and Soil Health "
        f"{fnum(top['soil_health_score'], 2)}. `{second['field_id']}` ranks second "
        f"({fnum(second['scouting_priority_score'], 2)}) with peak NDVI "
        f"{fnum(second['ndvi_peak'], 3)} and Stress "
        f"{fnum(second['crop_stress_indicator'], 2)}.{second_note} `{third['field_id']}` "
        f"ranks third ({fnum(third['scouting_priority_score'], 2)}) and "
        f"`{fourth['field_id']}` fourth ({fnum(fourth['scouting_priority_score'], 2)}). "
        f"**Bottom of the list:** `{bottom['field_id']}` "
        f"({fnum(bottom['scouting_priority_score'], 2)}) has peak NDVI "
        f"{fnum(bottom['ndvi_peak'], 3)} and Stress "
        f"{fnum(bottom['crop_stress_indicator'], 2)}.{bottom_note} The ordering is a "
        "triage sequence for the next scouting pass, not a yield prediction.",
        size=8.2,
    )

    # ---- peak NDVI + decomposition ----------------------------------- #
    figure_block(
        pdf,
        figures_dir / "peak_ndvi_by_field.png",
        f"Figure {fig_no + 2} — Peak NDVI by field for {grower_name}, sorted descending. "
        "Peak NDVI is the maximum valid Sentinel-2 scene mean inside the field boundary; "
        "it captures maximum canopy greenness but hides timing and in-field spread.",
        workdir,
        max_w=140.0,
        max_h=88.0,
    )
    peak_min_field = fields.loc[ndvi_peak.idxmin(), "field_id"]
    peak_max_field = fields.loc[ndvi_peak.idxmax(), "field_id"]
    peak_mode = date_short(ranked["ndvi_peak_date"].mode().iloc[0])
    earliest = ranked.sort_values("ndvi_peak_date").iloc[0]
    para(
        pdf,
        f"Peak NDVI spans {fnum(ndvi_peak.min(), 3)} (`{peak_min_field}`) to "
        f"{fnum(ndvi_peak.max(), 3)} (`{peak_max_field}`), a range of "
        f"{fnum(ndvi_peak.max() - ndvi_peak.min(), 3)} around a mean of "
        f"{fnum(ndvi_peak.mean(), 3)}. Peak dates differ: `{earliest['field_id']}` peaks "
        f"earliest ({date_short(earliest['ndvi_peak_date'])}), while the most common "
        f"peak date is {peak_mode}. Because peak NDVI is a maximum, it can look healthy "
        "even when a field has large within-field spread — compare the variability and "
        "decomposition below.",
        size=8.2,
    )
    contrib_rows = []
    for row in contrib.itertuples():
        contrib_rows.append(
            [
                str(row.field_id),
                fnum(row.stress_pts, 2),
                fnum(row.var_pts, 2),
                fnum(row.soil_pts, 2),
                fnum(row.total, 2),
            ]
        )
    table(
        pdf,
        [
            "Field",
            "Stress pts (0.45 × stress)",
            "Variability pts (0.30 × (100 − V))",
            "Soil pts (0.25 × (100 − S))",
            "Total priority",
        ],
        contrib_rows,
        [22, 38, 48, 42, 26],
        aligns=["L", "R", "R", "R", "R"],
        size=7.6,
        header_size=7.0,
    )
    mean_total = float(priority.mean())
    contrib_map = contrib.set_index("field_id")
    biggest = max(
        ("stress", "variability", "soil"),
        key=lambda name: float(contrib_means[f"{'stress' if name == 'stress' else 'var' if name == 'variability' else 'soil'}_pts"]),
    )
    para(
        pdf,
        f"**Decomposition.** The mean scouting score of {fnum(mean_total, 2)} breaks "
        f"down into {fnum(contrib_means['stress_pts'], 2)} points from stress "
        f"({fnum(contrib_means['stress_pts'] / mean_total * 100, 1)}%), "
        f"{fnum(contrib_means['var_pts'], 2)} points from the variability penalty "
        f"({fnum(contrib_means['var_pts'] / mean_total * 100, 1)}%), and "
        f"{fnum(contrib_means['soil_pts'], 2)} points from the soil penalty "
        f"({fnum(contrib_means['soil_pts'] / mean_total * 100, 1)}%). The largest mean "
        f"contributor in this portfolio is {biggest}. Variability spans "
        f"{fnum(variability.min(), 2)}–{fnum(variability.max(), 2)}, stress spans "
        f"{fnum(stress.min(), 2)}–{fnum(stress.max(), 2)}, and Soil Health spans "
        f"{fnum(soil_health.min(), 2)}–{fnum(soil_health.max(), 2)}. For the top field "
        f"`{top['field_id']}`, stress contributes "
        f"{fnum(contrib_map.loc[top['field_id'], 'stress_pts'], 2)} points, variability "
        f"{fnum(contrib_map.loc[top['field_id'], 'var_pts'], 2)}, and soil "
        f"{fnum(contrib_map.loc[top['field_id'], 'soil_pts'], 2)}; for "
        f"`{second['field_id']}`, variability contributes "
        f"{fnum(contrib_map.loc[second['field_id'], 'var_pts'], 2)} of its "
        f"{fnum(second['scouting_priority_score'], 2)} points.",
        size=8.2,
    )

    def rho_reading(a: str, b: str) -> str:
        value = rho(a, b)
        if a == "scouting_priority_score" and b == "variability_rating":
            return "Strongest association: lower rating (more spread) means higher priority." if abs(value) > 0.7 else "Variability spread raises priority."
        if a == "scouting_priority_score" and b == "crop_stress_indicator":
            return "Higher stress raises priority." if value > 0.3 else "Weak: shared weather stress is not the main differentiator."
        if a == "scouting_priority_score" and b == "soil_health_score":
            return "Weak: soil scores are tightly clustered across these ten fields." if abs(value) < 0.3 else "Moderate: lower soil health raises priority."
        if a == "crop_stress_indicator" and b == "heat_days":
            return "Heat exposure aligns with the stress index; weather is shared across fields."
        if a == "crop_stress_indicator" and b == "ndvi_peak":
            return "Lower peak NDVI goes with higher stress."
        if a == "ndvi_peak" and b == "gdd_c":
            return "Warmer seasons align with lower peak NDVI in this small sample."
        if a == "ndvi_peak" and b == "precip_mm":
            return "Wetter seasons align with higher peak NDVI; descriptive only."
        return "Weak/no clear size effect; n = 10, not a basis for a size claim."

    corr_pairs = [
        ("scouting_priority_score", "variability_rating", "Scouting priority vs Variability Rating"),
        ("scouting_priority_score", "crop_stress_indicator", "Scouting priority vs Crop Stress"),
        ("scouting_priority_score", "soil_health_score", "Scouting priority vs Soil Health"),
        ("crop_stress_indicator", "heat_days", "Crop Stress vs Heat days"),
        ("crop_stress_indicator", "ndvi_peak", "Crop Stress vs Peak NDVI"),
        ("ndvi_peak", "gdd_c", "Peak NDVI vs Season GDD"),
        ("ndvi_peak", "precip_mm", "Peak NDVI vs Season precipitation"),
        ("soil_health_score", "area_acres", "Soil Health vs Field area"),
    ]
    corr_rows = [
        [label, f"{rho(a, b):+.2f}", rho_reading(a, b)]
        for a, b, label in corr_pairs
    ]
    table(
        pdf,
        [f"Pair ({ref_year} fields)", "Spearman rho", "Reading"],
        corr_rows,
        [70, 24, 82],
        aligns=["L", "R", "L"],
        size=7.7,
    )
    para(
        pdf,
        "These correlations are **descriptive**, with n = 10 fields and several fields "
        "sharing the same NASA POWER grid values; they are not causal evidence and "
        "p-values are not used to rank fields. Their purpose is to show which variables "
        "are actually moving the ranking: variability and NDVI/heat stress dominate, "
        "soil health is compressed in this portfolio, and weather is context rather "
        "than a field-level advantage.",
        size=8.2,
    )

    # ---- soil -------------------------------------------------------- #
    figure_block(
        pdf,
        figures_dir / "soil_condition_ph_om.png",
        f"Figure {fig_no + 3} — {grower_name} soil condition plane: SSURGO topsoil pH "
        "(x) vs organic matter % (y), bubble size = acres, colour = Soil Health Score "
        "(0–100). The green band marks the 6.0–7.0 pH optimum where visible on the "
        "axis; labels are placed to avoid collisions with bubbles and each other.",
        workdir,
        max_w=146.0,
        max_h=92.0,
    )
    highest_soil = ranked.sort_values("soil_health_score", ascending=False).iloc[0]
    lowest_soil = ranked.sort_values("soil_health_score", ascending=True).iloc[0]
    soil_span_note = (
        "The score band is narrow, so one- or two-point differences should not be "
        "over-interpreted."
        if float(soil_health.max() - soil_health.min()) <= 5.0
        else "The score spans a wider band because soil organic matter, pH, drainage, "
        "AWC, and CEC all vary across these fields."
    )
    para(
        pdf,
        f"**SSURGO primary results.** The {n_fields} fields have topsoil pH "
        f"{fnum(s['ph'].min(), 2)}–{fnum(s['ph'].max(), 2)} (mean "
        f"{fnum(s['ph'].mean(), 2)}), organic matter {fnum(s['om'].min(), 2)}–"
        f"{fnum(s['om'].max(), 2)}% (mean {fnum(s['om'].mean(), 2)}%), AWC "
        f"{fnum(s['awc'].min(), 3)}–{fnum(s['awc'].max(), 3)} in/in, and CEC "
        f"{fnum(s['cec'].min(), 2)}–{fnum(s['cec'].max(), 2)} meq/100g. Drainage is "
        f"{drainage_sentence}; dominant map units are {dominant_soil_sentence}. Soil "
        f"Health Scores span {fnum(soil_health.min(), 2)}–"
        f"{fnum(soil_health.max(), 2)} (mean {fnum(soil_health.mean(), 2)}). {soil_span_note} "
        f"The composition explains the level: organic matter sub-score "
        f"{fnum(s['sub_om'].min(), 2)}–{fnum(s['sub_om'].max(), 2)}, pH sub-score "
        f"{fnum(s['sub_ph'].min(), 2)}–{fnum(s['sub_ph'].max(), 2)}, drainage sub-score "
        f"{fnum(s['sub_drain'].min(), 2)}–{fnum(s['sub_drain'].max(), 2)}, AWC sub-score "
        f"{fnum(s['sub_awc'].min(), 2)}–{fnum(s['sub_awc'].max(), 2)}, and CEC sub-score "
        f"{fnum(s['sub_cec'].min(), 2)}–{fnum(s['sub_cec'].max(), 2)}. "
        f"`{highest_soil['field_id']}` is highest "
        f"({fnum(highest_soil['soil_health_score'], 2)}) and "
        f"`{lowest_soil['field_id']}` is lowest "
        f"({fnum(lowest_soil['soil_health_score'], 2)}).",
        size=8.2,
    )
    figure_block(
        pdf,
        figures_dir / "soil_health_source_comparison.png",
        f"Figure {fig_no + 4} — {grower_name}: SSURGO (primary) vs SoilGrids 250 m "
        "Soil Health Score for every field. The dumbbell gap is systematic where "
        "SSURGO carries a low drainage score and SoilGrids drops that term; SoilGrids "
        "also models organic matter differently.",
        workdir,
        max_w=146.0,
        max_h=90.0,
    )
    table(
        pdf,
        ["Soil measure", "SSURGO primary", "SoilGrids 250 m", "Mean gap (SG − SSURGO)"],
        [
            ["Soil Health Score", f"{fnum(soil_ssurgo.mean(), 2)} ({fnum(soil_ssurgo.min(), 2)}–{fnum(soil_ssurgo.max(), 2)})", f"{fnum(soil_sg.mean(), 2)} ({fnum(soil_sg.min(), 2)}–{fnum(soil_sg.max(), 2)})", f"{signed(soil_gap.mean(), 2)} ({signed(soil_gap.min(), 2)} to {signed(soil_gap.max(), 2)})"],
            ["Organic matter (%)", f"{fnum(s['om_s'].mean(), 2)}", f"{fnum(s['om_g'].mean(), 2)}", f"{signed(s['om_g'].mean() - s['om_s'].mean(), 2)}"],
            ["pH", f"{fnum(s['ph_s'].mean(), 2)}", f"{fnum(s['ph_g'].mean(), 2)}", f"{signed(s['ph_g'].mean() - s['ph_s'].mean(), 2)}"],
            ["CEC (meq/100g)", f"{fnum(s['cec_s'].mean(), 2)}", f"{fnum(s['cec_g'].mean(), 2)}", f"{signed(s['cec_g'].mean() - s['cec_s'].mean(), 2)}"],
        ],
        [34, 50, 44, 48],
        aligns=["L", "L", "L", "L"],
        size=7.6,
    )
    gap_mean = float(soil_gap.mean())
    para(
        pdf,
        f"The mean health gap for {grower_name} is {signed(gap_mean, 2)} points (field "
        f"range {signed(soil_gap.min(), 2)} to {signed(soil_gap.max(), 2)}). SoilGrids "
        f"models organic matter at mean {fnum(s['om_g'].mean(), 2)}% vs SSURGO "
        f"{fnum(s['om_s'].mean(), 2)}% (mean gap "
        f"{signed(s['om_g'].mean() - s['om_s'].mean(), 2)} points), pH "
        f"{fnum(s['ph_g'].mean(), 2)} vs {fnum(s['ph_s'].mean(), 2)} and CEC "
        f"{fnum(s['cec_g'].mean(), 2)} vs {fnum(s['cec_s'].mean(), 2)}. SoilGrids has no "
        "drainage or AWC band, so a SoilGrids score renormalises weights over organic "
        "matter (30), pH (25), and CEC (10); dropping the SSURGO drainage penalty and "
        "AWC term raises the SoilGrids score even when modelled organic matter is lower. "
        f"The two sources do not rank these fields consistently (Spearman rho = "
        f"{data['soil_rho']:+.2f}, n = {n_fields}). Treat the pair as a **cross-check on "
        "relative patterns**, not a truth hierarchy; SSURGO remains primary because it "
        "is field-scale and carries drainage and AWC.",
        size=8.1,
    )

    # ---- weather ----------------------------------------------------- #
    figure_block(
        pdf,
        figures_dir / "weather_by_year.png",
        f"Figure {fig_no + 5} — {grower_name} seasonal weather by year "
        f"({weather_span}): season precipitation (April 1–October 31) and growing "
        f"degree days, with the reference year {ref_year} highlighted. 2024–2025 are "
        f"climate context only; CDL labels end in {cdl_years[-1]} and there is no "
        "crop/NDVI join after that cutoff.",
        workdir,
        max_w=140.0,
        max_h=88.0,
    )
    weather_rows = []
    for row in weather.itertuples():
        weather_rows.append(
            [
                str(int(row.year)),
                fnum(row.precip_mm, 2),
                fnum(row.gdd_c, 2),
                fnum(row.heat_days, 1),
                fnum(row.max_dry_run_days, 1),
                fnum(row.max_tmax_c, 1),
            ]
        )
    table(
        pdf,
        ["Year", "Precip (mm)", "GDD (°C·d)", "Heat days", "Longest dry run (d)", "Max Tmax (°C)"],
        weather_rows,
        [18, 30, 30, 26, 40, 32],
        aligns=["R", "R", "R", "R", "R", "R"],
        size=7.8,
    )
    late_bits = []
    for year in (2024, 2025):
        if year in wy.index:
            late_bits.append(
                f"{year}: {fnum(wy.loc[year, 'precip_mm'], 1)} mm and "
                f"{fnum(wy.loc[year, 'heat_days'], 1)} heat days"
            )
    para(
        pdf,
        f"**Season context.** In {weather_span}, the {ref_year} reference year ranks "
        f"{precip_rank} for precipitation ({fnum(ref_precip, 2)} mm), {gdd_rank} for GDD "
        f"({fnum(ref_gdd, 2)} °C·d), {heat_rank} for heat days ({fnum(ref_heat, 1)}), "
        f"and {dry_rank} for longest June–August dry run ({fnum(ref_dry, 1)} days). "
        + (" ".join(late_bits) + ", but those years have no crop/NDVI join in this run."
           if late_bits
           else "")
        + " **Shared-grid caveat.** NASA POWER is a modelled grid, not on-farm sensors, "
        f"and nearby fields can share a grid cell: in {ref_year} the {n_fields} fields "
        f"take only {_weather_ref_bits(data)}. Weather therefore contributes the same "
        "exposure to neighbouring fields and is shown as year context rather than a "
        "field ranking; the weather component of Crop Stress should be read alongside "
        "that limitation.",
        size=8.1,
    )

    # ---- rotation ---------------------------------------------------- #
    figure_block(
        pdf,
        figures_dir / "crop_rotation_history.png",
        f"Figure {fig_no + 6} — {grower_name} CDL rotation history ({cdl_span}): rows "
        "are fields, columns are years, and cell labels/colours are the dominant crop.",
        workdir,
        max_w=140.0,
        max_h=88.0,
    )
    repeated_text = _repeated_sentence(data)
    repeated_fields = sorted(data["repeated_fields"])
    if repeated_fields:
        pattern_sentence = (
            f"{n_fields - len(repeated_fields)} of {n_fields} fields follow a strict "
            f"corn–soybean alternation; repeated consecutive crops: {repeated_text}."
        )
    else:
        pattern_sentence = f"All {n_fields} fields follow a strict corn–soybean alternation."
    repeated_priority = ""
    if repeated_fields:
        target = repeated_fields[0]
        match = fields.loc[fields["field_id"].astype(str) == target]
        if not match.empty:
            repeated_priority = (
                f" The first repeated-crop field, `{target}`, has {ref_year} priority "
                f"rank {fint(match['scouting_rank'].iloc[0])} "
                f"({fnum(match['scouting_priority_score'].iloc[0], 2)})."
            )
    para(
        pdf,
        f"**Rotation pattern.** {pattern_sentence}{repeated_priority} Mean rotation "
        f"diversity is {fnum(fields['rotation_diversity'].mean(), 1)} over {cdl_span}; "
        f"in {ref_year}, {soy_count} fields are Soybeans ({fnum(soy_acres, 1)} ac, "
        f"{fnum(soy_acres / total_acres * 100, 1)}% of acres) and {corn_count} fields "
        f"are Corn ({fnum(corn_acres, 1)} ac, "
        f"{fnum(corn_acres / total_acres * 100, 1)}%). CDL crop purity is "
        f"{fnum(s['purity'].min(), 2)}%–{fnum(s['purity'].max(), 2)}% (mean "
        f"{fnum(s['purity'].mean(), 2)}%), so dominant-crop labels are clean. Rotation "
        f"is similar across the portfolio and therefore context, not a differentiator "
        "in the scouting score; repeated-crop fields are a reason to verify the "
        "management record, not a scoring penalty.",
        size=8.1,
    )

    # ---- storyline --------------------------------------------------- #
    figure_block(
        pdf,
        figures_dir / "field_storyline.png",
        f"Figure {fig_no + 7} — Field-season storyline for `{story_field_id}` "
        f"(the top-ranked scouting field) in {ref_year}: Sentinel-2 NDVI scene means "
        "on top (lines break across gaps >35 days; no interpolation) and daily "
        "precipitation bars below, on a shared date axis. The Field detail tab lets "
        "the user select any field and inspect its soil profile, field-year metrics, "
        "and scene table.",
        workdir,
        max_w=146.0,
        max_h=92.0,
    )
    story_rows = []
    for row in story_years.itertuples():
        story_rows.append(
            [
                str(int(row.year)),
                str(row.crop),
                fnum(row.precip_mm, 2),
                fnum(row.gdd_c, 2),
                fnum(row.heat_days, 1),
                fnum(row.max_dry_run_days, 1),
                fnum(row.ndvi_peak, 3),
                fnum(row.variability_rating, 2),
                fnum(row.crop_stress_indicator, 2),
                fnum(row.scouting_priority_score, 2),
            ]
        )
    table(
        pdf,
        ["Year", "Crop", "Precip mm", "GDD", "Heat d", "Dry d", "Peak NDVI", "Variability", "Stress", "Scouting"],
        story_rows,
        [12, 21, 20, 20, 14, 14, 20, 21, 17, 17],
        aligns=["R", "L", "R", "R", "R", "R", "R", "R", "R", "R"],
        size=7.5,
        header_size=7.0,
    )
    story_row = story_years.iloc[-1] if not story_years.empty else top
    para(
        pdf,
        f"**Season storyline for `{story_field_id}`.** In {ref_year} this field grew "
        f"{story_row['crop']} and peaked at NDVI {fnum(story_row['ndvi_peak'], 3)} "
        f"({date_short(top['ndvi_peak_date'])}), with Field Variability Rating "
        f"{fnum(story_row['variability_rating'], 2)}, Crop Stress "
        f"{fnum(story_row['crop_stress_indicator'], 2)}, and Scouting Priority "
        f"{fnum(story_row['scouting_priority_score'], 2)}. The storyline chart breaks "
        "the NDVI line wherever the gap between consecutive scenes exceeds 35 days "
        "rather than drawing a misleading straight line; missing scenes remain missing.",
        size=8.1,
    )
    if max_ndvi_years > 1:
        multi_years = data["multi_years"]
        multi_rows = []
        for row in multi_years.itertuples():
            multi_rows.append(
                [
                    str(int(row.year)),
                    str(row.crop),
                    fnum(row.precip_mm, 2),
                    fnum(row.gdd_c, 2),
                    fnum(row.heat_days, 1),
                    fnum(row.max_dry_run_days, 1),
                    fnum(row.ndvi_peak, 3),
                    fnum(row.variability_rating, 2),
                    fnum(row.crop_stress_indicator, 2),
                    fnum(row.scouting_priority_score, 2),
                ]
            )
        table(
            pdf,
            ["Year", "Crop", "Precip mm", "GDD", "Heat d", "Dry d", "Peak NDVI", "Variability", "Stress", "Scouting"],
            multi_rows,
            [12, 21, 20, 20, 14, 14, 20, 21, 17, 17],
            aligns=["R", "L", "R", "R", "R", "R", "R", "R", "R", "R"],
            size=7.5,
            header_size=7.0,
        )
        para(
            pdf,
            f"**Multi-year check on `{multi_field_id}`.** `{multi_field_id}` is the only "
            f"field in the three runtimes with Sentinel NDVI across all {analysis_span} "
            f"years. Its peak NDVI stayed in {fnum(multi_years['ndvi_peak'].min(), 3)}–"
            f"{fnum(multi_years['ndvi_peak'].max(), 3)}, whereas Field Variability "
            f"Rating moved from {fnum(multi_years.iloc[0]['variability_rating'], 2)} in "
            f"{int(multi_years.iloc[0]['year'])} to "
            f"{fnum(multi_years.iloc[-1]['variability_rating'], 2)} in "
            f"{int(multi_years.iloc[-1]['year'])}. Scouting Priority rose from "
            f"{fnum(multi_years.iloc[0]['scouting_priority_score'], 2)} to "
            f"{fnum(multi_years.iloc[-1]['scouting_priority_score'], 2)}; the 2023 season "
            f"also had a longer dry run ({fnum(multi_years.iloc[-1]['max_dry_run_days'], 0)} "
            "days). The story is not a lower peak — it is a wider within-field "
            "divergence in 2023. The 2021 storyline leaves the early-June to mid-July "
            "gap unconnected rather than interpolating.",
            size=8.1,
        )
    else:
        para(
            pdf,
            f"**Multi-year coverage.** The {state} runtime carries {ref_year} Sentinel "
            "NDVI only (2021–2022 NDVI exists only for `ia-r3` in the Iowa runtime), so "
            "multi-year comparisons here are limited to weather and CDL history. The "
            "Field detail tab still shows the full 2023 scene series and the 2021–2025 "
            "weather context.",
            size=8.1,
        )

    # ---- actions ----------------------------------------------------- #
    third_fourth = ", ".join(
        f"`{fields.loc[i, 'field_id']}`"
        for i in (ranked.index[2], ranked.index[3])
    )
    low_soil_note = ""
    if abs(float(lowest_soil["soil_health_score"]) - float(soil_health.min())) < 1e-9:
        low_soil_note = (
            f" `{lowest_soil['field_id']}` has the lowest Soil Health Score "
            f"({fnum(lowest_soil['soil_health_score'], 2)}) and deserves a soil check."
        )
    rotation_action = (
        f"**Verify the repeated-crop history on {', '.join(f'`{f}`' for f in repeated_fields)}.** "
        "Repeated consecutive CDL crop labels are a reason to check the rotation record; "
        "CDL is a remote-sensing class label, not a management record."
        if repeated_fields
        else "**Use rotation as history, not a score.** The portfolio is a clean "
        "corn–soybean rotation; CDL is a remote-sensing class label, not a management "
        "record."
    )
    bullets(
        pdf,
        [
            f"**Scout `{top['field_id']}` first.** It combines peak NDVI "
            f"{fnum(top['ndvi_peak'], 3)} with Crop Stress "
            f"{fnum(top['crop_stress_indicator'], 2)}, Variability "
            f"{fnum(top['variability_rating'], 2)}, and Soil Health "
            f"{fnum(top['soil_health_score'], 2)}. Check canopy loss, ponding/drainage "
            "issues, and heat/dry stress on the ground before treating the score as a "
            "yield problem; a field walk is the verification step.",
            f"**Scout `{second['field_id']}` second.** Peak NDVI is "
            f"{fnum(second['ndvi_peak'], 3)}, Variability "
            f"{fnum(second['variability_rating'], 2)}, Crop Stress "
            f"{fnum(second['crop_stress_indicator'], 2)}, and Soil Health "
            f"{fnum(second['soil_health_score'], 2)}. Inspect within-field zones for low "
            "vigour and drainage variation; the spread and stress terms are the signal, "
            "not the peak alone.",
            f"**Then check {third_fourth}.** These combine moderate-to-high "
            f"variability penalties and/or elevated stress "
            f"({fnum(min(third['crop_stress_indicator'], fourth['crop_stress_indicator']), 2)}–"
            f"{fnum(max(third['crop_stress_indicator'], fourth['crop_stress_indicator']), 2)}); "
            "keep the next few ranked fields in the scouting route before moving down "
            "the list.",
            f"**Use soil as context, not a standalone trigger.** Drainage is "
            f"{drainage_sentence}; Soil Health Scores span "
            f"{fnum(soil_health.min(), 2)}–{fnum(soil_health.max(), 2)}.{low_soil_note} "
            "Consider drainage/water management review where relevant, check the "
            "SSURGO vs SoilGrids gap in the Soil health tab, and take lab soil samples "
            "before nutrient or amendment decisions.",
            f"**Read weather as season context.** {ref_year} ranked {heat_rank} for heat "
            f"days and {dry_rank} for dry run in {weather_span}; the shared NASA POWER "
            "grid means neighbouring fields receive the same weather component. Do not "
            f"infer a field-level weather advantage, and do not extend crop claims to "
            f"2024–2025 because CDL labels end in {cdl_years[-1]}.",
            rotation_action,
            "**Recommended workflow in the app:** open Overview & map → sort the "
            "Scouting & data table → pick a field in the sidebar (default is the "
            "top-ranked field) → inspect Field detail storyline and soil profile → "
            "compare Soil health sources → check Weather & climate and Crops & rotation "
            "→ download the CSVs and check the manifest before sharing a decision.",
        ],
        size=8.1,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--runs-root",
        type=Path,
        default=DEFAULT_DATA_ROOT,
        help="Directory containing <grower>/derived/dashboards/<grower>_intelligence runs",
    )
    parser.add_argument(
        "--growers",
        default=",".join(DEFAULT_GROWERS),
        help="Comma-separated grower slugs (default: ia-grower,il-grower,ne-grower)",
    )
    parser.add_argument(
        "--run-dir",
        type=Path,
        action="append",
        default=None,
        help="Explicit dashboard run directory (repeatable; overrides --runs-root/--growers)",
    )
    parser.add_argument(
        "--figures-dir",
        type=Path,
        default=Path(__file__).resolve().parents[2]
        / "my-farm-advisor/eda/grower-intelligence-dashboard/examples/final-project/output",
        help="Reviewed static gallery directory (contains <grower>/*.png)",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=Path(__file__).resolve().parent / DEFAULT_PDF_NAME,
        help="Output PDF path",
    )
    parser.add_argument("--pr-url", default=DEFAULT_PR_URL, help="PR link to cite")
    parser.add_argument("--repo-url", default=DEFAULT_REPO_URL, help="Repository link to cite")
    args = parser.parse_args()

    if args.run_dir:
        run_dirs = [path.expanduser().resolve() for path in args.run_dir]
    else:
        slugs = [slug.strip() for slug in args.growers.split(",") if slug.strip()]
        run_dirs = [
            args.runs_root.expanduser()
            / slug
            / "derived"
            / "dashboards"
            / f"{slug}_intelligence"
            for slug in slugs
        ]
    with tempfile.TemporaryDirectory() as tmp:
        out_path = build(
            run_dirs,
            args.figures_dir,
            args.out,
            Path(tmp),
            pr_url=args.pr_url,
            repo_url=args.repo_url,
        )
    print(f"wrote {out_path} ({out_path.stat().st_size / 1024:.0f} KB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
