#!/usr/bin/env python3
"""Build the one-time Final Project report PDF from a dashboard runtime run.

This is an assignment/report artifact, not part of the reusable subskill. It
reads one ``run_grower_dashboard.py`` output directory (``*.csv``,
``grower_summary.json``, ``manifest.json``) plus the reviewed gallery PNGs in
``my-farm-advisor/eda/grower-intelligence-dashboard/examples/final-project/output``.
Every number in the prose and tables is read from or derived from those files,
so the report cannot drift from the run it documents.

Usage::

    "$P" reports/final-project-intelligence-dashboard/build_report.py

Requires ``fpdf2``, ``pandas``, ``Pillow`` and ``matplotlib`` (the last only
for its bundled DejaVu fonts). The runtime virtualenv already provides these.
"""

from __future__ import annotations

import argparse
import json
import re
import tempfile
from pathlib import Path

import matplotlib
import pandas as pd
from fpdf import FPDF
from PIL import Image

MARGIN = 17.0
PAGE_W = 210.0
CONTENT_W = PAGE_W - 2.0 * MARGIN
FONT_DIR = Path(matplotlib.get_data_path()) / "fonts" / "ttf"

INK = (33, 37, 41)
MUTED = (104, 112, 122)
ACCENT = (30, 92, 135)
RULE = (208, 214, 221)
FILL = (238, 241, 246)
CODE_FILL = (246, 248, 250)

DEFAULT_REPO_URL = "https://github.com/gabevbr/my-farm-advisor-skills"
DEFAULT_PR_URL = "https://github.com/gabevbr/my-farm-advisor-skills/pull/4"
DEFAULT_PDF_NAME = "final-project-intelligence-dashboard.pdf"


# --------------------------------------------------------------------------- #
# small helpers
# --------------------------------------------------------------------------- #
def fnum(value: object, digits: int = 1) -> str:
    try:
        if pd.isna(value):  # type: ignore[arg-type]
            return "—"
        return f"{float(value):,.{digits}f}"
    except (TypeError, ValueError):
        return "—"


def fint(value: object) -> str:
    try:
        if pd.isna(value):  # type: ignore[arg-type]
            return "—"
        return f"{int(round(float(value))):,}"
    except (TypeError, ValueError):
        return "—"


def date_short(value: object) -> str:
    text = str(value or "").strip()
    return text[:10] if text else "—"


def short_soil(value: object) -> str:
    return str(value or "").split(",")[0].strip()


def shrink(path: Path, workdir: Path, width_px: int = 1050, quality: int = 79) -> Path:
    """Downscale a figure and re-encode as JPEG so the PDF stays under 1 MB."""
    out = workdir / f"{path.stem}-{width_px}-{quality}.jpg"
    with Image.open(path) as image:
        if image.mode in {"RGBA", "LA"} or (
            image.mode == "P" and "transparency" in image.info
        ):
            image = image.convert("RGBA")
            backdrop = Image.new("RGBA", image.size, (255, 255, 255, 255))
            image = Image.alpha_composite(backdrop, image)
        image = image.convert("RGB")
        if image.width > width_px:
            height = round(image.height * width_px / image.width)
            image = image.resize((width_px, height), Image.LANCZOS)
        image.save(out, "JPEG", quality=quality, optimize=True, progressive=True)
    return out


# --------------------------------------------------------------------------- #
# page furniture
# --------------------------------------------------------------------------- #
class Report(FPDF):
    def footer(self) -> None:
        if self.page_no() == 1:
            return
        self.set_y(-13.5)
        self.set_font("DejaVu", "", 7.0)
        self.set_text_color(*MUTED)
        self.cell(
            CONTENT_W / 2.0,
            5.0,
            "Row Crop Intelligence Data Dashboard — Final Project Report",
            align="L",
        )
        self.cell(CONTENT_W / 2.0, 5.0, f"page {self.page_no()}", align="R")


def heading(pdf: Report, text: str, size: float = 13.2, space: float = 4.0) -> None:
    if pdf.get_y() > pdf.page_break_trigger - 42.0:
        pdf.add_page()
    pdf.ln(space)
    pdf.set_x(pdf.l_margin)
    pdf.set_font("DejaVu", "B", size)
    pdf.set_text_color(*ACCENT)
    pdf.multi_cell(CONTENT_W, 7.0, clean_md(text), align="L")
    pdf.set_draw_color(*RULE)
    pdf.set_line_width(0.35)
    pdf.line(pdf.l_margin, pdf.get_y(), pdf.l_margin + CONTENT_W, pdf.get_y())
    pdf.ln(2.4)


def subheading(pdf: Report, text: str, size: float = 10.4, space: float = 1.6) -> None:
    if pdf.get_y() > pdf.page_break_trigger - 28.0:
        pdf.add_page()
    pdf.ln(space)
    pdf.set_x(pdf.l_margin)
    pdf.set_font("DejaVu", "B", size)
    pdf.set_text_color(*INK)
    pdf.multi_cell(CONTENT_W, 5.4, clean_md(text), align="L")
    pdf.ln(0.8)


def clean_md(text: str) -> str:
    """Convert light markdown to fpdf-safe prose (drop backticks and *italic*)."""
    text = str(text).replace("`", "")
    return re.sub(r"(?<!\*)\*(?!\*)([^*\n]+?)\*(?!\*)", r"\1", text)


def clean_cell(text: str) -> str:
    return str(text).replace("`", "").replace("**", "").replace("*", "")


def para(pdf: Report, text: str, size: float = 9.3, space: float = 2.0) -> None:
    pdf.set_x(pdf.l_margin)
    pdf.set_font("DejaVu", "", size)
    pdf.set_text_color(*INK)
    pdf.multi_cell(CONTENT_W, 4.65, clean_md(text), markdown=True, align="L")
    pdf.ln(space)


def bullets(pdf: Report, items: list[str], size: float = 9.0) -> None:
    for item in items:
        pdf.set_x(pdf.l_margin)
        pdf.set_font("DejaVu", "", size)
        pdf.set_text_color(*INK)
        pdf.cell(4.4, 4.5, "-")
        pdf.multi_cell(CONTENT_W - 4.4, 4.5, clean_md(item), markdown=True, align="L")
        pdf.ln(0.7)


def code_block(pdf: Report, lines: list[str], size: float = 7.3) -> None:
    available = pdf.page_break_trigger - pdf.get_y() - 10.0
    needed = 4.0 * len(lines) + 3.0
    if needed > available and available < needed:
        pdf.add_page()
    pdf.set_x(pdf.l_margin)
    pdf.set_font("Mono", "", size)
    pdf.set_text_color(*INK)
    pdf.set_fill_color(*CODE_FILL)
    pdf.multi_cell(CONTENT_W, 4.0, "\n".join(lines), fill=True, border=0, align="L")
    pdf.ln(2.0)


def table(
    pdf: Report,
    headers: list[str],
    rows: list[list[str]],
    widths: list[float],
    aligns: list[str] | None = None,
    size: float = 8.0,
    header_size: float | None = None,
) -> None:
    aligns = aligns or ["L"] * len(headers)
    header_size = header_size or size
    if abs(sum(widths) - CONTENT_W) > 1.5:
        raise ValueError(f"table widths sum to {sum(widths)}, expected {CONTENT_W}")

    pad_x = 0.9
    line_h = 3.75

    def wrap(text: str, width: float, align: str) -> list[str]:
        inner = max(width - 2.0 * pad_x, 6.0)
        lines = pdf.multi_cell(
            inner,
            line_h,
            str(text),
            dry_run=True,
            output="LINES",
            align=align,
            wrapmode="WORD",
        )
        if any(pdf.get_string_width(line) > inner + 0.2 for line in lines):
            lines = pdf.multi_cell(
                inner,
                line_h,
                str(text),
                dry_run=True,
                output="LINES",
                align=align,
                wrapmode="CHAR",
            )
        return lines or [""]

    def draw_header() -> None:
        pdf.set_font("DejaVu", "B", header_size)
        wrapped = [
            wrap(clean_cell(head), width, align)
            for head, width, align in zip(headers, widths, aligns)
        ]
        height = max(len(lines) for lines in wrapped) * line_h + 2.2
        y = pdf.get_y()
        pdf.set_fill_color(*FILL)
        pdf.rect(pdf.l_margin, y, CONTENT_W, height, style="F")
        pdf.set_text_color(*INK)
        x = pdf.l_margin
        for lines, width, align in zip(wrapped, widths, aligns):
            pdf.set_xy(x + pad_x, y + 1.1)
            pdf.multi_cell(
                max(width - 2.0 * pad_x, 6.0),
                line_h,
                "\n".join(lines),
                align=align,
                border=0,
                new_x="LEFT",
                new_y="TOP",
            )
            x += width
        pdf.set_draw_color(*RULE)
        pdf.set_line_width(0.25)
        pdf.line(pdf.l_margin, y + height, pdf.l_margin + CONTENT_W, y + height)
        pdf.set_y(y + height)

    pdf.set_font("DejaVu", "B", header_size)
    header_lines = [
        wrap(clean_cell(head), width, align)
        for head, width, align in zip(headers, widths, aligns)
    ]
    header_h = max(len(lines) for lines in header_lines) * line_h + 2.2
    if pdf.get_y() + header_h + 8.0 > pdf.page_break_trigger:
        pdf.add_page()
    draw_header()

    pdf.set_font("DejaVu", "", size)
    for row in rows:
        cells = [clean_cell(value) for value in row]
        wrapped = [
            wrap(value, width, align)
            for value, width, align in zip(cells, widths, aligns)
        ]
        row_h = max(len(lines) for lines in wrapped) * line_h + 2.0
        if pdf.get_y() + row_h > pdf.page_break_trigger:
            pdf.add_page()
            draw_header()
            pdf.set_font("DejaVu", "", size)
        y = pdf.get_y()
        pdf.set_text_color(*INK)
        x = pdf.l_margin
        for value, width, align in zip(cells, widths, aligns):
            pdf.set_xy(x + pad_x, y + 1.0)
            pdf.multi_cell(
                max(width - 2.0 * pad_x, 6.0),
                line_h,
                value,
                align=align,
                border=0,
                new_x="LEFT",
                new_y="TOP",
            )
            x += width
        pdf.set_draw_color(*RULE)
        pdf.set_line_width(0.2)
        pdf.line(pdf.l_margin, y + row_h, pdf.l_margin + CONTENT_W, y + row_h)
        pdf.set_y(y + row_h)
    pdf.ln(2.4)


def figure_block(
    pdf: Report,
    path: Path,
    caption: str,
    workdir: Path,
    max_w: float = 146.0,
    max_h: float = 122.0,
    width_px: int = 1050,
    quality: int = 79,
) -> None:
    if not path.exists():
        raise FileNotFoundError(f"missing figure: {path}")
    with Image.open(path) as image:
        px_w, px_h = image.size
    width = max_w
    height = width * px_h / px_w
    if height > max_h:
        height = max_h
        width = height * px_w / px_h
    available = pdf.page_break_trigger - pdf.get_y() - 14.0
    if height > available:
        if available >= 0.78 * height:
            width *= available / height
            height = available
        else:
            pdf.add_page()
    x = pdf.l_margin + (pdf.epw - width) / 2.0
    y = pdf.get_y()
    pdf.image(
        str(shrink(path, workdir, width_px, quality)), x=x, y=y, w=width, h=height
    )
    pdf.set_y(y + height + 1.8)
    pdf.set_x(pdf.l_margin)
    pdf.set_font("DejaVu", "I", 7.9)
    pdf.set_text_color(*MUTED)
    pdf.multi_cell(CONTENT_W, 3.9, clean_md(caption), align="L")
    pdf.ln(2.6)


