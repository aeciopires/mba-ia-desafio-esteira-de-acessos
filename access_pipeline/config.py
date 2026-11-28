"""Runtime configuration loaded from environment variables and `.env`."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from access_pipeline.version import ROOT_DIR

# Model name that switches the extractor to the deterministic offline model.
# It exists only for tests and local runs without a Gemini key.
OFFLINE_MODEL = "offline-rules"


class Settings(BaseSettings):
    """All settings have safe defaults so `uv run access-pipeline-api` works out of the box."""

    model_config = SettingsConfigDict(
        env_file=ROOT_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        env_ignore_empty=True,
    )

    # Gemini
    google_api_key: str | None = Field(default=None, alias="GOOGLE_API_KEY")
    extractor_model: str = Field(default="gemini-2.5-flash", alias="EXTRACTOR_MODEL")
    extractor_max_attempts: int = Field(default=5, alias="EXTRACTOR_MAX_ATTEMPTS", ge=1)

    # API
    api_host: str = Field(default="127.0.0.1", alias="API_HOST")
    api_port: int = Field(default=8000, alias="API_PORT", ge=1, le=65535)

    # Nimbus services (their ports are fixed in nimbus/, only the URLs we call are configurable)
    nimbus_systems_url: str = Field(default="http://localhost:8100", alias="NIMBUS_SISTEMAS_URL")
    nimbus_directory_url: str = Field(default="http://localhost:8765/mcp", alias="NIMBUS_DIRETORIO_URL")

    # Storage
    data_dir: Path = Field(default=ROOT_DIR / "dados", alias="DATA_DIR")
    var_dir: Path = Field(default=ROOT_DIR / "var", alias="VAR_DIR")

    # Logging
    log_level: str = Field(default="INFO", alias="LOG_LEVEL")
    log_format: str = Field(default="text", alias="LOG_FORMAT")  # text | json

    # Retries towards the Nimbus systems
    retry_max_attempts: int = Field(default=8, alias="RETRY_MAX_ATTEMPTS", ge=1)
    offboarding_retry_max_attempts: int = Field(default=30, alias="OFFBOARDING_RETRY_MAX_ATTEMPTS", ge=1)
    retry_base_delay_s: float = Field(default=0.3, alias="RETRY_BASE_DELAY_S", ge=0)
    retry_max_delay_s: float = Field(default=5.0, alias="RETRY_MAX_DELAY_S", ge=0)
    systems_http_timeout_s: float = Field(default=10.0, alias="SYSTEMS_HTTP_TIMEOUT_S", gt=0)

    # Telemetry
    otel_enabled: bool = Field(default=False, alias="OTEL_ENABLED")
    otel_exporter_otlp_endpoint: str = Field(default="http://localhost:4317", alias="OTEL_EXPORTER_OTLP_ENDPOINT")
    otel_service_name: str = Field(default="access-pipeline", alias="OTEL_SERVICE_NAME")

    @property
    def policy_path(self) -> Path:
        return self.data_dir / "politica.json"

    @property
    def sessions_db_path(self) -> Path:
        return self.var_dir / "adk-sessions.db"

    @property
    def pipeline_db_path(self) -> Path:
        return self.var_dir / "access-pipeline.db"

    @property
    def offline_model(self) -> bool:
        return self.extractor_model == OFFLINE_MODEL


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
