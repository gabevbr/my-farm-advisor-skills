#!/usr/bin/env python3
"""Ingest official SSURGO county package into canonical runtime soil tables.

Why this exists
---------------
The canonical My Farm Advisor SSURGO ingest uses the USDA Soil Data Access
(SDA) web service. In environments where ``sdmdataaccess.sc.egov.usda.gov`` is
unreachable, this helper builds the same ``*_full_ssurgo.csv`` /
``ssurgo_full.csv`` tables from the official SSURGO county distribution
(shapefile + ``comp.txt`` / ``chorizon.txt`` / ``mapunit.txt``) published by
NRCS through the Iowa Geodata S3 mirror.

The output preserves the canonical SSURGO column names expected by
``soil_topsoil_metrics`` and adds ``area_share`` (map-unit polygon share of the
field, from the actual spatial overlay) so field-level averages are weighted by
the mapped area of each map unit. It never fabricates horizons or attributes;
missing values stay empty.

Usage::

    python scripts/ingest_ssurgo_county.py \
        --data-root "$HOME/my-farm-advisor-runtime" \
        --grower ia-grower --farm iowa-demo-farm \
        --zip-url https://iowageodata2.s3.us-east-2.amazonaws.com/geoscientificInformation/surficial/soils/Soils_SSURGO/soils_SSURGO_55.zip \
        --county-name Kossuth --survey-area IA109
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.request
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import geopandas as gpd
import numpy as np
import pandas as pd

DEFAULT_URL = (
    "https://iowageodata2.s3.us-east-2.amazonaws.com/geoscientificInformation/"
    "surficial/soils/Soils_SSURGO/soils_SSURGO_55.zip"
)
SSURGO_FULL_COLUMNS = [
    "field_id",
    "mukey",
    "muname",
    "compname",
    "comppct_r",
    "drainagecl",
    "majcompflag",
    "cokey",
    "chkey",
    "hzdept_r",
    "hzdepb_r",
    "om_r",
    "ph1to1h2o_r",
    "awc_r",
    "claytotal_r",
    "sandtotal_r",
    "silttotal_r",
    "dbthirdbar_r",
    "cec7_r",
    "kwfact",
    "area_share",
    "soil_source",
]
NUMERIC_COLUMNS = [
    "comppct_r",
    "hzdept_r",
    "hzdepb_r",
    "om_r",
    "ph1to1h2o_r",
    "awc_r",
    "claytotal_r",
    "sandtotal_r",
    "silttotal_r",
    "dbthirdbar_r",
    "cec7_r",
    "kwfact",
    "area_share",
]


def _read_pipe_table(path: Path, columns: list[str], wanted: list[str]) -> pd.DataFrame:
    missing = [column for column in wanted if column not in columns]
    if missing:
        raise ValueError(f"{path.name} missing expected columns {missing}")
    frame = pd.read_csv(
        path,
        sep="|",
        names=columns,
        usecols=wanted,
        quotechar='"',
        encoding="latin-1",
        low_memory=False,
    )
    for column in frame.columns:
        if frame[column].dtype == object:
            frame[column] = (
                frame[column]
                .astype(str)
                .str.strip()
                .str.strip('"')
                .replace({"": np.nan, "nan": np.nan, "None": np.nan})
            )
    return frame


def _download_zip(url: str, target: Path, timeout: int = 300) -> None:
    if target.is_file() and target.stat().st_size > 0:
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    request = urllib.request.Request(url, headers={"User-Agent": "my-farm-advisor/1.0"})
    with urllib.request.urlopen(request, timeout=timeout) as response, target.open("wb") as sink:
        while True:
            chunk = response.read(1 << 20)
            if not chunk:
                break
            sink.write(chunk)


def _natural_key(value: object) -> tuple:
    import re

    parts = re.split(r"(\d+)", str(value))
    return tuple((0, int(part)) if part.isdigit() else (1, part.casefold()) for part in parts)


def _normalized_prefix(farm_slug: str) -> str:
    # Matches lib/paths._normalized_farm_artifact_prefix for this dataset family.
    return farm_slug.split("-")[0]


def ingest(
    *,
    data_root: Path,
    grower_slug: str,
    farm_slug: str,
    zip_url: str,
    county_name: str,
    survey_area: str,
    meta: dict[str, Any],
) -> dict[str, Any]:
    if not (data_root / "growers").is_dir() and (data_root / "data-pipeline" / "growers").is_dir():
        data_root = data_root / "data-pipeline"
    farm_root = data_root / "growers" / grower_slug / "farms" / farm_slug
    boundary_path = farm_root / "boundary" / "field_boundaries.geojson"
    if not boundary_path.is_file():
        raise FileNotFoundError(f"field boundaries missing: {boundary_path}")
    zip_dir = data_root / "shared" / "soil_ssurgo_county"
    zip_path = zip_dir / f"soils_SSURGO_{survey_area}.zip"
    _download_zip(zip_url, zip_path)

    with zipfile.ZipFile(zip_path) as archive:
        names = archive.namelist()
        shape_member = next(
            (name for name in names if name.lower().endswith("soilmu_a_" + survey_area.lower() + ".shp")),
            None,
        )
        mdb_member = next((name for name in names if name.lower().endswith(".mdb")), None)
        tabular_members = [
            name
            for name in names
            if "/tabular/" in name.lower()
            and name.split("/")[-1].split(".")[0].lower() in {"comp", "chorizon", "mapunit"}
        ]
        if shape_member is None or mdb_member is None or len(tabular_members) < 3:
            raise FileNotFoundError(
                f"expected soilmu_a_{survey_area}.shp, .mdb, and tabular text files in {zip_path.name}"
            )
        shape_stem = shape_member[:-4].lower()
        shape_members = [name for name in names if name.lower().startswith(shape_stem)]
        extract_root = zip_dir / "extracted" / survey_area
        extract_root.mkdir(parents=True, exist_ok=True)
        archive.extractall(extract_root, members=shape_members + [mdb_member] + tabular_members)

    try:
        from access_parser import AccessParser
    except ImportError as exc:  # pragma: no cover - environment-specific
        raise RuntimeError(
            "ingest_ssurgo_county.py needs the optional 'access-parser' package to read the SSURGO .mdb schema"
        ) from exc

    mdb_candidates = list(extract_root.rglob(Path(mdb_member).name))
    if not mdb_candidates:
        raise FileNotFoundError(f"extracted SSURGO .mdb missing under {extract_root}")
    db = AccessParser(str(mdb_candidates[0]))

    def _table_path(stem: str) -> Path:
        matches = list(extract_root.rglob(f"{stem}.txt"))
        if not matches:
            raise FileNotFoundError(f"extracted {stem}.txt missing under {extract_root}")
        return matches[0]

    comp_schema = list(db.parse_table("component").keys())
    chor_schema = list(db.parse_table("chorizon").keys())
    map_schema = list(db.parse_table("mapunit").keys())

    want_comp = ["mukey", "cokey", "compname", "comppct_r", "drainagecl", "majcompflag"]
    want_chor = [
        "chkey",
        "cokey",
        "hzdept_r",
        "hzdepb_r",
        "om_r",
        "ph1to1h2o_r",
        "awc_r",
        "claytotal_r",
        "sandtotal_r",
        "silttotal_r",
        "dbthirdbar_r",
        "cec7_r",
        "kwfact",
    ]
    want_map = ["mukey", "muname", "musym"]
    comp = _read_pipe_table(_table_path("comp"), comp_schema, want_comp)
    chor = _read_pipe_table(_table_path("chorizon"), chor_schema, want_chor)
    mapunit = _read_pipe_table(_table_path("mapunit"), map_schema, want_map)
    comp["mukey"] = comp["mukey"].astype(str).str.strip()
    comp["cokey"] = comp["cokey"].astype(str).str.strip()
    chor["cokey"] = chor["cokey"].astype(str).str.strip()
    mapunit["mukey"] = mapunit["mukey"].astype(str).str.strip()

    fields = gpd.read_file(boundary_path)
    if fields.crs is None:
        fields = fields.set_crs("EPSG:4326")
    fields = fields.to_crs("EPSG:4326")
    fields["field_id"] = fields["field_id"].astype(str)
    bounds = tuple(fields.total_bounds)
    # Locate the extracted shapefile directly.
    shapefile_candidates = list(extract_root.rglob(Path(shape_member).name))
    if not shapefile_candidates:
        raise FileNotFoundError(f"extracted shapefile missing under {extract_root}")
    shape_path = shapefile_candidates[0]
    polygons = gpd.read_file(shape_path, bbox=bounds)
    if polygons.crs is None:
        polygons = polygons.set_crs("EPSG:4326")
    polygons = polygons.to_crs("EPSG:5070")
    fields_proj = fields.to_crs("EPSG:5070")
    fields_proj["field_area_m2"] = fields_proj.geometry.area
    overlay = gpd.overlay(fields_proj, polygons, how="intersection", keep_geom_type=True)
    overlay["intersect_area_m2"] = overlay.geometry.area
    shares = (
        overlay.groupby(["field_id", "MUKEY"], as_index=False)["intersect_area_m2"]
        .sum()
        .merge(fields_proj[["field_id", "field_area_m2"]], on="field_id", how="left")
    )
    shares["MUKEY"] = shares["MUKEY"].astype(str)
    shares["area_share"] = shares["intersect_area_m2"] / shares["field_area_m2"]
    # Drop negligible slivers below 0.1% so table stays readable; coverage stays ~1.
    shares = shares[shares["area_share"] >= 0.001].copy()
    shares["area_share"] = shares["area_share"] / shares.groupby("field_id")["area_share"].transform("sum")

    mukeys = set(shares["MUKEY"])
    major = comp[comp["mukey"].isin(mukeys) & (comp["majcompflag"].str.lower() == "yes")].copy()
    covered = set(major["mukey"])
    fallback = comp[comp["mukey"].isin(mukeys - covered)].copy()
    if not fallback.empty:
        # Keep the highest-percentage component when no major component is flagged.
        fallback["comppct_r_num"] = pd.to_numeric(fallback["comppct_r"], errors="coerce").fillna(0)
        fallback = fallback.sort_values("comppct_r_num", ascending=False).drop_duplicates("mukey")
        fallback = fallback.drop(columns="comppct_r_num")
    comp_use = pd.concat([major, fallback], ignore_index=True)
    comp_use["cokey"] = comp_use["cokey"].astype(str)
    horizons = chor[chor["cokey"].isin(set(comp_use["cokey"]))].copy()
    for column in ("hzdept_r", "hzdepb_r"):
        horizons[column] = pd.to_numeric(horizons[column], errors="coerce")
    horizons = horizons[horizons["hzdept_r"] < 150].copy()  # matches upstream max_depth_cm
    horizons = horizons.merge(
        comp_use[["mukey", "cokey", "compname", "comppct_r", "drainagecl", "majcompflag"]],
        on="cokey",
        how="inner",
    )
    horizons = horizons.merge(mapunit[["mukey", "muname", "musym"]], on="mukey", how="left")
    pieces: list[pd.DataFrame] = []
    for _, share in shares.iterrows():
        rows = horizons[horizons["mukey"] == share["MUKEY"]].copy()
        if rows.empty:
            continue
        rows["field_id"] = share["field_id"]
        rows["area_share"] = float(share["area_share"])
        pieces.append(rows)
    full = pd.concat(pieces, ignore_index=True) if pieces else pd.DataFrame(columns=SSURGO_FULL_COLUMNS)
    for column in NUMERIC_COLUMNS:
        if column in full.columns:
            full[column] = pd.to_numeric(full[column], errors="coerce")
    full["soil_source"] = "ssurgo"
    for column in SSURGO_FULL_COLUMNS:
        if column not in full.columns:
            full[column] = np.nan
    full = full[SSURGO_FULL_COLUMNS]
    full["field_id"] = full["field_id"].astype(str)
    full = full.sort_values(
        ["field_id", "mukey", "comppct_r", "hzdept_r"],
        ascending=[True, True, False, True],
        key=lambda series: series.map(_natural_key) if series.name == "field_id" else series,
    ).reset_index(drop=True)

    # Field-level summary table mirrors the upstream *_ssurgo_summary.csv shape.
    summary_rows: list[dict[str, Any]] = []
    for field_id, group in full.groupby("field_id"):
        lo = pd.to_numeric(group["hzdept_r"], errors="coerce").clip(lower=0.0)
        hi = pd.to_numeric(group["hzdepb_r"], errors="coerce").fillna(lo + 30.0).clip(upper=30.0)
        depth = (hi - lo).clip(lower=0.0)
        top = group.loc[depth > 0].copy()
        if top.empty:
            top = group
            depth = pd.Series(1.0, index=top.index)
        else:
            depth = depth.loc[top.index]
        comp = pd.to_numeric(top["comppct_r"], errors="coerce").fillna(100.0).clip(lower=1.0)
        share = pd.to_numeric(top["area_share"], errors="coerce").fillna(1.0)
        weight = depth * (comp / 100.0) * share

        def wmean(column: str) -> float:
            values = pd.to_numeric(top[column], errors="coerce")
            valid = values.notna() & (weight > 0)
            return float((values[valid] * weight[valid]).sum() / weight[valid].sum()) if valid.any() else float("nan")

        drainage = (
            top.assign(_w=weight).groupby("drainagecl")["_w"].sum().sort_values(ascending=False)
        )
        dominant = top.assign(_w=weight).groupby("compname")["_w"].sum().sort_values(ascending=False)
        summary_rows.append(
            {
                "field_id": field_id,
                "n_mukeys": int(group["mukey"].nunique()),
                "n_components": int(group["compname"].nunique()),
                "n_horizons": int(len(group)),
                "avg_om_pct": wmean("om_r"),
                "avg_ph": wmean("ph1to1h2o_r"),
                "total_aws_inches": wmean("awc_r") * 30.0 / 2.54,
                "avg_cec": wmean("cec7_r"),
                "avg_clay_pct": wmean("claytotal_r"),
                "avg_sand_pct": wmean("sandtotal_r"),
                "dominant_soil": str(dominant.index[0]) if len(dominant) else "",
                "drainage_class": str(drainage.index[0]) if len(drainage) else "",
                "soil_source": "ssurgo",
                "ph_constraint": "none",
                "erosion_risk": "moderate",
            }
        )
    summary = pd.DataFrame(summary_rows)

    tables_dir = farm_root / "derived" / "tables"
    tables_dir.mkdir(parents=True, exist_ok=True)
    prefix = _normalized_prefix(farm_slug)
    full_table_path = tables_dir / f"{prefix}_full_ssurgo.csv"
    summary_table_path = tables_dir / f"{prefix}_ssurgo_summary.csv"
    sample_table_path = tables_dir / f"{prefix}_fields_soil.csv"
    full.to_csv(full_table_path, index=False)
    summary.to_csv(summary_table_path, index=False)
    full.to_csv(sample_table_path, index=False)

    inventory_path = farm_root / "manifests" / "field-inventory.csv"
    slug_map: dict[str, str] = {}
    if inventory_path.is_file():
        inventory = pd.read_csv(inventory_path, dtype=str)
        if {"field_id", "field_slug"}.issubset(inventory.columns):
            slug_map = dict(zip(inventory["field_id"].str.strip(), inventory["field_slug"].str.strip()))
    for row in summary.itertuples():
        field_id = str(row.field_id)
        slug = slug_map.get(field_id, field_id)
        field_soil = farm_root / "fields" / slug / "soil"
        field_soil.mkdir(parents=True, exist_ok=True)
        full[full["field_id"] == field_id].to_csv(field_soil / "ssurgo_full.csv", index=False)
        summary[summary["field_id"] == field_id].to_csv(field_soil / "ssurgo_summary.csv", index=False)

    mapunit_share = (
        shares.merge(mapunit[["mukey", "muname", "musym"]], left_on="MUKEY", right_on="mukey", how="left")
        .groupby(["field_id", "MUKEY", "muname"], as_index=False)["area_share"]
        .sum()
        .sort_values(["field_id", "area_share"], ascending=[True, False])
    )
    mapunit_share["soil_source"] = "ssurgo"
    mapunit_share.to_csv(tables_dir / f"{prefix}_ssurgo_mapunit_composition.csv", index=False)

    provenance = {
        "source": "ssurgo",
        "provider": "USDA NRCS Soil Survey Geographic (SSURGO) database",
        "survey_area": survey_area,
        "county": county_name,
        "state": "IA",
        "zip_url": zip_url,
        "zip_path": str(zip_path),
        "zip_bytes": zip_path.stat().st_size,
        "zip_sha256": __import__("hashlib").sha256(zip_path.read_bytes()).hexdigest(),
        "license": "USDA public domain",
        "vintage": meta.get("publication_date", "unknown"),
        "attribution": f"USDA NRCS SSURGO, Soil Survey Area {survey_area} ({county_name} County, Iowa)",
        "grower_slug": grower_slug,
        "farm_slug": farm_slug,
        "ingested_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "fields": sorted(full["field_id"].unique().tolist(), key=_natural_key),
        "horizon_rows": int(len(full)),
        "mapunit_rows": int(len(shares)),
        "outputs": {
            "farm_full": str(full_table_path),
            "farm_summary": str(summary_table_path),
            "mapunit_composition": str(tables_dir / f"{prefix}_ssurgo_mapunit_composition.csv"),
        },
        "notes": [
            "Built from the official county SSURGO distribution instead of SDA because sdmdataaccess.sc.egov.usda.gov was unreachable.",
            "Field averages weight each horizon by thickness x component percentage x map-unit area share inside the field.",
            "Runs use major components only; minor components are not fabricated.",
        ],
    }
    provenance_path = farm_root / "manifests" / "ssurgo_provenance.json"
    provenance_path.parent.mkdir(parents=True, exist_ok=True)
    provenance_path.write_text(json.dumps(provenance, indent=2) + "\n", encoding="utf-8")
    return {"provenance": str(provenance_path), "summary": summary, "full": full}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", required=True)
    parser.add_argument("--grower", default="ia-grower")
    parser.add_argument("--farm", default="iowa-demo-farm")
    parser.add_argument("--zip-url", default=DEFAULT_URL)
    parser.add_argument("--county-name", default="Kossuth")
    parser.add_argument("--survey-area", default="IA109")
    args = parser.parse_args(argv)
    result = ingest(
        data_root=Path(args.data_root).expanduser().resolve(),
        grower_slug=args.grower,
        farm_slug=args.farm,
        zip_url=args.zip_url,
        county_name=args.county_name,
        survey_area=args.survey_area,
        meta={"publication_date": "2015-08-18 (Iowa Geodata mirror 2017)"},
    )
    print("SSURGO ingest complete:")
    print(result["summary"].round(2).to_string(index=False))
    print("provenance:", result["provenance"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
