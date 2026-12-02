# Data flow

## Capture to analytics

1. `ingest.camera` opens a USB device, stream or file and emits a
   `CapturedFrame` with camera IDs, dimensions, capture time and BGR pixels.
   Live sources reconnect after a failure. Files are paced at their recorded
   frame rate and stop at EOF unless `--loop-video` is set. A loop resets
   tracker, analytics, overlay and evidence capture state.
2. `ingest.frame_buffer.LatestFrameBuffer` replaces any unread frame.
   `orchestration.camera_process` discards frames older than the configured
   limit before inference (250 ms by default).
3. `perception.pose_client` letterboxes to 640 × 640, swaps BGR for RGB and
   sends UINT8 CHW data over gRPC. It filters detections, runs NMS and restores
   source-frame coordinates. `perception.processor` pairs the detections and
   keypoints with BoT-SORT tracks and returns a `TrackedFrame`.
4. `analytics.runtime` sends work to the enabled branches. Each branch has an
   independent bounded queue that drops the oldest item on overflow.
   Zone checks a track's bounding-box bottom center against its camera polygons
   and emits on confirmed entry. Fall uses timestamped keypoints, model scores
   and posture checks. PPE classifies body-part crops and emits on a change to
   a stable violating state. [Model cards](../models/README.md)

## Camera control

The host engine registers cameras on startup when publishing is configured.
Registration supplies the initial branch settings for new cameras. Existing
camera rows keep operator-owned settings. The dashboard edits model switches
and zone polygons through the API, which advances the camera's desired revision.
`delivery.api_client` polls about once a second by default, applies the
revision, and acknowledges success or failure. The dashboard displays
`PENDING`, `APPLIED`, `FAILED`, or `OFFLINE`. Changing or disabling a
branch invalidates in-flight work for its previous epoch. Disabling it also
clears queued tasks and the relevant overlay state. Zone polygons are stored
in normalized coordinates and scaled to the frame at runtime.

## Events, preview and telemetry

- `delivery.event_bus` sends typed safety and camera status events over
  internal HTTP. The bounded queue favors critical alerts under pressure, and
  transient delivery failures are retried. The API uses the event UUID for
  idempotency and broadcasts new events after persistence. [API routes](api.md)
- The engine publishes processing FPS, latency and last-frame time about every
  two seconds. Capture-to-tracking latency runs from the frame timestamp through the end of
  tracking. It includes the wait in the frame buffer.
- The preview publisher makes raw and annotated JPEGs at quality 78, capped at
  10 FPS by default. It skips updates while the previous pair is uploading.
  FastAPI stores the latest frame per variant and sends binary JPEGs to
  subscribers. The browser loads a REST snapshot at startup and reconnects
  the WebSocket if it closes.

## Evidence

If enabled, `delivery.evidence.capture` encodes a JPEG for zone, PPE and fall
events. Confirmed falls can include an H.264 MP4 clip built from a rolling
buffer and post-event frames. The defaults sample at 8 FPS with five seconds
on either side of the event. FFmpeg uses YUV420p and fast start for browser
playback.

The uploader records pending jobs in a local spool. It requests signed
uploads from the API after event ingestion, then PUTs the bytes to Azure Blob
Storage or the API's local file endpoint. The API verifies the uploaded
objects before marking them ready. On failure the uploader attempts to report
the failure and retains local files for retry. The browser gets a temporary
signed read URL when an authenticated user requests ready evidence.
[Evidence lifecycle decision](adr/0005-evidence-upload-lifecycle.md)

The API retention worker removes violations beyond the configured age, then
prunes the oldest rows if the count meets the configured limit. It deletes
associated blobs when configured and skips the row for that sweep if blob
deletion fails.
