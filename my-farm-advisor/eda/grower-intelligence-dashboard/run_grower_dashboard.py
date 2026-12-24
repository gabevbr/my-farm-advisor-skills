#!/usr/bin/env python3
"""Run the grower intelligence dashboard pipeline from a checkout.

Example:
    python my-farm-advisor/eda/grower-intelligence-dashboard/run_grower_dashboard.py \
        --grower ia-grower --dry-run
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from grower_dashboard.cli import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
