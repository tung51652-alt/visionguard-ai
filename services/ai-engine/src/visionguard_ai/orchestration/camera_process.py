"""Run capture, tracking, analytics, and delivery for one camera process."""

from __future__ import annotations

import logging
import multiprocessing as mp
import time
from dataclasses import dataclass
from pathlib import Path

import cv2

from visionguard_ai.analytics.runtime import CameraLayer2Config, Layer2Runtime, ModelToggles
from visionguard_ai.delivery.api_client import RuntimeConfigClient
from visionguard_ai.delivery.event_bus import EventBus, HttpEventTransport
from visionguard_ai.delivery.evidence import EvidenceCapture, EvidenceUploader
from visionguard_ai.delivery.evidence.local import LocalEvidenceSink
from visionguard_ai.domain.events import CameraStatus, CameraStatusEvent
from visionguard_ai.inference import create_inference
from visionguard_ai.ingest.camera import CameraConfig, CameraIngest
from visionguard_ai.logging import configure_logging
from visionguard_ai.perception.processor import Layer1MetricsSnapshot, Layer1Processor
from visionguard_ai.perception.tracker import BotSortAdapter
from visionguard_ai.settings import InferenceBackend
from visionguard_ai.visualization.overlay import OverlayStateStore, draw_tracking_overlay

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class DemoOptions:
    triton_url: str
    confidence: float
    iou: float
    max_frame_age_ms: float
    duration: float
    show: bool
    layer2_models: ModelToggles
    backend_event_url: str | None
    ai_service_token: str | None
    event_buffer_size: int
    evidence_enabled: bool
    evidence_spool_dir: str
    evidence_sample_fps: float
    evidence_pre_seconds: float
    evidence_post_seconds: float
    runtime_config_poll_seconds: float
    preview_fps: float
    backend_camera_status_url: str | None = None
    fall_threshold: float | None = None
    log_level: str = "INFO"
    inference_backend: InferenceBackend = "triton"
    evidence_local_only: bool = False


def draw_overlay(
    frame,
    tracked,
    metrics: Layer1MetricsSnapshot,
    overlay_store: OverlayStateStore,
    zones=(),
) -> None:
    draw_tracking_overlay(frame, tracked, metrics, overlay_store, zones=zones)


