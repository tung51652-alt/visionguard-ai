"""
Fall detection branch — 4-block pipeline matching the delivered model.

The model (Compact Temporal Transformer, trained in research/notebooks/fall_detection_training.ipynb on
Multiple Cameras Fall Dataset, keypoints from YOLO11n-pose) consumes a window of
shape (60, 85): 51 normalized pose values (17 COCO keypoints x x,y,conf) plus
34 joint velocities.

Preprocessing here MUST mirror the training notebook exactly — any drift
silently degrades accuracy without raising errors. The functions
`normalize_pose_frame`, `interpolate_missing`, `resample_sequence` and
`add_motion_features` are line-for-line ports of the notebook (pandas replaced
with equivalent numpy; verified by unit tests in tests/unit/test_fall_preprocessing.py).

`analytics/fall/inference_config.json` is the source of truth for keypoint
order, min confidence, window length and decision threshold.

Blocks:
    [1] TrackKeypointBuffer  — timestamp-based ring buffer per track
    [2] FallPreprocessor     — raw keypoint frames -> (60, 85) tensor
    [3] TritonFallDetector   — gRPC call to the fall_model on Triton
    [4] FallDecision         — threshold + M-of-N debounce + per-track cooldown

HeuristicFallDetector is kept as an independent safety net (WARNING severity):
the model's fall recall is 0.45 at the shipped threshold, so a second detector
with different failure modes meaningfully reduces missed falls.
"""
