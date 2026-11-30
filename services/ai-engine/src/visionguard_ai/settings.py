"""Environment-backed configuration for the AI engine entry point."""

from typing import Literal

from pydantic import AliasChoices, Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_TRITON_URL = "localhost:8001"
DEFAULT_EVENT_URL = "http://localhost:8080/api/v1/internal/events"
DEFAULT_POSE_CONFIDENCE = 0.25
DEFAULT_POSE_IOU = 0.45
InferenceBackend = Literal["triton", "mock"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="VG_", env_file=".env", extra="ignore")

    triton_url: str = DEFAULT_TRITON_URL
    inference_backend: InferenceBackend = "triton"
    demo_user_email: str | None = None
    demo_user_password: SecretStr | None = None
    backend_event_url: str | None = Field(
        default=None,
        validation_alias=AliasChoices("VG_BACKEND_EVENT_URL", "BACKEND_EVENT_URL"),
    )
    backend_camera_status_url: str | None = None
    ai_service_token: str | None = Field(
        default=None,
        validation_alias=AliasChoices("VG_AI_SERVICE_TOKEN", "AI_SERVICE_TOKEN"),
    )
    confidence: float = DEFAULT_POSE_CONFIDENCE
    iou: float = DEFAULT_POSE_IOU
    max_frame_age_ms: float = 250
    layer2_models: str = "zone,fall"
    # The packaged inference contract supplies the trained model's default threshold.
    fall_threshold: float | None = Field(default=None, ge=0, le=1)
    event_buffer_size: int = 200
    runtime_config_poll_seconds: float = Field(
        default=1,
        validation_alias=AliasChoices(
            "VG_RUNTIME_CONFIG_POLL_SECONDS", "RUNTIME_CONFIG_POLL_SECONDS"
        ),
    )
    preview_fps: float = Field(
        default=10,
        validation_alias=AliasChoices("VG_PREVIEW_FPS", "WEB_PREVIEW_FPS"),
    )
    evidence_enabled: bool = Field(
        default=False,
        validation_alias=AliasChoices("VG_EVIDENCE_ENABLED", "EVIDENCE_ENABLED"),
    )
    evidence_local_only: bool = False
    evidence_spool_dir: str = Field(
        default="evidence_spool",
        validation_alias=AliasChoices("VG_EVIDENCE_SPOOL_DIR", "EVIDENCE_SPOOL_DIR"),
    )
    evidence_sample_fps: float = 8.0
    evidence_pre_seconds: float = 5.0
    evidence_post_seconds: float = 5.0
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"

    @field_validator(
        "backend_event_url",
        "backend_camera_status_url",
        "ai_service_token",
        "fall_threshold",
        mode="before",
    )
    @classmethod
    def empty_as_none(cls, value: object) -> object:
        return None if value == "" else value

    @field_validator("evidence_enabled", mode="before")
    @classmethod
    def parse_evidence_enabled(cls, value: object) -> object:
        if isinstance(value, str):
            return value.lower() in {"1", "true", "yes"}
        return value
