"""Friendly grower/farm display labels resolved from runtime metadata.

Runtime ``grower.json`` and ``farm.json`` files may carry a human
``display_name``; when they are missing or still the generic ``Default Farm``
the slug is turned into a readable label instead. These helpers are pure
filesystem readers so they can be unit-tested without Streamlit.
"""

from __future__ import annotations

import json
from pathlib import Path

GROWER_PREFIX_NAMES = {"ia": "Iowa", "il": "Illinois", "ne": "Nebraska"}
GENERIC_FARM_NAMES = ("Default Farm",)


def prettify_slug(slug: str) -> str:
    tokens = [token for token in str(slug).replace("_", "-").split("-") if token]
    if not tokens:
        return str(slug)
    first = tokens[0].lower()
    tokens[0] = GROWER_PREFIX_NAMES.get(first, tokens[0].capitalize())
    return " ".join([tokens[0]] + [token.capitalize() for token in tokens[1:]])


def read_display_name(
    path: Path, slug: str, *, generic: tuple[str, ...] = ()
) -> str:
    name = ""
    if path.is_file():
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            name = str(payload.get("display_name") or "").strip()
        except (OSError, json.JSONDecodeError):
            name = ""
    if not name or name == slug or name in generic:
        return prettify_slug(slug)
    return name


def grower_labels(root: Path, growers: list[str]) -> dict[str, str]:
    return {
        slug: read_display_name(root / "growers" / slug / "grower.json", slug)
        for slug in growers
    }


def farm_labels(root: Path, grower_slug: str, farms: list[str]) -> dict[str, str]:
    return {
        slug: read_display_name(
            root / "growers" / grower_slug / "farms" / slug / "farm.json",
            slug,
            generic=GENERIC_FARM_NAMES,
        )
        for slug in farms
    }
