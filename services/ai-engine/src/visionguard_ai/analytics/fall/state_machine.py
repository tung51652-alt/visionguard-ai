"""Per-track fall decisions and incident lifecycle."""

from collections import deque
from dataclasses import dataclass

from visionguard_ai.analytics.fall.classifier import HeuristicFallDetector
from visionguard_ai.analytics.fall.preprocessing import FallPreprocessor, TrackKeypointBuffer


class FallDecision:
    """[4] Threshold + M-of-N debounce + per-track cooldown.

    False-alarm control lives HERE (debounce), not in the threshold — the
    threshold is tuned for recall (F2) and adjustable at runtime.
    """

    def __init__(self, threshold, m=2, n=3, cooldown_seconds=30.0):
        self.threshold = float(threshold)
        self.m = int(m)
        self.n = int(n)
        self.cooldown_seconds = float(cooldown_seconds)
        self._history = {}  # track_id -> deque of bool (last n predictions)
        self._last_fired = {}  # track_id -> timestamp

    def update(self, track_id, probability, now):
        """Returns True when a fall alert should fire for this track."""
        hist = self._history.setdefault(track_id, deque(maxlen=self.n))
        hist.append(probability >= self.threshold)
        if sum(hist) < self.m:
            return False
        last = self._last_fired.get(track_id)
        if last is not None and now - last < self.cooldown_seconds:
            return False
        self._last_fired[track_id] = now
        hist.clear()
        return True

    def drop_track(self, track_id):
        self._history.pop(track_id, None)
        self._last_fired.pop(track_id, None)


@dataclass(frozen=True)
class FallAnalysis:
    """One analyzer result plus the current per-track incident phase."""

    camera_id: int
    camera_key: str
    track_id: str
    captured_at: float
    probability: float | None
    sample_count: int
    phase: str = "NORMAL"
    warning_fired: bool = False
    critical_fired: bool = False
    recovered: bool = False
    event_confidence: float | None = None


@dataclass
class _FallIncident:
    started_at: float
    trigger_confidence: float
    upright_since: float | None = None
    critical: bool = False


class FallProcessor:
    """Layer 2 temporal Fall branch consuming lightweight FallTask values."""

    def __init__(
        self, config, detector, decision=None, inference_interval_s=0.25, posture_detector=None
    ):
        self.config = config
        self.detector = detector
        self.preprocessor = FallPreprocessor(config)
        self.buffer = TrackKeypointBuffer(window_seconds=config.window_seconds)
        self.decision = decision or FallDecision(config.threshold)
        self.posture_detector = posture_detector or HeuristicFallDetector(
            min_conf=config.min_kp_conf
        )
        self.inference_interval_s = float(inference_interval_s)
        self._last_inference = {}
        self._incidents = {}

    def _advance_incident(self, track_id, frames, now):
        incident = self._incidents.get(track_id)
        if incident is None:
            return "NORMAL", False, False

        still_down = self.posture_detector.classify(
            frames,
            min_valid_frames=self.config.still_down_min_valid_frames,
            vote_ratio=self.config.still_down_vote_ratio,
        )
        if still_down is True:
            incident.upright_since = None
        elif still_down is False:
            if incident.upright_since is None:
                incident.upright_since = now
            elif now - incident.upright_since >= self.config.recovery_confirmation_seconds:
                del self._incidents[track_id]
                return "NORMAL", False, True

        critical_fired = False
        if (
            not incident.critical
            and still_down is True
            and now - incident.started_at >= self.config.still_down_confirmation_seconds
        ):
            incident.critical = True
            critical_fired = True
        phase = "CRITICAL" if incident.critical else "WARNING"
        return phase, critical_fired, False

    def process(self, task):
        self.buffer.push(task.track_id, task.keypoints, task.captured_at)
        self.buffer.prune(task.captured_at)
        timed_frames = self.buffer.timed_window(task.track_id, task.captured_at)
        raw_frames = [frame for _, frame in timed_frames]
        phase, critical_fired, recovered = self._advance_incident(
            task.track_id, raw_frames, task.captured_at
        )
        incident = self._incidents.get(task.track_id)
        event_confidence = incident.trigger_confidence if incident is not None else None
        last = self._last_inference.get(task.track_id)
        if last is not None and task.captured_at - last < self.inference_interval_s:
            return FallAnalysis(
                task.camera_id,
                task.camera_key,
                task.track_id,
                task.captured_at,
                None,
                len(timed_frames),
                phase,
                critical_fired=critical_fired,
                recovered=recovered,
                event_confidence=event_confidence,
            )
        features = self.preprocessor.transform_timed(timed_frames)
        if features is None:
            return FallAnalysis(
                task.camera_id,
                task.camera_key,
                task.track_id,
                task.captured_at,
                None,
                len(timed_frames),
                phase,
                critical_fired=critical_fired,
                recovered=recovered,
                event_confidence=event_confidence,
            )
        probability = self.detector.predict(features)
        self._last_inference[task.track_id] = task.captured_at
        fired = self.decision.update(task.track_id, probability, task.captured_at)
        warning_fired = False
        if fired and task.track_id not in self._incidents:
            incident = _FallIncident(task.captured_at, float(probability))
            self._incidents[task.track_id] = incident
            phase = "WARNING"
            warning_fired = True
            event_confidence = incident.trigger_confidence
        return FallAnalysis(
            task.camera_id,
            task.camera_key,
            task.track_id,
            task.captured_at,
            probability,
            len(timed_frames),
            phase,
            warning_fired,
            critical_fired,
            recovered,
            event_confidence,
        )

    def drop_track(self, track_id):
        self.buffer.drop_track(track_id)
        self.decision.drop_track(track_id)
        self._last_inference.pop(track_id, None)
        self._incidents.pop(track_id, None)
