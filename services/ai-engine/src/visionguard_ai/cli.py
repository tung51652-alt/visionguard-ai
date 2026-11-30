"""Command line entry points for the product pipeline and camera demos."""
from __future__ import annotations

import argparse
import multiprocessing as mp
import os
import time
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Iterable

if TYPE_CHECKING:
    from visionguard_ai.analytics.runtime import ModelToggles
    from visionguard_ai.ingest.camera import CameraConfig


@dataclass(frozen=True)
class RunnerOptions:
    duration: float
    consumer_delay_ms: float
    show: bool


def parse_source(raw: str) -> str | int:
    return int(raw) if raw.isdigit() else raw


def parse_camera_spec(raw: str) -> CameraConfig:
    """Parse ID:KEY:SOURCE while preserving colons inside RTSP/HTTP URLs."""
    from visionguard_ai.ingest.camera import CameraConfig

    parts = raw.split(":", 2)
    if len(parts) != 3 or not parts[0] or not parts[1] or not parts[2]:
        raise argparse.ArgumentTypeError(
            "Camera must use ID:KEY:SOURCE, e.g. 1:cam1:0 or 2:cam2:rtsp://host/stream"
        )
    try:
        camera_id = int(parts[0])
    except ValueError as exc:
        raise argparse.ArgumentTypeError("Camera ID must be an integer") from exc
    return CameraConfig(camera_id=camera_id, camera_key=parts[1], source=parse_source(parts[2]))


def parse_layer2_models(raw: str) -> ModelToggles:
    names = {item.strip().lower() for item in raw.split(",") if item.strip()}
    allowed = {"zone", "fall", "ppe"}
    unknown = names - allowed
    if unknown:
        raise argparse.ArgumentTypeError(
            f"Unknown Layer 2 model(s): {sorted(unknown)}; allowed: zone, fall, ppe"
        )
    from visionguard_ai.analytics.runtime import ModelToggles

    return ModelToggles(**{name: name in names for name in allowed})


def _add_pipeline_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--camera",
        action="append",
        required=True,
        type=parse_camera_spec,
        metavar="ID:KEY:SOURCE",
    )
    parser.add_argument("--triton-url", default="localhost:8001")
    parser.add_argument("--confidence", type=float, default=0.25)
    parser.add_argument("--iou", type=float, default=0.45)
    parser.add_argument("--max-frame-age-ms", type=float, default=250)
    parser.add_argument("--duration", type=float, default=0)
    parser.add_argument(
        "--loop-video",
        action="store_true",
        help="restart finite video-file sources at EOF and reset per-track state",
    )

    parser.add_argument("--show", action="store_true", help="show compact bbox/ID/alerts and latency")
    parser.add_argument(
        "--layer2-models",
        type=parse_layer2_models,
        default="zone,fall",
        metavar="MODELS",
        help="comma-separated: zone,fall,ppe",
    )
    parser.add_argument(
        "--backend-event-url",
        default=os.getenv("BACKEND_EVENT_URL") or None,
        help="enable backend publishing, e.g. http://localhost:8080/api/v1/internal/events",
    )
    parser.add_argument(
        "--ai-service-token",
        default=os.getenv("AI_SERVICE_TOKEN") or None,
        help="Bearer token for internal backend endpoints",
    )
    parser.add_argument("--event-buffer-size", type=int, default=200)
    parser.add_argument(
        "--runtime-config-poll-seconds",
        type=float,
        default=os.getenv("RUNTIME_CONFIG_POLL_SECONDS", "1"),
    )
    parser.add_argument(
        "--preview-fps",
        type=float,
        default=os.getenv("WEB_PREVIEW_FPS", "10"),
        help="maximum browser preview frame rate",
    )
    parser.add_argument(
        "--evidence",
        action="store_true",
        default=os.getenv("EVIDENCE_ENABLED", "0").lower() in {"1", "true", "yes"},
        help="capture evidence and upload directly to object storage using backend-signed URLs",
    )
    parser.add_argument(
        "--evidence-spool-dir",
        default=os.getenv("EVIDENCE_SPOOL_DIR", "evidence_spool"),
    )
    parser.add_argument("--evidence-sample-fps", type=float, default=8.0)
    parser.add_argument("--evidence-pre-seconds", type=float, default=5.0)
    parser.add_argument("--evidence-post-seconds", type=float, default=5.0)
    parser.add_argument(
        "--skip-camera-registration",
        action="store_true",
        help="require camera rows to already exist in the backend",
    )


