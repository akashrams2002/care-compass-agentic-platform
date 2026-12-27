
import os
from dataclasses import dataclass

from dotenv import load_dotenv

load_dotenv()


@dataclass(frozen=True)
class Settings:
    APP_NAME: str = "Care Compass S5 - Explanation Agent"
    APP_VERSION: str = "1.0.0"

    APP_ENV: str = os.getenv("APP_ENV", "development")
    LOG_LEVEL: str = os.getenv("LOG_LEVEL", "INFO")

    AGENT_ID: str = "S5"
    AGENT_NAME: str = "Explanation Agent"

    DEFAULT_LANGUAGE: str = "en"

    GEMINI_API_KEY: str = (
        os.getenv("GEMINI_API_KEY")
        or os.getenv("GOOGLE_API_KEY")
        or ""
    )

    GEMINI_MODEL: str = os.getenv(
        "GEMINI_MODEL",
        ""
    )


settings = Settings()