import argparse
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description="Export YOLO weights to ONNX")
    parser.add_argument("--pose-weights", type=Path, default=Path("weights/yolov8n-pose.pt"))
    parser.add_argument("--ppe-weights-dir", type=Path, default=Path("weights/PPE_weights"))
    args = parser.parse_args()

    from ultralytics import YOLO

    yolo_models = [
        args.pose_weights,
        args.ppe_weights_dir / "head_best.pt",
        args.ppe_weights_dir / "face_best.pt",
        args.ppe_weights_dir / "hand_best.pt",
        args.ppe_weights_dir / "torso_best.pt",
    ]
    for weight_path in yolo_models:
        model = YOLO(str(weight_path))
        model.export(
            format="onnx",
            dynamic=True,  # Allow for dynamic batching
            opset=14,  # OpenVINO requirement
        )
        print(f"Exported ONNX model for {weight_path}")


if __name__ == "__main__":
    main()