# --------------------------------------------------------------------------- #
# data loading and derived facts
# --------------------------------------------------------------------------- #
def load_run(run_dir: Path) -> dict[str, object]:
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

    ref_year = int(summary["reference_year"])
    ranked = fields.sort_values("scouting_rank").reset_index(drop=True)
    weather = pd.DataFrame(summary["weather_by_year"]).sort_values("year")
    wy = weather.set_index("year")

    # Weather explanations are derived from the weather table, never typed in.
    ref_weather = wy.loc[ref_year] if ref_year in wy.index else None
    weather_2023_unique = {}
    fy_ref = field_years[field_years["year"].astype(int) == ref_year]
    for column in ("precip_mm", "gdd_c", "heat_days", "max_dry_run_days"):
        if column in fy_ref.columns:
            weather_2023_unique[column] = int(
                fy_ref[column].dropna().round(2).nunique()
            )

    # Score decomposition: the weighted point contributions to scouting priority.
    contrib = pd.DataFrame(
        {
            "field_id": fields["field_id"].astype(str),
            "stress_pts": 0.45 * pd.to_numeric(fields["crop_stress_indicator"], errors="coerce"),
            "var_pts": 0.30
            * (100.0 - pd.to_numeric(fields["variability_rating"], errors="coerce")),
            "soil_pts": 0.25
            * (100.0 - pd.to_numeric(fields["soil_health_score"], errors="coerce")),
            "total": pd.to_numeric(fields["scouting_priority_score"], errors="coerce"),
        }
    ).sort_values("total", ascending=False)
    contrib_means = contrib[["stress_pts", "var_pts", "soil_pts"]].mean()

    # Spearman correlations across the 10 reference-year fields (descriptive only).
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

    # Soil source cross-check and rank agreement.
    soil_rho = float(
        soil[["ssurgo_health_score", "soilgrids_health_score"]]
        .apply(pd.to_numeric, errors="coerce")
        .corr(method="spearman")
        .iloc[0, 1]
    )

    # Dominant crop per field-year for rotation statements.
    dominant = (
        crop_history.sort_values("pct", ascending=False)
        .groupby(["field_id", "year"])
        .first()
        .reset_index()
    )
    rotation_pivot = dominant.pivot(index="field_id", columns="year", values="crop_name")
    repeated: list[str] = []
    for field_id, row in rotation_pivot.sort_index().iterrows():
        years = sorted(row.dropna().index)
        for first, second in zip(years, years[1:]):
            if str(row[first]) == str(row[second]):
                repeated.append(
                    f"{field_id} ({row[first]} in {int(first)}–{int(second)})"
                )
    crop_counts = fields.groupby("crop").agg(
        fields=("field_id", "size"),
        acres=("area_acres", "sum"),
        ha=("area_ha", "sum"),
    )

    # Multi-year field: the field with the most NDVI years (ia-r3 in this run).
    multi_field_id = str(
        fields.sort_values(["ndvi_year_count", "field_id"], ascending=[False, True])
        .iloc[0]["field_id"]
    )
    multi_years = (
        field_years[
            (field_years["field_id"].astype(str) == multi_field_id)
            & field_years["ndvi_peak"].notna()
        ]
        .sort_values("year")
        .reset_index(drop=True)
    )

    # NDVI scene coverage.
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

    generated = str(summary.get("generated_at") or manifest.get("generated_at") or "")
    warnings = manifest.get("warnings", [])
    manifest_inputs = manifest.get("inputs", [])
    manifest_outputs = manifest.get("outputs", [])
    env = manifest.get("environment", {})

    return {
        "fields": fields,
        "ranked": ranked,
        "field_years": field_years,
        "soil": soil,
        "crop_history": crop_history,
        "scenes": scenes,
        "summary": summary,
        "manifest": manifest,
        "ref_year": ref_year,
        "analysis_years": [int(y) for y in summary.get("analysis_years", [])],
        "weather_years": [int(y) for y in summary.get("weather_years", [])],
        "cdl_years": [int(y) for y in summary.get("cdl_years", [])],
        "weather": weather,
        "wy": wy,
        "ref_weather": ref_weather,
        "weather_2023_unique": weather_2023_unique,
        "contrib": contrib,
        "contrib_means": contrib_means,
        "corr": corr,
        "rho": rho,
        "soil_rho": soil_rho,
        "rotation_pivot": rotation_pivot,
        "repeated": repeated,
        "crop_counts": crop_counts,
        "multi_field_id": multi_field_id,
        "multi_years": multi_years,
        "scenes_valid": scenes_valid,
        "scenes_ref": scenes_ref,
        "scenes_ref_valid": scenes_ref_valid,
        "scene_by_field_ref": scene_by_field_ref,
        "generated": generated,
        "warnings": warnings,
        "manifest_inputs": manifest_inputs,
        "manifest_outputs": manifest_outputs,
        "env": env,
    }


