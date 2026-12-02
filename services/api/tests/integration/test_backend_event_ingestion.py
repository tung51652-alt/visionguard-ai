from urllib.parse import urlsplit

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from visionguard_ai.domain.events import (
    CameraStatus,
    CameraStatusEvent,
    FallDetectedEvent,
)

from visionguard_api.api.v1.routes import evidence_files
from visionguard_api.core.config import settings
from visionguard_api.core.deps import get_db
from visionguard_api.db.base import Base
from visionguard_api.integrations.azure_blob import UploadLease
from visionguard_api.main import app
from visionguard_api.models.camera import Camera
from visionguard_api.models.system_event import SystemEvent
from visionguard_api.models.violation import Violation
from visionguard_api.services.retention_service import retention_service
from visionguard_api.services.storage_service import storage_service

TOKEN = "local-ai-service-token-change-me"
HEADERS = {"Authorization": f"Bearer {TOKEN}"}
NOW = 1_700_000_000.0


def make_test_app():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    local_session = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    Base.metadata.create_all(engine)

    def override_db():
        db = local_session()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_db
    return TestClient(app), local_session, engine


def close_test_app(client, engine):
    client.close()
    app.dependency_overrides.clear()
    Base.metadata.drop_all(engine)
    engine.dispose()


def register_camera(client):
    return client.put(
        "/api/v1/internal/cameras/1",
        headers=HEADERS,
        json={
            "camera_key": "cam1",
            "name": "Camera 1",
            "source": "0",
            "zone_enabled": True,
            "fall_enabled": True,
            "ppe_enabled": False,
        },
    )


@pytest.fixture(params=["local", "auto"])
def local_evidence_app(request, monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "EVIDENCE_STORAGE", request.param)
    monkeypatch.setattr(settings, "AZURE_STORAGE_CONNECTION_STRING", "")
    monkeypatch.setattr(settings, "EVIDENCE_LOCAL_DIR", tmp_path)
    monkeypatch.setattr(settings, "EVIDENCE_LOCAL_UPLOAD_BASE_URL", "http://api:8080")
    monkeypatch.setattr(storage_service, "_local", None)
    client, local_session, engine = make_test_app()
    try:
        yield client, local_session, tmp_path
    finally:
        close_test_app(client, engine)


def test_local_evidence_upload_complete_download_and_retention(local_evidence_app):
    client, local_session, evidence_dir = local_evidence_app
    assert register_camera(client).status_code == 201
    event = FallDetectedEvent(camera_id=1, track_id="cam1-5", detected_at=NOW, confidence=0.96)
    created = client.post(
        "/api/v1/internal/events", headers=HEADERS, json=event.to_backend_payload()
    )
    assert created.status_code == 201
    violation_id = created.json()["record_id"]
    jpeg = b"jpeg evidence"
    mp4 = b"mp4 evidence"
    files = {"IMAGE": (jpeg, "image/jpeg"), "VIDEO": (mp4, "video/mp4")}
    lifecycle_path = f"/api/v1/internal/events/{event.event_id}/evidence"
    presign = client.post(
        f"{lifecycle_path}/presign",
        headers=HEADERS,
        json={
            "objects": [
                {"kind": kind, "size_bytes": len(data), "content_type": content_type}
                for kind, (data, content_type) in files.items()
            ]
        },
    )
    assert presign.status_code == 200, presign.text
    completed = []
    for upload in presign.json()["uploads"]:
        upload_url = urlsplit(upload["upload_url"])
        assert (upload_url.scheme, upload_url.netloc) == ("http", "api:8080")
        data, content_type = files[upload["kind"]]
        assert upload["upload_headers"] == {"Content-Type": content_type}
        response = client.put(upload_url.path, headers=upload["upload_headers"], content=data)
        assert response.status_code == 201, response.text
        assert (evidence_dir / upload["object_key"]).read_bytes() == data
        completed.append({"evidence_id": upload["evidence_id"], "size_bytes": len(data)})

    completion = client.post(
        f"{lifecycle_path}/complete", headers=HEADERS, json={"objects": completed}
    )
    assert completion.status_code == 200, completion.text
    assert completion.json()["evidence_status"] == "READY"
    assert {item["status"] for item in completion.json()["objects"]} == {"READY"}
    assert (
        client.put(upload_url.path, headers=upload["upload_headers"], content=data).status_code
        == 409
    )

    viewer = {"gmail": "evidence-viewer@gmail.com", "password": "strong-password"}
    assert client.post("/api/v1/auth/register", json=viewer).status_code == 201
    login = client.post("/api/v1/auth/login", json=viewer)
    viewer_headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    links = client.get(f"/api/v1/violations/{violation_id}/presigned-url", headers=viewer_headers)
    assert links.status_code == 200, links.text
    image_url, video_url = (links.json()[field] for field in ("image_url", "video_url"))
    for url, (data, content_type) in zip((image_url, video_url), files.values(), strict=True):
        assert url.startswith("/api/v1/evidence-files/")
        response = client.get(url)
        assert response.status_code == 200
        assert response.headers["content-type"] == content_type
        assert response.content == data
    partial = client.get(video_url, headers={"Range": "bytes=1-4"})
    assert partial.status_code == 206
    assert partial.headers["content-range"] == f"bytes 1-4/{len(mp4)}"
    assert partial.content == mp4[1:5]

    with local_session() as db:
        assert retention_service.cleanup(
            db, retention_days=3, max_violations=1000, keep_violations=500
        ) == {"age_deleted": 1, "capacity_deleted": 0, "remaining": 0}
    assert not any(path.is_file() for path in evidence_dir.rglob("*"))
    assert client.get(image_url).status_code == 404
    assert client.get(video_url).status_code == 404


