# VisionGuard AI

Monitor industrial cameras in real time for falls, missing protective equipment,
and restricted-zone incursions, with live alerts and reviewable evidence.

<!-- TODO: Link the CI, MIT license, and Python 3.12 badges once the public repository is available. -->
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

![Pipeline from cameras through the AI engine, Triton and FastAPI to the operator dashboard](docs/assets/visionguard-system-architecture.svg)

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

Prepare the verified ONNX files from a local model repository or a mirror. The release assets are
pending, so `make models` without a source works once the files are present
or the release URLs are configured. [Model artifacts](models/README.md)

```sh
make models MODEL_ARGS='--local-from /path/to/triton_model_repo'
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

Spot measurements for one camera on a laptop (Intel Core i5-10300H, 7.6 GB RAM),
read from the engine's telemetry after warm-up. They are indicative, not
repeatable benchmarks.

| Setup | Input | Processing FPS | Pose inference | Tracking | End-to-end latency |
|---|---|---:|---:|---:|---:|
| `make demo` (simulated inference) | 1280x720 synthetic | ~17 | <1 ms | 1-3 ms | 2-4 ms |
| Real models, Triton 24.01 on CPU (3 cores) | 640x360 video | ~4.8 | ~180 ms | ~1 ms | ~200-225 ms |
| Real models, Triton on GPU (GTX 1650) | TBD | TBD | TBD | TBD | TBD |

On CPU the pose model dominates the latency, which is why production runs
place Triton on a GPU ([ADR 0002](docs/adr/0002-shared-triton-inference.md)).
Even at ~5 FPS the real pipeline raised PPE violations and suspected-fall
warnings on recorded fall footage.

## Roadmap

- Cross-camera Re-ID with OSNet was prototyped and removed from v2 to keep the
  pipeline focused on camera-local tracking.
- Add role-based access control for operators and administrators.
- Benchmark GPU and multi-camera throughput and evaluate fall detection on field footage.
- Mark cameras offline when telemetry stops arriving (status currently stays at its last value).

## Acknowledgements

VisionGuard AI was originally built as a team project at AE-AI-HIT16.
[Original team repository](https://github.com/AE-AI-HIT16/Real-Time-Industrial-Safety-AI-Analytics)

The v2 refactor reorganizes the pipeline into independently run services and
adds environment-backed configuration, model artifact verification, CI, and
architecture records.

## License

[MIT](LICENSE)
