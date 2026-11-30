# VisionGuard AI architecture

VisionGuard AI ingests USB cameras, video files, and RTSP or HTTP streams.
It detects and tracks people, checks PPE, falls, and restricted zones, and
delivers alerts and evidence to operators.

## 1. Scope

- PPE checks for helmets, glasses, gloves, and safety vests.
- Fall detection warns of a suspected fall and raises a critical alert if the
  person stays down.
- Zone analytics checks whether the person's foot point enters a restricted
  camera polygon.

The MVP uses camera-local track IDs and a single user role. Advanced reporting,
email/SMS, and review workflows are outside its scope.

## 2. Layers and deployable services

| Layer | Responsibility | Runs in |
|---|---|---|
| 0 | Open sources, read frames, reconnect, and keep the latest frame | AI camera process |
| 1 | YOLO Pose, decode/NMS, and BoT-SORT | AI camera process and Triton |
| 2 | PPE, fall, zone, and overlay state | Threads in the camera process |
| 3 | EventBus, evidence, telemetry, and preview publishing | AI camera process |
| 4 | Event ingestion, business rules, PostgreSQL, and Azure | FastAPI |
| 5 | Product REST API and WebSocket gateway | The same FastAPI application |
| 6 | Operator interface | React and Nginx |

## 3. System diagram

```text
USB / video / RTSP / HTTP
          |
          v
+---------------------------+
| L0 Camera ingestion       |
| OpenCV + LatestFrame      |
+---------------------------+
          | CapturedFrame
          v
+---------------------------+       gRPC       +----------------------+
| L1 Pose + tracking        | ----------------> | NVIDIA Triton/ONNX   |
| decode/NMS + BoT-SORT     | <---------------- | shared GPU serving   |
+---------------------------+                  +----------------------+
          | TrackedFrame
          v
+-----------------------------------------------------------+
| L2 Safety analytics per camera                            |
| Zone queue/thread | Fall queue/thread | PPE queue/thread  |
+-----------------------------------------------------------+
          | SafetyEvent + preview/evidence state
          v
+-----------------------------------------------------------+
| L3 Integration                                            |
| EventBus | evidence spool/uploader | telemetry and frames |
+-----------------------------------------------------------+
          | internal HTTP + AI_SERVICE_TOKEN
          v
+-----------------------------------------------------------+
| L4-5 FastAPI                                              |
| services | PostgreSQL | Azure SAS | REST | WebSocket     |
+-----------------------------------------------------------+
          | JWT REST/WS + temporary evidence URL
          v
+---------------------------+
| L6 React product UI       |
+---------------------------+
```

[Editable Draw.io diagram](assets/system-architecture.drawio) · [Excalidraw source](assets/architecture.excalidraw)

## 4. Data and control flows

### Data plane

```text
frame -> pose -> track -> PPE/Fall/Zone -> event -> database/evidence -> UI
```

Capture and analytics favor fresh data. Workers can discard old frames and
tasks under load. Each emitted violation has a UUID for idempotent ingestion.

### Control plane

```text
UI changes camera, models, or zones
 -> API stores desired config and increments the revision
 -> AI polls for runtime config
 -> Camera process applies config and ACKs the revision
 -> UI presents PENDING/APPLIED/FAILED/OFFLINE
```

The API owns persistence. Camera processes receive configuration over HTTP.

## 5. Processes and threads

The supervisor uses multiprocessing with the `spawn` start method. Each camera
has its own child process, which owns its tracking state, temporal buffers,
and queues. Camera processes share the Triton GPU service.

```text
Parent supervisor
 |- process cam1
 |   |- capture thread
 |   |- main pose/tracker loop
 |   |- zone, fall, PPE consumer threads
 |   |- event sender thread
 |   |- preview publisher thread
 |   `- evidence capture/uploader threads when enabled
 `- process cam2 with independent state
```

## 6. Camera ingestion

`CameraConfig` carries the camera ID and key, source, dimensions, FPS, FourCC,
and reconnect backoff. Sources can be USB indices, V4L2 paths, files, or URLs.
OpenCV prefers V4L2 for USB and requests MJPG, the configured dimensions and
FPS, and a capture buffer size of one. The Linux `/dev/v4l/by-id/…` path stays
stable when USB device indices change.

