#!/usr/bin/env python3
"""Run the field-season storyline subskill from a checkout without installing it.

Example:
    python my-farm-advisor/eda/field-season-storyline/run_field_season_storyline.py \
        --grower ia-grower --farm iowa-demo-farm --field ia-r3 --dry-run
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from field_season.cli import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
