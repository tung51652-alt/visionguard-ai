from __future__ import annotations

from fastapi import HTTPException

from visionguard_api.core.config import settings
from visionguard_api.integrations.azure_blob import AzureBlobStorage
from visionguard_api.integrations.evidence_storage import EvidenceStorage, UploadLease
from visionguard_api.integrations.local_file import LocalFileStorage


class StorageService:
    def __init__(self) -> None:
        self._azure: AzureBlobStorage | None = None
        self._local: LocalFileStorage | None = None

    @staticmethod
    def uses_local_storage() -> bool:
        return settings.EVIDENCE_STORAGE == "local" or (
            settings.EVIDENCE_STORAGE == "auto" and not settings.AZURE_STORAGE_CONNECTION_STRING
        )

    @classmethod
    def is_configured(cls) -> bool:
        return cls.uses_local_storage() or bool(
            settings.AZURE_STORAGE_CONNECTION_STRING and settings.AZURE_STORAGE_CONTAINER
        )

    def get_local_storage(self) -> LocalFileStorage:
        if not self.uses_local_storage():
            raise HTTPException(status_code=404, detail="Local evidence storage is disabled")
        if self._local is None:
            try:
                self._local = LocalFileStorage(
                    root=settings.EVIDENCE_LOCAL_DIR,
                    secret=settings.JWT_SECRET,
                    upload_base_url=settings.EVIDENCE_LOCAL_UPLOAD_BASE_URL,
                    api_prefix=settings.API_V1_STR,
                )
            except OSError as exc:
                raise HTTPException(
                    status_code=503, detail="Local evidence storage unavailable"
                ) from exc
        return self._local

    def _get_client(self) -> EvidenceStorage:
        if self.uses_local_storage():
            return self.get_local_storage()
        if not self.is_configured():
            raise HTTPException(status_code=503, detail="Azure Blob Storage is not configured")
        if self._azure is None:
            try:
                self._azure = AzureBlobStorage(
                    connection_string=settings.AZURE_STORAGE_CONNECTION_STRING,
                    container=settings.AZURE_STORAGE_CONTAINER,
                    public_blob_endpoint=(settings.AZURE_STORAGE_PUBLIC_BLOB_ENDPOINT or None),
                    create_container=settings.AZURE_STORAGE_CREATE_CONTAINER,
                )
            except Exception as exc:
                raise HTTPException(
                    status_code=503, detail="Azure Blob Storage signer unavailable"
                ) from exc
        return self._azure

    def create_upload_lease(
        self, key: str, content_type: str, expires_seconds: int | None = None
    ) -> UploadLease:
        default_expires = (
            900 if self.uses_local_storage() else settings.AZURE_STORAGE_SAS_EXPIRES_SECONDS
        )
        expires = expires_seconds or default_expires
        return self._get_client().create_upload_lease(key, content_type, expires)

    def generate_signed_download(self, key: str | None, expires_seconds: int = 3600) -> str | None:
        if not key:
            return None
        return self._get_client().create_download_url(key, expires_seconds)

    def verify_uploaded_object(
        self, key: str, expected_size: int, expected_content_type: str
    ) -> dict[str, object]:
        try:
            metadata = self._get_client().head(key)
        except HTTPException:
            raise
        except Exception as exc:
            backend = "Local evidence" if self.uses_local_storage() else "Azure Blob"
            raise HTTPException(
                status_code=503, detail=f"{backend} object verification failed"
            ) from exc
        if metadata["size_bytes"] != expected_size:
            raise HTTPException(status_code=409, detail="Blob object size does not match")
        content_type = metadata.get("content_type")
        if content_type and content_type != expected_content_type:
            raise HTTPException(status_code=409, detail="Blob object content type does not match")
        return metadata

    def delete_object(self, key: str) -> None:
        """Delete an object during retention cleanup."""
        self._get_client().delete(key)


storage_service = StorageService()
