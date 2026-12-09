"""Allow ``python -m field_season`` from the ``src`` directory."""

from __future__ import annotations

from .cli import main

if __name__ == "__main__":
    raise SystemExit(main())
