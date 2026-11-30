# Models and analytics

The [model cards](../models/README.md) provide the input and output contract,
source, and metrics for each ONNX artifact. The [manifest](../models/manifest.json)
contains the release URL and SHA-256 for each versioned file.

- **Pose and tracking.** `perception.pose_client` applies confidence
  filtering (0.25 by default) and NMS (IoU 0.45). BoT-SORT assigns tracks
  within each camera process, with its appearance Re-ID disabled.
- **Fall.** `analytics.fall.preprocessing` normalizes pose around the hips
  with a shoulder fallback, interpolates missing keypoints, and resamples a
  timestamped window to the model's 60 × 85 input. Sparse windows are
  skipped. The default threshold of 0.05 comes from the packaged inference
  contract. Two qualifying scores out of the last three can raise a warning.
  Posture over time can escalate the incident after five seconds down or
  clear it after two seconds upright by default. [Inference contract](../services/ai-engine/src/visionguard_ai/analytics/fall/inference_config.json)
- **PPE.** `analytics.ppe` derives body-part crops from the box and keypoints.
  The runtime schedules each track at most once every two seconds by
  default. The stabilizer requires two matching observations before
  switching state. A stable change with a violation emits an event.
- **Zone.** `analytics.zone.ZoneChecker` checks the box's bottom center
  against the camera's restricted polygons with OpenCV. It emits one event
  after five consecutive inside observations by default and rearms when the
  track leaves the zone.

Zone and fall are enabled by default for a newly registered camera. PPE can
be enabled in the dashboard or through the engine's initial model options.
Runtime toggles and zone edits apply per camera.
