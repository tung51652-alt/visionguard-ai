from queue import Empty, Queue
from time import monotonic

import numpy as np
import pytest

from visionguard_ai.analytics.runtime import CameraLayer2Config, Layer2Runtime, ModelToggles
from visionguard_ai.demo.scenario import FACTORY_SOURCE, LOOP_SECONDS, ZONE_POLYGON, render_factory
from visionguard_ai.domain.events import CapturedFrame, PpeViolationCode, ViolationType
from visionguard_ai.inference import create_inference
from visionguard_ai.ingest.camera import CameraConfig, CameraIngest, parse_source
from visionguard_ai.perception.pose_client import decode
from visionguard_ai.perception.processor import Layer1Processor
from visionguard_ai.perception.tracker import BotSortAdapter


class DetectionOrderTracker:
    """Supply stable IDs for analytics tests without BoxMOT or Torch."""

    def update(self, detections: np.ndarray, frame: np.ndarray) -> np.ndarray:
        rows = [
            [*row[:4], index + 1, row[4], row[5], index] for index, row in enumerate(detections)
        ]
        return np.asarray(rows, dtype=np.float32)


def mock_inference():
    return create_inference("mock", url="unused", confidence=0.25, iou=0.45, camera_id=1)


def test_demo_ingest_supplies_frames_to_pose_with_triton_output_contract():
    assert parse_source("0") == 0
    assert parse_source("rtsp://host:554/live") == "rtsp://host:554/live"
    with pytest.raises(ValueError, match="Unknown demo source"):
        parse_source("demo://unknown")
    config = CameraConfig(1, "factory", parse_source(FACTORY_SOURCE), width=320, height=180)
    ingest = CameraIngest(config)
    ingest.start()
    try:
        captured = ingest.buffer.take_latest(timeout=2)
    finally:
        ingest.stop()
    assert captured is not None
    assert captured.frame_bgr.shape == (180, 320, 3)

    pose = mock_inference().pose
    fall_frame = render_factory(7, 320, 180)
    outputs = pose.infer(captured.frame_bgr)
    triton_outputs = decode(np.ones((56, 1), dtype=np.float32), 1, 0, 0)
    assert [array.shape for array in outputs] == [(3, 4), (3,), (3, 17, 3)]
    for actual, expected in zip(outputs, triton_outputs, strict=True):
        assert actual.shape[1:] == expected.shape[1:]
        assert actual.dtype == expected.dtype == np.float32
    assert not np.array_equal(outputs[2], pose.infer(fall_frame)[2])
    for original, repeated in zip(outputs, pose.infer(captured.frame_bgr), strict=True):
        np.testing.assert_array_equal(original, repeated)
    np.testing.assert_array_equal(fall_frame, render_factory(7 + LOOP_SECONDS, 320, 180))


@pytest.mark.parametrize("use_boxmot", [False, True], ids=["deterministic-ids", "boxmot"])
def test_factory_emits_zone_entry_ppe_warning_and_escalated_fall(use_boxmot):
    fps = 16
    if use_boxmot:
        pytest.importorskip("torch")
        pytest.importorskip("boxmot")
        tracker = BotSortAdapter(frame_rate=fps)
    else:
        tracker = BotSortAdapter(tracker=DetectionOrderTracker())

    inference = mock_inference()
    processor = Layer1Processor("factory", inference.pose, tracker)
    events = Queue()
    runtime = Layer2Runtime(
        CameraLayer2Config(
            camera_id=1,
            camera_key="factory",
            models=ModelToggles(zone=True, fall=True, ppe=True),
            zones=({"id": 1, "polygon": ZONE_POLYGON},),
            queue_size=640,
        ),
        on_event=events.put,
        create_fall=inference.create_fall,
        create_ppe=inference.create_ppe,
    )
    runtime.start()
    start_time = 1000
    duration = 13
    received = {}
    try:
        for index in range(duration * fps):
            seconds = index / fps
            frame = render_factory(seconds, 320, 180)
            captured = CapturedFrame(1, "factory", start_time + seconds, frame, 320, 180)
            tracked, _ = processor.process(captured)
            runtime.dispatch(tracked)

        deadline = monotonic() + 3
        while len(received) < 4 and monotonic() < deadline:
            try:
                event = events.get(timeout=max(0, deadline - monotonic()))
            except Empty:
                break
            received[event.violation_type] = event
    finally:
        runtime.close()

    assert set(received) == {
        ViolationType.RESTRICTED_ZONE,
        ViolationType.PPE_VIOLATION,
        ViolationType.FALL_SUSPECTED,
        ViolationType.FALL_DETECTED,
    }
    assert received[ViolationType.RESTRICTED_ZONE].zone_id == 1
    assert received[ViolationType.PPE_VIOLATION].violation_codes == (PpeViolationCode.NO_HELMET,)
    warning = received[ViolationType.FALL_SUSPECTED]
    critical = received[ViolationType.FALL_DETECTED]
    assert warning.track_id == critical.track_id
    assert 5 <= critical.detected_at - warning.detected_at < 6
    assert critical.detected_at < start_time + duration
