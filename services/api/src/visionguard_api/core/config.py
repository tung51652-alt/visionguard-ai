from pathlib import Path
from typing import ClassVar, Literal

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    PROJECT_NAME: ClassVar[str] = "Industrial Safety AI Analytics API"
    VERSION: ClassVar[str] = "1.0.0"
    API_V1_STR: ClassVar[str] = "/api/v1"

    JWT_SECRET: str = "local-jwt-secret-change-me"
    AI_SERVICE_TOKEN: str = "local-ai-service-token-change-me"
    ALGORITHM: ClassVar[str] = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: ClassVar[int] = 60 * 24

    DEMO_SEED_USER: bool = False
    DEMO_USER_EMAIL: str | None = None
    DEMO_USER_PASSWORD: SecretStr | None = None

    DATABASE_URL: str = (
        "postgresql+psycopg2://postgres:industrial_safety_dev@localhost:5432/industrial_safety"
    )

    EVIDENCE_STORAGE: Literal["", "azure", "local"] = ""
    EVIDENCE_LOCAL_DIR: Path = Path("/var/lib/visionguard/evidence")
    EVIDENCE_LOCAL_UPLOAD_BASE_URL: str = "http://localhost:8080"

    AZURE_STORAGE_CONNECTION_STRING: str = ""
    AZURE_STORAGE_CONTAINER: str = "industrial-safety-evidence"
    AZURE_STORAGE_PUBLIC_BLOB_ENDPOINT: str = ""
    AZURE_STORAGE_SAS_EXPIRES_SECONDS: int = 900
    AZURE_STORAGE_CREATE_CONTAINER: bool = False

    VIOLATION_RETENTION_DAYS: int = 3
    VIOLATION_MAX_COUNT: int = 1000
    VIOLATION_KEEP_COUNT: int = 500
    VIOLATION_RETENTION_INTERVAL_SECONDS: int = 3600

    CORS_ORIGINS: ClassVar[list[str]] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:3000",
    ]

    @field_validator("AZURE_STORAGE_CREATE_CONTAINER", mode="before")
    @classmethod
    def parse_create_container(cls, value: object) -> object:
        if isinstance(value, str):
            return value.lower() in {"1", "true", "yes"}
        return value


settings = Settings()
