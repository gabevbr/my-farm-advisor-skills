#!/usr/bin/env python3
"""Container entrypoint: fetch the minimal runtime snapshot, then run Streamlit.

The dashboard image contains code and Python dependencies only. On first start
it downloads the runtime snapshot tarball (metadata, derived tables, NDVI
rasters, shared SoilGrids stats) into ``DATA_PIPELINE_DATA_ROOT`` from an
S3-compatible bucket or a plain HTTPS URL. Subsequent starts reuse the cached
data on the persistent volume.
"""

from __future__ import annotations

import os
import shutil
import sys
import tarfile
import tempfile
import time
import urllib.request
from pathlib import Path

DATA_ROOT = Path(os.environ.get("DATA_PIPELINE_DATA_ROOT", "/data"))
REQUIRED_MARKERS = (
    DATA_ROOT / "growers" / "ia-grower" / "grower.json",
    DATA_ROOT / "shared" / "soilgrids" / "tables" / "soilgrids_field_stats.parquet",
)


def _log(message: str) -> None:
    print(f"[entrypoint] {message}", flush=True)


def _download_http(url: str, dest: Path) -> None:
    _log(f"downloading runtime snapshot from URL ({url.split('?')[0]})")
    with urllib.request.urlopen(url, timeout=120) as response, dest.open("wb") as handle:
        shutil.copyfileobj(response, handle, length=1024 * 1024)


def _download_s3(dest: Path) -> None:
    try:
        import boto3
        from botocore.config import Config
    except ImportError as exc:  # pragma: no cover - image installs boto3
        raise SystemExit(f"boto3 is required for S3 snapshot download: {exc}")

    endpoint = os.environ.get("RUNTIME_S3_ENDPOINT", "").strip() or None
    bucket = os.environ.get("RUNTIME_S3_BUCKET", "").strip()
    key = os.environ.get("RUNTIME_S3_KEY", "").strip()
    access_key = os.environ.get("RUNTIME_S3_ACCESS_KEY", "").strip()
    secret_key = os.environ.get("RUNTIME_S3_SECRET_KEY", "").strip()
    region = os.environ.get("RUNTIME_S3_REGION", "us-east-1").strip() or "us-east-1"
    if not (bucket and key and access_key and secret_key):
        raise SystemExit(
            "runtime snapshot missing and RUNTIME_S3_BUCKET / RUNTIME_S3_KEY / "
            "RUNTIME_S3_ACCESS_KEY / RUNTIME_S3_SECRET_KEY are not all set"
        )
    _log(f"downloading runtime snapshot s3://{bucket}/{key}")
    client = boto3.client(
        "s3",
        endpoint_url=endpoint,
        aws_access_key_id=access_key,
        aws_secret_access_key=secret_key,
        region_name=region,
        config=Config(s3={"addressing_style": "path"}, retries={"max_attempts": 5}),
    )
    client.download_file(bucket, key, str(dest))


def ensure_runtime() -> None:
    if all(path.is_file() for path in REQUIRED_MARKERS):
        _log(f"using cached runtime at {DATA_ROOT}")
        return
    started = time.time()
    DATA_ROOT.mkdir(parents=True, exist_ok=True)
    fd, raw_tmp = tempfile.mkstemp(prefix="runtime-snapshot-", suffix=".tar.gz", dir="/tmp")
    os.close(fd)
    tmp = Path(raw_tmp)
    try:
        url = os.environ.get("RUNTIME_SNAPSHOT_URL", "").strip()
        if url:
            _download_http(url, tmp)
        else:
            _download_s3(tmp)
        size_mb = tmp.stat().st_size / 1_048_576
        _log(f"extracting {size_mb:.1f} MB runtime snapshot into {DATA_ROOT}")
        with tarfile.open(tmp, "r:gz") as archive:
            if hasattr(tarfile, "data_filter"):
                archive.extractall(DATA_ROOT, filter="data")
            else:  # pragma: no cover - Python < 3.12 fallback
                archive.extractall(DATA_ROOT)
    finally:
        tmp.unlink(missing_ok=True)
    if not all(path.is_file() for path in REQUIRED_MARKERS):
        raise SystemExit(f"runtime snapshot incomplete after extraction into {DATA_ROOT}")
    _log(f"runtime ready in {time.time() - started:.1f}s")


def main() -> int:
    ensure_runtime()
    app_path = Path(__file__).resolve().parent.parent / "app.py"
    port = os.environ.get("STREAMLIT_SERVER_PORT", "8501")
    _log(f"starting Streamlit on 0.0.0.0:{port} from {app_path}")
    os.execv(
        sys.executable,
        [
            sys.executable,
            "-m",
            "streamlit",
            "run",
            str(app_path),
            "--server.address=0.0.0.0",
            f"--server.port={port}",
            "--server.headless=true",
            "--browser.gatherUsageStats=false",
        ],
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
