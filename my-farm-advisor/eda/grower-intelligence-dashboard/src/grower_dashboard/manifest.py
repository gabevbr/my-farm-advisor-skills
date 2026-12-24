"""Run manifest: input hashes, output inventory, settings, and environment."""

from __future__ import annotations

import hashlib
import json
import platform
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


def sha256(path: Path, chunk_size: int = 1 << 20) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(chunk_size), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _file_record(path: Path, base: Path | None = None) -> dict[str, Any]:
    try:
        display = str(path.resolve().relative_to(base.resolve())) if base is not None else str(path)
    except ValueError:
        display = str(path)
    stat = path.stat()
    return {
        "path": display,
        "bytes": stat.st_size,
        "mtime_utc": datetime.fromtimestamp(stat.st_mtime, UTC).isoformat(),
        "sha256": sha256(path),
    }


def build_manifest(
    *,
    data_root: Path,
    grower_slug: str,
    reference_year: int,
    inputs: list[Path],
    outputs: list[Path],
    warnings: list[str],
    settings: dict[str, Any],
    coverage: dict[str, Any],
) -> dict[str, Any]:
    env_versions: dict[str, str] = {"python": sys.version.split()[0], "platform": platform.platform()}
    for module_name, label in (
        ("pandas", "pandas"),
        ("numpy", "numpy"),
        ("geopandas", "geopandas"),
        ("rasterio", "rasterio"),
        ("plotly", "plotly"),
        ("streamlit", "streamlit"),
    ):
        try:
            module = __import__(module_name)
            env_versions[label] = str(getattr(module, "__version__", "unknown"))
        except ImportError:
            env_versions[label] = "not installed"
    seen: set[Path] = set()
    input_records = []
    for path in inputs:
        resolved = path.resolve()
        if resolved in seen or not path.is_file():
            continue
        seen.add(resolved)
        input_records.append(_file_record(path, data_root))
    output_records = [_file_record(path, None) for path in outputs if path.is_file()]
    return {
        "generated_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "data_root": str(data_root),
        "grower_slug": grower_slug,
        "reference_year": int(reference_year),
        "settings": settings,
        "inputs": sorted(input_records, key=lambda item: item["path"]),
        "outputs": output_records,
        "coverage": coverage,
        "warnings": warnings,
        "environment": env_versions,
    }


def write_json(path: Path, payload: dict[str, Any]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, default=str) + "\n", encoding="utf-8")
    return path