def _run_pipeline(args: argparse.Namespace, parser: argparse.ArgumentParser) -> int:
    from visionguard_ai.delivery.api_client import register_runtime_cameras
    from visionguard_ai.orchestration.camera_process import DemoOptions
    from visionguard_ai.orchestration.supervisor import run_cameras

    if len({camera.camera_id for camera in args.camera}) != len(args.camera):
        parser.error("Camera IDs must be unique")
    if len({camera.camera_key for camera in args.camera}) != len(args.camera):
        parser.error("Camera keys must be unique")
    cameras = [
        replace(camera, loop_file=True)
        if args.loop_video and not camera.is_live_source
        else camera
        for camera in args.camera
    ]
    if args.backend_event_url and not args.ai_service_token:
        parser.error("--ai-service-token is required when backend publishing is enabled")
    if args.event_buffer_size <= 0:
        parser.error("--event-buffer-size must be positive")
    if args.runtime_config_poll_seconds <= 0:
        parser.error("--runtime-config-poll-seconds must be positive")
    if not 0 < args.preview_fps <= 30:
        parser.error("--preview-fps must be between 0 and 30")
    if args.evidence and not args.backend_event_url:
        parser.error("--evidence requires --backend-event-url")
    if min(
        args.evidence_sample_fps,
        args.evidence_pre_seconds,
        args.evidence_post_seconds,
    ) <= 0:
        parser.error("evidence fps/pre/post values must be positive")

    options = DemoOptions(
        args.triton_url,
        args.confidence,
        args.iou,
        args.max_frame_age_ms,
        args.duration,
        args.show,
        args.layer2_models,
        args.backend_event_url,
        args.ai_service_token,
        args.event_buffer_size,
        args.evidence,
        args.evidence_spool_dir,
        args.evidence_sample_fps,
        args.evidence_pre_seconds,
        args.evidence_post_seconds,
        args.runtime_config_poll_seconds,
        args.preview_fps,
    )
    if options.backend_event_url and not args.skip_camera_registration:
        register_runtime_cameras(cameras, options)

    return run_cameras(cameras, options)


def _add_ingest_arguments(parser: argparse.ArgumentParser) -> None:
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--source", default="0", help="USB index, video file, RTSP, or HTTP source")
    source.add_argument(
        "--camera",
        action="append",
        type=parse_camera_spec,
        metavar="ID:KEY:SOURCE",
        help="repeat once per camera; source may be a USB index, file path, RTSP or HTTP URL",
    )
    parser.add_argument("--camera-id", type=int, help="single-camera ID (default: 1)")
    parser.add_argument("--camera-key", help="single-camera key (default: cam1)")
    parser.add_argument("--duration", type=float, default=0, help="seconds; 0 means until q/Ctrl-C or EOF")
    parser.add_argument("--consumer-delay-ms", type=float, default=0, help="simulate a slow next layer")
    parser.add_argument("--show", action="store_true", help="show raw frames; press q to stop")
    parser.add_argument(
        "--loop-video",
        action="store_true",
        help="restart finite video-file sources at EOF in --camera mode",
    )


def _run_ingest(args: argparse.Namespace, parser: argparse.ArgumentParser) -> int:
    if args.camera:
        if args.camera_id is not None or args.camera_key is not None:
            parser.error("--camera-id and --camera-key are for single-camera ingest")
        return _run_multi_ingest(args, parser)
    if args.loop_video:
        parser.error("--loop-video requires --camera")
    return _run_single_ingest(args)


def _run_single_ingest(args: argparse.Namespace) -> int:
    import cv2

    from visionguard_ai.ingest.camera import CameraConfig, CameraIngest

    config = CameraConfig(
        camera_id=1 if args.camera_id is None else args.camera_id,
        camera_key="cam1" if args.camera_key is None else args.camera_key,
        source=parse_source(args.source),
    )
    ingest = CameraIngest(
        config,
        status_callback=lambda status, message: print(f"[layer0] {status}: {message}"),
    )
    ingest.start()
    started = time.monotonic()
    next_report = started + 1.0
    received = 0
    try:
        while True:
            frame = ingest.buffer.take_latest(timeout=0.5)
            if frame is not None:
                received += 1
                age_ms = (time.time() - frame.captured_at) * 1000
                if args.show:
                    cv2.putText(
                        frame.frame_bgr,
                        f"age={age_ms:.0f}ms",
                        (12, 28),
                        cv2.FONT_HERSHEY_SIMPLEX,
                        0.7,
                        (0, 255, 255),
                        2,
                    )
                    cv2.imshow(f"Layer 0 [{frame.camera_key}]", frame.frame_bgr)
                    if cv2.waitKey(1) & 0xFF == ord("q"):
                        break
                if args.consumer_delay_ms:
                    time.sleep(args.consumer_delay_ms / 1000)
            elif not ingest.is_alive():
                break
            now = time.monotonic()
            if now >= next_report:
                stats = ingest.buffer.stats()
                print(
                    f"[layer0] received={received} accepted={stats.accepted} "
                    f"overwritten={stats.overwritten} delivered={stats.delivered} "
                    f"reconnects={ingest.reconnect_count}"
                )
                next_report = now + 1.0
            if args.duration and now - started >= args.duration:
                break
    except KeyboardInterrupt:
        pass
    finally:
        ingest.stop()
        if args.show:
            cv2.destroyAllWindows()
    stats = ingest.buffer.stats()
    print(f"[layer0] stopped: accepted={stats.accepted}, overwritten={stats.overwritten}, delivered={stats.delivered}")
    return 0


