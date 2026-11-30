"""Command line entry points for the product pipeline and camera demos."""

from __future__ import annotations

import argparse
import logging
import multiprocessing as mp
import time
from collections.abc import Iterable
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from visionguard_ai.logging import configure_logging
from visionguard_ai.settings import Settings

logger = logging.getLogger(__name__)

if TYPE_CHECKING:
    from visionguard_ai.analytics.runtime import ModelToggles
    from visionguard_ai.ingest.camera import CameraConfig


@dataclass(frozen=True)
class RunnerOptions:
    duration: float
    consumer_delay_ms: float
    show: bool
    log_level: str


def parse_camera_spec(raw: str) -> CameraConfig:
    """Parse ID:KEY:SOURCE while preserving colons inside RTSP/HTTP URLs."""
    from visionguard_ai.ingest.camera import CameraConfig, parse_source

    parts = raw.split(":", 2)
    if len(parts) != 3 or not parts[0] or not parts[1] or not parts[2]:
        raise argparse.ArgumentTypeError(
            "Camera must use ID:KEY:SOURCE, e.g. 1:cam1:0 or 2:cam2:rtsp://host/stream"
        )
    try:
        camera_id = int(parts[0])
    except ValueError as exc:
        raise argparse.ArgumentTypeError("Camera ID must be an integer") from exc
    try:
        source = parse_source(parts[2])
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from exc
    return CameraConfig(camera_id=camera_id, camera_key=parts[1], source=source)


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


def _add_pipeline_arguments(parser: argparse.ArgumentParser, settings: Settings) -> None:
    parser.set_defaults(
        inference_backend=settings.inference_backend,
        demo_user_email=settings.demo_user_email,
        demo_user_password=settings.demo_user_password,
        evidence_local_only=settings.evidence_local_only,
    )
    parser.add_argument(
        "--camera",
        action="append",
        required=True,
        type=parse_camera_spec,
        metavar="ID:KEY:SOURCE",
    )
    parser.add_argument("--triton-url", default=settings.triton_url)
    parser.add_argument(
        "--backend-camera-status-url",
        default=settings.backend_camera_status_url,
        help="override the camera status endpoint derived from the events URL",
    )
    parser.add_argument(
        "--fall-threshold",
        type=float,
        default=settings.fall_threshold,
        help="override the score threshold in the packaged fall inference contract",
    )
    parser.add_argument("--confidence", type=float, default=settings.confidence)
    parser.add_argument("--iou", type=float, default=settings.iou)
    parser.add_argument("--max-frame-age-ms", type=float, default=settings.max_frame_age_ms)
    parser.add_argument("--duration", type=float, default=0)
    parser.add_argument(
        "--loop-video",
        action="store_true",
        help="restart finite video-file sources at EOF and reset per-track state",
    )

    parser.add_argument(
        "--show", action="store_true", help="show compact bbox/ID/alerts and latency"
    )
    parser.add_argument(
        "--layer2-models",
        type=parse_layer2_models,
        default=settings.layer2_models,
        metavar="MODELS",
        help="comma-separated: zone,fall,ppe",
    )
    parser.add_argument(
        "--backend-event-url",
        default=settings.backend_event_url,
        help="enable backend publishing by specifying the internal events endpoint",
    )
    parser.add_argument(
        "--ai-service-token",
        default=settings.ai_service_token,
        help="Bearer token for internal backend endpoints",
    )
    parser.add_argument("--event-buffer-size", type=int, default=settings.event_buffer_size)
    parser.add_argument(
        "--runtime-config-poll-seconds",
        type=float,
        default=settings.runtime_config_poll_seconds,
    )
    parser.add_argument(
        "--preview-fps",
        type=float,
        default=settings.preview_fps,
        help="maximum browser preview frame rate",
    )
    parser.add_argument(
        "--evidence",
        action=argparse.BooleanOptionalAction,
        default=settings.evidence_enabled,
        help="capture evidence (uploads by default, uses disk in local-only mode)",
    )
    parser.add_argument(
        "--evidence-spool-dir",
        default=settings.evidence_spool_dir,
    )
    parser.add_argument("--evidence-sample-fps", type=float, default=settings.evidence_sample_fps)
    parser.add_argument("--evidence-pre-seconds", type=float, default=settings.evidence_pre_seconds)
    parser.add_argument(
        "--evidence-post-seconds", type=float, default=settings.evidence_post_seconds
    )
    parser.add_argument(
        "--skip-camera-registration",
        action="store_true",
        help="require camera rows to already exist in the backend",
    )


