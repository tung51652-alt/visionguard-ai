# Models and safety analytics

The runtime uses `yolo_pose`, `fall_model`, and four PPE classifiers
(`ppe_head`, `ppe_face`, `ppe_hand`, `ppe_torso`). Zone analytics use geometry.

## 1. YOLO Pose

`yolo_pose` detects people and 17 COCO keypoints on the full frame. Triton
serves the model over gRPC. Python runs preprocessing, decoding, NMS, and
tracking.

1. Read the BGR frame from ingestion.
2. Letterbox to 640×640 while preserving the aspect ratio.
3. Convert BGR to RGB and HWC to CHW.
4. Send a `UINT8` batch with shape `(1, 3, 640, 640)`. The ONNX graph normalizes the input.

Triton returns a `(56, 8400)` tensor with box centers and sizes, detection
confidence, and 17 sets of keypoint coordinates and confidence. The client
filters by confidence (default 0.25), runs NumPy NMS (default 0.45 IoU), removes
the letterbox padding, and maps coordinates back to the original frame.

BoT-SORT assigns the track ID. All three analytics branches consume the resulting
`TrackedFrame`.

## 2. Fall detection

The Compact Temporal Transformer classifies a sequence of keypoints for one
track. `TrackKeypointBuffer` uses capture timestamps, a one-second inference
window, and three seconds of retention. The preprocessor mirrors the training
notebook.

1. Center the 17 keypoints at the hips, with the shoulders as a fallback,
   and scale by the torso.
2. Mark invalid keypoints as NaN and interpolate them over time.
3. Resample to `max_frames` from the inference configuration, currently 60.
4. Combine 51 pose features (17 × x, y, confidence) with 34 velocities.
5. Produce a `(60, 85)` tensor. Skip predictions with fewer than `min_real_points` observations.

`TritonFallDetector` returns the model's probability. `FallDecision` uses the
threshold in `weights/fall_model/inference_config.json`, M-of-N debounce, and
a per-track cooldown.

- `FallSuspectedEvent` records the initial warning. `HeuristicFallDetector`
  provides a warning path based on torso posture alongside the model.
- `FallDetectedEvent` records a critical fall after the person stays down for
  `still_down_confirmation_seconds`, currently five seconds.
- The incident recovers after `recovery_confirmation_seconds` of stable upright
  posture, currently two seconds.
- A track retains its incident state across an invalid frame. A new track ID
  starts its own temporal state.

## 3. PPE

| Model | Crop | Classes | Violation |
|---|---|---|---|
| `ppe_head` | Head | 0 helmet, 1 no helmet | `NO_HELMET` |
| `ppe_face` | Face | 0 glasses, 1 no glasses | `NO_GLASSES` |
| `ppe_hand` | Hand | 0 gloves, 1 no gloves | `NO_GLOVES` |
| `ppe_torso` | Torso | 0 no vest, 1 vest | `NO_VEST` |

Each crop is resized to 128×128, converted to RGB, normalized with `/255`, and
reordered to FP32 CHW before gRPC inference. `PPEDetector` combines the four
results into violation flags. The runtime schedules each track at the
`ppe_interval_s` cadence, with a default of two seconds.

`PPEStateStabilizer` requires two matching observations before a state change.
A stable change with any violation emits `PPEViolationEvent`. A stable clean
result clears the visible PPE state so a later violation can emit another event.

## 4. Zone analytics

`ZoneChecker` scales normalized polygon coordinates to the frame dimensions
and checks the bottom center of the bounding box. A configurable debounce
requires consecutive observations in the polygon before it emits a
`RestrictedZoneEvent`.

## 5. Tracking

BoT-SORT assigns IDs scoped to one camera runtime. Long occlusions, tracker
resets, or video loops can end the continuity of a track.

## 6. Per-camera model settings

`Layer2Control` supports `zone`, `fall`, and `ppe`. The runtime updates the
configuration under a lock and increments the epoch of each changed branch.
Disabling a branch clears its queue. Consumers discard stale work, and PPE
clears its stabilization state. Each camera owns its own controls.

## 7. Failure handling

Triton errors and invalid crops are handled in the respective branches.
Bounded queues continue to prioritize newer frames. The `dropped` metric
records overload. Changes to the model, thresholds, and windows should stay
aligned with the exported model's preprocessing contract.