def _run_ingest_camera_process(config: CameraConfig, options: RunnerOptions, stop_event: mp.synchronize.Event) -> None:
    """Child-process target. It owns its OpenCV handle, thread and frame buffer."""
    import cv2

    from visionguard_ai.ingest.camera import CameraIngest

    prefix = f"[layer0:{config.camera_key}]"
    ingest = CameraIngest(config, status_callback=lambda status, message: print(f"{prefix} {status}: {message}", flush=True))
    ingest.start()
    started = time.monotonic()
    next_report = started + 1.0
    received = 0
    try:
        while not stop_event.is_set():
            frame = ingest.buffer.take_latest(timeout=0.5)
            if frame is not None:
                received += 1
                age_ms = (time.time() - frame.captured_at) * 1000
                if options.show:
                    cv2.putText(
                        frame.frame_bgr,
                        f"{config.camera_key} age={age_ms:.0f}ms",
                        (12, 28),
                        cv2.FONT_HERSHEY_SIMPLEX,
                        0.7,
                        (0, 255, 255),
                        2,
                    )
                    cv2.imshow(f"Layer 0 [{config.camera_key}]", frame.frame_bgr)
                    if cv2.waitKey(1) & 0xFF == ord("q"):
                        stop_event.set()
                        break
                if options.consumer_delay_ms:
                    time.sleep(options.consumer_delay_ms / 1000)
            elif not ingest.is_alive():
                break
            now = time.monotonic()
            if now >= next_report:
                stats = ingest.buffer.stats()
                print(
                    f"{prefix} received={received} accepted={stats.accepted} "
                    f"overwritten={stats.overwritten} delivered={stats.delivered} "
                    f"reconnects={ingest.reconnect_count}",
                    flush=True,
                )
                next_report = now + 1.0
            if options.duration and now - started >= options.duration:
                break
    finally:
        ingest.stop()
        if options.show:
            cv2.destroyAllWindows()
        stats = ingest.buffer.stats()
        print(f"{prefix} stopped: accepted={stats.accepted}, overwritten={stats.overwritten}, delivered={stats.delivered}", flush=True)


def _run_multi_ingest(args: argparse.Namespace, parser: argparse.ArgumentParser) -> int:
    camera_ids = [config.camera_id for config in args.camera]
    camera_keys = [config.camera_key for config in args.camera]
    if len(camera_ids) != len(set(camera_ids)) or len(camera_keys) != len(set(camera_keys)):
        parser.error("Each --camera needs a unique camera ID and camera key")
    configs = [
        replace(config, loop_file=True)
        if args.loop_video and not config.is_live_source
        else config
        for config in args.camera
    ]

    context = mp.get_context("spawn")
    stop_event = context.Event()
    options = RunnerOptions(args.duration, args.consumer_delay_ms, args.show)
    processes = [
        context.Process(
            target=_run_ingest_camera_process,
            args=(config, options, stop_event),
            name=f"layer0-{config.camera_key}",
        )
        for config in configs
    ]
    for process in processes:
        process.start()
    try:
        while any(process.is_alive() for process in processes):
            if args.duration:
                time.sleep(args.duration)
                stop_event.set()
                break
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


def main(argv: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="VisionGuard camera pipeline")
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="run the multi-camera product pipeline")
    _add_pipeline_arguments(run)
    run.set_defaults(handler=_run_pipeline, command_parser=run)

    demo = commands.add_parser("demo", help="run a camera demo")
    demos = demo.add_subparsers(dest="demo", required=True)
    ingest = demos.add_parser("ingest", help="observe camera capture without inference")
    _add_ingest_arguments(ingest)
    ingest.set_defaults(handler=_run_ingest, command_parser=ingest)
    track = demos.add_parser("track", help="run the tracking and analytics demo")
    _add_pipeline_arguments(track)
    track.set_defaults(handler=_run_pipeline, command_parser=track)

    args = parser.parse_args(argv)
    return args.handler(args, args.command_parser)
