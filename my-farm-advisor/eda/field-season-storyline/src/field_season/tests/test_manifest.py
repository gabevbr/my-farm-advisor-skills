"""Manifest tests: hashing, thresholds, and per-year scene inventory.

Run directly or under pytest (no network, writes to tmp_path):

    python my-farm-advisor/eda/field-season-storyline/src/field_season/tests/test_manifest.py
"""

from __future__ import annotations

import hashlib
import json
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

import pandas as pd

PACKAGE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PACKAGE))

from field_season.events import Event  # noqa: E402
from field_season.manifest import build_manifest, thresholds, write_manifest  # noqa: E402


def _record(inputs: dict[str, str]) -> SimpleNamespace:
    ndvi = pd.DataFrame([{"date": pd.Timestamp("2022-07-20"), "mean": 0.85, "valid_share": 1.0}])
    field_year = SimpleNamespace(
        field_id="ia-r3",
        year=2022,
        crop="Corn",
        crop_pct=98.4,
        area_ha=267.9,
        weather=pd.DataFrame({"date": pd.date_range("2022-01-01", periods=365)}),
        ndvi=ndvi,
        inputs=inputs,
        warnings=["2022: one scene under 50 % valid pixels"],
    )
    observations = [
        SimpleNamespace(
            date=pd.Timestamp("2022-07-20"),
            mean=0.85,
            valid_share=1.0,
            scene_id="S2_TEST",
        )
    ]
    metrics = SimpleNamespace(
        precip_mm=455.0,
        gdd_c=1788.0,
        heat_days=36,
        heavy_rain_days=2,
        extreme_rain_days=0,
        wet_days=64,
        max_tmax_c=39.0,
        min_tmin_c=-7.0,
        days=214,
        gdd_half_date=pd.Timestamp("2022-07-22"),
        first_autumn_frost=None,
    )
    events = [
        Event(
            kind="heavy_rain",
            start=pd.Timestamp("2022-08-06"),
            end=pd.Timestamp("2022-08-06"),
            value=34.0,
            panel=2,
            label="34 mm",
            detail="heavy rain 34 mm on Aug 06",
        )
    ]

    def metrics_dict() -> dict:
        return {
            "precip_mm": metrics.precip_mm,
            "gdd_c": metrics.gdd_c,
            "heat_days": metrics.heat_days,
            "heavy_rain_days": metrics.heavy_rain_days,
            "extreme_rain_days": metrics.extreme_rain_days,
            "wet_days": metrics.wet_days,
            "max_tmax_c": metrics.max_tmax_c,
            "min_tmin_c": metrics.min_tmin_c,
            "season_days": metrics.days,
            "gdd_half_date": metrics.gdd_half_date.date().isoformat(),
            "first_autumn_frost": None,
        }

    return SimpleNamespace(
        field_year=field_year,
        observations=observations,
        events=events,
        metrics_dict=metrics_dict,
    )


def _run() -> None:
    assert thresholds()["gdd_base_c"] == 10.0
    assert thresholds()["gdd_cap_c"] == 30.0
    assert thresholds()["season_start"] == "04-01"
    assert thresholds()["season_end"] == "10-31"
    assert thresholds()["ndvi_max_gap_days"] == 35

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        weather = root / "tables" / "weather.csv"
        weather.parent.mkdir(parents=True)
        weather.write_text("date,T2M_MAX\n2022-07-20,30\n", encoding="utf-8")
        expected = hashlib.sha256(weather.read_bytes()).hexdigest()

        payload = build_manifest(
            run_id="test",
            data_root=root,
            data_root_input="TEST",
            field_years=[_record({"weather": str(weather)})],
            output_dir=root / "out",
            figures=[root / "out" / "figures" / "a.png"],
            tables=[root / "out" / "tables" / "b.csv"],
            warnings=["2022: one scene under 50 % valid pixels"],
        )

        assert payload["field_years"][0]["crop"] == "Corn"
        assert payload["field_years"][0]["metrics"]["gdd_c"] == 1788.0
        assert payload["field_years"][0]["events"][0]["kind"] == "heavy_rain"
        assert payload["field_years"][0]["ndvi_scenes"][0]["scene_id"] == "S2_TEST"
        assert payload["inputs"]["tables/weather.csv"]["sha256"] == expected
        assert payload["outputs"]["figures"] == ["a.png"]
        assert payload["thresholds"]["heavy_rain_mm"] == 25.0

        path = write_manifest(root / "out" / "manifest.json", payload)
        reloaded = json.loads(path.read_text(encoding="utf-8"))
        assert reloaded["run_id"] == "test"
        assert reloaded["warnings"], "warnings must survive the round trip"


if __name__ == "__main__":
    _run()
    print("ok: manifest")
