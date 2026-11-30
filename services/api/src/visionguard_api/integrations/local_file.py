"""Disk storage with signed URLs for API-hosted evidence."""

from __future__ import annotations

import base64
import hmac
import json
import re
import time
from errno import ENOTEMPTY
from pathlib import Path
from stat import S_ISREG
from typing import Literal

from visionguard_api.integrations.evidence_storage import UploadLease

UPLOAD_PATH = "/internal/evidence-uploads"
DOWNLOAD_PATH = "/evidence-files"
MAX_UPLOAD_BYTES = 50 * 1024 * 1024

_KEY_PATTERN = re.compile(r"(?:[a-zA-Z0-9_-]+/)*[a-zA-Z0-9_-]+\.(jpg|mp4)")
_CONTENT_TYPES = {".jpg": "image/jpeg", ".mp4": "video/mp4"}


class InvalidEvidenceToken(ValueError):
    pass


class LocalFileStorage:
    def __init__(self, *, root: Path, secret: str, upload_base_url: str, api_prefix: str) -> None:
        self.root = root.resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self._secret = secret.encode()
        self._upload_base_url = upload_base_url.rstrip("/")
        self._api_prefix = api_prefix

    def _path(self, key: str) -> Path:
        if not _KEY_PATTERN.fullmatch(key):
            raise ValueError("Invalid evidence object key")
        path = self.root / key
        if path.resolve() != path:
            raise ValueError("Invalid evidence object path")
        return path

    def _signature(self, payload: bytes) -> str:
        return hmac.digest(self._secret, b"visionguard-evidence:" + payload, "sha256").hex()

    def _sign(self, key: str, content_type: str, purpose: str, expires_seconds: int) -> str:
        payload = base64.urlsafe_b64encode(
            json.dumps(
                {
                    "key": key,
                    "content_type": content_type,
                    "purpose": purpose,
                    "expiry": time.time() + expires_seconds,
                },
                separators=(",", ":"),
            ).encode()
        ).rstrip(b"=")
        return f"{payload.decode()}.{self._signature(payload)}"

    def read_token(self, token: str, purpose: Literal["upload", "download"]) -> tuple[str, str]:
        try:
            payload, signature = token.encode("ascii").split(b".", 1)
            if not hmac.compare_digest(signature, self._signature(payload).encode()):
                raise ValueError
            claims = json.loads(base64.urlsafe_b64decode(payload + b"=" * (-len(payload) % 4)))
            key, content_type = claims["key"], claims["content_type"]
            if (
                claims["purpose"] != purpose
                or claims["expiry"] <= time.time()
                or _CONTENT_TYPES[self._path(key).suffix] != content_type
            ):
                raise ValueError
        except (KeyError, TypeError, ValueError) as exc:
            raise InvalidEvidenceToken("Invalid or expired evidence link") from exc
        return key, content_type

    def create_upload_lease(self, key: str, content_type: str, expires_seconds: int) -> UploadLease:
        if _CONTENT_TYPES[self._path(key).suffix] != content_type:
            raise ValueError("Evidence object key does not match its content type")
        token = self._sign(key, content_type, "upload", expires_seconds)
        return UploadLease(
            url=f"{self._upload_base_url}{self._api_prefix}{UPLOAD_PATH}/{token}",
            headers={"Content-Type": content_type},
            expires_in_seconds=expires_seconds,
        )

    def create_download_url(self, key: str, expires_seconds: int) -> str:
        content_type = _CONTENT_TYPES[self._path(key).suffix]
        token = self._sign(key, content_type, "download", expires_seconds)
        return f"{self._api_prefix}{DOWNLOAD_PATH}/{token}"

    def publish(self, key: str, temporary_path: Path) -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary_path.replace(path)

    def download_path(self, key: str) -> Path:
        path = self._path(key)
        if not S_ISREG(path.stat().st_mode):
            raise FileNotFoundError(key)
        return path

    def head(self, key: str) -> dict[str, object]:
        path = self.download_path(key)
        stat = path.stat()
        return {
            "size_bytes": stat.st_size,
            "etag": f"{stat.st_mtime_ns:x}-{stat.st_size:x}",
            "content_type": _CONTENT_TYPES[path.suffix],
        }

    def delete(self, key: str) -> None:
        path = self._path(key)
        path.unlink(missing_ok=True)
        if path.parent != self.root:
            try:
                path.parent.rmdir()
            except FileNotFoundError:
                pass
            except OSError as exc:
                if exc.errno != ENOTEMPTY:
                    raise
