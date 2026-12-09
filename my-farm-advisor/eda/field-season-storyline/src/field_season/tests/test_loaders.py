"""Loader tests against a tiny synthetic runtime (no network, writes to tmp_path).

Run directly or under pytest:

    python my-farm-advisor/eda/field-season-storyline/src/field_season/tests/test_loaders.py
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
from rasterio.transform import from_origin
from shapely.geometry import box

PACKAGE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PACKAGE))

from field_season.loaders import (  # noqa: E402
    LoadError,
    available_years,
    load_field_year,
    resolve_data_root,
)

FIELD = "ia-r3"
GEOJSON = {
    "type": "FeatureCollection",
    "features": [
        {
            "type": "Feature",
            "properties": {"field_id": FIELD, "area_ha_est": 12.5, "county": "Kossuth"},
            "geometry": box(-94.01, 43.00, -94.00, 43.01).__geo_interface__,
        }
    ],
}


def _build_runtime(root: Path) -> Path:
    farm = root / "growers" / "g" / "farms" / "f"
    (farm / "boundary").mkdir(parents=True)
    (farm / "derived" / "tables").mkdir(parents=True)
    (farm / "fields" / FIELD / "satellite" / "sentinel").mkdir(parents=True)

    gpd.GeoDataFrame.from_features(GEOJSON["features"], crs="EPSG:4326").to_file(
        farm / "boundary" / "field_boundaries.geojson", driver="GeoJSON"
    )

    dates = pd.date_range("2021-01-01", "2023-12-31", freq="D")
    weather = pd.DataFrame(
        {
            "field_id": FIELD,
            "date": dates,
            "T2M": 15.0,
            "T2M_MAX": 24.0,
            "T2M_MIN": 12.0,
            "PRECTOTCORR": 0.0,
        }
    )
    weather.to_csv(farm / "derived" / "tables" / "farm_weather_2021_2025.csv", index=False)

    cdl = pd.DataFrame(
        [
            {"field_id": FIELD, "year": 2022, "crop_code": 1, "crop_name": "Corn", "pct": 98.0},
            {"field_id": FIELD, "year": 2022, "crop_code": 5, "crop_name": "Soybeans", "pct": 2.0},
        ]
    )
    cdl.to_csv(farm / "derived" / "tables" / "farm_2022_cdl.csv", index=False)

    ndvi_rel = f"growers/g/farms/f/fields/{FIELD}/satellite/sentinel/2022/20220720_ndvi.tif"
    ndvi_path = root / ndvi_rel
    ndvi_path.parent.mkdir(parents=True, exist_ok=True)
    profile = {
        "driver": "GTiff",
        "height": 10,
        "width": 10,
        "count": 1,
        "dtype": "float32",
        "crs": "EPSG:4326",
        "transform": from_origin(-94.01, 43.01, 0.001, 0.001),
        "nodata": np.nan,
    }
    with rasterio.open(ndvi_path, "w", **profile) as dst:
        dst.write(np.full((10, 10), 0.5, dtype="float32"), 1)

    manifest = {
        "years": [
            {
                "year": 2022,
                "scenes": [
                    {
                        "scene_id": "S2_TEST",
                        "scene_date": "2022-07-20",
                        "ndvi_tif": ndvi_rel,
                        "boa_add_offset": -1000.0,
                    }
                ],
            }
        ]
    }
    (farm / "fields" / FIELD / "satellite" / "sentinel" / "manifest.json").write_text(
        json.dumps(manifest), encoding="utf-8"
    )
    return root


def _run() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = _build_runtime(Path(tmp))

        assert resolve_data_root(root) == root

        # A runtime that only has data-pipeline/growers is still recognised.
        nested_root = Path(tmp) / "nested"
        nested = nested_root / "data-pipeline"
        (nested / "growers").mkdir(parents=True)
        assert resolve_data_root(nested_root) == nested

        years = available_years(root / "growers" / "g" / "farms" / "f", FIELD)
        assert years == [2022], years

        field_year = load_field_year(root, "g", "f", FIELD, 2022)
        assert field_year.crop == "Corn"
        assert field_year.crop_pct == 98.0
        assert field_year.area_ha == 12.5
        assert len(field_year.weather) == 365
        assert len(field_year.ndvi) == 1
        assert abs(float(field_year.ndvi["mean"].iloc[0]) - 0.5) < 1e-6
        assert abs(float(field_year.ndvi["valid_share"].iloc[0]) - 1.0) < 1e-6
        assert "weather" in field_year.inputs and "cdl" in field_year.inputs

        try:
            load_field_year(root, "g", "f", FIELD, 2030)
        except LoadError as error:
            assert "2030" in str(error)
        else:
            raise AssertionError("a year with no weather rows must raise LoadError")


if __name__ == "__main__":
    _run()
    print("ok: loaders")
