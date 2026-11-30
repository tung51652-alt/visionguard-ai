"""Tests for the Layer 0 latest-frame policy."""

from pathlib import Path
import sys

import numpy as np

sys.path.append(str(Path(__file__).resolve().parent.parent))

from ai_engine.contracts.event_schema import CapturedFrame
from ai_engine.ingest.camera_stream import CameraConfig, CameraIngest
from ai_engine.ingest.latest_frame import LatestFrameBuffer
from ai_engine.ingest.layer0_multi_runner import parse_camera_spec


def frame(index: int) -> CapturedFrame:
    image = np.zeros((2, 3, 3), dtype=np.uint8)
    return CapturedFrame(
        camera_id=1,
        camera_key="cam1",
        captured_at=1000.0 + index,
        frame_bgr=image,
        frame_width=3,
        frame_height=2,
    )


def test_latest_frame_replaces_unread_frame() -> None:
    buffer = LatestFrameBuffer()
    buffer.publish(frame(1))
    buffer.publish(frame(2))
    received = buffer.take_latest(timeout=0)
    assert received is not None
    assert received.captured_at == 1002.0
    stats = buffer.stats()
    assert stats.accepted == 2
    assert stats.overwritten == 1
    assert stats.delivered == 1


def test_camera_spec_preserves_rtsp_colons() -> None:
    config = parse_camera_spec("2:cam2:rtsp://127.0.0.1:8554/stream")
    assert config.camera_id == 2
    assert config.camera_key == "cam2"
    assert config.source == "rtsp://127.0.0.1:8554/stream"


def test_closed_buffer_wakes_waiter() -> None:
    buffer = LatestFrameBuffer()
    buffer.close()
    assert buffer.take_latest(timeout=0) is None


def test_frame_contract_keeps_capture_metadata() -> None:
    captured = frame(7)
    assert captured.camera_key == "cam1"
    assert captured.captured_at == 1007.0
    assert captured.frame_bgr.shape == (2, 3, 3)


class _FiniteFakeStream:
    def __init__(self, fail_open: bool = False) -> None:
        self.fail_open = fail_open
        self.open_count = 0
        self._read_count = 0

    def open(self) -> None:
        self.open_count += 1
        self._read_count = 0
        if self.fail_open:
            raise RuntimeError("cannot open")

    def read(self):
        if self._read_count:
            return None
        self._read_count += 1
        return np.zeros((2, 3, 3), dtype=np.uint8)

    def frame_interval_seconds(self) -> float:
        return 0.0

    def release(self) -> None:
        pass


def test_finite_video_reopens_when_loop_is_enabled() -> None:
    statuses: list[str] = []
    ingest: CameraIngest

    def on_status(status: str, _message: str) -> None:
        statuses.append(status)
        if status == "ONLINE" and statuses.count("ONLINE") == 2:
            ingest._stop.set()

    ingest = CameraIngest(
        CameraConfig(1, "video", "test.mp4", loop_file=True),
        status_callback=on_status,
    )
    fake = _FiniteFakeStream()
    ingest._stream = fake
    ingest.start()
    ingest._thread.join(timeout=1.0)

    assert not ingest.is_alive()
    assert fake.open_count == 2
    assert ingest.loop_count == 1
    assert "LOOPING" in statuses


def test_loop_does_not_retry_a_file_that_never_opened() -> None:
    ingest = CameraIngest(CameraConfig(1, "missing", "missing.mp4", loop_file=True))
    fake = _FiniteFakeStream(fail_open=True)
    ingest._stream = fake
    ingest._capture_loop()

    assert fake.open_count == 1
    assert ingest.loop_count == 0


if __name__ == "__main__":
    tests = [value for name, value in globals().items() if name.startswith("test_")]
    for test in tests:
        test()
        print(f"PASS {test.__name__}")