def test_local_evidence_rejects_invalid_links_and_uploads(local_evidence_app, monkeypatch):
    client, _, evidence_dir = local_evidence_app
    storage = storage_service.get_local_storage()
    key = "evidence/camera-1/image.jpg"
    headers = {"Content-Type": "image/jpeg"}
    upload = storage.create_upload_lease(key, "image/jpeg", 60)
    upload_path = urlsplit(upload.url).path
    download_path = storage.create_download_url(key, 60)

    def tamper(path):
        return path[:-1] + ("a" if path[-1] != "a" else "b")

    assert client.put(tamper(upload_path), headers=headers, content=b"jpeg").status_code == 403
    assert client.get(tamper(download_path)).status_code == 403
    expired_upload = storage.create_upload_lease(key, "image/jpeg", -1)
    assert client.put(expired_upload.url, headers=headers, content=b"jpeg").status_code == 403
    assert client.get(storage.create_download_url(key, -1)).status_code == 403
    assert (
        client.get(download_path.rsplit("/", 1)[0] + "/" + upload_path.split("/")[-1]).status_code
        == 403
    )

    assert client.put(upload_path, headers={"Content-Type": "video/mp4"}).status_code == 415
    monkeypatch.setattr(evidence_files, "MAX_UPLOAD_BYTES", 3)
    assert client.put(upload_path, headers=headers, content=b"jpeg").status_code == 413
    assert client.put(upload_path, headers=headers, content=iter([b"jp", b"eg"])).status_code == 413
    assert not list(evidence_dir.iterdir())


@pytest.mark.parametrize("key", ["../outside.jpg", "/image.jpg", "folder/../image.jpg"])
def test_local_evidence_rejects_path_traversal(local_evidence_app, key):
    client, _, _ = local_evidence_app
    storage = storage_service.get_local_storage()
    with pytest.raises(ValueError, match="Invalid evidence object key"):
        storage.create_upload_lease(key, "image/jpeg", 60)
    with pytest.raises(ValueError, match="Invalid evidence object key"):
        storage.delete(key)
    token = storage._sign(key, "image/jpeg", "download", 60)
    assert client.get(f"/api/v1/evidence-files/{token}").status_code == 403


def test_typed_fall_event_is_persisted_once():
    client, local_session, engine = make_test_app()
    try:
        assert register_camera(client).status_code == 201
        event = FallDetectedEvent(
            camera_id=1,
            track_id="cam1-3",
            detected_at=NOW,
            confidence=0.93,
        )
        first = client.post(
            "/api/v1/internal/events",
            headers=HEADERS,
            json=event.to_backend_payload(),
        )
        duplicate = client.post(
            "/api/v1/internal/events",
            headers=HEADERS,
            json=event.to_backend_payload(),
        )
        assert first.status_code == 201
        assert first.json()["status"] == "created"
        assert duplicate.status_code == 200
        assert duplicate.json()["status"] == "duplicate"
        with local_session() as db:
            records = db.query(Violation).all()
            assert len(records) == 1
            assert records[0].confidence == 0.93
            assert records[0].severity_level == "CRITICAL"
    finally:
        close_test_app(client, engine)


def test_contract_rejects_removed_schema_fields_and_unknown_camera():
    client, _, engine = make_test_app()
    try:
        payload = FallDetectedEvent(
            camera_id=2,
            track_id="cam2-1",
            detected_at=NOW,
            confidence=0.8,
        ).to_backend_payload()
        payload["schema_version"] = "1.0"
        assert (
            client.post("/api/v1/internal/events", headers=HEADERS, json=payload).status_code == 422
        )
        payload.pop("schema_version")
        assert (
            client.post("/api/v1/internal/events", headers=HEADERS, json=payload).status_code == 404
        )
    finally:
        close_test_app(client, engine)


