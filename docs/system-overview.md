# VisionGuard AI system overview

## 1. Pipeline

```text
USB / video / RTSP / HTTP
  -> Capture: OpenCV, reconnect, latest-frame buffer
  -> Perception: YOLO Pose on Triton and BoT-SORT tracking
  -> Analytics: independent zone, fall, and PPE workers
  -> EventBus: HTTP event delivery
  -> FastAPI: authentication, persistence, and alert broadcast
  -> PostgreSQL: metadata and violation history
  -> Azure Blob Storage: evidence images and video
  -> React: live cameras, overlays, alerts, and evidence
```

## 2. Local operation

Start the Compose services, wait for readiness, and run the camera pipeline
on the host. The operational notes detail the credentials and evidence setup.
[Operational notes](operational-notes.md)

```sh
docker compose -f deploy/compose.yml -f deploy/compose.gpu.yml up -d
visionguard-ai run --camera 1:cam1:0 --show
```

| Service | Port | Purpose |
|---|---:|---|
| Web/Nginx | 3000 | React interface |
| API | 8080 | REST and WebSocket |
| Adminer | 8081 | PostgreSQL browser |
| PostgreSQL | 5432 | Database |
| Triton HTTP | 8000 | Inference and readiness |
| Triton gRPC | 8001 | Inference |
| Triton metrics | 8002 | Metrics |

## 3. Ingestion

Each camera has its own process and capture thread. OpenCV/V4L2 reads USB
cameras, video files, and RTSP or HTTP streams. The buffer keeps the newest
frame and replaces unread frames. Live sources reconnect after disconnection.
Linux USB sources can use `/dev/v4l/by-id/…` for stable device selection.

## 4. Pose and tracking

The pose client letterboxes frames and sends them to `yolo_pose` on Triton.
BoT-SORT tracks the returned detections over time. A `TrackedFrame` contains
the camera ID, capture timestamp, frame, and each person's box, keypoints,
confidence, and camera-local track ID.

## 5. Safety analytics

Independent bounded queues let branches work at different speeds.

- Zone checks the person's bounding box against a normalized polygon. Turning
  off the model stops checks and hides the polygon while the stored zone remains.
- Fall uses normalized and resampled keypoints and velocities in a 60×85 tensor.
  The result passes through debounce and cooldown. Re-enabling the model starts
  fresh temporal state.
- PPE classifies head, face, hand, and torso crops and stabilizes helmet,
  glasses, gloves, and vest results across observations.

## 6. Overlay

The UI can switch between raw and annotated live frames. Boxes and IDs show
green for normal, amber for PPE or zone, and red for critical falls. The
overlay displays processing metrics, and the web UI displays camera telemetry.

## 7. Model configuration

The UI calls `PATCH /api/v1/cameras/{id}/models`. The API persists the desired
flags and the revision. The runner polls about once a second, applies the
configuration, clears stale branch state as needed, and ACKs the revision.

## 8. Events and evidence

The EventBus sends internal requests with an AI service token. Users use JWT
authentication. The API stores safety events, camera status, telemetry, and
evidence metadata. Evidence workers capture JPEGs for PPE and zone events, and
JPEGs with H.264 MP4 clips for confirmed falls. The uploader uses a temporary
SAS URL. The API verifies blobs before marking evidence ready and issues a
read URL when needed.

## 9. Persistence and web UI

PostgreSQL stores users, cameras, zones, violations, evidence metadata, and system
events. Camera deletion is soft. Azure stores image and video bytes, and the API
takes its storage credentials from the environment.

React, TypeScript, and Vite power the web app. Nginx serves login, registration,
dashboard, cameras, violations, settings, and help. The dashboard receives
binary JPEGs and alerts over WebSocket and can fall back to REST snapshots.

## 10. Technology stack and limits

See the technology stack for the supporting libraries and protocols.
[Technology stack](technology-stack.md)

Tracking is scoped to a camera, and the MVP uses one user role. Advanced
reports, email/SMS, and review workflows are outside the MVP. The API's
in-memory frame and connection stores are scoped to one process.

## 11. Code map

- `services/ai-engine/src/visionguard_ai/` holds the CLI, frame ingestion,
  perception, analytics, event delivery, and process supervisor.
- `services/api/src/visionguard_api/` holds REST and WebSocket routes, persistence,
  and Azure integration. Alembic revisions live in `services/api/migrations/`.
- `services/web/src/` holds the live UI and its API clients.
- `deploy/` holds Compose files. `models/triton/` holds Triton model definitions.

The architecture guide explains the runtime in more detail. [Architecture](architecture.md)
