
import os
from dataclasses import dataclass
from dotenv import load_dotenv


# Load environment variables from .env
load_dotenv()


@dataclass(frozen=True)
class Settings:

    app_name: str
    app_env: str
    debug: bool

    max_retries: int
    agent_execution_timeout: int

    enable_parallel_execution: bool
    enable_mock_agents: bool

    log_level: str


def _get_bool(name: str, default: bool) -> bool:
    value = os.getenv(name)

    if value is None:
        return default

    return value.strip().lower() in ("true", "1", "yes", "on")


def get_settings() -> Settings:

    return Settings(
        app_name=os.getenv(
            "APP_NAME",
            "Care Compass C2 Supervisor"
        ),

        app_env=os.getenv(
            "APP_ENV",
            "development"
        ),

        debug=_get_bool("DEBUG", True),

        max_retries=int(
            os.getenv("MAX_RETRIES", "2")
        ),

        agent_execution_timeout=int(
            os.getenv("AGENT_EXECUTION_TIMEOUT", "60")
        ),

        enable_parallel_execution=_get_bool(
            "ENABLE_PARALLEL_EXECUTION",
            True
        ),

        enable_mock_agents=_get_bool(
            "ENABLE_MOCK_AGENTS",
            True
        ),

        log_level=os.getenv(
            "LOG_LEVEL",
            "INFO"
        ),
    )


settings = get_settings()

