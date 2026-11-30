"""Training-compatible fall feature extraction and temporal keypoint buffering."""

import json
from collections import deque
from pathlib import Path

import numpy as np

COCO_KEYPOINTS = [
    "nose",
    "left_eye",
    "right_eye",
    "left_ear",
    "right_ear",
    "left_shoulder",
    "right_shoulder",
    "left_elbow",
    "right_elbow",
    "left_wrist",
    "right_wrist",
    "left_hip",
    "right_hip",
    "left_knee",
    "right_knee",
    "left_ankle",
    "right_ankle",
]
KP = {name: i for i, name in enumerate(COCO_KEYPOINTS)}

_XY_COLS = [i for i in range(51) if i % 3 != 2]
_CONF_COLS = [i for i in range(51) if i % 3 == 2]


class FallConfig:
    """Inference contract exported by the training notebook."""

    def __init__(
        self,
        max_frames,
        num_features,
        min_keypoint_confidence,
        threshold,
        window_seconds=1.0,
        min_real_points=8,
        still_down_confirmation_seconds=5.0,
        recovery_confirmation_seconds=2.0,
        still_down_vote_ratio=0.6,
        still_down_min_valid_frames=3,
    ):
        self.max_frames = int(max_frames)
        self.num_features = int(num_features)
        self.min_kp_conf = float(min_keypoint_confidence)
        self.threshold = float(threshold)
        self.window_seconds = float(window_seconds)
        self.min_real_points = int(min_real_points)
        self.still_down_confirmation_seconds = float(still_down_confirmation_seconds)
        self.recovery_confirmation_seconds = float(recovery_confirmation_seconds)
        self.still_down_vote_ratio = float(still_down_vote_ratio)
        self.still_down_min_valid_frames = int(still_down_min_valid_frames)

    @classmethod
    def from_json(cls, path, *, threshold: float | None = None):
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        notes = raw.get("_notes", {})
        cfg = cls(
            max_frames=raw["max_frames"],
            num_features=raw["num_features"],
            min_keypoint_confidence=raw["min_keypoint_confidence"],
            threshold=raw["threshold"] if threshold is None else threshold,
            window_seconds=notes.get("window_seconds_realtime", 1.0),
            min_real_points=notes.get("min_real_points_per_window", 8),
            still_down_confirmation_seconds=notes.get("still_down_confirmation_seconds", 5.0),
            recovery_confirmation_seconds=notes.get("recovery_confirmation_seconds", 2.0),
            still_down_vote_ratio=notes.get("still_down_vote_ratio", 0.6),
            still_down_min_valid_frames=notes.get("still_down_min_valid_frames", 3),
        )
        if raw["keypoint_order"] != COCO_KEYPOINTS:
            raise ValueError("keypoint_order in config differs from COCO_KEYPOINTS")
        return cfg


# ---------------------------------------------------------------------------
# Notebook-port preprocessing (do not "improve" without retraining the model)
# ---------------------------------------------------------------------------


def _midpoint(pose, left_name, right_name, min_conf):
    pts = []
    for name in (left_name, right_name):
        p = pose[KP[name]]
        if np.isfinite(p[:2]).all() and p[2] >= min_conf:
            pts.append(p[:2])
    return np.mean(pts, axis=0) if pts else None


def normalize_pose_frame(pose_17x3, min_conf):
    """(17, 3) raw pixels -> (51,) hip-centered, torso-scaled; invalid xy = NaN."""
    pose = np.asarray(pose_17x3, dtype=np.float32).reshape(17, 3).copy()
    hip = _midpoint(pose, "left_hip", "right_hip", min_conf)
    shoulder = _midpoint(pose, "left_shoulder", "right_shoulder", min_conf)
    center = hip if hip is not None else shoulder
    if center is None:
        out = np.full_like(pose, np.nan)
        out[:, 2] = np.nan_to_num(pose[:, 2], nan=0.0)
        return out.reshape(-1)

    scale_candidates = []
    if hip is not None and shoulder is not None:
        scale_candidates.append(np.linalg.norm(shoulder - hip))
    for a, b in [("left_shoulder", "right_shoulder"), ("left_hip", "right_hip")]:
        pa, pb = pose[KP[a]], pose[KP[b]]
        if (
            pa[2] >= min_conf
            and pb[2] >= min_conf
            and np.isfinite(pa[:2]).all()
            and np.isfinite(pb[:2]).all()
        ):
            scale_candidates.append(np.linalg.norm(pa[:2] - pb[:2]))
    scale = next((s for s in scale_candidates if np.isfinite(s) and s > 1e-4), None)
    if scale is None:
        out = np.full_like(pose, np.nan)
        out[:, 2] = np.nan_to_num(pose[:, 2], nan=0.0)
        return out.reshape(-1)

    valid = (pose[:, 2] >= min_conf) & np.isfinite(pose[:, :2]).all(axis=1)
    pose[:, :2] = (pose[:, :2] - center) / scale
    pose[~valid, :2] = np.nan
    pose[:, 2] = np.nan_to_num(pose[:, 2], nan=0.0)
    return pose.reshape(-1)