1. Ingestion reports `CONNECTING` and opens the source.
2. The first frame moves the source to `ONLINE`.
3. A live failure reports `OFFLINE`, releases the source, and reconnects after a backoff.
4. Files are paced at the source FPS. They report `EOF` and stop by default.
   With `--loop-video`, the source reopens and the pipeline resets tracking,
   temporal state, overlays, and evidence buffers before processing the new loop.

`LatestFrameBuffer` has one slot. Capture overwrites any unread frame. Fall
analysis resamples by timestamp and skips inference if the window is too sparse.

```text
capture:  F1 -> F2 -> F3 -> F4
consumer:                   takes F4
```

`CapturedFrame` is immutable and carries the camera ID and key, a Unix capture
timestamp, the in-memory NumPy BGR frame, and its width and height.

## 7. Pose and tracking

Each camera processes pose and tracking synchronously. Multiple cameras can
call Triton at the same time.

1. Letterbox the frame to 640×640.
2. Convert BGR to RGB and HWC to CHW.
3. Send a `UINT8` tensor of shape `(1, 3, 640, 640)` to Triton's `yolo_pose`.
4. Decode the `(56, 8400)` output into boxes, confidence scores, and 17 COCO
   keypoints.
5. Filter by confidence, apply NumPy NMS, and map coordinates back to the source frame.

The ONNX graph casts the input and divides by 255. The gRPC payload uses about
a quarter of the bytes of a float32 tensor. Browser camera frames travel over
a separate WebSocket connection.

`BotSortAdapter` consumes the detections and assigns IDs such as `cam1-7`.
A `TrackedFrame` contains the source frame, metadata, and a tuple of person
observations with track ID, bbox, `(17, 3)` keypoints, and detection confidence.

The processor measures FPS, pose and tracker time, end-to-end latency, and
track count. The pipeline discards frames older than `--max-frame-age-ms`,
which defaults to 250 ms.

## 8. Safety analytics

`Layer2Runtime` distributes work among three `DropOldestQueue` instances,
each with a default capacity of 32 tasks. Every branch has its own consumer
and metrics for dispatched, dropped, processed, and queued work.

### Zone

`ZoneTask` carries the box, track, timestamp, and frame dimensions. The
normalized zone polygon is scaled to pixels. The box's bottom center
approximates the person's feet. `cv2.pointPolygonTest` checks containment.

The person must be in the zone for five consecutive frames by default.
`RestrictedZoneEvent` includes the zone ID and has `DANGER` severity. The
overlay follows each observation so it can clear when the person exits.

### PPE

The runtime samples each track every two seconds by default. It crops the
person, projects the keypoints into the crop, and extracts head, face, hand,
and torso regions. Triton receives normalized 128×128 RGB FP32 crops. Two
matching observations establish a stable state. A change to a violation state
emits `PPEViolationEvent` with severity `DANGER`.

| Model | Violation class | Code |
|---|---:|---|
| `ppe_head` | 1 | `NO_HELMET` |
| `ppe_face` | 1 | `NO_GLASSES` |
| `ppe_hand` | 1 | `NO_GLOVES` |
| `ppe_torso` | 0 | `NO_VEST` |

### Fall

1. The track buffer retains three seconds of keypoints and uses a one-second
   window containing at least eight real observations.
2. Preprocessing filters by confidence (0.2), centers on the hips, scales by
   the torso, interpolates missing points, and resamples to 60 timestamps.
   It combines 51 pose features with 34 velocities. The transformation
   mirrors the training notebook.
3. Triton receives a `(1, 60, 85)` FP32 tensor for the Compact Temporal
   Transformer and returns `fall_probability`. The documented threshold is
   0.05, selected to prioritize recall.
4. The state machine checks at most once per 0.25 seconds per track. Two of
   three recent classifications must meet the threshold to issue the initial
   `FALL_SUSPECTED` warning. The posture heuristic checks torso tilt beyond
   60 degrees using at least three valid poses and a down-vote ratio of 0.6.
   Five seconds down can trigger critical `FALL_DETECTED`. Two seconds upright
   clears the incident. The per-track cooldown is 30 seconds.

