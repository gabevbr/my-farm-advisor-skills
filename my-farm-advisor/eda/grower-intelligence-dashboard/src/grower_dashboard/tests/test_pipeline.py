"""Offline end-to-end pipeline tests over a small synthetic runtime fixture.

Covers SSURGO-only, SoilGrids-only fallback, and mixed per-field source cases.
Run directly or under pytest:

    python my-farm-advisor/eda/grower-intelligence-dashboard/src/grower_dashboard/tests/test_pipeline.py
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
from rasterio.transform import from_bounds
from shapely.geometry import box

PACKAGE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PACKAGE))

from grower_dashboard.loaders import load_grower  # noqa: E402
from grower_dashboard.pipeline import assemble_dashboard, write_dashboard  # noqa: E402

GROWER = "test-grower"
FARM = "test-farm"


def _write_weather(path: Path, fields: list[str]) -> None:
    dates = pd.date_range("2022-01-01", "2023-12-31", freq="D")
    rows = []
    for field_id in fields:
        for date in dates:
            tmax = 33.0 if (date.month == 7 and date.day <= 20) else 28.0
            precip = 2.0 if date.year == 2023 else 1.5
            rows.append(
                {
                    "field_id": field_id,
                    "date": date.strftime("%Y-%m-%d"),
                    "T2M_MAX": tmax,
                    "T2M_MIN": 12.0,
                    "PRECTOTCORR": precip,
                }
            )
    pd.DataFrame(rows).to_csv(path, index=False)


def _write_cdl(tables: Path, prefix: str, fields: list[str]) -> None:
    for year, crops in ((2022, {"f1": "Corn", "f2": "Soybeans"}), (2023, {"f1": "Soybeans", "f2": "Corn"})):
        rows = [
            {"field_id": field_id, "year": year, "crop_name": crops[field_id], "pct": 99.5}
            for field_id in fields
        ]
        pd.DataFrame(rows).to_csv(tables / f"{prefix}_{year}_cdl.csv", index=False)


def _write_soil_ssurgo(tables: Path, prefix: str, fields: list[str]) -> None:
    rows = []
    for field_id in fields:
        for mukey, share, om in (("1", 0.75, 5.0), ("2", 0.25, 2.0)):
            for top, bottom, om_value in ((0, 20, om), (20, 40, om * 0.5)):
                rows.append(
                    {
                        "field_id": field_id,
                        "mukey": mukey,
                        "muname": f"Test loam {mukey}",
                        "compname": f"Soil {mukey}",
                        "comppct_r": 100,
                        "drainagecl": "Moderately well drained",
                        "majcompflag": "Yes",
                        "cokey": f"{field_id}-{mukey}",
                        "chkey": f"{field_id}-{mukey}-{top}",
                        "hzdept_r": top,
                        "hzdepb_r": bottom,
                        "om_r": om_value,
                        "ph1to1h2o_r": 6.5,
                        "awc_r": 0.20,
                        "claytotal_r": 30.0,
                        "sandtotal_r": 30.0,
                        "silttotal_r": 40.0,
                        "dbthirdbar_r": 1.3,
                        "cec7_r": 25.0,
                        "kwfact": 0.3,
                        "area_share": share,
                        "soil_source": "ssurgo",
                    }
                )
    pd.DataFrame(rows).to_csv(tables / f"{prefix}_full_ssurgo.csv", index=False)


def _write_soilgrids(root: Path, fields: list[str]) -> None:
    rows = []
    for field_id in fields:
        for band, unit, values in (
            ("soc", "hg/cdm3", (25.0, 20.0, 15.0)),
            ("phh2o", "pH (H2O)", (6.5, 6.6, 6.7)),
            ("cec", "cmol(+)/kg", (25.0, 25.0, 25.0)),
            ("clay", "%", (30.0, 30.0, 30.0)),
            ("sand", "%", (30.0, 30.0, 30.0)),
            ("silt", "%", (40.0, 40.0, 40.0)),
            ("bdod", "Mg/m3", (1.4, 1.4, 1.4)),
            ("nitrogen", "g/kg", (2.5, 2.0, 1.5)),
        ):
            for depth, value in zip(("0-5cm", "5-15cm", "15-30cm"), values):
                rows.append(
                    {
                        "field_id": field_id,
                        "field_slug": field_id,
                        "band": band,
                        "depth": depth,
                        "unit": unit,
                        "scale": 0.1,
                        "mean": value,
                        "min": value,
                        "max": value,
                        "stdev": 0.0,
                        "n_pixels": 4,
                    }
                )
    path = root / "shared" / "soilgrids" / "tables" / "soilgrids_field_stats.parquet"
    path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_parquet(path, index=False)


def _write_sentinel(root: Path, farm_dir: Path, field_id: str, geometry, peak: float) -> None:
    minx, miny, maxx, maxy = geometry.bounds
    sentinel_dir = farm_dir / "fields" / field_id / "satellite" / "sentinel"
    scenes = []
    for date, value in (("2023-07-15", peak - 0.03), ("2023-08-15", peak)):
        year = date[:4]
        tif = sentinel_dir / year / f"scene_{date}_ndvi.tif"
        tif.parent.mkdir(parents=True, exist_ok=True)
        array = np.full((20, 20), value, dtype="float32")
        with rasterio.open(
            tif,
            "w",
            driver="GTiff",
            height=20,
            width=20,
            count=1,
            dtype="float32",
            crs="EPSG:4326",
            transform=from_bounds(minx, miny, maxx, maxy, 20, 20),
            nodata=-9999.0,
        ) as dst:
            dst.write(array, 1)
        scenes.append(
            {
                "scene_id": f"scene_{date}",
                "scene_date": date,
                "cloud_cover": 5.0,
                "status": "complete",
                "ndvi_tif": str(tif.relative_to(root)),
            }
        )
    manifest = {
        "dataset_name": "sentinel",
        "field_id": field_id,
        "field_slug": field_id,
        "grower_slug": GROWER,
        "farm_slug": FARM,
        "years": [{"year": 2023, "status": "complete", "scene_count": len(scenes), "scenes": scenes}],
    }
    manifest_path = sentinel_dir / "manifest.json"
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")


def build_runtime(tmp: str, soil_mode: str) -> Path:
    """Create a minimal runtime; soil_mode is 'both', 'ssurgo', 'soilgrids', or 'mixed'."""
    root = Path(tmp) / "data-pipeline"
    grower_dir = root / "growers" / GROWER
    farm_dir = grower_dir / "farms" / FARM
    for directory in (
        farm_dir / "boundary",
        farm_dir / "derived" / "tables",
        farm_dir / "manifests",
        grower_dir,
    ):
        directory.mkdir(parents=True, exist_ok=True)
    (grower_dir / "grower.json").write_text(json.dumps({"display_name": "Test Grower"}), encoding="utf-8")
    (farm_dir / "farm.json").write_text(json.dumps({"display_name": "Test Farm"}), encoding="utf-8")

    geometries = {
        "f1": box(-94.10, 43.20, -94.09, 43.21),
        "f2": box(-94.05, 43.20, -94.04, 43.21),
    }
    boundaries = gpd.GeoDataFrame(
        [
            {
                "field_id": field_id,
                "area_ha_est": 100.0,
                "area_acres": 247.1,
                "crop": "Soybeans" if field_id == "f1" else "Corn",
                "county": "Test",
                "state": "IA",
                "geometry": geom,
            }
            for field_id, geom in geometries.items()
        ],
        crs="EPSG:4326",
    )
    boundaries.to_file(farm_dir / "boundary" / "field_boundaries.geojson", driver="GeoJSON")
    pd.DataFrame({"field_id": ["f1", "f2"], "field_slug": ["f1", "f2"]}).to_csv(
        farm_dir / "manifests" / "field-inventory.csv", index=False
    )

    tables = farm_dir / "derived" / "tables"
    prefix = "test"
    _write_weather(tables / f"{prefix}_weather_2022_2023.csv", ["f1", "f2"])
    _write_cdl(tables, prefix, ["f1", "f2"])
    if soil_mode in ("both", "ssurgo"):
        _write_soil_ssurgo(tables, prefix, ["f1", "f2"])
    elif soil_mode == "mixed":
        _write_soil_ssurgo(tables, prefix, ["f1"])
    if soil_mode in ("both", "mixed", "soilgrids"):
        _write_soilgrids(root, ["f1", "f2"])

    _write_sentinel(root, farm_dir, "f1", geometries["f1"], peak=0.90)
    _write_sentinel(root, farm_dir, "f2", geometries["f2"], peak=0.80)
    return root


def test_both_sources_uses_ssurgo_primary_and_soilgrids_crosscheck() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = build_runtime(tmp, "both")
        grower = load_grower(root, GROWER)
        dataset = assemble_dashboard(grower, reference_year=2023, compute_pixels=True)
        assert len(dataset.fields) == 2
        assert set(dataset.fields["soil_source"]) == {"ssurgo"}
        assert dataset.fields["soil_ssurgo_health_score"].notna().all()
        assert dataset.fields["soil_soilgrids_health_score"].notna().all()
        assert dataset.fields["soil_health_score"].notna().all()
        assert len(dataset.soil_comparison) == 2
        assert dataset.coverage["fields_with_ssurgo"] == 2
        assert dataset.coverage["fields_with_soilgrids"] == 2
        assert dataset.coverage["soil_fallback_fields"] == []
        # NDVI peak comes from the raster sampled inside the boundary.
        f1 = dataset.fields[dataset.fields["field_id"] == "f1"].iloc[0]
        f2 = dataset.fields[dataset.fields["field_id"] == "f2"].iloc[0]
        assert np.isclose(f1["ndvi_peak"], 0.90, atol=1e-5)
        assert np.isclose(f2["ndvi_peak"], 0.80, atol=1e-5)
        assert f1["scouting_priority_score"] < 100.0
        assert dataset.summary["weather_shared_across_fields"] is True


def test_ssurgo_only_scores_without_soilgrids() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = build_runtime(tmp, "ssurgo")
        dataset = assemble_dashboard(load_grower(root, GROWER), reference_year=2023, compute_pixels=False)
        assert set(dataset.fields["soil_source"]) == {"ssurgo"}
        assert dataset.fields["soil_health_score"].notna().all()
        assert dataset.fields["soil_soilgrids_health_score"].isna().all()
        assert dataset.coverage["fields_with_soilgrids"] == 0
        assert dataset.fields["soil_source_label"].str.contains("SSURGO").all()


def test_soilgrids_fallback_when_ssurgo_missing() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = build_runtime(tmp, "soilgrids")
        dataset = assemble_dashboard(load_grower(root, GROWER), reference_year=2023, compute_pixels=False)
        assert set(dataset.fields["soil_source"]) == {"soilgrids_250m"}
        assert dataset.fields["soil_is_fallback"].all()
        assert dataset.fields["soil_health_score"].notna().all()
        assert dataset.fields["soil_ssurgo_health_score"].isna().all()
        assert dataset.fields["soil_sub_drainage"].isna().all()
        assert dataset.fields["soil_sub_awc"].isna().all()
        assert any("SoilGrids 250 m fallback" in warning for warning in dataset.warnings)
        assert dataset.coverage["soil_fallback_fields"] == ["f1", "f2"]
        assert dataset.fields["soil_source_label"].str.contains("fallback").all()


def test_mixed_sources_use_per_field_primary_and_fallback() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = build_runtime(tmp, "mixed")
        dataset = assemble_dashboard(load_grower(root, GROWER), reference_year=2023, compute_pixels=False)
        sources = dict(zip(dataset.fields["field_id"], dataset.fields["soil_source"]))
        assert sources == {"f1": "ssurgo", "f2": "soilgrids_250m"}
        assert dataset.coverage["fields_with_ssurgo"] == 1
        assert dataset.coverage["fields_with_soilgrids"] == 2
        assert dataset.coverage["soil_fallback_fields"] == ["f2"]
        assert dataset.summary["soil_sources"] == {"ssurgo": 1, "soilgrids_250m": 1}
        f2 = dataset.fields[dataset.fields["field_id"] == "f2"].iloc[0]
        assert bool(f2["soil_is_fallback"]) is True


def test_write_dashboard_writes_tables_boundaries_and_manifest() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = build_runtime(tmp, "mixed")
        dataset = assemble_dashboard(load_grower(root, GROWER), reference_year=2023, compute_pixels=False)
        written = write_dashboard(dataset, settings={"test": True})
        names = set(written)
        assert {
            "field_intelligence.csv",
            "field_year_metrics.csv",
            "soil_source_comparison.csv",
            "ndvi_scenes.csv",
            "weather_daily.csv",
            "crop_history.csv",
            "field_boundaries.geojson",
            "grower_summary.json",
            "manifest.json",
        }.issubset(names)
        manifest = json.loads(written["manifest.json"].read_text(encoding="utf-8"))
        assert manifest["grower_slug"] == GROWER
        assert manifest["coverage"]["fields_with_ssurgo"] == 1
        assert manifest["outputs"]
        assert manifest["inputs"]


if __name__ == "__main__":
    for name, value in sorted(globals().items()):
        if name.startswith("test_") and callable(value):
            value()
    print("ok: pipeline")
