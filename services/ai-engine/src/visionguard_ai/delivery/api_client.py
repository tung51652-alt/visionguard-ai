"""HTTP client for runtime configuration, telemetry, and preview frames."""

from __future__ import annotations

import logging
from concurrent.futures import Future, ThreadPoolExecutor
from datetime import UTC, datetime
from typing import TYPE_CHECKING

import cv2

if TYPE_CHECKING:
    from visionguard_ai.analytics.runtime import Layer2Runtime
    from visionguard_ai.ingest.camera import CameraConfig
    from visionguard_ai.orchestration.camera_process import PipelineOptions
    from visionguard_ai.perception.processor import Layer1MetricsSnapshot


logger = logging.getLogger(__name__)


class RuntimeConfigClient:
    def __init__(self, event_url: str, service_token: str, camera_id: int) -> None:
        import requests

        internal_base = event_url.rsplit("/", 1)[0]
        self.config_url = f"{internal_base}/cameras/{camera_id}/runtime-config"
        self.ack_url = f"{self.config_url}/ack"
        self.telemetry_url = f"{internal_base}/cameras/{camera_id}/telemetry"
        self.frame_url = f"{internal_base}/cameras/{camera_id}/frame"
        self.headers = {"Authorization": f"Bearer {service_token}"}
        self.session = requests.Session()
        self.frame_session = requests.Session()
        self.frame_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="frame-publish")
        self.frame_future: Future | None = None
        self.applied_revision: int | None = None

    def poll_and_apply(self, runtime: Layer2Runtime, timeout: float = 3.0) -> bool:
        response = self.session.get(self.config_url, headers=self.headers, timeout=timeout)
        response.raise_for_status()
        payload = response.json()
        revision = int(payload["revision"])
        if revision == self.applied_revision:
            return False
        models = {
            "zone": bool(payload["zone_enabled"]),
            "fall": bool(payload["fall_enabled"]),
            "ppe": bool(payload["ppe_enabled"]),
        }
        try:
            runtime.set_models(**models)
            runtime.set_zones(payload.get("zones", []))
            ack_payload = {
                "revision": revision,
                "status": "APPLIED",
                "zone_enabled": models["zone"],
                "fall_enabled": models["fall"],
                "ppe_enabled": models["ppe"],
            }
        except Exception as exc:
            ack_payload = {
                "revision": revision,
                "status": "FAILED",
                "zone_enabled": models["zone"],
                "fall_enabled": models["fall"],
                "ppe_enabled": models["ppe"],
                "error": str(exc)[:1000],
            }
        ack = self.session.post(
            self.ack_url, json=ack_payload, headers=self.headers, timeout=timeout
        )
        ack.raise_for_status()
        if ack_payload["status"] == "FAILED":
            raise RuntimeError(ack_payload["error"])
        self.applied_revision = revision
        return True

    def close(self) -> None:
        self.frame_executor.shutdown(wait=True, cancel_futures=True)
        self.frame_session.close()
        self.session.close()

    def publish_telemetry(
        self, metrics: Layer1MetricsSnapshot, last_frame_at: float, timeout: float = 3.0
    ) -> None:
        response = self.session.post(
            self.telemetry_url,
            json={
                "processing_fps": metrics.processing_fps,
                "latency_ms": metrics.end_to_end_ms,
                "last_frame_at": datetime.fromtimestamp(last_frame_at, UTC).isoformat(),
            },
            headers=self.headers,
            timeout=timeout,
        )
        response.raise_for_status()

    def _publish_frame(self, frame, overlay: bool, timeout: float = 3.0) -> None:
        encoded, jpeg = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 78])
        if not encoded:
            raise RuntimeError("JPEG encoding failed")
        response = self.frame_session.post(
            self.frame_url,
            params={"overlay": str(overlay).lower()},
            data=jpeg.tobytes(),
            headers={**self.headers, "Content-Type": "image/jpeg"},
            timeout=timeout,
        )
        response.raise_for_status()

    def submit_frames(self, raw_frame, annotated_frame) -> bool:
        """Drop a preview update while the previous one is still uploading."""
        if self.frame_future is not None and not self.frame_future.done():
            return False
        if self.frame_future is not None:
            self.frame_future.result()
        self.frame_future = self.frame_executor.submit(
            self._publish_frame_pair, raw_frame.copy(), annotated_frame.copy()
        )
        return True

    def _publish_frame_pair(self, raw_frame, annotated_frame) -> None:
        self._publish_frame(raw_frame, overlay=False)
        self._publish_frame(annotated_frame, overlay=True)


def register_runtime_cameras(
    cameras: list[CameraConfig], options: PipelineOptions, timeout: float = 5.0
) -> None:
    """Create/update DB camera rows before child processes begin sending events."""
    if options.backend_event_url is None:
        return

    import requests

    internal_base = options.backend_event_url.rsplit("/", 1)[0]
    headers = {"Authorization": f"Bearer {options.ai_service_token}"}
    for camera in cameras:
        response = requests.put(
            f"{internal_base}/cameras/{camera.camera_id}",
            json={
                "camera_key": camera.camera_key,
                "name": camera.camera_key,
                "source": str(camera.source),
                "zone_enabled": options.layer2_models.zone,
                "fall_enabled": options.layer2_models.fall,
                "ppe_enabled": options.layer2_models.ppe,
            },
            headers=headers,
            timeout=timeout,
        )
        if response.status_code not in (200, 201):
            raise RuntimeError(
                f"Camera {camera.camera_key} registration failed: "
                f"HTTP {response.status_code} {response.text[:500]}"
            )
        action = "created" if response.status_code == 201 else "updated"
        logger.info(
            "camera_id=%s camera_key=%s Backend camera %s",
            camera.camera_id,
            camera.camera_key,
            action,
        )
