"""Supervise independent camera processes."""

from __future__ import annotations

import multiprocessing as mp
import time

from visionguard_ai.ingest.camera import CameraConfig
from visionguard_ai.orchestration.camera_process import PipelineOptions, run_camera_process


def run_cameras(cameras: list[CameraConfig], options: PipelineOptions) -> int:
    context = mp.get_context("spawn")
    stop_event = context.Event()
    processes = [
        context.Process(
            target=run_camera_process,
            args=(camera, options, stop_event),
            name=f"pipeline-{camera.camera_key}",
        )
        for camera in cameras
    ]
    for process in processes:
        process.start()
    try:
        while any(process.is_alive() for process in processes):
            time.sleep(0.2)
    except KeyboardInterrupt:
        stop_event.set()
    finally:
        stop_event.set()
        for process in processes:
            process.join(timeout=5)
            if process.is_alive():
                process.terminate()
                process.join(timeout=2)
    return 0 if all(process.exitcode in (0, None) for process in processes) else 1
