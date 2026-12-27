
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Central configuration for the S4 Component Resilience Agent."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )

    AGENT_ID: str = "S4"
    AGENT_NAME: str = "Component Resilience Agent"

    ENVIRONMENT: str = "development"
    LOG_LEVEL: str = "INFO"

    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = ""

    S2_INTEGRATION_MODE: Literal["mock", "real"] = "mock"
    S3_INTEGRATION_MODE: Literal["mock", "real"] = "mock"
    HOSPITAL_INTEGRATION_MODE: Literal["mock", "real"] = "mock"
    SHIPMENT_INTEGRATION_MODE: Literal["mock", "real"] = "mock"
    PATIENT_INTEGRATION_MODE: Literal["mock", "real"] = "mock"
    RECOVERY_INTEGRATION_MODE: Literal["mock", "real"] = "mock"

    REQUEST_TIMEOUT_SECONDS: int = Field(default=30, gt=0)
    MAX_RETRIES: int = Field(default=2, ge=0)


settings = Settings()