def run_camera_process(
    config: CameraConfig, options: DemoOptions, stop_event: mp.synchronize.Event
) -> None:
    configure_logging(options.log_level)
    prefix = f"camera_id={config.camera_id} camera_key={config.camera_key}"
    event_bus = None
    if options.backend_event_url is not None:
        event_bus = EventBus(
            HttpEventTransport(
                event_url=options.backend_event_url,
                camera_status_url=options.backend_camera_status_url,
                service_token=options.ai_service_token,
            ),
            max_buffer=options.event_buffer_size,
        )

    evidence_uploader = None
    evidence_capture = None
    if options.evidence_enabled:
        camera_spool = Path(options.evidence_spool_dir)
        evidence_sink: LocalEvidenceSink | EvidenceUploader
        if options.evidence_local_only:
            camera_spool /= "local"
            evidence_sink = LocalEvidenceSink(camera_spool / config.camera_key)
        else:
            if options.backend_event_url is None or not options.ai_service_token:
                raise RuntimeError("Evidence upload requires backend URL and AI service token")
            evidence_uploader = EvidenceUploader(
                options.backend_event_url,
                options.ai_service_token,
                camera_spool / config.camera_key,
                camera_id=config.camera_id,
            )
            evidence_sink = evidence_uploader
        evidence_capture = EvidenceCapture(
            config.camera_key,
            camera_spool,
            evidence_sink.submit,
            sample_fps=options.evidence_sample_fps,
            pre_seconds=options.evidence_pre_seconds,
            post_seconds=options.evidence_post_seconds,
        )

    last_camera_status: CameraStatus | None = None

    def publish_camera_status(raw_status: str, message: str) -> None:
        nonlocal last_camera_status
        mapped = {
            "ONLINE": CameraStatus.ONLINE,
            "OFFLINE": CameraStatus.OFFLINE,
            "EOF": CameraStatus.OFFLINE,
        }.get(raw_status)
        if event_bus is None or mapped is None:
            return
        if mapped == last_camera_status:
            return
        last_camera_status = mapped
        event_bus.publish(
            CameraStatusEvent(
                camera_id=config.camera_id,
                status=mapped,
                observed_at=time.time(),
                reason=message,
                source="CAMERA_PROCESS",
            )
        )

    def on_ingest_status(status: str, message: str) -> None:
        logger.info("%s %s: %s", prefix, status, message)
        publish_camera_status(status, message)

    ingest = CameraIngest(config, status_callback=on_ingest_status)
    inference = create_inference(
        options.inference_backend,
        url=options.triton_url,
        confidence=options.confidence,
        iou=options.iou,
        camera_id=config.camera_id,
    )
    tracker = BotSortAdapter(frame_rate=config.fps)
    processor = Layer1Processor(config.camera_key, inference.pose, tracker)
    overlay_store = OverlayStateStore()

    def on_layer2_event(event) -> None:
        overlay_store.apply_event(event)
        if event_bus is not None:
            event_bus.publish(event)
        if evidence_capture is not None:
            evidence_capture.submit_event(event)
        logger.info(
            "%s %s track=%s payload=%s",
            prefix,
            event.violation_type.value,
            event.track_id,
            event.to_backend_payload(),
        )

    def on_track_update(update) -> None:
        overlay_store.apply_update(update)

    def on_models_changed(previous: ModelToggles, current: ModelToggles) -> None:
        for branch in Layer2Runtime.BRANCHES:
            if getattr(previous, branch) and not getattr(current, branch):
                overlay_store.clear_branch(branch)

    layer2 = Layer2Runtime(
        CameraLayer2Config(
            camera_id=config.camera_id,
            camera_key=config.camera_key,
            models=options.layer2_models,
            triton_url=options.triton_url,
            fall_threshold=options.fall_threshold,
        ),
        on_event=on_layer2_event,
        on_track_update=on_track_update,
        on_models_changed=on_models_changed,
        create_fall=inference.create_fall,
        create_ppe=inference.create_ppe,
    )
    layer2.start()
    runtime_config = None
    if options.backend_event_url is not None and options.ai_service_token:
        runtime_config = RuntimeConfigClient(
            options.backend_event_url, options.ai_service_token, config.camera_id
        )
        try:
            runtime_config.poll_and_apply(layer2)
        except Exception as exc:
            logger.warning("%s Runtime configuration failed: %s", prefix, exc)
    next_config_poll = time.monotonic() + options.runtime_config_poll_seconds
    next_telemetry_publish = time.monotonic() + 2.0
    next_frame_publish = time.monotonic()
    stale_drops = 0
    handled_loop_count = ingest.loop_count
    ingest.start()
    started = time.monotonic()
    try:
        while not stop_event.is_set():
            now = time.monotonic()
            if runtime_config is not None and now >= next_config_poll:
                try:
                    if runtime_config.poll_and_apply(layer2):
                        logger.info("%s Runtime configuration applied", prefix)
                except Exception as exc:
                    logger.warning("%s Runtime configuration failed: %s", prefix, exc)
                next_config_poll = now + options.runtime_config_poll_seconds
            captured = ingest.buffer.take_latest(timeout=0.5)
            if captured is None:
                if not ingest.is_alive():
                    break
                continue
            loop_count = ingest.loop_count
            if loop_count != handled_loop_count:
                processor.reset_tracker(BotSortAdapter(frame_rate=config.fps))
                layer2.reset_stream_state()
                overlay_store.clear_all()
                if evidence_capture is not None:
                    evidence_capture.reset_stream_state()
                handled_loop_count = loop_count
                logger.info(
                    "%s Video loop %d: reset tracker and analysis state",
                    prefix,
                    loop_count,
                )
                # The capture may have crossed EOF just after this frame was
                # taken. Drop this boundary frame so no old timeline state can
                # enter the freshly reset tracker.
                continue

            frame_age_ms = (time.time() - captured.captured_at) * 1000
            if frame_age_ms > options.max_frame_age_ms:
                stale_drops += 1
                continue
            try:
                tracked, metrics = processor.process(captured)
            except Exception as exc:
                logger.warning("%s Pose inference or tracking failed: %s", prefix, exc)
                time.sleep(0.2)
                continue
            if runtime_config is not None and time.monotonic() >= next_telemetry_publish:
                try:
                    runtime_config.publish_telemetry(metrics, captured.captured_at)
                except Exception as exc:
                    logger.warning("%s Telemetry publish failed: %s", prefix, exc)
                next_telemetry_publish = time.monotonic() + 2.0
            if evidence_capture is not None:
                evidence_capture.observe(tracked)
            layer2.dispatch(tracked)
            if runtime_config is not None and time.monotonic() >= next_frame_publish:
                try:
                    annotated = tracked.frame_bgr.copy()
                    visible_zones = layer2.zones() if layer2.models().zone else ()
                    draw_overlay(annotated, tracked, metrics, overlay_store, visible_zones)
                    runtime_config.submit_frames(tracked.frame_bgr, annotated)
                except Exception as exc:
                    logger.warning("%s Preview frame publish failed: %s", prefix, exc)
                next_frame_publish = time.monotonic() + (1.0 / options.preview_fps)
            if options.show:
                visual = tracked.frame_bgr.copy()
                visible_zones = layer2.zones() if layer2.models().zone else ()
                draw_overlay(visual, tracked, metrics, overlay_store, visible_zones)
                cv2.putText(
                    visual,
                    f"stale drops: {stale_drops}",
                    (12, visual.shape[0] - 16),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.55,
                    (0, 100, 255),
                    2,
                )
                cv2.imshow(f"Pipeline [{config.camera_key}]", visual)
                if cv2.waitKey(1) & 0xFF == ord("q"):
                    stop_event.set()
                    break
            if options.duration and time.monotonic() - started >= options.duration:
                break
    finally:
        ingest.stop()
        publish_camera_status("OFFLINE", "Camera process stopped")
        layer2.close()
        if evidence_capture is not None:
            evidence_capture.close(timeout=12.0)
            logger.info("%s evidence_capture=%s", prefix, evidence_capture.stats())
        if options.show:
            cv2.destroyAllWindows()
        logger.info("%s layer2=%s", prefix, layer2.metrics())
        snapshot = processor.metrics.snapshot(0)
        logger.info(
            "%s Pipeline stopped: fps=%.1f, pose=%.1fms, tracker=%.1fms, "
            "e2e=%.1fms, stale_drops=%d",
            prefix,
            snapshot.processing_fps,
            snapshot.pose_ms,
            snapshot.tracker_ms,
            snapshot.end_to_end_ms,
            stale_drops,
        )
        if event_bus is not None:
            event_bus.close(timeout=5.0)
            logger.info("%s event_bus=%s", prefix, event_bus.stats())
        if runtime_config is not None:
            runtime_config.close()
        if evidence_uploader is not None:
            evidence_uploader.close(timeout=20.0)
            logger.info("%s evidence_uploader=%s", prefix, evidence_uploader.stats())
