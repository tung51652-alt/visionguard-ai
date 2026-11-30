# VisionGuard AI

Monitor industrial cameras in real time for falls, missing protective equipment,
and restricted-zone incursions, with live alerts and reviewable evidence.

[![CI](https://github.com/tung51652-alt/visionguard-ai/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/tung51652-alt/visionguard-ai/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![Python 3.12](https://img.shields.io/badge/python-3.12-blue.svg)
![TypeScript](https://img.shields.io/badge/typescript-React%2019-3178c6.svg)

![Simulated factory demo: zone entry, missing helmet and a fall escalating to a critical alert](docs/assets/demo.gif)

## Features

- Monitor USB cameras, RTSP and HTTP streams, and recorded video through a
  dashboard with raw and annotated previews.
- Track people per camera and detect missing helmets, glasses, gloves, and
  safety vests.
- Warn on suspected falls and escalate when a person remains down.
- Draw restricted-zone polygons and control each camera's analytics at runtime.
- Filter violation history and view evidence through time-limited links.

| Dashboard | Evidence review | Camera control |
|---|---|---|
| ![Dashboard with live camera grid and latest alerts](docs/assets/screenshot-dashboard.png) | ![Alert modal playing the H.264 fall clip](docs/assets/screenshot-evidence.png) | ![Camera card with per-model toggles and zone editor](docs/assets/screenshot-cameras.png) |

## Architecture

[![VisionGuard architecture: AI engine per camera, shared Triton GPU server, FastAPI backend, storage and web console](docs/assets/visionguard-system-architecture.svg)](docs/assets/architecture.excalidraw)

The diagram links to its Excalidraw source; open it at [excalidraw.com](https://excalidraw.com) to edit.

`orchestration` starts one AI process per camera. `ingest` keeps the latest
frame, and `perception` calls shared Triton inference and assigns camera-local
tracks through BoT-SORT. `analytics` dispatches zone, fall, and PPE work to
separate threads. `delivery` sends events, telemetry, and JPEG previews to
FastAPI and uploads evidence through short-lived signed URLs to Azure Blob
Storage or the API's local file store. The API stores metadata in
PostgreSQL and serves the React dashboard over REST and WebSocket.
[Architecture guide](docs/architecture.md) · [Data flow](docs/data-flow.md)

## Tech stack

| Area | Technology |
|---|---|
| Camera pipeline | Python 3.12, OpenCV, NumPy, BoxMOT |
| Inference | NVIDIA Triton, ONNX Runtime, gRPC |
| API and data | FastAPI, SQLAlchemy, Alembic, PostgreSQL 16 |
| Evidence | Azure Blob Storage or local disk, FFmpeg H.264 |
| Dashboard | React, TypeScript, Vite, Nginx |
| Local orchestration | Docker Compose, Make |

## Quick start

### Try it without a GPU

From the repository root, run with Docker Compose installed.

```sh
make demo
```

Open [http://localhost:3000](http://localhost:3000) and log in with
`visionguard.demo@gmail.com` and `visionguard-demo`. Open the
`demo-factory` camera to watch restricted-zone, PPE, and fall alerts.
The scene and model responses are simulated. [Demo design](docs/adr/0006-simulated-demo-mode.md)

Run `make demo-down` to stop the demo.

### Run with a GPU and real cameras

Use a host with an NVIDIA GPU and NVIDIA Container Toolkit. For the host
engine workflow, install the development dependencies with Python 3.12 and
Node.js 22 from the repository root.

```sh
python3.12 -m venv .venv
. .venv/bin/activate
cp .env.example .env
make setup
```

`make models` downloads the ONNX files from the
[`models-v1` release](https://github.com/tung51652-alt/visionguard-ai/releases/tag/models-v1)
and verifies their checksums. [Model artifacts](models/README.md)

```sh
make models
make up-gpu
make run ARGS='--camera 1:gate:0 --backend-event-url http://localhost:8080/api/v1/internal/events'
```

The engine runs on the host. Camera source `0` selects a USB camera and can be
replaced with a video file or stream URL. The local service token comes from
`.env`. Set `VG_BACKEND_EVENT_URL` there to omit the CLI URL flag. Evidence
capture and browser playback use Azure settings on the API and `VG_EVIDENCE_ENABLED=true`
on the engine. The deployment guide also covers running the engine as part of
the GPU Compose stack. [Deployment guide](docs/deployment.md)

## Project structure

```text
services/
  ai-engine/    Camera capture, tracking, analytics, and delivery
  api/          FastAPI, persistence, and realtime gateway
  web/          Operator dashboard
models/         Triton configs, artifact manifest, and model cards
research/       Training notebooks and ONNX export scripts
deploy/         Base, demo, and GPU Compose files
docs/           Architecture, runbooks, and decision records
scripts/        Model downloader
```

[Documentation index](docs/README.md) · [Development guide](docs/development.md)

## Design decisions

- [Run each camera in its own process](docs/adr/0001-process-per-camera.md)
- [Serve inference through shared Triton](docs/adr/0002-shared-triton-inference.md)
- [Keep the newest frame and drop stale queued work](docs/adr/0003-latest-frame-and-drop-oldest.md)
- [Push binary JPEG previews over WebSocket](docs/adr/0004-binary-websocket-preview.md)
- [Presign, upload, and complete evidence](docs/adr/0005-evidence-upload-lifecycle.md)
- [Provide a simulated demo without a GPU](docs/adr/0006-simulated-demo-mode.md)

## Performance

Spot measurements on a laptop (Intel Core i5-10300H, 7.6 GB RAM, GeForce GTX 1650
4 GB), read from the engine's telemetry after warm-up. Each camera replays a
640x360 video at its native 24 FPS, so 24 FPS is the ceiling. Zone, fall and PPE
analytics are enabled. These are indicative figures, not repeatable benchmarks.

| Setup | Cameras | Processing FPS per camera | End-to-end latency (mean) | GPU util | VRAM |
|---|---:|---:|---:|---:|---:|
| Triton 24.01 on GTX 1650 | 1 | 21.3 | 28 ms | 26% | 0.46 GB |
| Triton 24.01 on GTX 1650 | 2 | 21.8 | 22 ms | 45% | 0.65 GB |
| Triton 24.01 on GTX 1650 | 4 | 19.5 | 71 ms | 78% | 0.65 GB |
| Triton 24.01 on CPU (3 cores) | 1 | 4.8 | ~210 ms | - | - |
| `make demo` (simulated inference) | 1 | ~17 | 2-4 ms | - | - |

One shared Triton instance keeps four cameras close to real time on an
entry-level GPU, while CPU-only inference is limited by the pose model
(~180 ms per frame). See [ADR 0002](docs/adr/0002-shared-triton-inference.md).
The real pipeline raised PPE violations and suspected-fall warnings on the
recorded footage in both setups.

## Roadmap

- Cross-camera Re-ID with OSNet was prototyped and removed from v2 to keep the
  pipeline focused on camera-local tracking.
- Add role-based access control for operators and administrators.
- Benchmark more cameras and higher resolutions, and evaluate fall detection on field footage.
- Mark cameras offline when telemetry stops arriving (status currently stays at its last value).

## Acknowledgements

VisionGuard AI was originally built as a team project at AE-AI-HIT16.
[Original team repository](https://github.com/AE-AI-HIT16/Real-Time-Industrial-Safety-AI-Analytics)

The v2 refactor reorganizes the pipeline into independently run services and
adds environment-backed configuration, model artifact verification, CI, and
architecture records.

## License

[MIT](LICENSE)
