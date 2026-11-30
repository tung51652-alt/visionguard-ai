import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import visionguard_api.main as api_main
from visionguard_api.core.deps import get_db
from visionguard_api.db.base import Base
from visionguard_api.models.user import User


@pytest.mark.parametrize("enabled", [False, True])
def test_startup_seeds_a_login_only_when_enabled_and_preserves_it(monkeypatch, enabled):
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine)

    def override_db():
        with session_factory() as db:
            yield db

    async def skip_retention():
        pass

    monkeypatch.setitem(api_main.app.dependency_overrides, get_db, override_db)
    monkeypatch.setattr(api_main, "SessionLocal", session_factory)
    monkeypatch.setattr(api_main, "_retention_loop", skip_retention)
    monkeypatch.setattr(api_main.settings, "DEMO_SEED_USER", enabled)
    monkeypatch.setattr(api_main.settings, "DEMO_USER_EMAIL", " VisionGuard.Demo@GMAIL.COM ")
    monkeypatch.setattr(api_main.settings, "DEMO_USER_PASSWORD", SecretStr("demo-password"))
    login = {"gmail": "visionguard.demo@gmail.com", "password": "demo-password"}
    try:
        with TestClient(api_main.app) as client:
            response = client.post("/api/v1/auth/login", json=login)
            assert response.status_code == (200 if enabled else 401)
        monkeypatch.setattr(api_main.settings, "DEMO_USER_PASSWORD", SecretStr("other-password"))
        with TestClient(api_main.app) as client:
            response = client.post("/api/v1/auth/login", json=login)
            assert response.status_code == (200 if enabled else 401)
        with session_factory() as db:
            users = db.scalars(select(User)).all()
            assert len(users) == int(enabled)
            if enabled:
                assert users[0].gmail == login["gmail"]
                assert users[0].password_hash != login["password"]
    finally:
        engine.dispose()
