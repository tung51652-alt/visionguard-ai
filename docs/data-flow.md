# Data flow

[Editable architecture diagram](assets/system-architecture.drawio)

## 1. Runtime overview

VisionGuard processes USB, video file, RTSP, and HTTP sources per camera. It
tracks people, runs safety analytics, sends events to FastAPI, persists them in
PostgreSQL, and pushes alerts to React over WebSocket. Azure Blob Storage can
store evidence for those alerts.

```text
Camera / video stream
  → Layer 0: OpenCV capture, reconnect, latest-frame buffer
  → Layer 1: YOLO pose inference + decode/NMS + BoT-SORT tracking
  → Layer 2: bounded queues per camera
       ├─ Restricted Zone
       ├─ Fall
       └─ PPE
  → typed SafetyEvent
  → EventBus / internal FastAPI endpoint
  → PostgreSQL, evidence workflow, WebSocket dashboard
```

Each camera owns the `zone`, `fall`, and `ppe` toggles. Disabling a branch
increments its epoch, clears its queue, and drops stale results for that camera.

## 2. Client and API

1. Operators sign in through the React UI.
2. The web client uses FastAPI for cameras, zones, violations, reports, and model configuration.
3. Live view consumes WebSocket frames with a REST snapshot fallback.
4. `useAlertsRealtime` refreshes the dashboard, violations, and camera state when events arrive.
5. The API supplies temporary SAS URLs for private evidence.

FastAPI uses port 8080. Nginx serves the web UI on host port 3000 by default.

## 3. Camera ingestion

`CameraIngest` opens the device, file, or URL with OpenCV and reconnects
interrupted live sources. A frame carries the camera ID and key, capture
timestamp, and dimensions. The one-slot buffer overwrites an unread frame when
a new one arrives, keeping latency bounded when the consumer is slow.

## 4. Pose and tracking

The pose client letterboxes the frame to 640×640, converts BGR to RGB, and sends a
CHW `UINT8` tensor to Triton. It decodes the `(56, 8400)` output into boxes,
confidence scores, and 17 COCO keypoints, runs NMS, and restores the coordinates
to the source frame. BoT-SORT runs in the camera process and assigns track IDs.
`TrackedFrame` carries the observations, original frame, and timestamp.

## 5. Analytics fan-out

`Layer2Runtime.dispatch()` enqueues work per person for enabled models.

- `ZoneTask` carries the box, camera, capture time, and frame dimensions.
- `FallTask` carries the track ID and keypoints for temporal analysis.
- `PpeTask` carries the body crop, relative keypoints, and capture time. The
  default sampling interval is two seconds per track.

Each branch has a consumer thread and a bounded queue of 32 tasks by default.
Metrics report dispatched, dropped, and processed tasks and the queue depth.

## 6. Event delivery

The event contract lives in `visionguard_ai.domain.events`. Analytics emit
`RestrictedZoneEvent`, `FallSuspectedEvent`, `FallDetectedEvent`, and
`PPEViolationEvent`. The EventBus delivers them to the internal API. FastAPI
validates the service token and payload, stores the event, and broadcasts it.
The sender handles retries independently of the analytics queues.

## 7. Evidence and storage

1. The API records evidence metadata and signs a temporary SAS write URL.
2. The uploader PUTs images or clips directly to Azure Blob Storage.
3. The API verifies the blob and updates the evidence status.
4. The web client requests a SAS read URL when an authorized user opens evidence.

Local deployments can store events with Azure unconfigured. Evidence upload
requires an Azure configuration.

## 8. Retention and health

The worker periodically applies the configured retention policy. The defaults
delete violations older than three days and retain the latest 500 when the
capacity threshold reaches 1,000. The API exposes liveness and readiness
endpoints. Triton exposes HTTP and gRPC plus metrics on port 8002. PostgreSQL
keeps its data in a Compose volume across restarts.

## 9. Offline model workflow

The notebooks train the fall model. The export scripts convert PyTorch and Keras
models to ONNX. Triton loads the exported artifacts from `models/triton/`.
Both research workflows run offline from the camera pipeline.

## 10. Runtime defaults

Track IDs are camera-local. Queues can drop old frames or tasks to maintain
low latency. Model toggles affect one camera at a time. Zone and fall default to
enabled, and PPE defaults to disabled. The API persists alerts before the web
UI receives them.
