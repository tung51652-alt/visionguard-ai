"""Render the factory scene and generate matching COCO pose detections."""

from __future__ import annotations

import math

import cv2
import numpy as np

FACTORY_SOURCE = "demo://factory"
ZONE_NAME = "Restricted loading bay"
ZONE_POLYGON = ((0.735, 0.59), (0.96875, 0.59), (0.96875, 0.90), (0.735, 0.90))
LOOP_SECONDS = 36
BARE_HEAD_BGR = (199, 91, 223)
HELMET_BGR = (78, 212, 252)

# COCO keypoint order, with the standing hip midpoint at the origin.
_STANDING = np.array(
    [
        (0, -54),
        (-3, -57),
        (3, -57),
        (-7, -54),
        (7, -54),
        (-11, -35),
        (11, -35),
        (-17, -18),
        (17, -18),
        (-20, -3),
        (20, -3),
        (-7, 0),
        (7, 0),
        (-9, 25),
        (9, 25),
        (-12, 50),
        (12, 50),
    ],
    dtype=np.float32,
)
_BONES = (
    (0, 5),
    (0, 6),
    (5, 6),
    (5, 7),
    (7, 9),
    (6, 8),
    (8, 10),
    (5, 11),
    (6, 12),
    (11, 12),
    (11, 13),
    (13, 15),
    (12, 14),
    (14, 16),
)


class FactoryFrame(np.ndarray):
    """Carry scene time on the original image through the latest-frame buffer."""

    scene_time: float


def factory_poses(seconds: float, width: int, height: int) -> np.ndarray:
    """Return poses for the walker, worker without a helmet, and fall subject."""
    t = seconds % LOOP_SECONDS
    walk = float(np.interp(t, (0, 1, 5, 10, 15, LOOP_SECONDS), (410, 410, 545, 545, 410, 410)))
    walker = _STANDING.copy()
    if 1 < t < 5 or 10 < t < 15:
        stride = 6 * math.sin(t * math.tau * 1.6)
        walker[[13, 15], 0] += stride
        walker[[14, 16], 0] -= stride
    walker += (walk, 217)

    worker = _STANDING + (135, 216)
    tilt = float(np.interp(t, (0, 5, 6, 16, 17, LOOP_SECONDS), (0, 0, 1, 1, 0, 0)))
    angle = tilt * math.pi / 2
    cos, sin = math.cos(angle), math.sin(angle)
    faller = _STANDING @ np.array(((cos, sin), (-sin, cos)), dtype=np.float32)
    faller += (278, 214 + 39 * tilt)

    poses = np.ones((3, 17, 3), dtype=np.float32)
    poses[:, :, :2] = np.stack((walker, worker, faller)) * (width / 640, height / 360)
    return poses


def render_factory(seconds: float, width: int, height: int) -> FactoryFrame:
    """Draw the scene at the same instant used by pose inference."""
    frame = np.full((height, width, 3), (44, 37, 29), dtype=np.uint8).view(FactoryFrame)
    frame.scene_time = seconds
    scale = min(width / 640, height / 360)
    floor_y = int(height * 0.55)
    frame[floor_y:] = (56, 49, 42)
    polygon = np.rint(np.asarray(ZONE_POLYGON) * (width, height)).astype(np.int32)
    cv2.fillConvexPoly(frame, polygon, (54, 62, 88))
    cv2.polylines(frame, [polygon], True, (83, 184, 244), max(1, round(2 * scale)), cv2.LINE_AA)
    cv2.putText(
        frame,
        "SIMULATED FACTORY",
        (round(18 * scale), height - round(18 * scale)),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.66 * scale,
        (230, 224, 210),
        max(1, round(scale)),
        cv2.LINE_AA,
    )

    poses = factory_poses(seconds, width, height)
    for index, pose in enumerate(poses):
        points = [tuple(point) for point in np.rint(pose[:, :2]).astype(int)]
        for start, end in _BONES:
            cv2.line(
                frame,
                points[start],
                points[end],
                (199, 226, 221),
                max(1, round(3 * scale)),
                cv2.LINE_AA,
            )
        head = BARE_HEAD_BGR if index == 1 and seconds % LOOP_SECONDS < 14 else HELMET_BGR
        cv2.circle(frame, points[0], max(2, round(9 * scale)), head, -1)
    return frame


class FactoryStream:
    """An infinite, paced-by-ingest synthetic camera."""

    def __init__(self, width: int, height: int, fps: int) -> None:
        self.width = width
        self.height = height
        self.fps = max(fps, 1)
        self._frame_index = 0

    def open(self) -> None:
        self._frame_index = 0

    def read(self) -> FactoryFrame:
        seconds = self._frame_index / self.fps
        self._frame_index += 1
        return render_factory(seconds, self.width, self.height)

    def frame_interval_seconds(self) -> float:
        return 1 / self.fps

    def release(self) -> None:
        pass