def _run_pipeline(args: argparse.Namespace, parser: argparse.ArgumentParser) -> int:
    from visionguard_ai.delivery.api_client import register_runtime_cameras
    from visionguard_ai.demo.scenario import FACTORY_SOURCE
    from visionguard_ai.orchestration.camera_process import DemoOptions
    from visionguard_ai.orchestration.supervisor import run_cameras

    if len({camera.camera_id for camera in args.camera}) != len(args.camera):
        parser.error("Camera IDs must be unique")
    if len({camera.camera_key for camera in args.camera}) != len(args.camera):
        parser.error("Camera keys must be unique")
    cameras = [
        replace(camera, loop_file=True) if args.loop_video and not camera.is_live_source else camera
        for camera in args.camera
    ]
    factory_ids = [camera.camera_id for camera in cameras if camera.source == FACTORY_SOURCE]
    if args.inference_backend == "mock" and len(factory_ids) != len(cameras):
        parser.error("VG_INFERENCE_BACKEND=mock requires demo://factory camera sources")
    if factory_ids and args.inference_backend != "mock":
        parser.error("demo://factory requires VG_INFERENCE_BACKEND=mock for inference")
    if args.backend_event_url and not args.ai_service_token:
        parser.error("--ai-service-token is required when backend publishing is enabled")
    if args.fall_threshold is not None and not 0 <= args.fall_threshold <= 1:
        parser.error("--fall-threshold must be between 0 and 1")
    if args.event_buffer_size <= 0:
        parser.error("--event-buffer-size must be positive")
    if args.runtime_config_poll_seconds <= 0:
        parser.error("--runtime-config-poll-seconds must be positive")
    if not 0 < args.preview_fps <= 30:
        parser.error("--preview-fps must be between 0 and 30")
    if args.evidence and not args.evidence_local_only and not args.backend_event_url:
        parser.error("--evidence requires --backend-event-url")
    if (
        min(
            args.evidence_sample_fps,
            args.evidence_pre_seconds,
            args.evidence_post_seconds,
        )
        <= 0
    ):
        parser.error("evidence fps/pre/post values must be positive")

    options = DemoOptions(
        triton_url=args.triton_url,
        confidence=args.confidence,
        iou=args.iou,
        max_frame_age_ms=args.max_frame_age_ms,
        duration=args.duration,
        show=args.show,
        layer2_models=args.layer2_models,
        backend_event_url=args.backend_event_url,
        ai_service_token=args.ai_service_token,
        event_buffer_size=args.event_buffer_size,
        evidence_enabled=args.evidence,
        evidence_spool_dir=args.evidence_spool_dir,
        evidence_sample_fps=args.evidence_sample_fps,
        evidence_pre_seconds=args.evidence_pre_seconds,
        evidence_post_seconds=args.evidence_post_seconds,
        runtime_config_poll_seconds=args.runtime_config_poll_seconds,
        preview_fps=args.preview_fps,
        backend_camera_status_url=args.backend_camera_status_url,
        fall_threshold=args.fall_threshold,
        log_level=args.log_level,
        inference_backend=args.inference_backend,
        evidence_local_only=args.evidence_local_only,
    )
    if factory_ids and bool(args.demo_user_email) != bool(args.demo_user_password):
        parser.error("Set both VG_DEMO_USER_EMAIL and VG_DEMO_USER_PASSWORD to seed factory zones")
    if options.backend_event_url and not args.skip_camera_registration:
        register_runtime_cameras(cameras, options)
    if factory_ids and options.backend_event_url and args.demo_user_email:
        from visionguard_ai.demo.bootstrap import ensure_factory_zones

        ensure_factory_zones(
            options.backend_event_url,
            factory_ids,
            args.demo_user_email,
            args.demo_user_password.get_secret_value(),
        )

    return run_cameras(cameras, options)


def _add_ingest_arguments(parser: argparse.ArgumentParser) -> None:
    source = parser.add_mutually_exclusive_group()
    source.add_argument(
        "--source", default="0", help="USB index, video file, RTSP/HTTP URL, or demo://factory"
    )
    source.add_argument(
        "--camera",
        action="append",
        type=parse_camera_spec,
        metavar="ID:KEY:SOURCE",
        help="repeat once per camera; source may be a USB index, file path, RTSP or HTTP URL",
    )
    parser.add_argument("--camera-id", type=int, help="single-camera ID (default: 1)")
    parser.add_argument("--camera-key", help="single-camera key (default: cam1)")
    parser.add_argument(
        "--duration", type=float, default=0, help="seconds; 0 means until q/Ctrl-C or EOF"
    )
    parser.add_argument(
        "--consumer-delay-ms", type=float, default=0, help="simulate a slow next layer"
    )
    parser.add_argument("--show", action="store_true", help="show raw frames; press q to stop")
    parser.add_argument(
        "--loop-video",
        action="store_true",
        help="restart finite video-file sources at EOF in --camera mode",
    )