def interpolate_missing(sequence_51):
    """Time-interpolate NaN xy (edges clamped to nearest valid), conf -> [0, 1]."""
    seq = np.asarray(sequence_51, dtype=np.float32).copy()
    t = np.arange(len(seq))
    for col in _XY_COLS:
        values = seq[:, col]
        valid = np.isfinite(values)
        if not valid.any():
            seq[:, col] = 0.0
        elif not valid.all():
            seq[:, col] = np.interp(t, t[valid], values[valid])
    conf = seq[:, _CONF_COLS]
    seq[:, _CONF_COLS] = np.clip(np.nan_to_num(conf, nan=0.0), 0.0, 1.0)
    return seq


def resample_sequence(sequence, target_len):
    sequence = np.asarray(sequence, dtype=np.float32)
    if len(sequence) == target_len:
        return sequence.copy()
    old_t = np.linspace(0.0, 1.0, len(sequence))
    new_t = np.linspace(0.0, 1.0, target_len)
    return np.stack(
        [np.interp(new_t, old_t, sequence[:, j]) for j in range(sequence.shape[1])],
        axis=1,
    ).astype(np.float32)


def resample_sequence_at_timestamps(sequence, timestamps, target_len):
    """Resample a sequence onto evenly spaced capture timestamps."""
    sequence = np.asarray(sequence, dtype=np.float32)
    timestamps = np.asarray(timestamps, dtype=np.float64)
    if len(sequence) != len(timestamps):
        raise ValueError("sequence and timestamps must have the same length")
    if len(sequence) == 1:
        return np.repeat(sequence, target_len, axis=0)
    unique_times, unique_indices = np.unique(timestamps, return_index=True)
    sequence = sequence[unique_indices]
    if len(unique_times) == 1:
        return np.repeat(sequence[:1], target_len, axis=0)
    target_times = np.linspace(unique_times[0], unique_times[-1], target_len)
    return np.stack(
        [
            np.interp(target_times, unique_times, sequence[:, col])
            for col in range(sequence.shape[1])
        ],
        axis=1,
    ).astype(np.float32)


def add_motion_features(sequence_51):
    """(T, 51) -> (T, 85): append per-joint xy velocity clipped to [-5, 5]."""
    xy = sequence_51[:, _XY_COLS]
    velocity = np.diff(xy, axis=0, prepend=xy[:1])
    velocity = np.clip(velocity, -5.0, 5.0)
    return np.concatenate([sequence_51, velocity], axis=1).astype(np.float32)


# ---------------------------------------------------------------------------
# Runtime blocks
# ---------------------------------------------------------------------------


class TrackKeypointBuffer:
    """[1] Timestamp-based sliding window of raw (17, 3) keypoints per track."""

    def __init__(self, window_seconds=1.0, retention_seconds=3.0):
        self.window_seconds = float(window_seconds)
        self.retention_seconds = float(retention_seconds)
        self._buffers = {}  # track_id -> deque of (timestamp, (17, 3) array)

    def push(self, track_id, keypoints_17x3, timestamp):
        buf = self._buffers.setdefault(track_id, deque())
        buf.append((float(timestamp), np.asarray(keypoints_17x3, dtype=np.float32)))
        cutoff = timestamp - self.retention_seconds
        while buf and buf[0][0] < cutoff:
            buf.popleft()

    def window(self, track_id, now):
        """Frames inside [now - window_seconds, now], oldest first."""
        return [keypoints for _, keypoints in self.timed_window(track_id, now)]

    def timed_window(self, track_id, now):
        """Timestamped frames inside [now - window_seconds, now], oldest first."""
        buf = self._buffers.get(track_id)
        if not buf:
            return []
        start = now - self.window_seconds
        return [(ts, kps) for ts, kps in buf if ts >= start]

    def drop_track(self, track_id):
        self._buffers.pop(track_id, None)

    def prune(self, now):
        stale = [
            tid
            for tid, buf in self._buffers.items()
            if not buf or buf[-1][0] < now - self.retention_seconds
        ]
        for tid in stale:
            del self._buffers[tid]


class FallPreprocessor:
    """[2] Raw keypoint frames -> the exact (max_frames, 85) tensor of training."""

    def __init__(self, config: FallConfig):
        self.config = config

    def transform(self, frames):
        """
        frames: list of (17, 3) raw-pixel keypoint arrays, oldest first.
        Returns (max_frames, num_features) float32, or None when the window is
        too sparse to trust (caller should skip prediction, not guess).
        """
        if len(frames) < self.config.min_real_points:
            return None
        normalized = np.stack([normalize_pose_frame(f, self.config.min_kp_conf) for f in frames])
        sequence = resample_sequence(interpolate_missing(normalized), self.config.max_frames)
        features = add_motion_features(sequence)
        if features.shape != (self.config.max_frames, self.config.num_features):
            raise ValueError(f"Unexpected feature shape {features.shape}")
        return features

    def transform_timed(self, timed_frames):
        """Like transform, but resamples against capture timestamps."""
        if len(timed_frames) < self.config.min_real_points:
            return None
        timestamps, frames = zip(*timed_frames, strict=False)
        normalized = np.stack(
            [normalize_pose_frame(frame, self.config.min_kp_conf) for frame in frames]
        )
        sequence = resample_sequence_at_timestamps(
            interpolate_missing(normalized), timestamps, self.config.max_frames
        )
        features = add_motion_features(sequence)
        if features.shape != (self.config.max_frames, self.config.num_features):
            raise ValueError(f"Unexpected feature shape {features.shape}")
        return features
