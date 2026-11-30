"""Triton and posture classifiers for fall detection."""

import math

import numpy as np


class TritonFallDetector:
    """[3] gRPC call to fall_model on Triton (Keras model converted to ONNX)."""

    def __init__(self, url='localhost:8001', model_name='fall_model',
                 input_name='pose_sequence', output_name='fall_probability'):
        import tritonclient.grpc as grpcclient
        self._grpcclient = grpcclient
        self.client = grpcclient.InferenceServerClient(url=url)
        self.model_name = model_name
        self.input_name = input_name
        self.output_name = output_name

    def predict(self, features_60x85):
        batch = np.expand_dims(features_60x85.astype(np.float32), axis=0)
        inputs = [self._grpcclient.InferInput(self.input_name, batch.shape, 'FP32')]
        inputs[0].set_data_from_numpy(batch)
        outputs = [self._grpcclient.InferRequestedOutput(self.output_name)]
        response = self.client.infer(
            model_name=self.model_name, inputs=inputs, outputs=outputs
        )
        return float(response.as_numpy(self.output_name).ravel()[0])


class HeuristicFallDetector:
    """
    Model-free safety net (WARNING severity), independent failure modes from
    the transformer: flags when the torso tilts far from vertical over the
    recent frames. Operates on RAW keypoints, not the normalized tensor.
    """

    L_SHOULDER, R_SHOULDER, L_HIP, R_HIP = 5, 6, 11, 12

    def __init__(self, angle_threshold_deg=60.0, min_conf=0.3):
        self.angle_threshold_deg = angle_threshold_deg
        self.min_conf = min_conf

    def _frame_vote(self, keypoints):
        kps = np.asarray(keypoints, dtype=np.float32)
        parts = kps[[self.L_SHOULDER, self.R_SHOULDER, self.L_HIP, self.R_HIP]]
        if (parts[:, 2] < self.min_conf).any() or not np.isfinite(parts).all():
            return None
        shoulder_mid = (parts[0, :2] + parts[1, :2]) / 2
        hip_mid = (parts[2, :2] + parts[3, :2]) / 2
        spine = shoulder_mid - hip_mid
        norm = np.linalg.norm(spine)
        if norm == 0:
            return None
        cos_angle = np.clip(
            np.dot(spine / norm, np.array([0.0, -1.0])), -1.0, 1.0
        )
        return math.degrees(math.acos(cos_angle)) > self.angle_threshold_deg

    def _votes(self, frames):
        return [vote for vote in (self._frame_vote(kps) for kps in frames[-5:])
                if vote is not None]

    def predict(self, frames):
        """Return the horizontal-torso vote ratio in [0, 1]."""
        votes = self._votes(frames)
        if not votes:
            return 0.0
        return float(sum(votes)) / len(votes)

    def classify(self, frames, min_valid_frames=3, vote_ratio=0.6):
        """Return True=down, False=upright, None=not enough reliable poses."""
        votes = self._votes(frames)
        if len(votes) < min_valid_frames:
            return None
        return float(sum(votes)) / len(votes) >= vote_ratio
