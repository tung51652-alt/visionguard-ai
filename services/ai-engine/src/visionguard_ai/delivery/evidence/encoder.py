"""Annotate evidence frames and encode browser-compatible H.264 clips."""
from __future__ import annotations

import subprocess
from pathlib import Path
from typing import TYPE_CHECKING

import cv2
import numpy as np

from visionguard_ai.domain.events import FallDetectedEvent, SafetyEvent

if TYPE_CHECKING:
    from visionguard_ai.delivery.evidence.capture import _FrameSample


def draw_event(frame: np.ndarray, bbox: np.ndarray | None, event: SafetyEvent) -> None:
    color = (0, 0, 255) if isinstance(event, FallDetectedEvent) else (0, 140, 255)
    if bbox is not None:
        x1, y1, x2, y2 = np.asarray(bbox, dtype=int)
        cv2.rectangle(frame, (x1, y1), (x2, y2), color, 4)
        origin = (x1, max(25, y1 - 8))
    else:
        origin = (12, 30)
    label = f"{event.violation_type.value} {event.track_id}"
    cv2.putText(
        frame,
        label[:80],
        origin,
        cv2.FONT_HERSHEY_SIMPLEX,
        0.65,
        color,
        2,
        cv2.LINE_AA,
    )


def encode_fall_clip(
    samples: list[_FrameSample], event: FallDetectedEvent, video_path: Path, sample_fps: float
) -> None:
    if not samples:
        raise RuntimeError("fall clip has no frames")
    first = cv2.imdecode(
        np.frombuffer(samples[0].jpeg, dtype=np.uint8), cv2.IMREAD_COLOR
    )
    if first is None:
        raise RuntimeError("could not decode first fall evidence frame")
    height, width = first.shape[:2]
    temporary_path = video_path.with_name(f"{video_path.stem}.encoding.mp4")
    temporary_path.unlink(missing_ok=True)

    try:
        import imageio_ffmpeg
    except ImportError as exc:
        raise RuntimeError(
            "imageio-ffmpeg is required to create browser-compatible evidence"
        ) from exc

    command = [
        imageio_ffmpeg.get_ffmpeg_exe(),
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "bgr24",
        "-video_size",
        f"{width}x{height}",
        "-framerate",
        str(sample_fps),
        "-i",
        "pipe:0",
        "-an",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-vf",
        "pad=ceil(iw/2)*2:ceil(ih/2)*2",
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+faststart",
        str(temporary_path),
    ]
    process = subprocess.Popen(
        command,
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
    try:
        for sample in samples:
            frame = cv2.imdecode(
                np.frombuffer(sample.jpeg, dtype=np.uint8), cv2.IMREAD_COLOR
            )
            if frame is None:
                raise RuntimeError("could not decode fall evidence frame")
            if frame.shape[1] != width or frame.shape[0] != height:
                frame = cv2.resize(frame, (width, height))
            draw_event(frame, sample.bboxes.get(event.track_id), event)
            if process.stdin is None:
                raise RuntimeError("FFmpeg input pipe is unavailable")
            process.stdin.write(np.ascontiguousarray(frame).tobytes())
        if process.stdin is not None:
            process.stdin.close()
        stderr = process.stderr.read() if process.stderr is not None else b""
        return_code = process.wait()
        if return_code != 0:
            detail = stderr.decode("utf-8", errors="replace").strip()
            raise RuntimeError(f"FFmpeg H.264 encoding failed: {detail[-1000:]}")
        if not temporary_path.is_file() or temporary_path.stat().st_size == 0:
            raise RuntimeError("FFmpeg produced an empty fall evidence video")
        temporary_path.replace(video_path)
    except Exception:
        if process.poll() is None:
            process.kill()
        process.wait()
        temporary_path.unlink(missing_ok=True)
        video_path.unlink(missing_ok=True)
        raise
