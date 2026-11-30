"""Keep recent evidence files on disk for a standalone demo."""

from collections import deque
from pathlib import Path

from visionguard_ai.delivery.evidence.uploader import EvidenceJob


class LocalEvidenceSink:
    def __init__(self, spool_dir: Path, max_files: int = 24) -> None:
        self._max_files = max_files
        self._files = deque(
            sorted(
                (*spool_dir.glob("*_image.jpg"), *spool_dir.glob("*_video.mp4")),
                key=lambda path: path.stat().st_mtime_ns,
            )
        )
        self._prune()

    def submit(self, job: EvidenceJob) -> None:
        self._files.extend(item.path for item in job.files)
        self._prune()

    def _prune(self) -> None:
        while len(self._files) > self._max_files:
            self._files.popleft().unlink(missing_ok=True)
