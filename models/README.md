# VisionGuard model cards

Triton serves these version 1 ONNX artifacts using its ONNX Runtime backend.
The per-model `config.pbtxt` files define the serving contract. Shapes below
include batch dimension `N`. The [manifest](manifest.json) pins the SHA-256 of
each file from the original Triton model repository.

From the project root, run `make models` to download the six files from the
[`models-v1` release](https://github.com/tung51652-alt/visionguard-ai/releases/tag/models-v1)
and verify their SHA-256 checksums. Files already on disk are verified and kept.
For a local copy of a Triton model repository, use
`make models MODEL_ARGS='--local-from /path/to/triton_model_repo'`. For a
mirror, set `MODELS_BASE_URL` to the directory serving the six
`<name>.onnx` files.

## yolo_pose

- **Task** — Detect people and localize 17 COCO keypoints per person.
- **Input** — `images_u8`, UINT8 `[N, 3, 640, 640]`, letterboxed RGB in CHW order.
  The ONNX graph casts to FP32 and divides by 255.
- **Output** — `output0`, FP32 `[N, 56, anchors]` (typically 8,400 anchors).
  Each anchor has box center and size, confidence, and 17 `(x, y, score)`
  keypoints. The engine filters detections, applies NMS and maps coordinates
  back to the source frame before tracking.
- **Source and training** — Ultralytics YOLO11n-pose weights exported through
  the pose export script. VisionGuard-specific fine-tuning details are TBD.
  [Export script](../research/export/export_pose.py)
- **Metrics** — VisionGuard pose and field metrics TBD.

## fall_model

- **Task** — Score a sequence of poses for a single track for fall classification.
- **Input** — `pose_sequence`, FP32 `[N, 60, 85]`. Each step has 51 normalized
  pose values and 34 joint velocity values.
- **Output** — `fall_probability`, FP32 `[N, 1]`. The runtime uses a score
  threshold and debounce for the warning, then uses posture to check whether
  the person stays down or recovers.
- **Source and training** — A Keras Compact Temporal Transformer trained on
  staged falls from the Multiple Cameras Fall Dataset with YOLO11n-pose
  keypoints. [Training notebook](../research/notebooks/fall_detection_training.ipynb) · [ONNX export](../research/export/export_fall.py)
- **Metrics** — The held-out notebook split reported ROC-AUC 0.842 and PR-AUC
  0.855. At the deployed default threshold of 0.05, fall recall was 0.70 and
  precision was 0.83. Field metrics TBD. [Notebook results](../research/notebooks/README.md#test-results)

## PPE classifiers

All four models use body-part crops. The engine resizes each crop to
128 × 128, converts BGR to RGB CHW and divides pixel values by 255. It selects
the highest-scoring class and stabilizes per-track observations before
publishing a violation. The [PPE export script](../research/export/export_ppe.py)
uses the original Ultralytics checkpoints. Detailed training data and
evaluation records are TBD for all four models.

| Model | Task | Input | Output | Source checkpoint | Metrics |
|---|---|---|---|---|---|
| `ppe_head` | Check for a helmet in the head crop | `images`, FP32 `[N, 3, 128, 128]` | `output0`, FP32 `[N, 2]`. Class 0 helmet, class 1 no helmet. | `head_best.pt` | TBD |
| `ppe_face` | Check for glasses in the face crop | `images`, FP32 `[N, 3, 128, 128]` | `output0`, FP32 `[N, 2]`. Class 0 glasses, class 1 no glasses. | `face_best.pt` | TBD |
| `ppe_hand` | Check for gloves in the hand crop | `images`, FP32 `[N, 3, 128, 128]` | `output0`, FP32 `[N, 2]`. Class 0 gloves, class 1 no gloves. | `hand_best.pt` | TBD |
| `ppe_torso` | Check for a vest in the torso crop | `images`, FP32 `[N, 3, 128, 128]` | `output0`, FP32 `[N, 2]`. Class 0 no vest, class 1 vest. | `torso_best.pt` | TBD |