def _run_ingest(args: argparse.Namespace, parser: argparse.ArgumentParser) -> int:
    from visionguard_ai.ingest.camera import parse_source

    if args.camera:
        if args.camera_id is not None or args.camera_key is not None:
            parser.error("--camera-id and --camera-key are for single-camera ingest")
        return _run_multi_ingest(args, parser)
    if args.loop_video:
        parser.error("--loop-video requires --camera")
    try:
        source = parse_source(args.source)
    except ValueError as exc:
        parser.error(str(exc))
    return _run_single_ingest(args, source)


def _run_single_ingest(args: argparse.Namespace, source: str | int) -> int:
    import cv2

    from visionguard_ai.ingest.camera import CameraConfig, CameraIngest

    config = CameraConfig(
        camera_id=1 if args.camera_id is None else args.camera_id,
        camera_key="cam1" if args.camera_key is None else args.camera_key,
        source=source,
    )
    prefix = f"camera_id={config.camera_id} camera_key={config.camera_key}"
    ingest = CameraIngest(
        config,
        status_callback=lambda status, message: logger.info("%s %s: %s", prefix, status, message),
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
                logger.info(
                    "%s received=%d accepted=%d overwritten=%d delivered=%d reconnects=%d",
                    prefix,
                    received,
                    stats.accepted,
                    stats.overwritten,
                    stats.delivered,
                    ingest.reconnect_count,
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
    logger.info(
        "%s ingest stopped: accepted=%d, overwritten=%d, delivered=%d",
        prefix,
        stats.accepted,
        stats.overwritten,
        stats.delivered,
    )
    return 0


def _run_ingest_camera_process(
    config: CameraConfig, options: RunnerOptions, stop_event: mp.synchronize.Event
) -> None:
    """Child-process target. It owns its OpenCV handle, thread and frame buffer."""
    import cv2

    from visionguard_ai.ingest.camera import CameraIngest

    configure_logging(options.log_level)
    prefix = f"camera_id={config.camera_id} camera_key={config.camera_key}"
    ingest = CameraIngest(
        config,
        status_callback=lambda status, message: logger.info("%s %s: %s", prefix, status, message),
    )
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
                logger.info(
                    "%s received=%d accepted=%d overwritten=%d delivered=%d reconnects=%d",
                    prefix,
                    received,
                    stats.accepted,
                    stats.overwritten,
                    stats.delivered,
                    ingest.reconnect_count,
                )
                next_report = now + 1.0
            if options.duration and now - started >= options.duration:
                break
    finally:
        ingest.stop()
        if options.show:
            cv2.destroyAllWindows()
        stats = ingest.buffer.stats()
        logger.info(
            "%s ingest stopped: accepted=%d, overwritten=%d, delivered=%d",
            prefix,
            stats.accepted,
            stats.overwritten,
            stats.delivered,
        )


def _run_multi_ingest(args: argparse.Namespace, parser: argparse.ArgumentParser) -> int:
    camera_ids = [config.camera_id for config in args.camera]
    camera_keys = [config.camera_key for config in args.camera]
    if len(camera_ids) != len(set(camera_ids)) or len(camera_keys) != len(set(camera_keys)):
        parser.error("Each --camera needs a unique camera ID and camera key")
    configs = [
        replace(config, loop_file=True) if args.loop_video and not config.is_live_source else config
        for config in args.camera
    ]

    context = mp.get_context("spawn")
    stop_event = context.Event()
    options = RunnerOptions(args.duration, args.consumer_delay_ms, args.show, args.log_level)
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
    settings = Settings()
    parser = argparse.ArgumentParser(description="VisionGuard camera pipeline")
    parser.add_argument(
        "--log-level",
        default=settings.log_level,
        choices=("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"),
    )
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="run the multi-camera product pipeline")
    _add_pipeline_arguments(run, settings)
    run.set_defaults(handler=_run_pipeline, command_parser=run)

    demo = commands.add_parser("demo", help="run a camera demo")
    demos = demo.add_subparsers(dest="demo", required=True)
    ingest = demos.add_parser("ingest", help="observe camera capture without inference")
    _add_ingest_arguments(ingest)
    ingest.set_defaults(handler=_run_ingest, command_parser=ingest)
    track = demos.add_parser("track", help="run the tracking and analytics demo")
    _add_pipeline_arguments(track, settings)
    track.set_defaults(handler=_run_pipeline, command_parser=track)

    args = parser.parse_args(argv)
    configure_logging(args.log_level)
    return args.handler(args, args.command_parser)
