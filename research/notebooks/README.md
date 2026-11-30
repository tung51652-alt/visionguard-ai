# Notebooks

## Fall detection training

`fall_detection_training.ipynb` is the source for the fall model's preprocessing.
The runtime ports those transformations to NumPy. [Fall preprocessing](../../services/ai-engine/src/visionguard_ai/analytics/fall/preprocessing.py)

| Item | Value |
|---|---|
| Architecture | Compact Temporal Transformer with Conv1D, two encoders, and d_model 96 |
| Dataset | Multiple Cameras Fall Dataset with 23 chutes and 551 segments |
| Input | `(60, 85)` with 51 normalized pose features and 34 velocities |
| Keypoints | YOLO11n-pose, `imgsz=640` and `conf=0.25` |
| Training | Early stopping at epoch 46 of 100, with a best validation PR-AUC of 0.883 |
| Weights | `weights/fall_model/best_fall_model.keras` at the repository root |
| Export | `research/export/export_fall.py` checks ONNX parity with a tolerance of 1e-4 |

### Test results

The test set had 112 samples, balanced 56/56. It reached ROC-AUC 0.842 and
PR-AUC 0.855.

| Threshold | Fall recall | Fall precision | Accuracy |
|---|---:|---:|---:|
| 0.525 (macro F1, cell 19) | 0.45 | 0.93 | 0.71 |
| 0.05 (F2, cell 22, deployed threshold) | 0.70 | 0.83 | 0.78 |

The deployed threshold prioritizes recall. `FallDecision` uses M-of-N
debounce to control false alarms. The dataset uses staged falls in a lab.
Validation recall was 0.833 and test recall was 0.70. Field validation remains
pending, with a target recall of at least 0.8 on field footage.

### Rerunning the notebook

The notebook targets Kaggle with GPU and internet enabled. Add the dataset
`soumicksarker/multiple-cameras-fall-dataset` and run all cells. The first run
downloads the pose model and extracts poses for 48 videos, caching them in
`pose_cache/`.

Use cell 22 to recalculate the threshold for a different beta, then update
`threshold` in the [packaged inference contract](../../services/ai-engine/src/visionguard_ai/analytics/fall/inference_config.json).
This threshold change uses the existing model artifact.

The pose extraction output omits repetitive deprecation warnings. Training
logs, metrics, plots, and the confusion matrix are retained.
