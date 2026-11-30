"""Asynchronous frame sampling and event-specific evidence capture."""

from __future__ import annotations

import logging
import queue
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from visionguard_ai.delivery.evidence.encoder import draw_event, encode_fall_clip
from visionguard_ai.delivery.evidence.uploader import EvidenceFile, EvidenceJob
from visionguard_ai.domain.events import FallDetectedEvent, SafetyEvent, TrackedFrame

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class _FrameInput:
    captured_at: float
    frame_bgr: np.ndarray
    bboxes: dict[str, np.ndarray]


@dataclass(frozen=True)
class _FrameSample:
    captured_at: float
    jpeg: bytes
    bboxes: dict[str, np.ndarray]


@dataclass
class _PendingFall:
    event: FallDetectedEvent
    image_path: Path
    samples: list[_FrameSample]
    deadline: float


class EvidenceCapture:
    """Sample frames off the hot path and create event-specific JPEG/MP4 files."""

    def __init__(
        self,
        camera_key: str,
        spool_dir: Path,
        submit_job: Callable[[EvidenceJob], None],
        *,
        sample_fps: float = 8.0,
        pre_seconds: float = 5.0,
        post_seconds: float = 5.0,
        jpeg_quality: int = 82,
    ) -> None:
        self.camera_key = camera_key
        self.spool_dir = Path(spool_dir) / camera_key
        self.spool_dir.mkdir(parents=True, exist_ok=True)
        self.submit_job = submit_job
        self.sample_fps = float(sample_fps)
        self.pre_seconds = float(pre_seconds)
        self.post_seconds = float(post_seconds)
        self.jpeg_quality = int(jpeg_quality)
        self._frames: queue.Queue[_FrameInput] = queue.Queue(maxsize=2)
        self._events: queue.Queue[SafetyEvent] = queue.Queue()
        self._ring: deque[_FrameSample] = deque()
        self._pending_falls: list[_PendingFall] = []
        self._last_enqueued_at = float("-inf")
        self._stop = threading.Event()
        self._reset = threading.Event()
        self.dropped_frames = 0
        self._thread = threading.Thread(
            target=self._run, name=f"evidence-capture-{camera_key}", daemon=True
        )
        self._thread.start()

    def observe(self, tracked: TrackedFrame) -> None:
        interval = 1.0 / max(self.sample_fps, 0.1)
        if tracked.captured_at - self._last_enqueued_at < interval:
            return
        self._last_enqueued_at = tracked.captured_at
        item = _FrameInput(
            tracked.captured_at,
            tracked.frame_bgr.copy(),
            {person.track_id: person.bbox_xyxy.copy() for person in tracked.persons},
        )
        try:
            self._frames.put_nowait(item)
        except queue.Full:
            try:
                self._frames.get_nowait()
                self._frames.task_done()
                self.dropped_frames += 1
            except queue.Empty:
                pass
            try:
                self._frames.put_nowait(item)
            except queue.Full:
                self.dropped_frames += 1

    def submit_event(self, event: SafetyEvent) -> None:
        self._events.put(event)

    def reset_stream_state(self) -> None:
        """Separate evidence history when a finite video starts a new pass."""
        self._reset.set()

    def _run(self) -> None:
        while not self._stop.is_set() or not self._frames.empty() or not self._events.empty():
            if self._reset.is_set():
                self._reset_at_boundary()
            self._drain_events()
            try:
                frame = self._frames.get(timeout=0.1)
            except queue.Empty:
                continue
            try:
                self._handle_frame(frame)
            finally:
                self._frames.task_done()
        self._drain_events()
        for pending in list(self._pending_falls):
            try:
                self._finalize_fall(pending)
            except Exception:
                logger.exception(
                    "camera_id=%s Could not finalize fall evidence %s",
                    pending.event.camera_id,
                    pending.event.event_id,
                )

    def _reset_at_boundary(self) -> None:
        self._reset.clear()
        self._drain_events()
        for pending in list(self._pending_falls):
            try:
                self._finalize_fall(pending)
            except Exception:
                logger.exception(
                    "camera_id=%s Could not finalize fall evidence %s at video loop",
                    pending.event.camera_id,
                    pending.event.event_id,
                )
        self._ring.clear()
        self._last_enqueued_at = float("-inf")
        while True:
            try:
                self._frames.get_nowait()
            except queue.Empty:
                break
            else:
                self._frames.task_done()

    def _drain_events(self) -> None:
        while True:
            try:
                event = self._events.get_nowait()
            except queue.Empty:
                return
            try:
                self._handle_event(event)
            except Exception:
                logger.exception(
                    "camera_id=%s Could not capture evidence for event %s",
                    event.camera_id,
                    event.event_id,
                )
            finally:
                self._events.task_done()

    def _handle_frame(self, frame: _FrameInput) -> None:
        ok, encoded = cv2.imencode(
            ".jpg", frame.frame_bgr, [cv2.IMWRITE_JPEG_QUALITY, self.jpeg_quality]
        )
        if not ok:
            return
        sample = _FrameSample(frame.captured_at, encoded.tobytes(), frame.bboxes)
        self._ring.append(sample)
        cutoff = frame.captured_at - self.pre_seconds
        while self._ring and self._ring[0].captured_at < cutoff:
            self._ring.popleft()
        for pending in list(self._pending_falls):
            if sample.captured_at <= pending.deadline:
                pending.samples.append(sample)
            if sample.captured_at >= pending.deadline:
                self._finalize_fall(pending)

    def _handle_event(self, event: SafetyEvent) -> None:
        if not self._ring:
            raise RuntimeError("no sampled frame available")
        sample = min(self._ring, key=lambda item: abs(item.captured_at - event.detected_at))
        image_path = self.spool_dir / f"{event.event_id}_image.jpg"
        image_path.write_bytes(self._annotated_jpeg(sample, event))
        if isinstance(event, FallDetectedEvent):
            pre_samples = [
                item
                for item in self._ring
                if event.detected_at - self.pre_seconds <= item.captured_at
            ]
            self._pending_falls.append(
                _PendingFall(
                    event=event,
                    image_path=image_path,
                    samples=pre_samples,
                    deadline=event.detected_at + self.post_seconds,
                )
            )
            return
        self.submit_job(
            EvidenceJob(
                event.event_id,
                (EvidenceFile("IMAGE", "image/jpeg", image_path),),
            )
        )

    def _annotated_jpeg(self, sample: _FrameSample, event: SafetyEvent) -> bytes:
        frame = cv2.imdecode(np.frombuffer(sample.jpeg, dtype=np.uint8), cv2.IMREAD_COLOR)
        draw_event(frame, sample.bboxes.get(event.track_id), event)
        ok, encoded = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, self.jpeg_quality])
        if not ok:
            raise RuntimeError("could not encode annotated evidence image")
        return encoded.tobytes()

    def _finalize_fall(self, pending: _PendingFall) -> None:
        if pending not in self._pending_falls:
            return
        self._pending_falls.remove(pending)
        video_path = self.spool_dir / f"{pending.event.event_id}_video.mp4"
        encode_fall_clip(pending.samples, pending.event, video_path, self.sample_fps)
        self.submit_job(
            EvidenceJob(
                pending.event.event_id,
                (
                    EvidenceFile("IMAGE", "image/jpeg", pending.image_path),
                    EvidenceFile("VIDEO", "video/mp4", video_path),
                ),
            )
        )

    def close(self, timeout: float = 10.0) -> None:
        deadline = time.monotonic() + timeout
        while (
            self._frames.unfinished_tasks or self._events.unfinished_tasks
        ) and time.monotonic() < deadline:
            time.sleep(0.05)
        self._stop.set()
        self._thread.join(timeout=max(1.0, timeout))

    def stats(self) -> dict[str, int]:
        return {
            "dropped_frames": self.dropped_frames,
            "ring_frames": len(self._ring),
            "pending_falls": len(self._pending_falls),
        }
