# VisionGuard AI

Monitor industrial cameras in real time for falls, missing protective equipment,
and restricted-zone incursions, with live alerts and reviewable evidence.

[![CI](https://github.com/tung51652-alt/visionguard-ai/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/tung51652-alt/visionguard-ai/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![Python 3.12](https://img.shields.io/badge/python-3.12-blue.svg)
![TypeScript](https://img.shields.io/badge/typescript-React%2019-3178c6.svg)

<!-- Screenshots and a demo recording of the real pipeline go here. -->

## Features

- Monitor USB cameras, RTSP and HTTP streams, and recorded video through a
  dashboard with raw and annotated previews.
- Track people per camera and detect missing helmets, glasses, gloves, and
  safety vests.
- Warn on suspected falls and escalate when a person remains down.
- Draw restricted-zone polygons and control each camera's analytics at runtime.
- Filter violation history and view evidence through time-limited links.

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

Use a host with an NVIDIA GPU, NVIDIA Container Toolkit, and Docker Compose.
Run these commands from the repository root.

```sh
cp .env.example .env
make models
make up-gpu
```

`make models` downloads the ONNX files from the
[`models-v1` release](https://github.com/tung51652-alt/visionguard-ai/releases/tag/models-v1)
and verifies their checksums. [Model artifacts](models/README.md)

To run the engine on the host, install it in a Python 3.12 virtual environment
and start a camera pipeline. Source `0` selects a USB camera. Replace it with
a video path or a stream URL to use that source.

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -e services/ai-engine
make run ARGS='--camera 1:gate:0 --backend-event-url http://localhost:8080/api/v1/internal/events'
```

To run the engine in Compose, set `VG_GPU_CAMERA` to your camera spec and start
the `engine` profile. USB and file sources need to be passed into the container.
[Deployment guide](docs/deployment.md#run-the-engine-in-the-gpu-stack)

```sh
VG_GPU_CAMERA='1:gate:rtsp://camera.example/stream' COMPOSE_PROFILES=engine make up-gpu
```

Open the dashboard, choose **Register**, and create an account with a Gmail
address ending in `@gmail.com`. Then sign in to view the camera.
[http://localhost:3000](http://localhost:3000)

To capture evidence, set `VG_EVIDENCE_ENABLED=true` in `.env`. Set
`EVIDENCE_STORAGE=local` to keep evidence on disk without Azure. Compose also
selects local storage automatically when no Azure connection string is set.
[Evidence configuration](docs/deployment.md#enable-evidence)

## Project structure

```text
services/
  ai-engine/    Camera capture, tracking, analytics, and delivery
  api/          FastAPI, persistence, and realtime gateway
  web/          Operator dashboard
models/         Triton configs, artifact manifest, and model cards
research/       Training notebooks and ONNX export scripts
deploy/         Base and GPU Compose files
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
