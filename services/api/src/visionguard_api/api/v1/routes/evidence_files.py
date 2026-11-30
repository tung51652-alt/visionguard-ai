from pathlib import Path
from tempfile import TemporaryDirectory

import anyio
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from visionguard_api.core.deps import get_db
from visionguard_api.integrations.local_file import (
    DOWNLOAD_PATH,
    MAX_UPLOAD_BYTES,
    UPLOAD_PATH,
    InvalidEvidenceToken,
)
from visionguard_api.services.evidence_service import evidence_service
from visionguard_api.services.storage_service import storage_service

router = APIRouter()


@router.put(f"{UPLOAD_PATH}/{{token}}", status_code=201)
async def upload_evidence(token: str, request: Request, db: Session = Depends(get_db)):
    storage = storage_service.get_local_storage()
    try:
        key, content_type = storage.read_token(token, "upload")
    except InvalidEvidenceToken as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    if request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != content_type:
        raise HTTPException(status_code=415, detail=f"Evidence must be {content_type}")
    try:
        content_length = int(request.headers.get("content-length", "0"))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid Content-Length") from exc
    if content_length > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="Evidence exceeds the 50 MiB upload limit")

    size = 0
    with TemporaryDirectory(dir=storage.root) as temporary_dir:
        temporary_path = Path(temporary_dir) / "upload"
        async with await anyio.open_file(temporary_path, "wb") as stream:
            async for chunk in request.stream():
                size += len(chunk)
                if size > MAX_UPLOAD_BYTES:
                    raise HTTPException(
                        status_code=413, detail="Evidence exceeds the 50 MiB upload limit"
                    )
                await stream.write(chunk)
        await run_in_threadpool(
            evidence_service.publish_local_upload, db, storage, key, temporary_path, size
        )
    return Response(status_code=201)


@router.get(f"{DOWNLOAD_PATH}/{{token}}", response_class=FileResponse)
def download_evidence(token: str):
    storage = storage_service.get_local_storage()
    try:
        key, content_type = storage.read_token(token, "download")
    except InvalidEvidenceToken as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    try:
        path = storage.download_path(key)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Evidence file not found") from exc
    return FileResponse(
        path,
        media_type=content_type,
        headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"},
    )
