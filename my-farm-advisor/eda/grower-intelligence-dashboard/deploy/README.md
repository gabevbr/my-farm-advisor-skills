# Hosted deployment bundle

Container-oriented deployment for the grower intelligence dashboard. The image
contains only code and Python dependencies; the runtime demo data is kept outside
Git and fetched on first start from an S3-compatible bucket.

- **Dockerfile** — `python:3.12-slim`, installs [`requirements.txt`](../requirements.txt)
  plus `boto3`, copies `app.py`, `src/`, and `deploy/entrypoint.py`.
- **entrypoint.py** — downloads and extracts a minimal runtime snapshot into
  `DATA_PIPELINE_DATA_ROOT` (`/data`), then starts Streamlit on port 8501.
- **docker-compose.yml** — one service on `dokploy-network` with a persistent
  `/data` volume and Traefik labels for
  `https://my-farm-advisor.world-building-advisor.com/`.

## Hosted site

- **Dashboard:** <https://my-farm-advisor.world-building-advisor.com/>
- **Dokploy compose service:** `my-farm-advisor-dashboard` in the
  `world-building-advisor-com` project, deployed from this repository's
  `final-project` branch (`composePath`:
  `my-farm-advisor/eda/grower-intelligence-dashboard/deploy/docker-compose.yml`).
- **Runtime snapshot:** `Files/my-farm-advisor-dashboard/runtime-snapshot.tar.gz`
  in the workspace FileX/S3 bucket (`http://world-building-advisor-com-filex:5212/s3`).
  The S3 access key and secret live only in Dokploy's service environment
  (`RUNTIME_S3_*`), never in Git.

The hosted site is the same Streamlit app as the local run, with the same
three growers, 30 fields, six tabs, and 13 Plotly charts. The sidebar runtime
root is prefilled with `/data`; the 24 reviewed gallery PNGs are not served by
the app (they live in the repository for documentation and the report PDF).

## 1. Build the minimal runtime snapshot

From the repository root, with the full local runtime built:

```bash
export DATA_PIPELINE_DATA_ROOT="$HOME/my-farm-advisor-runtime"
P="$HOME/my-farm-advisor-runtime/data-pipeline/.venv/bin/python"
"$P" my-farm-advisor/eda/grower-intelligence-dashboard/scripts/export_runtime_snapshot.py \
    --out /tmp/opencode/runtime-snapshot.tar.gz
```

The snapshot keeps the runtime-relative layout (`growers/...`, `shared/soilgrids/...`)
and includes only the files the dashboard reads: grower/farm metadata, field
boundaries, manifests, derived tables, existing dashboard manifests, Sentinel-2
scene manifests plus the 255 NDVI rasters they reference, and shared SoilGrids
250 m zonal statistics. Expected output is about 43 MB (371 files, 30 fields).

## 2. Upload the snapshot to FileX/S3

The workspace mounts FileX at `~/shared`; the same bucket is reachable through the
S3 endpoint configured in `~/.config/rclone/rclone.conf`:

```bash
~/.local/bin/rclone copyto /tmp/opencode/runtime-snapshot.tar.gz \
    filex:Files/my-farm-advisor-dashboard/runtime-snapshot.tar.gz
```

Keep the snapshot path as
`Files/my-farm-advisor-dashboard/runtime-snapshot.tar.gz` unless you also change
`RUNTIME_S3_BUCKET` / `RUNTIME_S3_KEY` in the Dokploy environment.

## 3. Run locally with Docker (optional)

Docker Compose is available on the host but not inside this workspace container.
On a host with Docker and access to the S3 bucket:

```bash
cd my-farm-advisor/eda/grower-intelligence-dashboard/deploy
export RUNTIME_S3_ACCESS_KEY=...
export RUNTIME_S3_SECRET_KEY=...
docker compose up --build -d
```

For a non-Dokploy host, override `RUNTIME_S3_ENDPOINT`, `RUNTIME_S3_BUCKET`,
`RUNTIME_S3_KEY`, and remove/replace the Traefik labels and `dokploy-network`.

## 4. Dokploy configuration

The checked-in `docker-compose.yml` is the source of truth. Dokploy clones
`https://github.com/gabevbr/my-farm-advisor-skills.git` at branch `final-project`
and runs `docker compose -f <composePath> up -d --build --remove-orphans` from
the repository root clone, so the build context `..` resolves to
`my-farm-advisor/eda/grower-intelligence-dashboard/`.

Required Dokploy compose settings:

| Field | Value |
| --- | --- |
| Name | `my-farm-advisor-dashboard` |
| Source type | `git` (custom Git URL) |
| Repository URL | `https://github.com/gabevbr/my-farm-advisor-skills.git` |
| Branch | `final-project` |
| Compose path | `my-farm-advisor/eda/grower-intelligence-dashboard/deploy/docker-compose.yml` |
| Compose type | `docker-compose` |
| Auto deploy | false (deploy explicitly) |
| Environment | `RUNTIME_S3_ACCESS_KEY=...`, `RUNTIME_S3_SECRET_KEY=...` (and optionally `RUNTIME_S3_ENDPOINT`, `RUNTIME_S3_BUCKET`, `RUNTIME_S3_KEY`, `RUNTIME_S3_REGION`) |

Dokploy writes the environment into a `.env` next to the compose file for
variable interpolation. Deploy from the Dokploy UI or via the authenticated
`/api/trpc/compose.deploy` mutation with `{"json":{"composeId":"..."}}`.

## 5. Verify the deployment

```bash
curl -sS https://my-farm-advisor.world-building-advisor.com/_stcore/health
# -> ok

curl -sS -o /dev/null -w '%{http_code}\n' https://my-farm-advisor.world-building-advisor.com/
# -> 200
```

In the Dokploy deployment log, `entrypoint.py` prints the snapshot download,
extraction, and `Runtime ready` lines, followed by Streamlit's
`You can now view your Streamlit app` message. On first request Streamlit loads
and scores each grower from the snapshot; the sidebar switches between
Iowa Grower, Illinois Grower, and Nebraska Grower (10 fields each).

**Verified 2026-12-25:** Dokploy built the image from `final-project` and started
the container; logs recorded the 43.2 MB snapshot downloaded, extracted, and
`runtime ready in 5.5s`; `/_stcore/health` returned `200 ok`; and a headless-browser
CDP render of `/` reached `CONNECTED`/`running` with the title, Iowa Grower header,
10 fields, 0 warnings, the six tabs, and all KPI cards.

## What stays out of Git

The snapshot tarball, runtime directory, FileX bucket, and Dokploy `.env` are
runtime artifacts. Only this deployment bundle, `scripts/export_runtime_snapshot.py`,
the app code, reviewed gallery PNGs, and docs are committed.
