#!/usr/bin/env python3
"""PDF layout helpers shared by the Final Project report builder.

This is an assignment/report artifact, not part of the reusable subskill. The
helpers render headings, paragraphs, bullets, tables, code blocks, and figures
for ``build_report.py``, which reads the ``run_grower_dashboard.py`` output
directories for the demo growers plus the reviewed gallery PNGs under
``my-farm-advisor/eda/grower-intelligence-dashboard/examples/final-project/output/<grower>/``.
Requires ``fpdf2``, ``pandas``, ``Pillow`` and ``matplotlib`` (the last only
for its bundled DejaVu fonts).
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
    parent_tag = path.parent.name if path.parent.name else "root"
    out = workdir / f"{parent_tag}-{path.stem}-{width_px}-{quality}.jpg"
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
    width_px: int = 950,
    quality: int = 72,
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

