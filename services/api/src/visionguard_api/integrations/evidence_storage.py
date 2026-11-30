"""Storage contract for evidence leases and object lifecycle operations."""

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class UploadLease:
    url: str
    headers: dict[str, str]
    expires_in_seconds: int


class EvidenceStorage(Protocol):
    def create_upload_lease(
        self, key: str, content_type: str, expires_seconds: int
    ) -> UploadLease: ...

    def create_download_url(self, key: str, expires_seconds: int) -> str: ...

    def head(self, key: str) -> dict[str, object]: ...

    def delete(self, key: str) -> None: ...
