"""Regression test for the Sentinel-2 BOA offset in NDVI.

Bug: ``compute_sentinel_ndvi`` divided raw L2A DNs. ESA processing baseline
04.00 (live 2022-01-25) added ``BOA_ADD_OFFSET = -1000`` to every reflectance
band, so every 2022+ scene produced NDVI compressed by ~0.2 while 2021 scenes
stayed correct. In a multi-year series that reads as crop stress in the newer
years, which is an artifact, not agronomy. Observed on ia-r3: corn 2022-07-20
read 0.610 raw vs 0.828 corrected; soybean 2023-08-22 read 0.588 vs 0.831.

The offset is applied from ``s2:processing_baseline`` (the STAC items expose no
offset field) and is also stamped on the clipped band so a stored clip can be
recomputed without the item.

Run directly or under pytest (no network, no fixtures on disk):

    python data-pipeline/src/scripts/tests/test_sentinel_ndvi_offset.py
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

import numpy as np
import rasterio

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(SCRIPTS / "lib"))

from satellite_imagery import (  # noqa: E402
    SENTINEL_BOA_OFFSET,
    compute_sentinel_ndvi,
    sentinel_boa_offset,
)

PROFILE = {
    "driver": "GTiff",
    "height": 4,
    "width": 4,
    "count": 1,
    "dtype": "uint16",
    "crs": "EPSG:32615",
    "transform": rasterio.transform.from_origin(500000, 4800000, 10, 10),
    "nodata": 0,
}


def _write(path: Path, array: np.ndarray, *, tags: dict[str, str] | None = None) -> Path:
    profile = {**PROFILE, "height": array.shape[0], "width": array.shape[1]}
    with rasterio.open(path, "w", **profile) as dst:
        dst.write(array.astype("uint16"), 1)
        if tags:
            dst.update_tags(**tags)
    return path


def _ndvi(red: np.ndarray, nir: np.ndarray, *, boa_offset: float | None) -> np.ndarray:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        red_path = _write(root / "red.tif", red)
        nir_path = _write(root / "nir.tif", nir)
        out = compute_sentinel_ndvi(red_path, nir_path, None, root / "ndvi.tif", boa_offset=boa_offset)
        with rasterio.open(out) as src:
            return src.read(1)


def test_offset_reproduces_pre_2022_ndvi() -> None:
    raw_red = np.full((4, 4), 700, dtype=np.uint16)
    raw_nir = np.full((4, 4), 4000, dtype=np.uint16)
    shifted_red = raw_red + 1000
    shifted_nir = raw_nir + 1000

    legacy = _ndvi(raw_red, raw_nir, boa_offset=0.0)
    corrected = _ndvi(shifted_red, shifted_nir, boa_offset=SENTINEL_BOA_OFFSET)
    uncorrected = _ndvi(shifted_red, shifted_nir, boa_offset=0.0)

    assert np.allclose(legacy, corrected, atol=1e-6), "offset must restore the legacy NDVI"
    # The regression this guards against: ignoring the offset compresses NDVI.
    assert legacy.mean() - uncorrected.mean() > 0.15


def test_offset_is_read_from_band_tag() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        red = _write(
            root / "red.tif",
            np.full((4, 4), 1700, dtype=np.uint16),
            tags={"BOA_ADD_OFFSET": "-1000.0", "PROCESSING_BASELINE": "05.1"},
        )
        nir = _write(
            root / "nir.tif",
            np.full((4, 4), 5000, dtype=np.uint16),
            tags={"BOA_ADD_OFFSET": "-1000.0", "PROCESSING_BASELINE": "05.1"},
        )
        out = compute_sentinel_ndvi(red, nir, None, root / "ndvi.tif")
        with rasterio.open(out) as src:
            ndvi = src.read(1)
        # (4000-700)/(4000+700) = 0.7021
        assert np.allclose(ndvi, 0.7021, atol=1e-3)


def test_fill_pixels_never_become_valid_reflectance() -> None:
    red = np.array([[1700, 0], [1700, 0]], dtype=np.uint16)
    nir = np.array([[5000, 0], [5000, 0]], dtype=np.uint16)
    ndvi = _ndvi(red, nir, boa_offset=SENTINEL_BOA_OFFSET)
    assert np.isfinite(ndvi[0, 0])
    assert np.isnan(ndvi[0, 1]) and np.isnan(ndvi[1, 1]), "DN 0 is fill, not -1000 reflectance"


def test_baseline_parsing() -> None:
    def feature(value: str | None) -> dict:
        props = {} if value is None else {"s2:processing_baseline": value}
        return {"id": "x", "properties": props}

    assert sentinel_boa_offset(feature("02.12")) == 0.0
    assert sentinel_boa_offset(feature("04.00")) == SENTINEL_BOA_OFFSET
    assert sentinel_boa_offset(feature("05.10")) == SENTINEL_BOA_OFFSET
    assert sentinel_boa_offset(feature(None)) == 0.0
    assert sentinel_boa_offset({"id": "x", "properties": {"s2:processing_baseline": "n/a"}}) == 0.0


if __name__ == "__main__":
    test_offset_reproduces_pre_2022_ndvi()
    test_offset_is_read_from_band_tag()
    test_fill_pixels_never_become_valid_reflectance()
    test_baseline_parsing()
    print("ok: sentinel NDVI offset")