Occluded keypoints, unfavorable camera angles, and tracking ID changes can
disrupt temporal confirmation. The model requires field validation.

### Model toggles

A toggle increments the affected branch's epoch so stale work can be discarded.
Disabling a branch clears its queue and overlay state. PPE clears its sampling
and stabilizer state. Re-enabled fall analysis starts fresh temporal state.
Disabling Zone hides polygons while retaining the database records.

## 9. Overlay and preview

The overlay uses green for normal, amber for PPE or zone, and red for critical
fall, with a separate warning state. It draws bounding boxes and IDs and can
show FPS, pose and tracking times, latency, and stale drops.

The UI selects raw or annotated JPEGs without changing inference. The AI
publishes both variants at quality 78, with a default cap of 10 FPS. A single
worker uploads the pair and drops new previews while the previous pair is
in flight.

## 10. Events and integration

The contract is implemented in `visionguard_ai.domain.events`. In-memory
frames and analytics tasks carry NumPy data. Wire events carry event IDs,
camera and track IDs, a detection timestamp, type, severity, and evidence
state. PPE adds codes, fall adds confidence, and zone adds a zone ID.
Camera status has its own event type. The timestamps describe capture time
and the UUID supports deduplication.

The EventBus holds 200 items by default and sends them on a worker thread
using `AI_SERVICE_TOKEN`. It retries network errors and HTTP
408/425/429/5xx with exponential backoff. A critical event can displace an old
item when the queue fills. The queue lives in memory, so a crash may lose
events that are still pending.

The camera process sends status when capture changes state and publishes FPS,
latency, and last-frame telemetry about every two seconds.

## 11. Evidence

`EvidenceCapture` samples about eight FPS with a two-slot input queue and
holds five seconds of pre-event frames. PPE, zone, and suspected fall produce
an annotated JPEG. Confirmed falls also produce an H.264 MP4 with approximately
five seconds before and after the event, using YUV420p and fast start.

The local spool holds evidence and `.job.json` manifests so the uploader can
retry after restart.

```text
AI -> API: request write lease
API -> AI: short-lived SAS write URL
AI -> Azure Blob: PUT evidence
AI -> API: complete or fail
API -> Azure Blob: verify metadata before setting READY
```

PostgreSQL stores keys and metadata. The API signs evidence read URLs on demand
and holds the Azure credentials.

## 12. API persistence

FastAPI authenticates internal requests, validates typed payloads, calls the
service layer, commits to PostgreSQL, and broadcasts WebSocket events.
Internal routes cover registration, configuration and ACKs, telemetry,
previews, events, camera status, and evidence.

| Table | Data |
|---|---|
| `users` | Gmail account, password hash, role |
| `cameras` | Source, status, desired/applied config, revision, telemetry |
| `zones` | Per-camera polygon JSON |
| `violations` | Event, track, type, severity, confidence, zone, and PPE codes |
| `evidence_objects` | Blob key, kind, content type, size, ETag, status |
| `system_events` | Camera status history |

Camera and zone deletion is soft. Event IDs are unique. Evidence is unique by
`(violation_id, kind)`. Default retention deletes violations older than three
days and keeps the 500 newest when capacity reaches 1,000.

## 13. Product REST and WebSocket

Register and sign in with Gmail and a password to receive a JWT. The
`USER` role can manage cameras and zones, get telemetry and previews,
and filter violations or request their evidence.

`/ws/alerts` carries JSON alert, configuration, and evidence envelopes.
`/ws/cameras/{camera_id}?overlay=true|false` serves binary JPEG previews.
The JWT is passed in a WebSocket subprotocol. The REST snapshot can serve
the latest JPEG during interruptions. Both the frame store and connection
manager live in one API process.

[API notes](api.md)

## 14. React UI

React 19, TypeScript, Vite, React Router, and CSS Modules power the web app.
Nginx serves the production build. The protected UI includes login and
registration, the dashboard camera grid, camera and zone management, model
toggles, violation details and evidence, settings, and help. `CameraLiveFrame`
handles previews. `useAlertsRealtime` refreshes data on events and reconnect.

