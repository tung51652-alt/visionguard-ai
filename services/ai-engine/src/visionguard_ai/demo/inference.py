"""Deterministic inference substitutes with the production model interfaces."""

import cv2
import numpy as np

from visionguard_ai.analytics.fall.preprocessing import KP
from visionguard_ai.demo.scenario import BARE_HEAD_BGR, FactoryFrame, factory_poses


class MockPoseClient:
    def infer(self, frame_bgr: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        if not isinstance(frame_bgr, FactoryFrame):
            raise ValueError("Mock pose inference requires a frame from demo://factory")
        height, width = frame_bgr.shape[:2]
        poses = factory_poses(frame_bgr.scene_time, width, height)
        xy = poses[:, :, :2]
        padding = np.array((13 * width / 640, 13 * height / 360), dtype=np.float32)
        boxes = np.concatenate((xy.min(axis=1) - padding, xy.max(axis=1) + padding), axis=1)
        scores = np.full(len(poses), 0.99, dtype=np.float32)
        return boxes, scores, poses


class MockFallDetector:
    def predict(self, features_60x85: np.ndarray) -> float:
        # The latest feature row contains hip-centered, torso-scaled COCO joints.
        pose = features_60x85[-1, :51].reshape(17, 3)
        shoulders = (pose[KP["left_shoulder"], :2] + pose[KP["right_shoulder"], :2]) / 2
        hips = (pose[KP["left_hip"], :2] + pose[KP["right_hip"], :2]) / 2
        dx, dy = shoulders - hips
        return 0.99 if abs(dx) > 2 * abs(dy) else 0.0


class MockPPEDetector:
    def detect_violations(self, crops: dict[str, np.ndarray | None]) -> dict[str, int]:
        # The marker is part of the scene and remains visible in the real head crop.
        head = crops.get("head")
        no_helmet = (
            head is not None
            and head.size > 0
            and bool(cv2.countNonZero(cv2.inRange(head, BARE_HEAD_BGR, BARE_HEAD_BGR)))
        )
        return {"no_helmet": int(no_helmet), "no_glasses": 0, "no_gloves": 0, "no_vest": 0}
