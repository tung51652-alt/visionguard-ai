# Architecture

[![VisionGuard services and runtime data flow](assets/visionguard-system-architecture.svg)](assets/architecture.excalidraw)

| Component | Responsibility |
|---|---|
| `orchestration` | Starts one host process per camera and coordinates shutdown. Each process owns its tracker, queues and temporal state. |
| `ingest` | Reads USB/V4L2, RTSP, HTTP or file sources through OpenCV and exposes the freshest frame. |
| `perception` | Runs YOLO pose inference on Triton and handles letterbox, decode, NMS and camera-local BoT-SORT tracking in Python. |
| `analytics` | Runs separate zone, fall and PPE consumers on bounded queues. |
| `visualization` | Combines branch state with track IDs, boxes, zones and metrics for annotated previews and local OpenCV windows. |
| `delivery` | Sends typed events, publishes JPEGs and telemetry, polls runtime configuration, and uploads optional evidence. |
| `visionguard_api` | Authenticates, persists events and configuration, verifies evidence, and serves REST and WebSocket traffic. |
| `services/web` | Displays a live dashboard, camera and zone controls, and violation history with evidence. |

## Execution and ownership

The supervisor uses the `spawn` multiprocessing context. Within each camera
process a capture thread feeds a one-slot buffer. The main loop runs perception,
then hands off to the analytics workers and optional delivery workers. All
processes share a Triton endpoint for YOLO pose, fall, and four PPE classifiers
through gRPC. Tracking, zone checks and per-track state stay in the camera
process. The API owns PostgreSQL and the evidence storage configuration.

The API's FastAPI routes validate requests and call services that use
SQLAlchemy sessions and mapped models. Product routes use user JWTs. Internal
routes use a separate service token. PostgreSQL stores users, cameras, zones,
violations, camera status events and evidence metadata. The API stores private
JPEG and MP4 objects on local disk or in Azure Blob Storage. Camera removal is
soft so existing violations retain their association. The MVP uses one account
role, `USER`, and exposes report summaries through the API.

## Realtime boundaries

The camera process submits raw and annotated previews. The API caches one JPEG
per camera and overlay mode and relays arriving frames as binary WebSocket
messages. The snapshot endpoint reads the same in-memory cache. A separate
WebSocket channel broadcasts JSON for alerts and camera status. Both the
connection registry and the preview cache are process-local. The Compose API
runs a single worker.

The API also holds the desired configuration revision for each camera.
Operators can update branch toggles and normalized zone polygons through the
dashboard. The camera process polls for changes and acknowledges what it
applied. Camera source changes require the host process to be started with
the new source. [Data and control flows](data-flow.md)

[Excalidraw source](assets/architecture.excalidraw) (open at [excalidraw.com](https://excalidraw.com)) · [Earlier Draw.io diagram](assets/system-architecture.drawio)
