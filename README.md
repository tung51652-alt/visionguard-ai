# VisionGuard AI

Real-time safety monitoring for industrial cameras. VisionGuard detects missing
protective equipment, people entering restricted areas and falls, then raises
alerts on a live dashboard with image and video evidence.

[![CI](https://github.com/tung51652-alt/visionguard-ai/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/tung51652-alt/visionguard-ai/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![Python 3.12](https://img.shields.io/badge/python-3.12-blue.svg)
![TypeScript](https://img.shields.io/badge/typescript-React%2019-3178c6.svg)

<!-- Screenshots and a demo recording of the real pipeline go here. -->

## Contents

- [What it detects](#what-it-detects)
- [Architecture](#architecture)
- [Engineering highlights](#engineering-highlights)
- [Performance](#performance)
- [Quick start](#quick-start)
- [Development](#development)
- [Project structure](#project-structure)
- [Limitations and roadmap](#limitations-and-roadmap)

## What it detects

Every camera runs YOLO11n-pose for people and 17 body keypoints, and BoT-SORT
gives each person a stable track ID. Three analytics run in parallel on those
tracks:

| Alert | How it works | Severity |
|---|---|---|
| **Missing PPE** | Keypoints locate the head, face, hands and torso. Four small classifiers check for a helmet, glasses, gloves and a safety vest. Each person is checked every 2 s, and a result must repeat twice before it changes the alert state. | Danger |
| **Restricted zone** | Operators draw polygons on the camera view. A person is inside when the bottom-centre of their box stays in the polygon for 5 consecutive frames. | Danger |
| **Fall** | A temporal transformer scores a 1 s window of normalised poses (`FALL_SUSPECTED`). If a posture check shows the person is still down after 5 s, the alert escalates to `FALL_DETECTED`. | Warning → Critical |

Each analytic can be switched on or off per camera from the dashboard. The
running engine picks up the change within about a second and acknowledges it,
so the UI shows what is actually applied. Alerts carry a JPEG snapshot;
confirmed falls also get an H.264 clip covering the seconds around the event.

## Architecture

[![VisionGuard architecture: AI engine per camera, shared Triton GPU server, FastAPI backend, storage and web console](docs/assets/visionguard-system-architecture.svg)](docs/assets/architecture.excalidraw)

<sub>Click the diagram for its Excalidraw source.</sub>

| Component | Stack | Responsibility |
|---|---|---|
| AI engine | Python 3.12, OpenCV, BoxMOT | One process per camera: capture, tracking, analytics, overlay, evidence |
| Inference server | NVIDIA Triton 24.01, ONNX Runtime, gRPC | Serves the pose, fall and PPE models to all cameras from one GPU |
| API | FastAPI, SQLAlchemy, Alembic, PostgreSQL 16 | Event ingestion, camera and zone management, auth, realtime gateway |
| Evidence storage | Azure Blob Storage or local disk | Private images and clips behind short-lived signed URLs |
| Web console | React 19, TypeScript, Vite, Nginx | Live camera grid, zone editor, alert history and evidence review |

Inside the engine, a frame moves through `ingest` → `perception` → `analytics`
→ `delivery`, with `orchestration` supervising one process per camera. The
engine never writes to the database: it sends typed events to the API over
internal HTTP, and the API stores them and pushes them to browsers over
WebSocket. See the [architecture guide](docs/architecture.md) and
[data flow](docs/data-flow.md) for details.

## Engineering highlights

- **One process per camera, one shared GPU.** A stalled or crashing camera
  cannot block the others, while Triton's dynamic batching groups requests from
  all of them on a single GPU. ([ADR 0001](docs/adr/0001-process-per-camera.md),
  [ADR 0002](docs/adr/0002-shared-triton-inference.md))
- **Latency over completeness.** Capture keeps only the newest frame and the
  analytics queues drop their oldest work, so a slow model never builds a
  backlog of stale frames. ([ADR 0003](docs/adr/0003-latest-frame-and-drop-oldest.md))
- **Binary WebSocket preview.** Replacing one-second REST polling with pushed
  JPEG frames took the live view from about 1 FPS to 10 FPS.
  ([ADR 0004](docs/adr/0004-binary-websocket-preview.md))
- **Evidence never passes through the API.** The engine asks for a signed upload
  URL, uploads the file directly to storage, then confirms. The same flow works
  with Azure Blob Storage or the API's local file store.
  ([ADR 0005](docs/adr/0005-evidence-upload-lifecycle.md))
- **Verified model artifacts.** Models are published as a GitHub release and
  checked against SHA-256 hashes in [`models/manifest.json`](models/manifest.json)
  before Triton loads them.
- **CI on every pull request.** Lint and tests for the engine, the API (against
  PostgreSQL) and the web build must pass before `main` accepts a merge.

## Performance

Measured on a laptop (Intel Core i5-10300H, 7.6 GB RAM, GeForce GTX 1650 4 GB)
from the engine's telemetry after warm-up. Each camera replays a 640x360 video
at its native 24 FPS, which is the ceiling. All three analytics are enabled.
These are spot measurements, not a formal benchmark.

| Inference | Cameras | FPS per camera | Mean end-to-end latency | GPU utilisation | VRAM |
|---|---:|---:|---:|---:|---:|
| Triton on GTX 1650 | 1 | 21.3 | 28 ms | 26% | 0.46 GB |
| Triton on GTX 1650 | 2 | 21.8 | 22 ms | 45% | 0.65 GB |
| Triton on GTX 1650 | 4 | 19.5 | 71 ms | 78% | 0.65 GB |
| Triton on CPU (3 cores) | 1 | 4.8 | ~210 ms | – | – |

A single entry-level GPU keeps four cameras close to real time. On CPU the pose
model alone takes about 180 ms per frame.

## Quick start

Requirements: an NVIDIA GPU with drivers, NVIDIA Container Toolkit and Docker
Compose. Run from the repository root:

```sh
cp .env.example .env
make models    # download the ONNX models and verify their checksums
make up-gpu    # PostgreSQL, API, web console and Triton
```

Start the engine for a camera. The spec is `ID:KEY:SOURCE`, where the source is
a USB index, a video file or an RTSP/HTTP URL:

```sh
python3.12 -m venv .venv && . .venv/bin/activate
python -m pip install -e services/ai-engine
make run ARGS='--camera 1:gate:0 --backend-event-url http://localhost:8080/api/v1/internal/events'
```

Open <http://localhost:3000>, register with a Gmail address and sign in. The
camera appears on the dashboard once the engine connects.

- To run the engine inside Compose instead, see
  [Run the engine in the GPU stack](docs/deployment.md#run-the-engine-in-the-gpu-stack).
- To record evidence, set `VG_EVIDENCE_ENABLED=true`. Without an Azure
  connection string, evidence is kept on a local Docker volume.
  ([Enable evidence](docs/deployment.md#enable-evidence))

## Development

```sh
make setup      # editable installs of both Python services + web dependencies
make lint       # ruff for Python, oxlint for the web app
make test       # pytest for the engine and the API
```

`make help` lists every target. Conventions, test layout and the local
workflow are described in the [development guide](docs/development.md).

## Project structure

```text
services/
  ai-engine/    Camera pipeline: ingest, perception, analytics, delivery
  api/          FastAPI service, database models, migrations, realtime gateway
  web/          React operator console
models/         Triton model configs, artifact manifest and model cards
research/       Training notebook and ONNX export scripts
deploy/         Docker Compose files (base and GPU)
docs/           Architecture, data flow, deployment and decision records
scripts/        Model downloader
```

## Limitations and roadmap

- **Fall model accuracy.** On the held-out test set the fall model reaches 0.70
  recall at 0.83 precision. It has not been validated on field footage yet, and
  precision will be lower in practice because falls are rare.
  ([Model cards](models/README.md))
- **PPE classifier metrics** are not published yet.
- **Camera status** stays at its last value when an engine stops abruptly;
  cameras should switch to offline when telemetry stops arriving.
- **Single role.** All users have the same permissions; role-based access is
  planned.
- **Tracking is per camera.** Cross-camera re-identification (OSNet) was
  prototyped and left out of v2 to keep the pipeline focused.

## Acknowledgements

VisionGuard AI started as a team project at AE-AI-HIT16
([original repository](https://github.com/AE-AI-HIT16/Real-Time-Industrial-Safety-AI-Analytics)).
Version 2 restructures it into independent services with environment-based
configuration, verified model artifacts, CI and documented design decisions.

## License

[MIT](LICENSE)