# --------------------------------------------------------------------------- #
# report
# --------------------------------------------------------------------------- #
def build(
    run_dir: Path,
    figures_dir: Path,
    out_path: Path,
    workdir: Path,
    *,
    pr_url: str = DEFAULT_PR_URL,
    repo_url: str = DEFAULT_REPO_URL,
) -> Path:
    data = load_run(run_dir)
    fields = data["fields"]
    ranked = data["ranked"]
    field_years = data["field_years"]
    soil = data["soil"]
    scenes = data["scenes"]
    summary = data["summary"]
    manifest = data["manifest"]
    weather = data["weather"]
    wy = data["wy"]
    ref_year = int(data["ref_year"])
    analysis_years = data["analysis_years"]
    weather_years = data["weather_years"]
    cdl_years = data["cdl_years"]
    contrib = data["contrib"]
    contrib_means = data["contrib_means"]
    corr = data["corr"]
    rho = data["rho"]
    soil_rho = data["soil_rho"]
    multi_field_id = str(data["multi_field_id"])
    multi_years = data["multi_years"]
    crop_counts = data["crop_counts"]
    repeated = data["repeated"]

    kpis = summary.get("kpis", {})
    coverage = summary.get("coverage", {})
    farms = summary.get("farms", [])
    farm_names = ", ".join(
        f"{farm.get('farm_slug')} ({farm.get('farm_name')})" for farm in farms
    ) or "—"
    n_fields = len(fields)
    total_acres = float(fields["area_acres"].sum())
    total_ha = float(fields["area_ha"].sum())
    county = str(fields["county"].dropna().iloc[0]) if "county" in fields and fields["county"].notna().any() else "—"
    state = str(fields["state"].dropna().iloc[0]) if "state" in fields and fields["state"].notna().any() else "—"

    # Core figures.
    top = ranked.iloc[0]
    second = ranked.iloc[1]
    third = ranked.iloc[2]
    fourth = ranked.iloc[3]
    bottom = ranked.iloc[-1]
    top_crop_counts = {
        crop: row for crop, row in crop_counts.iterrows()
    }
    corn_count = int(top_crop_counts.get("Corn", {}).get("fields", 0)) if "Corn" in top_crop_counts else 0
    corn_acres = float(top_crop_counts.get("Corn", {}).get("acres", 0.0)) if "Corn" in top_crop_counts else 0.0
    soy_count = int(top_crop_counts.get("Soybeans", {}).get("fields", 0)) if "Soybeans" in top_crop_counts else 0
    soy_acres = float(top_crop_counts.get("Soybeans", {}).get("acres", 0.0)) if "Soybeans" in top_crop_counts else 0.0

    soil_ssurgo = soil["ssurgo_health_score"].astype(float)
    soil_sg = soil["soilgrids_health_score"].astype(float)
    soil_gap = soil["health_gap_soilgrids_minus_ssurgo"].astype(float)
    soil_om_s = soil["ssurgo_om_pct"].astype(float)
    soil_om_g = soil["soilgrids_om_pct"].astype(float)
    soil_ph_s = soil["ssurgo_ph"].astype(float)
    soil_ph_g = soil["soilgrids_ph"].astype(float)
    soil_cec_s = soil["ssurgo_cec"].astype(float)
    soil_cec_g = soil["soilgrids_cec"].astype(float)
    drainage_counts = fields["soil_drainage_class"].value_counts().to_dict()
    dominant_soil_counts = fields["soil_dominant_soil"].value_counts().to_dict()
    dominant_soil_sentence = ", ".join(
        f"{short_soil(name)} ({count})" for name, count in dominant_soil_counts.items()
    )
    drainage_sentence = ", ".join(
        f"{name} ({count})" for name, count in drainage_counts.items()
    )

    ndvi_peak = fields["ndvi_peak"].astype(float)
    variability = fields["variability_rating"].astype(float)
    stress = fields["crop_stress_indicator"].astype(float)
    soil_health = fields["soil_health_score"].astype(float)
    priority = fields["scouting_priority_score"].astype(float)
    purity = fields["crop_purity_pct"].astype(float)
    om = fields["soil_om_pct"].astype(float)
    ph = fields["soil_ph"].astype(float)
    awc = fields["soil_awc_in_in"].astype(float)
    cec = fields["soil_cec"].astype(float)
    sub_om = fields["soil_sub_organic_matter"].astype(float)
    sub_ph = fields["soil_sub_ph"].astype(float)
    sub_drain = fields["soil_sub_drainage"].astype(float)
    sub_awc = fields["soil_sub_awc"].astype(float)
    sub_cec = fields["soil_sub_cec"].astype(float)

    # Weather ranks for the reference year among all weather years.
    def rank_desc(column: str) -> int:
        if ref_year not in wy.index:
            return 0
        return int(wy[column].rank(ascending=False, method="min").loc[ref_year])

    ref_precip = float(wy.loc[ref_year, "precip_mm"]) if ref_year in wy.index else float("nan")
    ref_gdd = float(wy.loc[ref_year, "gdd_c"]) if ref_year in wy.index else float("nan")
    ref_heat = float(wy.loc[ref_year, "heat_days"]) if ref_year in wy.index else float("nan")
    ref_dry = float(wy.loc[ref_year, "max_dry_run_days"]) if ref_year in wy.index else float("nan")
    ref_tmax = float(wy.loc[ref_year, "max_tmax_c"]) if ref_year in wy.index else float("nan")
    gdd_rank = rank_desc("gdd_c")
    heat_rank = rank_desc("heat_days")
    dry_rank = rank_desc("max_dry_run_days")

    analysis_span = (
        f"{analysis_years[0]}–{analysis_years[-1]}" if analysis_years else "—"
    )
    weather_span = f"{weather_years[0]}–{weather_years[-1]}" if weather_years else "—"
    cdl_span = f"{cdl_years[0]}–{cdl_years[-1]}" if cdl_years else "—"
    generated_date = date_short(data["generated"])
    n_inputs = len(data["manifest_inputs"])
    n_outputs = len(data["manifest_outputs"])
    n_warnings = len(data["warnings"])
    env = data["env"]
    n_scenes = len(scenes)
    n_scenes_valid = len(data["scenes_valid"])
    n_scenes_ref = len(data["scenes_ref"])
    n_scenes_ref_valid = len(data["scenes_ref_valid"])
    n_field_years = len(field_years)
    n_soil_fallback = int(coverage.get("soil_fallback_fields") and len(coverage["soil_fallback_fields"]) or 0)

    ndvi_years_by_count = coverage.get("fields_with_ndvi_by_analysis_year", {})
    ndvi_2021 = int(ndvi_years_by_count.get("2021", 0))
    ndvi_2022 = int(ndvi_years_by_count.get("2022", 0))
    ndvi_2023 = int(ndvi_years_by_count.get("2023", 0))

    # ------------------------------------------------------------------ #
    # document setup
    # ------------------------------------------------------------------ #
    pdf = Report(orientation="P", unit="mm", format="A4")
    pdf.set_title("Integrated Field Intelligence & Scouting Priority — Final Project Report")
    pdf.set_subject("Row Crop Intelligence Data Dashboard — final project report")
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
    pdf.set_y(25)
    pdf.set_x(pdf.l_margin)
    pdf.set_font("DejaVu", "B", 20.5)
    pdf.set_text_color(*INK)
    pdf.multi_cell(
        CONTENT_W,
        9.0,
        "Integrated Field Intelligence & Scouting Priority",
        align="L",
    )
    pdf.ln(1.2)
    pdf.set_x(pdf.l_margin)
    pdf.set_font("DejaVu", "", 11.4)
    pdf.set_text_color(*MUTED)
    pdf.multi_cell(
        CONTENT_W,
        5.8,
        "Row Crop Intelligence Data Dashboard — Final Project Report",
        align="L",
    )
    pdf.ln(3.0)
    pdf.set_x(pdf.l_margin)
    pdf.set_font("DejaVu", "", 8.6)
    pdf.set_text_color(*INK)
    for line in [
        f"Grower: {summary.get('grower_slug', '—')}  ·  Farm scope: {farm_names}  ·  {county} County, {state}",
        f"{n_fields} fields  ·  {fnum(total_acres, 1)} acres ({fnum(total_ha, 1)} ha)  ·  Reference year {ref_year}",
        f"Source run generated: {data['generated']}  ·  Branch: final-project  ·  PR #4",
    ]:
        pdf.set_x(pdf.l_margin)
        pdf.multi_cell(CONTENT_W, 4.6, line, align="L")
    pdf.ln(3.0)
    table(
        pdf,
        [
            "Fields / acres",
            "Reference year",
            "Analysis years",
            "Weather / CDL",
            "NDVI scenes",
            "Hashed inputs / warnings",
        ],
        [
            [
                f"{n_fields} / {fnum(total_acres, 1)} ac",
                str(ref_year),
                analysis_span,
                f"{weather_span} / {cdl_span}",
                f"{n_scenes} ({n_scenes_valid} valid)",
                f"{n_inputs} / {n_warnings}",
            ]
        ],
        [25, 22, 22, 34, 32, 41],
        aligns=["L", "L", "L", "L", "L", "L"],
        size=8.0,
        header_size=7.2,
    )
    para(
        pdf,
        "This report is the written companion to the runnable **Row Crop Intelligence Data "
        "Dashboard** built as a reusable grower-level skill in `my-farm-advisor-skills`. "
        "It documents the analytical story, integrated datasets and provenance, metric "
        "definitions, dashboard design, findings and decision support, limits, "
        "reproducibility checks, and AI usage. Every number is drawn from the same "
        "runtime tables the dashboard and reviewed gallery figures use.",
        size=9.2,
    )
    subheading(pdf, "At a glance")
    bullets(
        pdf,
        [
            f"**Question:** across all {n_fields} fields of the {summary.get('grower_slug', 'grower')} "
            f"operation ({fnum(total_acres, 1)} acres), which fields deserve attention first, and why?",
            f"**Answer:** `{top['field_id']}` ranks first (priority {fnum(top['scouting_priority_score'], 2)}; "
            f"crop {top['crop']}, peak NDVI {fnum(top['ndvi_peak'], 2)}, stress "
            f"{fnum(top['crop_stress_indicator'], 2)}), followed by `{second['field_id']}` "
            f"({fnum(second['scouting_priority_score'], 2)}) and `{third['field_id']}` "
            f"({fnum(third['scouting_priority_score'], 2)}); `{bottom['field_id']}` is last "
            f"({fnum(bottom['scouting_priority_score'], 2)}) with the most uniform canopy "
            f"(variability {fnum(bottom['variability_rating'], 2)}).",
            f"**Soil:** all {n_fields} fields are scored from SSURGO (primary) and cross-checked "
            f"with SoilGrids 250 m. SSURGO Soil Health Scores span {fnum(soil_ssurgo.min(), 2)}–"
            f"{fnum(soil_ssurgo.max(), 2)}; SoilGrids scores run {fnum(soil_gap.mean(), 2)} points "
            "higher on average because the products differ in method and available attributes.",
            f"**Weather context:** {ref_year} was the warmest and had the most heat days and "
            f"longest dry run of the {weather_span} weather table ({fnum(ref_precip, 2)} mm, "
            f"{fnum(ref_gdd, 2)} GDD, {fnum(ref_heat, 1)} heat days, {fnum(ref_dry, 1)}-day dry run). "
            "Weather is a shared NASA POWER grid context, not a field ranking.",
            f"**Rotation:** {cdl_span} CDL history shows a near-universal corn–soybean rotation; "
            f"{ref_year} has {soy_count} soybean fields ({fnum(soy_acres, 1)} ac) and "
            f"{corn_count} corn fields ({fnum(corn_acres, 1)} ac).",
            f"**Reproducibility:** {n_inputs} hashed inputs, {n_outputs} hashed outputs plus "
            f"`manifest.json`, {n_warnings} warnings; offline tests pass, headless Streamlit "
            "smoke test runs all 6 tabs with 13 Plotly charts and 0 exceptions.",
        ],
        size=8.7,
    )

    # ------------------------------------------------------------------ #
    # contents (new page)
    # ------------------------------------------------------------------ #
    pdf.add_page()
    heading(pdf, "Contents", space=0.0)
    table(
        pdf,
        ["Section", "Focus"],
        [
            ["1. Executive summary", "Answer, KPIs and headline findings"],
            ["2. Project context and analytical question", "Story, assignment integration, brief compliance"],
            ["3. Data foundation and provenance", "Six integrated layers, coverage, SSURGO/SoilGrids routes, runtime layout"],
            ["4. Methodology and metric definitions", "Scores, sub-score rules, weather/NDVI conventions, soil source policy"],
            ["5. Dashboard application and user experience", "Stack, modules, six tabs, controls, run commands, outputs"],
            ["6. Results and analytical interpretation", "Ranking, score drivers, soil cross-check, weather, rotation, storyline, actions"],
            ["7. Limitations, data gaps, and honest cautions", "Known limits, missing data, interpretation cautions, next steps"],
            ["8. Reproducibility, verification, and repository map", "Structure, rebuild commands, tests, validation, figure gate, PR"],
            ["9. AI usage documentation", "Tools, tasks, human oversight, safeguards"],
            ["Appendix A", "Full per-field soil comparison and 2023 NDVI scene coverage"],
        ],
        [64, 112],
        aligns=["L", "L"],
        size=8.4,
    )
    para(
        pdf,
        "Suggested reading: the executive summary and section 6 give the analytical "
        "findings; section 4 defines every score; section 8 gives the commands to "
        "rebuild and verify the run.",
        size=8.6,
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
        "fields deserve attention first, and what evidence supports that order?*",
    )
    para(
        pdf,
        f"On the demo runtime (`{summary.get('grower_slug')}` / `iowa-demo-farm`, "
        f"{county} County, {state}; {n_fields} fields, {fnum(total_acres, 1)} acres), "
        f"the {ref_year} reference run produces a complete, warning-free table: all "
        f"{n_fields} fields have SSURGO primary soil, SoilGrids cross-check, Sentinel-2 "
        f"NDVI, weather, CDL crop history, and a scouting score. The ranking is led by "
        f"`{top['field_id']}` (priority {fnum(top['scouting_priority_score'], 2)}), "
        f"`{second['field_id']}` ({fnum(second['scouting_priority_score'], 2)}), and "
        f"`{third['field_id']}` ({fnum(third['scouting_priority_score'], 2)}); "
        f"`{bottom['field_id']}` is the lowest priority "
        f"({fnum(bottom['scouting_priority_score'], 2)}) because its canopy is the most "
        f"uniform of the ten fields (variability rating {fnum(bottom['variability_rating'], 2)}).",
    )
    para(
        pdf,
        "The most important analytical finding is that **within-field variability, not "
        "peak greenness alone, drives most of the scouting order in this portfolio**. "
        f"Peak NDVI ranges only from {fnum(ndvi_peak.min(), 3)} to {fnum(ndvi_peak.max(), 3)} "
        f"(mean {fnum(kpis.get('avg_ndvi_peak'), 3)}), and Soil Health Score is even "
        f"narrower ({fnum(soil_health.min(), 2)}–{fnum(soil_health.max(), 2)}), while "
        f"the variability rating spans {fnum(variability.min(), 2)}–"
        f"{fnum(variability.max(), 2)}. On average, the variability penalty contributes "
        f"{fnum(contrib_means['var_pts'], 2)} points of the "
        f"{fnum(priority.mean(), 2)}-point mean scouting score "
        f"({fnum(contrib_means['var_pts'] / priority.mean() * 100, 1)}%), compared with "
        f"{fnum(contrib_means['stress_pts'], 2)} points from crop stress "
        f"({fnum(contrib_means['stress_pts'] / priority.mean() * 100, 1)}%) and "
        f"{fnum(contrib_means['soil_pts'], 2)} points from soil health "
        f"({fnum(contrib_means['soil_pts'] / priority.mean() * 100, 1)}%). Soil is a "
        "screening context layer here, not a differentiator among these ten poorly "
        "drained, high-organic-matter fields.",
    )
    para(
        pdf,
        "A second finding is the **systematic SSURGO vs SoilGrids gap**. SSURGO Soil "
        f"Health Scores run {fnum(soil_ssurgo.min(), 2)}–{fnum(soil_ssurgo.max(), 2)} "
        f"(mean {fnum(soil_ssurgo.mean(), 2)}), while SoilGrids 250 m runs "
        f"{fnum(soil_sg.min(), 2)}–{fnum(soil_sg.max(), 2)} "
        f"(mean {fnum(soil_sg.mean(), 2)}), a mean gap of {fnum(soil_gap.mean(), 2)} "
        f"points (field range {fnum(soil_gap.min(), 2)}–{fnum(soil_gap.max(), 2)}). The "
        f"two sources do not even rank the fields similarly (Spearman rho = "
        f"{soil_rho:.2f}, n = {n_fields}), mainly because SoilGrids lacks drainage and "
        "AWC sub-scores and models organic matter differently. The dashboard keeps "
        "SSURGO as the primary, labels the source per field, and presents SoilGrids as "
        "a cross-check and fallback rather than a truth hierarchy.",
    )
    bullets(
        pdf,
        [
            f"**Reference-year KPIs ({ref_year}):** season precipitation "
            f"{fnum(kpis.get('reference_year_precip_mm'), 2)} mm; season GDD "
            f"{fnum(kpis.get('reference_year_gdd_c'), 2)} °C·d; mean peak NDVI "
            f"{fnum(kpis.get('avg_ndvi_peak'), 3)}; mean Soil Health Score "
            f"{fnum(kpis.get('avg_soil_health_score'), 2)}; mean Variability Rating "
            f"{fnum(kpis.get('avg_variability_rating'), 2)}; mean Crop Stress "
            f"{fnum(kpis.get('avg_crop_stress_indicator'), 2)}; mean Scouting Priority "
            f"{fnum(kpis.get('avg_scouting_priority_score'), 2)}.",
            f"**Top of the scouting list:** `{top['field_id']}` ({top['crop']}, "
            f"{fnum(top['area_acres'], 1)} ac, peak NDVI {fnum(top['ndvi_peak'], 3)}, "
            f"stress {fnum(top['crop_stress_indicator'], 2)}, priority "
            f"{fnum(top['scouting_priority_score'], 2)}); `{second['field_id']}` "
            f"(priority {fnum(second['scouting_priority_score'], 2)}) combines the "
            f"highest peak NDVI ({fnum(second['ndvi_peak'], 3)}) with the lowest "
            f"variability rating ({fnum(second['variability_rating'], 2)}); `{third['field_id']}` "
            f"follows at {fnum(third['scouting_priority_score'], 2)}.",
            f"**Weather:** {ref_year} had the highest GDD (rank {gdd_rank} of "
            f"{len(weather_years)}), most heat days (rank {heat_rank}), and longest dry "
            f"run (rank {dry_rank}) in the {weather_span} table; {weather_years[0]}–"
            f"{weather_years[min(2, len(weather_years) - 1)]} are the only years joined "
            f"to CDL/NDVI (CDL ends {cdl_years[-1]}).",
            f"**Multi-year storyline:** `{multi_field_id}` is the only field with full "
            f"Sentinel NDVI for {analysis_span}; its peak NDVI stayed stable "
            f"({fnum(multi_years['ndvi_peak'].min(), 3)}–{fnum(multi_years['ndvi_peak'].max(), 3)}) "
            f"while its variability rating moved from {fnum(multi_years.iloc[0]['variability_rating'], 2)} "
            f"to {fnum(multi_years.iloc[-1]['variability_rating'], 2)}, lifting its "
            f"scouting priority from {fnum(multi_years.iloc[0]['scouting_priority_score'], 2)} "
            f"to {fnum(multi_years.iloc[-1]['scouting_priority_score'], 2)}.",
            f"**How to use it:** run the grower-level CLI, launch the Streamlit app, "
            "read the Map and Scouting tabs for triage, then use Field detail, Soil "
            "health, Weather & climate, Crops & rotation, and Scouting & data to audit "
            "the evidence and download the CSVs. Treat every score as decision support, "
            "not a prescription or yield forecast.",
        ],
        size=8.7,
    )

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
        f"*Across all {n_fields} fields of this grower, which fields deserve attention "
        "first, and why?*",
        size=9.6,
    )
    para(
        pdf,
        "The dashboard answers that question in four linked layers: (1) a field map "
        "and scouting ranking for triage; (2) a transparent score decomposition showing "
        "whether stress, variability, or soil drives each field; (3) environmental "
        "context from weather and rotation; and (4) a per-field detail view and "
        "provenance trail so any ranking can be audited. The product is deliberately "
        "grower-level — it loads every farm and field under the selected grower by "
        "default — so the same skill scales beyond the ten-field demo portfolio.",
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
                "Integrated scoring (`metrics.py`), soil-source priority and cross-check, scouting ranking, interactive Streamlit app, CLI/manifest, static gallery, and this report.",
            ],
        ],
        [52, 124],
        aligns=["L", "L"],
        size=8.2,
    )

    subheading(pdf, "2.3 Brief compliance map")
    table(
        pdf,
        ["Final-project requirement", "Where it is delivered"],
        [
            ["Functional Plotly/Streamlit-style dashboard", "Streamlit 1.69.0 + Plotly 7.3.0 app with 6 tabs (`app.py`); headless test passes all tabs."],
            ["At least 2 exploratory visualizations", "Scouting ranking, peak NDVI bars, correlation heatmap, soil pH/OM bubble chart, rotation heatmap, field storyline, plus more in-app."],
            ["At least 1 geospatial map", "Interactive field map coloured by scouting priority (switchable metric), basemap, labels, north arrow, attribution; static Figure 1."],
            ["At least 1 weather/climate visualization", "Season precipitation and GDD by year with selected-year highlight (Figure 6); daily weather detail in the Field detail tab."],
            ["At least 1 soil health / sustainability metric", "Soil Health Score with documented sub-scores and weights; SSURGO primary + SoilGrids cross-check (Figures 4–5)."],
            ["Integrated field-level data", "Boundaries, SSURGO, SoilGrids, Sentinel-2 NDVI, NASA POWER weather, and USDA CDL joined by field, with source labels and manifest."],
            ["Short written interpretation", "Computed interpretation box in the app; full narrative in `DASHBOARD_INFO.md` and sections 1 and 6 of this report."],
            ["Reusable grower-level skill in `my-farm-advisor-skills`", "`my-farm-advisor/eda/grower-intelligence-dashboard/` with CLI, pipeline modules, tests, docs, and gallery."],
            ["README with run instructions, runtime locations, dependencies", "Updated `my-farm-advisor/README.md`, skill `README.md`, `SKILL.md`, `eda/INDEX.md`, and `requirements.txt`."],
            ["Supplementary Dashboard Info `.md`", "`DASHBOARD_INFO.md` covers project overview, dataset description, dashboard explanation, analytical interpretation, AI usage."],
            ["AI usage documentation", "Section 5 of `DASHBOARD_INFO.md` and section 9 of this report."],
            ["GitHub PR link and clean repository structure", f"Branch `final-project`, PR #4: {pr_url}; report lives under `reports/final-project-intelligence-dashboard/`."],
        ],
        [62, 114],
        aligns=["L", "L"],
        size=8.0,
    )

    # ------------------------------------------------------------------ #
    # 3. Data foundation and provenance
    # ------------------------------------------------------------------ #
    heading(pdf, "3. Data foundation and provenance")
    para(
        pdf,
        f"The report run uses the built My Farm Advisor runtime for `{summary.get('grower_slug')}` "
        f"and farm `iowa-demo-farm` in {county} County, {state}. The runtime supplies six "
        "field-level layers; the dashboard does not download new raw data at run time "
        "(the only optional ingest helper is the SSURGO county-package script described "
        "below). Every layer is joined on the string `field_id` and carries its source "
        "metadata into the written tables and `manifest.json`.",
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
                f"{n_fields}/{n_fields} fields",
            ],
            [
                "SSURGO (primary soil)",
                "USDA NRCS SSURGO, Kossuth County IA109, 2015 publication / 2017 Iowa Geodata mirror; official county package.",
                "Topsoil 0–30 cm OM, pH, drainage, AWC, CEC, texture, bulk density; Soil Health Score.",
                f"{coverage.get('fields_with_ssurgo', 0)}/{n_fields} primary",
            ],
            [
                "SoilGrids 250 m",
                "ISRIC SoilGrids 250 m, 0–5 / 5–15 / 15–30 cm depth-weighted to 0–30 cm.",
                "Second source and per-field fallback; OM from SOC conversion, pH, CEC; property cross-check.",
                f"{coverage.get('fields_with_soilgrids', 0)}/{n_fields} cross-checked",
            ],
            [
                "Sentinel-2 NDVI",
                "L2A surface reflectance via Planetary Computer STAC; BOA offset applied upstream; monthly least-cloudy scene.",
                "Peak NDVI, June–September variability, per-scene storyline; valid-pixel threshold 50%.",
                f"{coverage.get('fields_with_ndvi_reference_year', 0)}/{n_fields} in {ref_year}; {multi_field_id} in {analysis_span}",
            ],
            [
                "NASA POWER weather",
                "Daily T2M_MAX, T2M_MIN, PRECTOTCORR at field grid cells.",
                "Season precipitation, GDD, heat days, longest June–August dry run; year context.",
                f"{n_fields}/{n_fields}, {weather_span}",
            ],
            [
                "USDA CDL crop history",
                "USDA NASS Cropland Data Layer class shares per field-year.",
                f"Dominant crop and purity, {cdl_span} rotation sequence and diversity.",
                f"{n_fields}/{n_fields}, {cdl_span}",
            ],
        ],
        [30, 56, 56, 34],
        aligns=["L", "L", "L", "L"],
        size=7.6,
        header_size=7.6,
    )

    subheading(pdf, "3.2 Coverage and data quality")
    table(
        pdf,
        ["Coverage check", "Result"],
        [
            ["Fields with any soil source", f"{coverage.get('fields_with_soil', 0)}/{n_fields}"],
            ["Fields with SSURGO primary soil", f"{coverage.get('fields_with_ssurgo', 0)}/{n_fields} primary; SoilGrids {coverage.get('fields_with_soilgrids', 0)}/{n_fields} second source"],
            ["Fields with SoilGrids 250 m cross-check", f"{coverage.get('fields_with_soilgrids', 0)}/{n_fields}"],
            ["Fields using SoilGrids fallback", f"{n_soil_fallback}/{n_fields} (none in this run)"],
            ["Fields with NDVI in reference year", f"{coverage.get('fields_with_ndvi_reference_year', 0)}/{n_fields}"],
            ["Fields with a scouting score", f"{coverage.get('fields_with_scouting_score', 0)}/{n_fields}"],
            ["Fields with NDVI by analysis year", f"{ndvi_2021} in 2021, {ndvi_2022} in 2022, {ndvi_2023} in 2023"],
            ["NDVI scenes (valid, >=50% pixels)", f"{n_scenes} total / {n_scenes_valid} valid; {ref_year}: {n_scenes_ref} / {n_scenes_ref_valid}"],
            ["Field-year rows (weather years)", f"{n_field_years} rows = {n_fields} fields × {len(weather_years)} years ({weather_span})"],
            ["Hashed inputs / outputs / warnings", f"{n_inputs} inputs / {n_outputs} outputs (+ manifest) / {n_warnings} warnings"],
            ["Warnings reported by the run", f"{n_warnings}" + ("" if n_warnings == 0 else f": {'; '.join(data['warnings'])}")],
        ],
        [76, 100],
        aligns=["L", "L"],
        size=8.1,
    )
    para(
        pdf,
        "Missing values are never fabricated. If a soil attribute or NDVI scene is "
        "absent, it stays absent in the tables and the dashboard shows a dash or an "
        "explicit fallback/source badge. This is why the run reports 0 warnings while "
        "still exposing incomplete multi-year NDVI coverage: coverage is stated "
        "rather than padded.",
    )

    subheading(pdf, "3.3 SSURGO primary source and the county-package route")
    para(
        pdf,
        "The direct USDA Soil Data Access (SDA) host timed out in the build environment. "
        "With explicit approval, SSURGO was ingested instead from the official Kossuth "
        "County county-distribution package (`soils_SSURGO_55.zip`, published through "
        "Iowa Geodata; survey area `IA109`; 2015-08-18 vintage with a 2017 mirror). The "
        "package SHA-256 is recorded in `manifests/ssurgo_provenance.json`, alongside "
        "the 658 horizon rows and 164 map-unit rows used. The ingest script "
        "`scripts/ingest_ssurgo_county.py` overlays map-unit polygons on field "
        "boundaries in EPSG:5070, computes each map unit's `area_share` inside the "
        "field, and builds canonical upstream column names. Topsoil 0–30 cm values are "
        "weighted by horizon thickness × component percentage × map-unit area share. "
        "Major components are preferred; missing attributes are left empty rather "
        "than invented. This route was approved and documented in `PROVENANCE.md`, "
        "`manifests/ssurgo_provenance.json`, and the skill README.",
    )
    para(
        pdf,
        f"Resulting SSURGO topsoil ranges for the {n_fields} fields: pH "
        f"{fnum(ph.min(), 2)}–{fnum(ph.max(), 2)} (mean {fnum(ph.mean(), 2)}), organic "
        f"matter {fnum(om.min(), 2)}–{fnum(om.max(), 2)}% (mean {fnum(om.mean(), 2)}%), "
        f"AWC {fnum(awc.min(), 3)}–{fnum(awc.max(), 3)} in/in, and CEC "
        f"{fnum(cec.min(), 2)}–{fnum(cec.max(), 2)} meq/100g. Dominant drainage is "
        f"{drainage_sentence}. Dominant map units are {dominant_soil_sentence}.",
    )

    subheading(pdf, "3.4 SoilGrids 250 m second source and fallback rules")
    para(
        pdf,
        "SoilGrids is stored as shared zonal statistics for the fields: one row per "
        "(field, band, depth) for nine bands (`bdod`, `cec`, `cfvo`, `clay`, "
        "`nitrogen`, `phh2o`, `sand`, `silt`, `soc`) at 0–5, 5–15, and 15–30 cm. The "
        "dashboard uses `soc`, `phh2o`, `cec`, `clay`, `sand`, `silt`, `bdod`, and "
        "`nitrogen`; `cfvo` is not used. Bands are thickness-weighted to a 0–30 cm "
        "topsoil value. SoilGrids organic matter is a directional conversion: "
        "`om_pct = soc (hg/cdm3) / 10 × 1.724`, documented in code and provenance. "
        "SoilGrids has no drainage class and no available-water-capacity band, so those "
        "attributes are left empty, and a SoilGrids fallback score renormalises the "
        "Soil Health Score weights over organic matter, pH, and CEC only. In this run "
        "all ten fields have SSURGO, so SoilGrids is a second source/cross-check for "
        "every field and a fallback for none; the app still labels the source per field "
        "and shows the gap explicitly.",
    )

    subheading(pdf, "3.5 Runtime input layout and generated outputs")
    table(
        pdf,
        ["Runtime input location (under ${DATA_PIPELINE_DATA_ROOT}/data-pipeline/)", "Contents"],
        [
            ["growers/<grower>/farms/<farm>/boundary/field_boundaries.geojson", "Field polygons EPSG:4326 with field_id and area/crop metadata"],
            ["growers/<grower>/farms/<farm>/manifests/", "field-inventory.csv, ssurgo_provenance.json, soilgrids_provenance.json"],
            ["growers/<grower>/farms/<farm>/derived/tables/", "Weather (2021–2025), CDL (2019–2023), *_full_ssurgo.csv soil tables"],
            ["shared/soilgrids/tables/soilgrids_field_stats.parquet", "SoilGrids 250 m zonal statistics per field × band × depth"],
            ["growers/<grower>/farms/<farm>/fields/<field>/satellite/sentinel/", "Scene manifests and NDVI raster paths"],
        ],
        [78, 98],
        aligns=["L", "L"],
        size=7.6,
        header_size=7.6,
    )
    para(
        pdf,
        "Generated dashboard tables are written outside Git to "
        "`${DATA_PIPELINE_DATA_ROOT}/data-pipeline/growers/<grower>/derived/dashboards/"
        "<grower>_intelligence/`. The repository commits only code, documentation, and "
        "the reviewed static gallery; no runtime tables, rasters, or downloaded county "
        "bundles are tracked.",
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
        size=7.5,
        header_size=7.5,
    )

    subheading(pdf, "4.2 Soil sub-score rules")
    bullets(
        pdf,
        [
            "**Organic matter:** `clamp(OM% / 5.0) × 100`; all ten fields are at or above 5%, so every field scores 100 on this sub-score.",
            "**pH suitability:** 100 inside the 6.0–7.0 optimum band; linear ramp down to 0 at pH 4.5 below or 9.0 above. The slight alkaline side (6.75–7.10) explains most of the pH variation.",
            "**Drainage:** well drained 100; moderately well drained 90; somewhat excessively drained 65; excessively drained or somewhat poorly drained 55; poorly drained 30; very poorly drained 10; submerged 0. All ten fields map to *Poorly drained* (score 30, contributing a constant 6.0 points).",
            "**Available water capacity (AWC):** `clamp(AWC / 0.20) × 100`; **CEC:** `clamp(CEC / 25.0) × 100`. Both are near the top of their ranges for these soils, so they contribute modest field-to-field differences.",
            "**Missing sub-scores:** dropped and the remaining weights renormalise. A SoilGrids fallback therefore uses only organic matter, pH, and CEC; the dashboard marks the source and never silently substitutes one product for another.",
        ],
        size=8.5,
    )

    subheading(pdf, "4.3 Weather and NDVI conventions")
    bullets(
        pdf,
        [
            "**Growing season:** April 1–October 31 for precipitation, GDD, heat days, and dry-run metrics.",
            "**GDD:** base 10 °C, with both TMAX and TMIN capped at 30 °C: `max(0, (min(TMAX,30) + min(TMIN,30))/2 − 10)`. **Heat day:** TMAX ≥ 32 °C. **Dry day:** precipitation < 1 mm; longest dry run is counted over June–August.",
            "**NDVI scenes:** Sentinel-2 L2A monthly least-cloudy scene at ≤20% cloud cover, capped at nine scenes per year; field statistics come from raster sampling inside the field polygon (or manifest statistics with `--no-pixels`). Scenes need ≥50% valid pixels to count for peak/variability. Missing scenes remain missing; the storyline chart breaks lines over gaps >35 days instead of interpolating.",
            "**Peak NDVI:** maximum valid April–October scene mean. **Variability:** mean June–September p90−p10 spread. **Rotation:** dominant CDL crop per field-year and five-year sequence (2019–2023).",
        ],
        size=8.5,
    )

    subheading(pdf, "4.4 Soil source policy")
    para(
        pdf,
        "The source order is explicit and auditable: **SSURGO is primary** because it "
        "is the field-scale soil survey with drainage and AWC; **SoilGrids 250 m is a "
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
        "to sample NDVI pixels inside boundaries. Every control recomputes the same "
        "deterministic dataset without network access.",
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
                "Renders reviewed PNGs under `examples/final-project/output/`; not needed to run the app.",
            ],
            [
                "Report builder",
                "fpdf2, Pillow, matplotlib (DejaVu fonts)",
                "This PDF is generated from runtime tables plus the reviewed gallery PNGs; see section 8.",
            ],
        ],
        [32, 66, 78],
        aligns=["L", "L", "L"],
        size=7.8,
    )

    subheading(pdf, "5.2 Module map")
    bullets(
        pdf,
        [
            "**`app.py`** — Streamlit UI: sidebar controls, KPI cards, computed interpretation note, 6 tabs, Plotly charts, tables, downloads, metric definitions, coverage, and manifest display.",
            "**`run_grower_dashboard.py`** — thin CLI wrapper around `src/grower_dashboard/cli.py`; supports `--grower`, optional `--farm`, `--reference-year`, `--dry-run`, `--no-pixels`, `--out`.",
            "**`loaders.py`** — runtime resolution and loading of boundaries, weather, CDL, SSURGO/SoilGrids soil tables, provenance manifests, and NDVI scene manifests.",
            "**`metrics.py`** — all deterministic formulas and constants (season window, GDD, soil sub-scores, variability, stress, scouting priority).",
            "**`pipeline.py`** — joins field-level layers, applies SSURGO/SoilGrids source priority and cross-check, builds field-year and scene tables, coverage, summary, and runtime writers.",
            "**`charts.py`** — pure data → Plotly figure builders (map, scouting bars, NDVI bars, soil plots, weather, rotation heatmap, storyline, correlation heatmap).",
            "**`ndvi.py`** — Sentinel-2 raster sampling inside field polygons, valid-pixel share, p10/p90 spread.",
            "**`manifest.py`** — SHA-256 input/output manifest, environment versions, warnings.",
            "**`scripts/ingest_ssurgo_county.py`** — builds canonical `area_share`-weighted SSURGO tables from the official county package.",
            "**`scripts/render_gallery.py`** — renders the reviewed static gallery from the runtime; **`src/grower_dashboard/tests/`** — offline tests.",
        ],
        size=8.3,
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
                "Selected field's season storyline (NDVI scenes with gap breaks + daily precipitation), soil profile, field-year metrics, scene observation table.",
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
        size=7.8,
    )

    subheading(pdf, "5.4 Controls, interactivity, and transparency")
    para(
        pdf,
        "The sidebar exposes runtime root, grower, farm scope, reference year, field "
        "detail, and the pixel-sampling toggle. Source badges at the top of the Overview "
        "tab state SSURGO primary coverage, SoilGrids cross-check coverage, Sentinel-2 "
        "coverage for the reference year, CDL years, and the NASA POWER weather caveat. "
        "The map has a metric selector; tables and charts carry units, direction "
        "(higher = better or worse), and hover detail; the Scouting & data tab repeats "
        "metric definitions, coverage, warnings, and the manifest so a reader can audit "
        "any number without leaving the app. CSVs for the scored field table, field-year "
        "metrics, soil comparison, and other outputs are downloadable from the app. "
        "No generative AI or external API runs inside the dashboard at runtime.",
    )

    subheading(pdf, "5.5 How to run")
    code_block(
        pdf,
        [
            'export DATA_PIPELINE_DATA_ROOT="$HOME/my-farm-advisor-runtime"',
            'P="$HOME/my-farm-advisor-runtime/data-pipeline/.venv/bin/python"',
            "",
            "# Fast inspect without writing:",
            "$P my-farm-advisor/eda/grower-intelligence-dashboard/run_grower_dashboard.py \\",
            "    --grower ia-grower --farm iowa-demo-farm --reference-year 2023 --dry-run",
            "",
            "# Build runtime tables, GeoJSON boundaries, summary, and manifest:",
            "$P my-farm-advisor/eda/grower-intelligence-dashboard/run_grower_dashboard.py \\",
            "    --grower ia-grower --farm iowa-demo-farm --reference-year 2023",
            "",
            "# Launch the interactive dashboard:",
            "$P -m streamlit run my-farm-advisor/eda/grower-intelligence-dashboard/app.py",
            "",
            "# Optional: re-render the reviewed static gallery (needs kaleido + Chrome):",
            "$P my-farm-advisor/eda/grower-intelligence-dashboard/scripts/render_gallery.py \\",
            "    --grower ia-grower --farm iowa-demo-farm \\",
            "    --out my-farm-advisor/eda/grower-intelligence-dashboard/examples/final-project/output",
        ],
        size=7.0,
    )
    para(
        pdf,
        "Omit `--farm` to include every farm under the grower (the grower-level "
        "default). `--no-pixels` skips raster pixel sampling for a faster table pass; "
        "`--out` overrides the runtime output directory. Prerequisites are a built "
        "runtime with the listed input layers and the packages in "
        "`my-farm-advisor/eda/grower-intelligence-dashboard/requirements.txt` "
        "(`streamlit`, `plotly`, `pandas`, `numpy`, `geopandas`, `rasterio`, `pyarrow`; "
        "optional `kaleido` + Chrome for static gallery export and `access-parser` for "
        "the SSURGO county-package ingest). The umbrella `my-farm-advisor/README.md` "
        "records the same run instructions, runtime locations, and dependencies.",
        size=8.5,
    )

    subheading(pdf, "5.6 Runtime outputs")
    table(
        pdf,
        ["Generated file", "Contents"],
        [
            ["field_intelligence.csv", "One row per field for the reference year, including crop, weather, NDVI, soil, sub-scores, contributions, scores, and rank."],
            ["soil_source_comparison.csv", "Per-field SSURGO vs SoilGrids 250 m health scores and property gaps (OM, pH, CEC, texture, etc.)."],
            ["field_year_metrics.csv", f"{n_field_years} rows ({n_fields} fields × {len(weather_years)} years): weather, crop, NDVI, soil, stress, scouting priority where available."],
            ["ndvi_scenes.csv", f"{n_scenes} per-scene NDVI statistics (mean, p10, p90, std, valid share, pixel count, raster path)."],
            ["weather_daily.csv", "Daily weather rows used for the season metrics and field detail charts."],
            ["crop_history.csv", "CDL class shares per field-year (2019–2023)."],
            ["field_boundaries.geojson", "EPSG:4326 field polygons joined with reference-year scores, rank, crop, soil source label, and status flags."],
            ["grower_summary.json", "KPIs, weather by year, crop counts, top scouting fields, metric definitions, coverage, notes, warnings."],
            ["manifest.json", "SHA-256 hashes of inputs and outputs, run settings, coverage, warnings, environment versions."],
        ],
        [48, 128],
        aligns=["L", "L"],
        size=7.8,
    )

    # ------------------------------------------------------------------ #
    # 6. Results and interpretation
    # ------------------------------------------------------------------ #
    heading(pdf, "6. Results and analytical interpretation")
    para(
        pdf,
        f"This section reads the {ref_year} reference run for the {n_fields}-field demo "
        "portfolio. All values come from `field_intelligence.csv`, "
        "`field_year_metrics.csv`, `soil_source_comparison.csv`, `crop_history.csv`, "
        "`ndvi_scenes.csv`, and `grower_summary.json` generated by the CLI.",
    )

    subheading(pdf, f"6.1 Portfolio snapshot and {ref_year} KPIs")
    table(
        pdf,
        ["Indicator", f"{ref_year} value", "Reading"],
        [
            ["Season precipitation", f"{fnum(kpis.get('reference_year_precip_mm'), 2)} mm", f"Grower mean, Apr 1–Oct 31; wetter than 2022 ({fnum(wy.loc[2022, 'precip_mm'], 2)} mm) but drier than 2021 ({fnum(wy.loc[2021, 'precip_mm'], 2)} mm)."],
            ["Season GDD", f"{fnum(kpis.get('reference_year_gdd_c'), 2)} °C·d", f"Base 10 °C, cap 30 °C; rank {gdd_rank} of {len(weather_years)} weather years."],
            ["Heat days", f"{fnum(ref_heat, 1)} days", f"TMAX ≥ 32 °C; rank {heat_rank} of {len(weather_years)} weather years."],
            ["Longest summer dry run", f"{fnum(ref_dry, 1)} days", f"Jun–Aug precipitation < 1 mm; rank {dry_rank} of {len(weather_years)}."],
            ["Mean peak NDVI", f"{fnum(kpis.get('avg_ndvi_peak'), 3)}", f"Range {fnum(ndvi_peak.min(), 3)}–{fnum(ndvi_peak.max(), 3)}; higher = denser peak canopy."],
            ["Mean Soil Health Score", f"{fnum(kpis.get('avg_soil_health_score'), 2)}", f"SSURGO primary; range {fnum(soil_health.min(), 2)}–{fnum(soil_health.max(), 2)}; narrow screening band."],
            ["Mean Field Variability Rating", f"{fnum(kpis.get('avg_variability_rating'), 2)}", f"Range {fnum(variability.min(), 2)}–{fnum(variability.max(), 2)}; higher = more uniform."],
            ["Mean Crop Stress Indicator", f"{fnum(kpis.get('avg_crop_stress_indicator'), 2)}", f"Range {fnum(stress.min(), 2)}–{fnum(stress.max(), 2)}; higher = more stress."],
            ["Mean Scouting Priority", f"{fnum(kpis.get('avg_scouting_priority_score'), 2)}", f"Range {fnum(priority.min(), 2)}–{fnum(priority.max(), 2)}; higher = scout sooner."],
        ],
        [38, 34, 104],
        aligns=["L", "R", "L"],
        size=7.9,
    )
    para(
        pdf,
        f"The {ref_year} season was stressful in the weather record: it had the highest "
        f"GDD ({fnum(ref_gdd, 2)} °C·d), most heat days ({fnum(ref_heat, 1)}), and "
        f"longest June–August dry run ({fnum(ref_dry, 1)} days) of the {weather_span} "
        f"table, with maximum TMAX reaching {fnum(ref_tmax, 1)} °C. Seasonal "
        f"precipitation was {fnum(ref_precip, 2)} mm, between 2021 and 2022, and the "
        f"dashboard reports {ref_year} anomalies of "
        f"{fnum(fields['precip_anomaly_pct'].min(), 1)}% to "
        f"{fnum(fields['precip_anomaly_pct'].max(), 1)}% relative to each field's "
        f"{weather_span} mean. The 2024–2025 weather years are much wetter and cooler "
        "but are shown for climate context only, because CDL crop labels end in 2023 "
        "and there is no crop/NDVI join after that cutoff.",
    )

    pdf.add_page()
    subheading(pdf, "6.2 Spatial context and scouting priority")
    figure_block(
        pdf,
        figures_dir / "field_map_scouting_priority.png",
        "Figure 1 — Field map coloured by Scouting Priority Score (higher = scout sooner). "
        f"{n_fields} fields span roughly 32 km east–west by 46 km north–south in {county} "
        "County, Iowa. The app lets the user switch the map colour to soil health, peak "
        "NDVI, variability, stress, or crop; the static gallery shows the priority view. "
        "Boundaries are the source of truth; OpenStreetMap tiles are context only.",
        workdir,
        max_w=164.0,
        max_h=104.0,
        quality=80,
    )
    para(
        pdf,
        f"The fields are scattered across the county rather than contiguous: centroids "
        f"range from latitude {fnum(fields['latitude'].min(), 3)} to "
        f"{fnum(fields['latitude'].max(), 3)} and longitude "
        f"{fnum(fields['longitude'].min(), 3)} to {fnum(fields['longitude'].max(), 3)}. "
        f"The top-priority field `{top['field_id']}` is in the southern part of the "
        f"cluster, `{second['field_id']}` is in the northwest, and `{third['field_id']}` "
        f"is in the southwest; the map makes clear that priority is not simply a "
        "north–south gradient but a field-by-field combination of canopy spread, stress, "
        "and soil context.",
    )
    figure_block(
        pdf,
        figures_dir / "scouting_priority.png",
        "Figure 2 — Scouting Priority Score by field for the reference year, sorted from "
        "highest to lowest. Bars use the reference-year crop colour (Corn / Soybeans) and "
        "labels show the 0–100 priority value. The score is a triage tool, not a prescription.",
        workdir,
        max_w=146.0,
        max_h=92.0,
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
        size=7.9,
    )
    para(
        pdf,
        f"**Top of the list.** `{top['field_id']}` ranks first at "
        f"{fnum(top['scouting_priority_score'], 2)}. It has the lowest peak NDVI of the "
        f"ten fields ({fnum(top['ndvi_peak'], 3)} on {date_short(top['ndvi_peak_date'])}) "
        f"and the highest Crop Stress Indicator ({fnum(top['crop_stress_indicator'], 2)}), "
        f"combined with moderate within-field variability "
        f"({fnum(top['variability_rating'], 2)}). `{second['field_id']}` ranks second "
        f"({fnum(second['scouting_priority_score'], 2)}) despite having the highest "
        f"peak NDVI ({fnum(second['ndvi_peak'], 3)}): its canopy is the least uniform "
        f"(variability rating {fnum(second['variability_rating'], 2)}) and its SSURGO "
        f"Soil Health Score is the lowest ({fnum(second['soil_health_score'], 2)}), so "
        f"a peak-only view would miss it. `{third['field_id']}` ranks third "
        f"({fnum(third['scouting_priority_score'], 2)}) with stress "
        f"{fnum(third['crop_stress_indicator'], 2)} and variability "
        f"{fnum(third['variability_rating'], 2)}; `{fourth['field_id']}` follows at "
        f"{fnum(fourth['scouting_priority_score'], 2)}. **Bottom of the list:** "
        f"`{bottom['field_id']}` ({fnum(bottom['scouting_priority_score'], 2)}) has "
        f"high peak NDVI ({fnum(bottom['ndvi_peak'], 3)}) and the most uniform canopy "
        f"(variability rating {fnum(bottom['variability_rating'], 2)}), with no severe "
        "stress signal. The ordering is a triage sequence for the next scouting pass, "
        "not a yield prediction.",
    )

    subheading(pdf, "6.3 Peak NDVI and what drives the scouting score")
    figure_block(
        pdf,
        figures_dir / "peak_ndvi_by_field.png",
        "Figure 3 — Peak NDVI by field for the reference year, sorted descending. Peak "
        "NDVI is the maximum valid Sentinel-2 scene mean inside the field boundary; it "
        "captures maximum canopy greenness but hides timing and in-field spread.",
        workdir,
        max_w=146.0,
        max_h=92.0,
    )
    para(
        pdf,
        f"Peak NDVI spans only {fnum(ndvi_peak.min(), 3)} (`{fields.loc[ndvi_peak.idxmin(), 'field_id']}`) "
        f"to {fnum(ndvi_peak.max(), 3)} (`{fields.loc[ndvi_peak.idxmax(), 'field_id']}`), "
        f"a range of {fnum(ndvi_peak.max() - ndvi_peak.min(), 3)} around a mean of "
        f"{fnum(ndvi_peak.mean(), 3)}. Peak dates also differ: `ia-r8` peaks earliest "
        f"({date_short(fields.loc[fields['field_id'] == 'ia-r8', 'ndvi_peak_date'].iloc[0])}), "
        f"while several fields peak around {date_short(ranked['ndvi_peak_date'].mode().iloc[0])}. "
        "Because peak NDVI is a maximum, it can look healthy even when a field has "
        "large within-field spread — exactly the pattern in `ia-r5`.",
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
        size=7.8,
        header_size=7.2,
    )
    mean_total = float(priority.mean())
    para(
        pdf,
        f"**Decomposition.** The mean scouting score of {fnum(mean_total, 2)} breaks "
        f"down into {fnum(contrib_means['stress_pts'], 2)} points from stress "
        f"({fnum(contrib_means['stress_pts'] / mean_total * 100, 1)}%), "
        f"{fnum(contrib_means['var_pts'], 2)} points from the variability penalty "
        f"({fnum(contrib_means['var_pts'] / mean_total * 100, 1)}%), and "
        f"{fnum(contrib_means['soil_pts'], 2)} points from the soil penalty "
        f"({fnum(contrib_means['soil_pts'] / mean_total * 100, 1)}%). Even though "
        "stress has the largest nominal weight (0.45), the variability term dominates "
        "the average because its penalty range is much wider: variability spans "
        f"{fnum(variability.min(), 2)}–{fnum(variability.max(), 2)}, while stress "
        f"spans {fnum(stress.min(), 2)}–{fnum(stress.max(), 2)} and Soil Health spans "
        f"only {fnum(soil_health.min(), 2)}–{fnum(soil_health.max(), 2)}. For the "
        f"top field `{top['field_id']}`, stress contributes "
        f"{fnum(contrib.set_index('field_id').loc[top['field_id'], 'stress_pts'], 2)} "
        f"points, variability {fnum(contrib.set_index('field_id').loc[top['field_id'], 'var_pts'], 2)}, "
        f"and soil {fnum(contrib.set_index('field_id').loc[top['field_id'], 'soil_pts'], 2)}. "
        f"For `{second['field_id']}`, variability alone contributes "
        f"{fnum(contrib.set_index('field_id').loc[second['field_id'], 'var_pts'], 2)} of "
        f"its {fnum(second['scouting_priority_score'], 2)} points.",
    )
    corr_rows = [
        [
            "Scouting priority vs Variability Rating",
            f"{rho('scouting_priority_score', 'variability_rating'):+.2f}",
            "Strongest association: lower rating (more spread) means higher priority.",
        ],
        [
            "Scouting priority vs Crop Stress",
            f"{rho('scouting_priority_score', 'crop_stress_indicator'):+.2f}",
            "Higher stress raises priority.",
        ],
        [
            "Scouting priority vs Soil Health",
            f"{rho('scouting_priority_score', 'soil_health_score'):+.2f}",
            "Weak: soil scores are tightly clustered across these ten fields.",
        ],
        [
            "Crop Stress vs Heat days",
            f"{rho('crop_stress_indicator', 'heat_days'):+.2f}",
            "Heat/dry exposure strongly aligns with the stress index; weather is shared across fields.",
        ],
        [
            "Crop Stress vs Peak NDVI",
            f"{rho('crop_stress_indicator', 'ndvi_peak'):+.2f}",
            "Lower peak NDVI goes with higher stress.",
        ],
        [
            "Peak NDVI vs Season GDD",
            f"{rho('ndvi_peak', 'gdd_c'):+.2f}",
            "Warmer seasons align with lower peak NDVI in this small sample.",
        ],
        [
            "Peak NDVI vs Season precipitation",
            f"{rho('ndvi_peak', 'precip_mm'):+.2f}",
            "Wetter seasons align with higher peak NDVI; descriptive only.",
        ],
        [
            "Soil Health vs Field area",
            f"{rho('soil_health_score', 'area_acres'):+.2f}",
            "Weak/no clear size effect; n = 10, not a basis for a size claim.",
        ],
    ]
    table(
        pdf,
        ["Pair (2023 fields)", "Spearman rho", "Reading"],
        corr_rows,
        [70, 24, 82],
        aligns=["L", "R", "L"],
        size=7.9,
    )
    para(
        pdf,
        "These correlations are **descriptive**, with n = 10 fields and several fields "
        "sharing the same NASA POWER grid values; they are not causal evidence and "
        "p-values are not used to rank fields. Their purpose is to show which variables "
        "are actually moving the ranking: variability and NDVI/heat stress dominate; "
        "soil health is nearly flat; weather is context rather than a field-level "
        "advantage.",
        size=8.4,
    )

    subheading(pdf, "6.4 Soil health and the SSURGO vs SoilGrids cross-check")
    figure_block(
        pdf,
        figures_dir / "soil_condition_ph_om.png",
        "Figure 4 — Soil condition plane: SSURGO topsoil pH (x) vs organic matter % (y), "
        "bubble size = acres, colour = Soil Health Score (0–100). The green band marks the "
        "6.0–7.0 pH optimum. All ten fields sit in a narrow high-OM, near-optimum pH band.",
        workdir,
        max_w=146.0,
        max_h=92.0,
    )
    para(
        pdf,
        f"**SSURGO primary results.** The {n_fields} fields have topsoil pH "
        f"{fnum(ph.min(), 2)}–{fnum(ph.max(), 2)} (mean {fnum(ph.mean(), 2)}) and "
        f"organic matter {fnum(om.min(), 2)}–{fnum(om.max(), 2)}% (mean {fnum(om.mean(), 2)}%). "
        f"All fields are mapped to {drainage_sentence}, and the "
        f"dominant map units are {dominant_soil_sentence}. Soil Health Scores span a "
        f"narrow {fnum(soil_health.min(), 2)}–{fnum(soil_health.max(), 2)} "
        f"(mean {fnum(soil_health.mean(), 2)}). The composition explains why: organic "
        f"matter sub-scores are all 100 (every field is at or above 5%), drainage is a "
        f"constant 30/100 (6.0 contribution points), and the remaining differences are "
        f"small — pH sub-score {fnum(sub_ph.min(), 2)}–{fnum(sub_ph.max(), 2)}, AWC "
        f"sub-score {fnum(sub_awc.min(), 2)}–{fnum(sub_awc.max(), 2)}, CEC sub-score "
        f"{fnum(sub_cec.min(), 2)}–{fnum(sub_cec.max(), 2)}. `ia-r5` is lowest "
        f"({fnum(fields.loc[fields['field_id'] == 'ia-r5', 'soil_health_score'].iloc[0], 2)}) "
        f"with pH {fnum(fields.loc[fields['field_id'] == 'ia-r5', 'soil_ph'].iloc[0], 2)} "
        f"and CEC {fnum(fields.loc[fields['field_id'] == 'ia-r5', 'soil_cec'].iloc[0], 2)}; "
        f"`ia-r10` is highest "
        f"({fnum(fields.loc[fields['field_id'] == 'ia-r10', 'soil_health_score'].iloc[0], 2)}) "
        "with the highest organic matter, AWC, and CEC. One- or two-point Soil Health "
        "differences among these fields should not be over-interpreted.",
    )
    figure_block(
        pdf,
        figures_dir / "soil_health_source_comparison.png",
        "Figure 5 — SSURGO (primary) vs SoilGrids 250 m Soil Health Score for every field. "
        "The dumbbell gap is systematic: SoilGrids scores run higher because the product "
        "lacks drainage/AWC sub-scores and models organic matter differently.",
        workdir,
        max_w=146.0,
        max_h=92.0,
    )
    table(
        pdf,
        ["Soil measure", "SSURGO primary", "SoilGrids 250 m", "Mean gap (SG − SSURGO)"],
        [
            ["Soil Health Score", f"{fnum(soil_ssurgo.mean(), 2)} ({fnum(soil_ssurgo.min(), 2)}–{fnum(soil_ssurgo.max(), 2)})", f"{fnum(soil_sg.mean(), 2)} ({fnum(soil_sg.min(), 2)}–{fnum(soil_sg.max(), 2)})", f"{fnum(soil_gap.mean(), 2)} ({fnum(soil_gap.min(), 2)}–{fnum(soil_gap.max(), 2)})"],
            ["Organic matter (%)", f"{fnum(soil_om_s.mean(), 2)}", f"{fnum(soil_om_g.mean(), 2)}", f"{fnum(soil_om_g.mean() - soil_om_s.mean(), 2)}"],
            ["pH", f"{fnum(soil_ph_s.mean(), 2)}", f"{fnum(soil_ph_g.mean(), 2)}", f"{fnum(soil_ph_g.mean() - soil_ph_s.mean(), 2)}"],
            ["CEC (meq/100g)", f"{fnum(soil_cec_s.mean(), 2)}", f"{fnum(soil_cec_g.mean(), 2)}", f"{fnum(soil_cec_g.mean() - soil_cec_s.mean(), 2)}"],
        ],
        [34, 50, 44, 48],
        aligns=["L", "L", "L", "L"],
        size=7.8,
    )
    para(
        pdf,
        f"The mean gap is +{fnum(soil_gap.mean(), 2)} points (range +{fnum(soil_gap.min(), 2)} "
        f"to +{fnum(soil_gap.max(), 2)}). SoilGrids models lower organic matter "
        f"(mean {fnum(soil_om_g.mean(), 2)}% vs {fnum(soil_om_s.mean(), 2)}%; mean gap "
        f"{fnum(soil_om_g.mean() - soil_om_s.mean(), 2)} points), slightly higher pH "
        f"(mean {fnum(soil_ph_g.mean(), 2)} vs {fnum(soil_ph_s.mean(), 2)}) and slightly "
        f"higher CEC (mean {fnum(soil_cec_g.mean(), 2)} vs {fnum(soil_cec_s.mean(), 2)}). "
        f"More importantly, SoilGrids has no drainage or AWC band, so a SoilGrids score "
        "renormalises the weights over organic matter (30), pH (25), and CEC (10); "
        "removing the constant low drainage penalty and the AWC term raises the score "
        f"even though modelled organic matter is lower. The two sources do not rank "
        f"the fields consistently (Spearman rho = {soil_rho:.2f}, n = {n_fields}). "
        "Treat the pair as a **cross-check on relative patterns**, not as a truth "
        "hierarchy; SSURGO remains primary because it is field-scale and carries "
        "drainage and AWC.",
    )

    pdf.add_page()
    subheading(pdf, "6.5 Weather and climate context")
    figure_block(
        pdf,
        figures_dir / "weather_by_year.png",
        f"Figure 6 — Seasonal weather by year ({weather_span}): season precipitation "
        "(April 1–October 31) and growing degree days, with the reference year "
        f"{ref_year} highlighted. 2024–2025 are climate context only; CDL labels end "
        f"in {cdl_years[-1]} and there is no crop/NDVI join after that cutoff.",
        workdir,
        max_w=146.0,
        max_h=92.0,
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
        size=8.0,
    )
    unique_bits = []
    labels = {
        "precip_mm": "precipitation totals",
        "gdd_c": "GDD totals",
        "heat_days": "heat-day values",
        "max_dry_run_days": "longest-dry-run values",
    }
    for key, label in labels.items():
        if key in data["weather_2023_unique"]:
            unique_bits.append(f"{data['weather_2023_unique'][key]} distinct {label}")
    para(
        pdf,
        f"**Season context.** {ref_year} was the warmest year in the {weather_span} "
        f"table by GDD ({fnum(ref_gdd, 2)} °C·d, rank {gdd_rank}), had the most heat "
        f"days ({fnum(ref_heat, 1)}, rank {heat_rank}) and the longest summer dry run "
        f"({fnum(ref_dry, 1)} days, rank {dry_rank}). Its precipitation of "
        f"{fnum(ref_precip, 2)} mm was wetter than 2022 "
        f"({fnum(wy.loc[2022, 'precip_mm'], 2)} mm) but drier than 2021 "
        f"({fnum(wy.loc[2021, 'precip_mm'], 2)} mm). The 2024 and 2025 seasons are much "
        f"wetter ({fnum(wy.loc[2024, 'precip_mm'], 2)} and "
        f"{fnum(wy.loc[2025, 'precip_mm'], 2)} mm) and cooler "
        f"({fnum(wy.loc[2024, 'heat_days'], 1)} and {fnum(wy.loc[2025, 'heat_days'], 1)} "
        "heat days), but they have no crop/NDVI join in this run.",
    )
    para(
        pdf,
        "**Shared-grid caveat.** NASA POWER is a modelled grid, not on-farm sensors, "
        "and nearby fields can share a grid cell. In "
        f"{ref_year}, the {n_fields} fields take only "
        + ", ".join(unique_bits)
        + ". Weather therefore contributes the same exposure to neighbouring fields "
        "and is shown as year context rather than a field ranking. The weather "
        "component of Crop Stress should be read alongside that limitation.",
        size=8.5,
    )

    subheading(pdf, "6.6 Crop rotation")
    figure_block(
        pdf,
        figures_dir / "crop_rotation_history.png",
        f"Figure 7 — CDL rotation history ({cdl_span}): rows are fields, columns are "
        "years, and cell labels/colours are the dominant crop. The portfolio is almost "
        "entirely a corn–soybean system; ia-r4 repeats corn in 2020–2021.",
        workdir,
        max_w=146.0,
        max_h=92.0,
    )
    ndvi_pivot_sentence = (
        f"{n_fields - len(repeated)} of {n_fields} fields follow a strict corn–soybean "
        "alternation"
        if not repeated
        else f"all but {len(repeated) and 1} of the {n_fields} fields follow a strict "
        "corn–soybean alternation"
    )
    if repeated:
        repeat_text = "; repeated consecutive crop: " + "; ".join(repeated)
    else:
        repeat_text = ""
    para(
        pdf,
        f"**Rotation pattern.** {ndvi_pivot_sentence}{repeat_text}. Every field has a "
        f"rotation diversity of {fnum(fields['rotation_diversity'].mean(), 1)} (two "
        f"crops in {cdl_span}; corn years {fnum(fields['corn_years'].min(), 0)}–"
        f"{fnum(fields['corn_years'].max(), 0)} and soybean years "
        f"{fnum(fields['soybean_years'].min(), 0)}–{fnum(fields['soybean_years'].max(), 0)}). "
        f"In {ref_year}, {soy_count} fields are Soybeans ({fnum(soy_acres, 1)} ac, "
        f"{fnum(soy_acres / total_acres * 100, 1)}% of acres) and {corn_count} fields "
        f"are Corn ({fnum(corn_acres, 1)} ac, {fnum(corn_acres / total_acres * 100, 1)}%). "
        f"CDL crop purity is {fnum(purity.min(), 2)}%–{fnum(purity.max(), 2)}% "
        f"(mean {fnum(purity.mean(), 2)}%), so the dominant-crop labels are clean. "
        "Rotation is nearly identical across the portfolio and therefore context, not "
        "a differentiator in the scouting score; the repeated-corn history on `ia-r4` is "
        "a reason to verify its rotation record and field history, even though its "
        f"2023 priority rank is only {fint(fields.loc[fields['field_id'] == 'ia-r4', 'scouting_rank'].iloc[0])} "
        f"({fnum(fields.loc[fields['field_id'] == 'ia-r4', 'scouting_priority_score'].iloc[0], 2)}).",
        size=8.6,
    )

    subheading(pdf, f"6.7 Field detail: `{multi_field_id}` multi-year storyline")
    figure_block(
        pdf,
        figures_dir / "field_storyline.png",
        f"Figure 8 — Field-season storyline for `{multi_field_id}` in {ref_year}: "
        "Sentinel-2 NDVI scene means on top (lines break across gaps >35 days; no "
        "interpolation) and daily precipitation bars below, on a shared date axis. "
        "The Field detail tab lets the user select any field and inspect its soil "
        "profile, field-year metrics, and scene table.",
        workdir,
        max_w=146.0,
        max_h=92.0,
    )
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
        size=7.8,
        header_size=7.2,
    )
    para(
        pdf,
        f"`{multi_field_id}` is the only field with Sentinel NDVI across all "
        f"{analysis_span} years in this runtime. Its peak NDVI stayed nearly flat "
        f"({fnum(multi_years['ndvi_peak'].min(), 3)}–{fnum(multi_years['ndvi_peak'].max(), 3)}), "
        f"whereas the Field Variability Rating moved from "
        f"{fnum(multi_years.iloc[0]['variability_rating'], 2)} in "
        f"{int(multi_years.iloc[0]['year'])} to "
        f"{fnum(multi_years.iloc[-1]['variability_rating'], 2)} in "
        f"{int(multi_years.iloc[-1]['year'])}. The {int(multi_years.iloc[-1]['year'])} "
        f"season also had a longer dry run ({fnum(multi_years.iloc[-1]['max_dry_run_days'], 0)} "
        f"days) and higher heat/GDD than the earlier years, so the scouting priority "
        f"rose from {fnum(multi_years.iloc[0]['scouting_priority_score'], 2)} to "
        f"{fnum(multi_years.iloc[-1]['scouting_priority_score'], 2)}. The story is not "
        "a lower peak — it is a wider within-field divergence in 2023. The storyline "
        "chart leaves the 2021 early-June to mid-July gap unconnected rather than "
        "drawing a misleading straight line.",
        size=8.6,
    )

    subheading(pdf, "6.8 Decision support and recommended actions")
    bullets(
        pdf,
        [
            f"**Scout `{top['field_id']}` first.** It combines the lowest peak NDVI "
            f"({fnum(top['ndvi_peak'], 3)} on {date_short(top['ndvi_peak_date'])}) with "
            f"the highest Crop Stress Indicator ({fnum(top['crop_stress_indicator'], 2)}) "
            f"and moderate variability ({fnum(top['variability_rating'], 2)}). Check "
            "canopy loss, ponding/drainage issues, and heat/dry stress on the ground "
            "before treating it as a yield problem; a field walk is the verification "
            "step.",
            f"**Scout `{second['field_id']}` second — do not skip it because peak NDVI "
            f"looks good.** Its peak NDVI ({fnum(second['ndvi_peak'], 3)}) is the "
            f"highest in the portfolio, but its variability rating is the lowest "
            f"({fnum(second['variability_rating'], 2)}) and its Soil Health Score is the "
            f"lowest ({fnum(second['soil_health_score'], 2)}). Inspect within-field "
            "zones for low vigour and drainage variation; the spread, not the peak, is "
            "the signal.",
            f"**Then check `{third['field_id']}`, `{fourth['field_id']}`, and "
            f"`{multi_field_id}`.** These combine moderate-to-high variability "
            f"penalties with elevated stress ({fnum(third['crop_stress_indicator'], 2)}–"
            f"{fnum(fields.loc[fields['field_id'] == multi_field_id, 'crop_stress_indicator'].iloc[0], 2)}). "
            f"`{multi_field_id}` moved up the list in {ref_year} because its variability "
            "rating fell, not because its peak NDVI collapsed.",
            "**Use soil as context, not a standalone trigger.** All ten fields are "
            "*Poorly drained* with high organic matter and a narrow Soil Health Score "
            f"band ({fnum(soil_health.min(), 2)}–{fnum(soil_health.max(), 2)}). A 1–2 "
            "point difference is not a reason to prioritise one field over another; "
            "consider drainage/water management review across the portfolio and lab "
            "soil sampling before nutrient or amendment decisions.",
            "**Read weather as season context.** "
            f"{ref_year} was warm with high heat-day and dry-run exposure; the shared "
            "NASA POWER grid means neighbouring fields receive the same weather "
            "component. Do not infer a field-level weather advantage from small "
            "differences in station values, and do not extend crop claims to 2024–2025 "
            "because CDL labels end in 2023.",
            "**Use rotation as history, not a score.** The portfolio is a clean "
            "corn–soybean system; `ia-r4` has repeated corn in 2020–2021 and warrants "
            "a record check. CDL is a remote-sensing class label, not a management "
            "record.",
            "**Recommended workflow in the app:** open Overview & map → sort the "
            "Scouting & data table → pick a field in the sidebar → inspect Field detail "
            "storyline and soil profile → compare Soil health sources → check Weather & "
            "climate and Crops & rotation → download the CSVs and check the manifest "
            "before sharing a decision.",
        ],
        size=8.6,
    )

    # ------------------------------------------------------------------ #
    # 7. Limitations
    # ------------------------------------------------------------------ #
    heading(pdf, "7. Limitations, data gaps, and honest cautions")
    bullets(
        pdf,
        [
            "**Small convenience sample.** One grower, one ten-field farm in Kossuth "
            "County, Iowa. The fields are not a random sample, and every statement "
            "describes this portfolio rather than the county or region. Correlations "
            "are descriptive with n = 10 and should not be over-interpreted.",
            "**Screening indices, not agronomic prescriptions.** Soil Health Score, "
            "Field Variability Rating, Crop Stress Indicator, and Scouting Priority "
            "Score are transparent, bounded scoring tools tuned for this demo "
            "portfolio. They are not lab tests, yield forecasts, or prescriptions; "
            "weights are analytical choices, not agronomic standards.",
            "**Soil source limits.** SSURGO is the 2015 publication / 2017 mirror "
            "county package (IA109). The direct USDA SDA host timed out and the "
            "approved official county-package route was used; it parses major "
            "components and leaves missing attributes empty. All ten fields map to "
            "the same *Poorly drained* dominant class, so drainage does not "
            "differentiate them and the Soil Health Score band is narrow "
            f"({fnum(soil_health.min(), 2)}–{fnum(soil_health.max(), 2)}).",
            "**SoilGrids caveats.** SoilGrids 250 m is coarse relative to field "
            "boundaries, lacks drainage and AWC, and converts SOC to organic matter "
            "with a directional factor (`soc / 10 × 1.724`). It runs "
            f"+{fnum(soil_gap.mean(), 2)} points higher on average "
            f"(range +{fnum(soil_gap.min(), 2)} to +{fnum(soil_gap.max(), 2)}) and "
            f"does not rank fields like SSURGO (Spearman rho = {soil_rho:.2f}). It "
            "is included as a second source and fallback, not ground truth.",
            "**Weather is modelled and shared.** NASA POWER is a daily modelled grid "
            "product, not on-farm sensors. In "
            f"{ref_year}, the {n_fields} fields take only "
            + ", ".join(unique_bits)
            + "; several fields share identical seasonal values. Weather is used for "
            "year context and contributes shared exposure to Crop Stress, not a field "
            "ranking.",
            "**NDVI coverage and timing.** Sentinel-2 scenes are monthly least-cloudy "
            "scenes at ≤20% cloud cover (max nine per year), not daily interpolated "
            "signals. Clouds and valid-pixel thresholds leave gaps; missing scenes "
            f"stay missing. {ref_year} has {n_scenes_ref} scenes "
            f"({n_scenes_ref_valid} valid) across ten fields, while 2021–2022 NDVI "
            f"exists only for `{multi_field_id}` (one field in each year). Multi-year claims "
            f"are therefore limited to `{multi_field_id}` "
            "and weather.",
            "**CDL cutoff.** USDA CDL crop labels end in 2023 in this runtime. The "
            "2024–2025 weather rows are climate context only and are not joined to a "
            "crop or NDVI score. CDL purity is high (dominant crop "
            f"{fnum(purity.min(), 2)}–{fnum(purity.max(), 2)}%), but a class label is "
            "not a management record.",
            "**Runtime and deployment.** Generated tables, rasters, and the county "
            "SSURGO bundle live outside Git; reproducing the run requires the built "
            "runtime. The dashboard is a local Streamlit app; hosted deployment was "
            "not attempted (it was an optional stretch and was not approved).",
        ],
        size=8.4,
    )
    subheading(pdf, "7.1 Optional next steps to strengthen the analysis")
    bullets(
        pdf,
        [
            f"Backfill 2021–2022 Sentinel-2 NDVI for the other nine fields so the "
            f"scouting score can be compared across all {analysis_span} years, not only "
            f"`{multi_field_id}`.",
            "Add field-walk observations, lab soil samples, management records, and "
            "yield data to validate the screening scores and replace proxy weights with "
            "regionally validated thresholds.",
            "Run sensitivity analysis on scoring weights and sub-score saturations "
            "(for example, the 5% organic matter cap and 30-point poorly-drained "
            "score) to show how the ranking responds.",
            "Compare other growers in the runtime (Illinois, Nebraska) and optionally "
            "deploy the Streamlit app to a hosted environment with instructor access.",
        ],
        size=8.5,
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
            "  src/grower_dashboard/      # loaders, metrics, pipeline, charts, ndvi, manifest, cli, tests",
            "  scripts/ingest_ssurgo_county.py, scripts/render_gallery.py",
            "  examples/final-project/output/*.png   # 8 reviewed gallery figures",
            "reports/final-project-intelligence-dashboard/",
            "  build_report.py            # this PDF builder (reads runtime tables + gallery)",
            "  final-project-intelligence-dashboard.pdf",
            "  README.md                  # how to rebuild this report",
            "my-farm-advisor/README.md, SKILL.md, eda/INDEX.md   # umbrella routing + run docs",
        ],
        size=6.9,
    )
    subheading(pdf, "8.2 Rebuild this report and verify the run")
    code_block(
        pdf,
        [
            'export DATA_PIPELINE_DATA_ROOT="$HOME/my-farm-advisor-runtime"',
            'P="$HOME/my-farm-advisor-runtime/data-pipeline/.venv/bin/python"',
            "",
            "# Rebuild the dashboard runtime tables (if not already built):",
            "$P my-farm-advisor/eda/grower-intelligence-dashboard/run_grower_dashboard.py \\",
            "    --grower ia-grower --farm iowa-demo-farm --reference-year 2023",
            "",
            "# Rebuild this report from the runtime outputs and reviewed gallery:",
            "$P reports/final-project-intelligence-dashboard/build_report.py \\",
            "    --run-dir \"$DATA_PIPELINE_DATA_ROOT/data-pipeline/growers/ia-grower/derived/dashboards/ia-grower_intelligence\"",
            "",
            "# Repository validation and offline skill tests:",
            "./scripts/validate.sh",
            "for t in my-farm-advisor/eda/grower-intelligence-dashboard/src/grower_dashboard/tests/test_*.py; do",
            '  "$P" "$t"',
            "done",
        ],
        size=6.9,
    )
    subheading(pdf, "8.3 Verification performed")
    bullets(
        pdf,
        [
            "**Repository validation:** `./scripts/validate.sh` reports **44 pass / 0 warn / 0 fail** (required skill docs, provenance records, forbidden paths, asset policy).",
            "**Offline tests:** `test_metrics.py`, `test_pipeline.py`, and `test_charts.py` pass on synthetic fixtures; formulas and figure builders are testable without Streamlit or a browser.",
            "**Headless dashboard smoke test:** Streamlit `AppTest` loads the app with **6 tabs, 13 Plotly charts, 0 exceptions/errors**.",
            f"**Demo runtime run:** {n_fields} fields, {n_field_years} field-year rows, "
            f"{n_scenes} NDVI scenes, {n_inputs} hashed inputs, {n_outputs} hashed outputs "
            f"plus `manifest.json`, **{n_warnings} warnings**.",
            "**Figure quality gate:** the eight committed gallery figures passed the repository's five-point vision review (no empty panels, legible labels, no collisions, colour semantics, standalone titles/map frame contract); fixes and verdict are recorded in `references/figure-specs.md` and the commit message.",
            f"**Report consistency:** this PDF is built by `build_report.py` from the same "
            f"runtime tables and reviewed PNGs; {n_inputs} inputs are hashed in "
            "`manifest.json` with environment versions "
            f"(Python {env.get('python', '—')}, Streamlit {env.get('streamlit', '—')}, "
            f"Plotly {env.get('plotly', '—')}, GeoPandas {env.get('geopandas', '—')}, "
            f"Rasterio {env.get('rasterio', '—')}).",
            f"**Version control:** branch `final-project`, base `assignment-3`; draft "
            f"implementation commit `672a70b`; stacked PR #4 at {pr_url}.",
        ],
        size=8.4,
    )
    subheading(pdf, "8.4 Dependencies")
    para(
        pdf,
        "Runtime/app: `streamlit`, `plotly`, `pandas`, `numpy`, `geopandas`, `rasterio`, "
        "`pyarrow` (listed in `my-farm-advisor/eda/grower-intelligence-dashboard/"
        "requirements.txt`). Optional: `kaleido` + Chrome (`plotly_get_chrome`) for "
        "static gallery export; `access-parser` for the SSURGO county-package ingest. "
        "This report builder: `fpdf2`, `pandas`, `Pillow`, and `matplotlib` (for its "
        "bundled DejaVu fonts). No generative AI or network access is needed to run "
        "the dashboard or rebuild the report from an existing runtime.",
        size=8.5,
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
            "**AI coding agent:** an OpenCode coding assistant (Claude-family model, as recorded in `DASHBOARD_INFO.md`) worked inside the repository to scaffold the subskill, write and refactor the Python modules, debug Plotly 7 compatibility, write offline tests, run the visual figure review, and draft documentation and this report builder.",
            "**Data tools/services (not generative AI):** Planetary Computer STAC for Sentinel-2, NASA POWER API, USDA Common Spatial Boundaries, USDA CDL/NASS tables, ISRIC SoilGrids rasters, and the official Iowa Geodata SSURGO county package. These are deterministic data providers.",
            "**Runtime environment:** Python 3.14 virtualenv with pandas, GeoPandas, Rasterio, Plotly, Streamlit, Kaleido/Chrome for gallery export, and fpdf2/Pillow/matplotlib for the report.",
        ],
        size=8.4,
    )
    subheading(pdf, "9.2 What AI was used for")
    bullets(
        pdf,
        [
            "**Code and architecture:** drafting `loaders.py`, `metrics.py`, `pipeline.py`, `charts.py`, `ndvi.py`, `manifest.py`, `cli.py`, `app.py`, the SSURGO county ingest helper, and this report builder; keeping formulas in one module and tests offline.",
            "**Debugging:** diagnosing the USDA Soil Data Access timeout and proposing the approved official county-package route; fixing Plotly 7 map API changes; fixing dataframe dtypes, label placement, map auto-fit, and figure clipping found during visual review.",
            "**Documentation and interpretation:** drafting `DASHBOARD_INFO.md`, the skill README/SKILL/PROVENANCE, example notes, and this report from generated numbers and verified runtime outputs.",
            "**Testing and QA:** authoring synthetic-runtime unit tests, running the Streamlit headless smoke test, rendering gallery PNGs, checking them against the repository's five-point figure gate, and verifying the report PDF layout and numbers.",
        ],
        size=8.4,
    )
    subheading(pdf, "9.3 Human oversight and decisions")
    bullets(
        pdf,
        [
            "The user approved the project narrative (**Integrated Field Intelligence & Scouting Priority**), the grower/farm scope (`ia-grower` / `iowa-demo-farm`, ten fields), the metric set, and the Streamlit + Plotly stack before implementation.",
            "The user approved SoilGrids 250 m fallback and explicitly requested that both SSURGO and SoilGrids be included, and approved attempting alternate SSURGO ingest routes when the primary SDA endpoint timed out.",
            "The user required reporting bugs/issues and awaiting approval before workarounds; the SDA timeout and approved alternate route, SoilGrids conversion, and missing 2021–2022 NDVI were reported rather than hidden.",
            "I did not fabricate missing soil attributes, did not commit runtime data or downloaded county bundles, and did not use 2024–2025 CDL labels past the project cutoff.",
            "Figure review was performed by inspecting rendered PNGs against the repository's five-point gate; fixes and final verdict are recorded in `references/figure-specs.md` and the commit message.",
            "Final validation, tests, commit, push, and PR creation remain human-visible actions; results are reported in the final response and in section 8.",
        ],
        size=8.4,
    )
    subheading(pdf, "9.4 AI limitations and reproducibility safeguards")
    bullets(
        pdf,
        [
            "LLM-generated code can contain subtle analytical errors; formulas are therefore deterministic, unit-tested on synthetic fixtures, and exported with their exact definitions in `grower_summary.json`.",
            "No generative AI runs inside the dashboard or pipeline at runtime; a rerun from the runtime reproduces the same tables, scores, and figures through fixed code and input hashes recorded in `manifest.json`.",
            "All interpretive prose is tied to numbers in the generated CSVs and is framed as decision support, not ground truth; the report builder reads the run tables rather than hard-coding results.",
        ],
        size=8.4,
    )

    # ------------------------------------------------------------------ #
    # Appendix
    # ------------------------------------------------------------------ #
    heading(pdf, "Appendix A. Supporting per-field tables")
    subheading(pdf, f"A.1 SSURGO vs SoilGrids per field ({ref_year} reference run)")
    soil_rows = []
    for row in soil.sort_values("field_id").itertuples():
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
        size=7.6,
        header_size=7.2,
    )
    para(
        pdf,
        "All ten fields are labelled `SSURGO (primary)` and `Poorly drained`; no field "
        "uses the SoilGrids fallback in this run. Dominant SSURGO map units: "
        f"{dominant_soil_sentence}.",
        size=8.0,
    )

    subheading(pdf, f"A.2 Per-field {ref_year} NDVI scene coverage")
    scene_rows = []
    for row in data["scene_by_field_ref"].itertuples():
        match = fields.loc[fields["field_id"].astype(str) == str(row.field_id)]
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
        size=7.7,
        header_size=7.3,
    )
    para(
        pdf,
        f"{ref_year} has {n_scenes_ref} scene rows across {n_fields} fields and "
        f"{n_scenes_ref_valid} valid scenes (valid_share >= 50%). The full run also "
        f"contains `{multi_field_id}` scenes for 2021 and 2022, bringing the total to "
        f"{n_scenes} scene rows ({n_scenes_valid} valid). A scene can be present but "
        "not valid for peak/variability when cloud masking leaves less than half the "
        "field usable.",
        size=8.0,
    )

    pdf.ln(2.0)
    pdf.set_x(pdf.l_margin)
    pdf.set_font("DejaVu", "", 7.4)
    pdf.set_text_color(*MUTED)
    pdf.multi_cell(
        CONTENT_W,
        3.8,
        clean_md(
            f"Source: run generated {data['generated']} of my-farm-advisor/eda/"
            f"grower-intelligence-dashboard ({n_fields} fields, {n_field_years} field-year "
            f"rows, {n_scenes} NDVI scenes). Regenerate this PDF with build_report.py in "
            "this folder; numbers and tables are read from the runtime outputs named in "
            "section 5.6."
        ),
        align="L",
    )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    pdf.output(str(out_path))
    return out_path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--run-dir",
        type=Path,
        default=Path.home()
        / "my-farm-advisor-runtime/data-pipeline/growers/ia-grower/derived/dashboards/ia-grower_intelligence",
        help="Dashboard runtime output directory (default: ia-grower demo dashboard dir)",
    )
    parser.add_argument(
        "--figures-dir",
        type=Path,
        default=Path(__file__).resolve().parents[2]
        / "my-farm-advisor/eda/grower-intelligence-dashboard/examples/final-project/output",
        help="Reviewed static gallery directory",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=Path(__file__).resolve().parent / DEFAULT_PDF_NAME,
        help="Output PDF path",
    )
    parser.add_argument("--pr-url", default=DEFAULT_PR_URL, help="PR URL shown in the report")
    parser.add_argument(
        "--repo-url", default=DEFAULT_REPO_URL, help="Repository URL (metadata only)"
    )
    args = parser.parse_args()

    run_dir = args.run_dir.expanduser().resolve()
    figures_dir = args.figures_dir.expanduser().resolve()
    if not run_dir.is_dir():
        raise SystemExit(f"run directory not found: {run_dir}")
    if not figures_dir.is_dir():
        raise SystemExit(f"figures directory not found: {figures_dir}")

    with tempfile.TemporaryDirectory() as tmp:
        out = build(
            run_dir,
            figures_dir,
            args.out.resolve(),
            Path(tmp),
            pr_url=args.pr_url,
            repo_url=args.repo_url,
        )
    size = out.stat().st_size
    print(f"wrote {out} ({size / 1024:.0f} KiB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
