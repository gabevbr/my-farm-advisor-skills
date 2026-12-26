"""Friendly grower/farm label tests.

Run directly or under pytest:

    python my-farm-advisor/eda/grower-intelligence-dashboard/src/grower_dashboard/tests/test_naming.py
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PACKAGE))

from grower_dashboard import naming  # noqa: E402


def test_prettify_slugs() -> None:
    assert naming.prettify_slug("ia-grower") == "Iowa Grower"
    assert naming.prettify_slug("il-grower") == "Illinois Grower"
    assert naming.prettify_slug("ne-grower") == "Nebraska Grower"
    assert naming.prettify_slug("iowa-demo-farm") == "Iowa Demo Farm"
    assert naming.prettify_slug("illinois_demo_farm") == "Illinois Demo Farm"


def test_display_names_prefer_runtime_metadata_and_replace_generic() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        grower_dir = root / "growers" / "ia-grower"
        farm_dir = grower_dir / "farms" / "iowa-demo-farm"
        farm_dir.mkdir(parents=True)
        (grower_dir / "grower.json").write_text(
            json.dumps({"display_name": "Iowa Grower"}), encoding="utf-8"
        )
        (farm_dir / "farm.json").write_text(
            json.dumps({"display_name": "Kossuth County Demo Farm"}), encoding="utf-8"
        )
        other_farm = grower_dir / "farms" / "illinois-demo-farm"
        other_farm.mkdir(parents=True)
        (other_farm / "farm.json").write_text(
            json.dumps({"display_name": "Default Farm"}), encoding="utf-8"
        )
        assert naming.grower_labels(root, ["ia-grower"]) == {"ia-grower": "Iowa Grower"}
        labels = naming.farm_labels(
            root, "ia-grower", ["iowa-demo-farm", "illinois-demo-farm", "missing-farm"]
        )
        assert labels == {
            "iowa-demo-farm": "Kossuth County Demo Farm",
            "illinois-demo-farm": "Illinois Demo Farm",
            "missing-farm": "Missing Farm",
        }


def test_missing_or_malformed_metadata_falls_back_to_slug() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        bad = root / "growers" / "ne-grower" / "grower.json"
        bad.parent.mkdir(parents=True)
        bad.write_text("{not json", encoding="utf-8")
        assert naming.grower_labels(root, ["ne-grower"]) == {"ne-grower": "Nebraska Grower"}
        assert naming.farm_labels(root, "ne-grower", ["nebraska-demo-farm"]) == {
            "nebraska-demo-farm": "Nebraska Demo Farm"
        }


if __name__ == "__main__":
    test_prettify_slugs()
    test_display_names_prefer_runtime_metadata_and_replace_generic()
    test_missing_or_malformed_metadata_falls_back_to_slug()
    print("naming tests passed")
