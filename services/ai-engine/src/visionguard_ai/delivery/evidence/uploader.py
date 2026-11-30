"""Durable evidence spool and direct-to-object-storage upload."""

from __future__ import annotations

import json
import logging
import queue
import threading
import time
from dataclasses import dataclass
from pathlib import Path

logger = logging.getLogger(__name__)


class _PermanentRequestError(RuntimeError):
    pass


@dataclass(frozen=True)
class EvidenceFile:
    kind: str
    content_type: str
    path: Path


@dataclass(frozen=True)
class EvidenceJob:
    event_id: str
    files: tuple[EvidenceFile, ...]
    manifest_path: Path | None = None


class EvidenceUploader:
    """Durable spool consumer: obtain upload lease, PUT bytes, then complete/fail."""

    def __init__(
        self,
        backend_event_url: str,
        service_token: str,
        spool_dir: Path,
        *,
        camera_id: int | None = None,
        session=None,
        request_timeout: float = 10.0,
        upload_timeout: float = 90.0,
        retries: int = 4,
        backoff_seconds: float = 0.5,
    ) -> None:
        self.internal_base = backend_event_url.rsplit("/", 1)[0]
        self.service_token = service_token
        self.camera_id = camera_id
        self.spool_dir = Path(spool_dir)
        self.spool_dir.mkdir(parents=True, exist_ok=True)
        self._session = session
        self.request_timeout = request_timeout
        self.upload_timeout = upload_timeout
        self.retries = retries
        self.backoff_seconds = backoff_seconds
        self.sent_count = 0
        self.failed_count = 0
        self._jobs: queue.Queue[EvidenceJob] = queue.Queue()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="evidence-uploader", daemon=True)
        self._load_manifests()
        self._thread.start()

    def _get_session(self):
        if self._session is None:
            import requests

            self._session = requests.Session()
        return self._session

    def submit(self, job: EvidenceJob) -> None:
        manifest = job.manifest_path or self.spool_dir / f"{job.event_id}.job.json"
        payload = {
            "event_id": job.event_id,
            "files": [
                {
                    "kind": item.kind,
                    "content_type": item.content_type,
                    "path": str(item.path.resolve()),
                }
                for item in job.files
            ],
        }
        temporary = manifest.with_suffix(manifest.suffix + ".tmp")
        temporary.write_text(json.dumps(payload, separators=(",", ":")))
        temporary.replace(manifest)
        self._jobs.put(EvidenceJob(job.event_id, job.files, manifest))

    def _load_manifests(self) -> None:
        for manifest in sorted(self.spool_dir.glob("*.job.json")):
            try:
                payload = json.loads(manifest.read_text())
                files = tuple(
                    EvidenceFile(item["kind"], item["content_type"], Path(item["path"]))
                    for item in payload["files"]
                )
                if files and all(item.path.is_file() for item in files):
                    self._jobs.put(EvidenceJob(payload["event_id"], files, manifest))
            except Exception:
                logger.exception(
                    "camera_id=%s Invalid evidence manifest retained at %s",
                    self.camera_id,
                    manifest,
                )

    def _run(self) -> None:
        while not self._stop.is_set() or not self._jobs.empty():
            try:
                job = self._jobs.get(timeout=0.2)
            except queue.Empty:
                continue
            try:
                if self._upload_job(job):
                    self.sent_count += 1
                    self._remove_job(job)
                else:
                    self.failed_count += 1
            except Exception:
                self.failed_count += 1
                logger.exception(
                    "camera_id=%s Evidence upload failed for event %s", self.camera_id, job.event_id
                )
            finally:
                self._jobs.task_done()

    def _upload_job(self, job: EvidenceJob) -> bool:
        session = self._get_session()
        headers = {"Authorization": f"Bearer {self.service_token}"}
        specs = [
            {
                "kind": item.kind,
                "content_type": item.content_type,
                "size_bytes": item.path.stat().st_size,
            }
            for item in job.files
        ]
        presign_url = f"{self.internal_base}/events/{job.event_id}/evidence/presign"
        presign = self._request_json(
            "post",
            presign_url,
            headers=headers,
            json={"objects": specs},
            retry_statuses={404, 408, 425, 429},
        )
        if presign is None:
            return True

        uploads = {item["kind"]: item for item in presign["uploads"]}
        completed = []
        try:
            for local_file in job.files:
                remote = uploads[local_file.kind]
                etag = self._put_file(
                    session,
                    remote["upload_url"],
                    remote.get("upload_headers", {}),
                    local_file,
                )
                completed.append(
                    {
                        "evidence_id": remote["evidence_id"],
                        "size_bytes": local_file.path.stat().st_size,
                        "etag": etag,
                    }
                )
            complete_url = f"{self.internal_base}/events/{job.event_id}/evidence/complete"
            self._request_json(
                "post",
                complete_url,
                headers=headers,
                json={"objects": completed},
                retry_statuses={408, 425, 429},
            )
            return True
        except Exception as exc:
            failed_ids = [item["evidence_id"] for item in uploads.values()]
            try:
                self._request_json(
                    "post",
                    f"{self.internal_base}/events/{job.event_id}/evidence/fail",
                    headers=headers,
                    json={
                        "objects": [
                            {"evidence_id": item_id, "reason": str(exc)[:1000]}
                            for item_id in failed_ids
                        ]
                    },
                    retry_statuses={408, 425, 429},
                )
            except Exception:
                logger.exception(
                    "camera_id=%s Could not report evidence failure for %s",
                    self.camera_id,
                    job.event_id,
                )
            logger.error(
                "camera_id=%s Evidence files retained for retry: %s", self.camera_id, job.event_id
            )
            return False

    def _request_json(self, method: str, url: str, *, retry_statuses: set[int], **kwargs):
        session = self._get_session()
        last_error: Exception | None = None
        for attempt in range(self.retries + 1):
            try:
                response = getattr(session, method)(url, timeout=self.request_timeout, **kwargs)
                if 200 <= response.status_code < 300:
                    return response.json()
                if response.status_code == 409 and "already uploaded" in response.text.lower():
                    return None
                error = RuntimeError(
                    f"HTTP {response.status_code} from {url}: {response.text[:500]}"
                )
                if response.status_code not in retry_statuses and response.status_code < 500:
                    raise _PermanentRequestError(str(error))
                last_error = error
            except _PermanentRequestError:
                raise
            except Exception as exc:
                last_error = exc
            if attempt < self.retries:
                time.sleep(self.backoff_seconds * (2**attempt))
        raise RuntimeError(f"request failed after {self.retries + 1} attempts") from last_error

    def _put_file(
        self, session, upload_url: str, upload_headers: dict[str, str], item: EvidenceFile
    ) -> str | None:
        headers = dict(upload_headers)
        headers.setdefault("Content-Type", item.content_type)
        last_error: Exception | None = None
        for attempt in range(self.retries + 1):
            try:
                with item.path.open("rb") as stream:
                    response = session.put(
                        upload_url,
                        data=stream,
                        headers=headers,
                        timeout=self.upload_timeout,
                    )
                if 200 <= response.status_code < 300:
                    return response.headers.get("ETag")
                last_error = RuntimeError(
                    f"object storage PUT returned HTTP {response.status_code}: "
                    f"{response.text[:500]}"
                )
                if response.status_code < 500 and response.status_code not in {408, 425, 429}:
                    break
            except Exception as exc:
                last_error = exc
            if attempt < self.retries:
                time.sleep(self.backoff_seconds * (2**attempt))
        raise RuntimeError(f"object storage upload failed for {item.kind}") from last_error

    @staticmethod
    def _remove_job(job: EvidenceJob) -> None:
        for item in job.files:
            item.path.unlink(missing_ok=True)
        if job.manifest_path is not None:
            job.manifest_path.unlink(missing_ok=True)

    def close(self, timeout: float = 20.0) -> None:
        deadline = time.monotonic() + timeout
        while self._jobs.unfinished_tasks and time.monotonic() < deadline:
            time.sleep(0.05)
        self._stop.set()
        self._thread.join(timeout=1.0)

    def stats(self) -> dict[str, int]:
        return {
            "uploaded": self.sent_count,
            "failed": self.failed_count,
            "pending": self._jobs.qsize(),
        }
