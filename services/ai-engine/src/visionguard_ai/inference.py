"""Compose the pose, fall and PPE inference implementations for a camera."""

from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from typing import Protocol

import numpy as np

from visionguard_ai.analytics.fall.classifier import TritonFallDetector
from visionguard_ai.analytics.ppe.classifier import PPEDetector
from visionguard_ai.perception.pose_client import PoseClient
from visionguard_ai.settings import InferenceBackend


class PoseInference(Protocol):
    def infer(self, frame_bgr: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]: ...


class FallInference(Protocol):
    def predict(self, features_60x85: np.ndarray) -> float: ...


class PPEInference(Protocol):
    def detect_violations(self, crops: dict[str, np.ndarray | None]) -> dict[str, int]: ...


@dataclass(frozen=True)
class CameraInference:
    pose: PoseInference
    create_fall: Callable[[], FallInference]
    create_ppe: Callable[[], PPEInference]


def create_inference(
    backend: InferenceBackend, *, url: str, confidence: float, iou: float, camera_id: int
) -> CameraInference:
    if backend == "mock":
        from visionguard_ai.demo.inference import MockFallDetector, MockPoseClient, MockPPEDetector

        return CameraInference(MockPoseClient(), MockFallDetector, MockPPEDetector)
    return CameraInference(
        PoseClient(url=url, conf_thresh=confidence, iou_thresh=iou),
        partial(TritonFallDetector, url=url),
        partial(PPEDetector, triton_url=url, camera_id=camera_id),
    )