def test_camera_status_has_separate_table_and_updates_current_status():
    client, local_session, engine = make_test_app()
    try:
        assert register_camera(client).status_code == 201
        event = CameraStatusEvent(
            camera_id=1,
            status=CameraStatus.ONLINE,
            observed_at=NOW,
            reason="first frame",
            source="CAMERA_PROCESS",
        )
        response = client.post(
            "/api/v1/internal/camera-status",
            headers=HEADERS,
            json=event.to_backend_payload(),
        )
        assert response.status_code == 201
        with local_session() as db:
            assert db.query(SystemEvent).count() == 1
            assert db.get(Camera, 1).status == "ONLINE"
            assert db.query(Violation).count() == 0
    finally:
        close_test_app(client, engine)


def test_fall_evidence_presign_and_complete_lifecycle(monkeypatch):
    monkeypatch.setattr(
        storage_service,
        "create_upload_lease",
        lambda key, content_type, expires_seconds=None: UploadLease(
            url=f"https://azure.example/{key}?signed=1",
            headers={"x-ms-blob-type": "BlockBlob"},
            expires_in_seconds=900,
        ),
    )
    monkeypatch.setattr(
        storage_service,
        "verify_uploaded_object",
        lambda key, expected_size, expected_content_type: {
            "size_bytes": expected_size,
            "etag": "verified-etag",
            "content_type": expected_content_type,
        },
    )
    client, local_session, engine = make_test_app()
    try:
        assert register_camera(client).status_code == 201
        event = FallDetectedEvent(
            camera_id=1,
            track_id="cam1-5",
            detected_at=NOW,
            confidence=0.96,
        )
        assert (
            client.post(
                "/api/v1/internal/events", headers=HEADERS, json=event.to_backend_payload()
            ).status_code
            == 201
        )

        presign = client.post(
            f"/api/v1/internal/events/{event.event_id}/evidence/presign",
            headers=HEADERS,
            json={
                "objects": [
                    {"kind": "IMAGE", "content_type": "image/jpeg", "size_bytes": 1200},
                    {"kind": "VIDEO", "content_type": "video/mp4", "size_bytes": 6400},
                ]
            },
        )
        assert presign.status_code == 200, presign.text
        uploads = presign.json()["uploads"]
        assert {item["kind"] for item in uploads} == {"IMAGE", "VIDEO"}
        assert all(item["upload_url"].startswith("https://azure.example/") for item in uploads)
        assert all(str(event.event_id) in item["object_key"] for item in uploads)

        complete = client.post(
            f"/api/v1/internal/events/{event.event_id}/evidence/complete",
            headers=HEADERS,
            json={
                "objects": [
                    {
                        "evidence_id": item["evidence_id"],
                        "size_bytes": 1200 if item["kind"] == "IMAGE" else 6400,
                        "etag": '"abc123"',
                    }
                    for item in uploads
                ]
            },
        )
        assert complete.status_code == 200, complete.text
        body = complete.json()
        assert body["evidence_status"] == "READY"
        assert body["image_storage_key"].endswith("/image.jpg")
        assert body["video_storage_key"].endswith("/video.mp4")
        assert {item["status"] for item in body["objects"]} == {"READY"}
        with local_session() as db:
            record = db.query(Violation).one()
            assert record.evidence_status == "READY"
            assert len(record.evidence_objects) == 2
    finally:
        close_test_app(client, engine)


def test_ppe_evidence_rejects_video(monkeypatch):
    from visionguard_ai.domain.events import PpeViolationCode, PPEViolationEvent

    monkeypatch.setattr(
        storage_service,
        "create_upload_lease",
        lambda key, content_type, expires_seconds=None: UploadLease(
            url="https://azure.example/upload",
            headers={"x-ms-blob-type": "BlockBlob"},
            expires_in_seconds=900,
        ),
    )
    client, _, engine = make_test_app()
    try:
        assert register_camera(client).status_code == 201
        event = PPEViolationEvent(
            camera_id=1,
            track_id="cam1-6",
            detected_at=NOW,
            violation_codes=(PpeViolationCode.NO_HELMET,),
        )
        assert (
            client.post(
                "/api/v1/internal/events", headers=HEADERS, json=event.to_backend_payload()
            ).status_code
            == 201
        )
        response = client.post(
            f"/api/v1/internal/events/{event.event_id}/evidence/presign",
            headers=HEADERS,
            json={"objects": [{"kind": "VIDEO", "content_type": "video/mp4", "size_bytes": 1000}]},
        )
        assert response.status_code == 422
    finally:
        close_test_app(client, engine)