## 15. Example PPE event

1. OpenCV captures a frame and Triton returns person boxes and keypoints.
2. BoT-SORT assigns `cam1-7` and analytics creates a `PpeTask`.
3. Two matching observations confirm a missing helmet.
4. The EventBus posts a `PPEViolationEvent` and the API persists and broadcasts it.
5. The uploader requests a SAS URL and puts the JPEG in Azure.
6. The API verifies the blob, and the UI requests a read URL to display it.

## 16. Example per-camera configuration change

1. The UI sends `PATCH /api/v1/cameras/2/models`.
2. The API increments the configuration revision and marks it `PENDING`.
3. Camera 2 polls, increments its fall branch epoch, and clears its stale queue and state.
4. The camera process acknowledges the revision. The API marks it `APPLIED` and broadcasts.
5. Other cameras keep their own settings. An offline camera applies its desired revision when it returns.

## 17. Service ports

| Port | Service |
|---:|---|
| 3000 | Web HTTP via Nginx |
| 5432 | PostgreSQL on localhost |
| 8080 | FastAPI REST and WebSocket on localhost |
| 8081 | Adminer on localhost |
| 8000 | Triton HTTP |
| 8001 | Triton gRPC |
| 8002 | Triton metrics |

The AI CLI runs on the camera host. Compose runs infrastructure, API, web, and
optionally Triton. [Operational notes](operational-notes.md)

## 18. Source layout

| Path | Responsibility |
|---|---|
| `services/ai-engine/src/visionguard_ai/domain/events.py` | In-memory and wire contracts |
| `services/ai-engine/src/visionguard_ai/ingest/` | Capture and latest-frame buffer |
| `services/ai-engine/src/visionguard_ai/perception/` | Triton pose client and tracking |
| `services/ai-engine/src/visionguard_ai/analytics/` | Fan-out, PPE, fall, and zone |
| `services/ai-engine/src/visionguard_ai/delivery/` | Events, API client, and evidence |
| `services/ai-engine/src/visionguard_ai/orchestration/` | Camera process and supervisor |
| `services/ai-engine/src/visionguard_ai/visualization/` | Overlays |
| `services/api/src/visionguard_api/` | Routes, services, models, schemas, realtime, and Azure |
| `services/api/migrations/` | Alembic migrations |
| `services/web/src/` | Pages, product features, client, and live camera components |
| `models/triton/` | Triton model definitions |
| `deploy/` | Compose service definitions |

## 19. Backpressure and error handling

| Condition | Behavior |
|---|---|
| Capture outpaces inference | Overwrite the unread frame |
| A frame exceeds the age limit | Drop it before inference |
| An analytics queue fills | Drop its oldest task |
| API event delivery is slow | Send in the background and retry |
| Preview publishing is slow | Skip a preview update |
| A live camera disconnects | Reconnect after backoff |
| Pose inference fails | Log and continue on a later frame |
| Evidence upload fails | Keep the spool for retry |

## 20. Operational limits

Track IDs are camera-local. Occlusion and tracking changes matter for fall
confirmation. Review the debounce and evaluation data when adjusting the fall
threshold. JPEG bandwidth scales with image size, camera count, and audience.
In-memory frames and WebSockets are scoped to one API process. Production
uses deployment-specific secrets and a private evidence container. Reports
remain available through the API.

## 21. Reading the code

Start with `domain/events.py`, then follow `ingest/camera.py`,
`perception/processor.py`, and `analytics/runtime.py`. Read the branch of
interest and follow its delivery through `delivery/event_bus.py` or
`delivery/evidence/`. On the API side, follow the route, service, and database
model. The web clients connect those endpoints to pages and realtime hooks.

Contract changes can affect AI dataclasses, API schemas and database
migrations, TypeScript types, tests, and documentation.

## 22. Contract references

The AI domain defines serialized events. The camera process defines pipeline
orchestration. The Triton `config.pbtxt` files define model I/O. SQLAlchemy and
Alembic describe persistence, and FastAPI routes and Pydantic schemas define
the OpenAPI surface. [API notes](api.md) · [Data flow](data-flow.md)
