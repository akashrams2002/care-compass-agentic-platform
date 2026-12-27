"""Shared application settings loaded from the repository root .env file."""
from functools import lru_cache
from ipaddress import ip_address
from pathlib import Path
from urllib.parse import quote, unquote, urlparse

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]


def _database_url_host(host: str) -> str:
    try:
        address = ip_address(host)
    except ValueError:
        return host
    if address.version == 6:
        return f"[{host.replace('%', '%25')}]"
    return host


class Settings(BaseSettings):
    database_url: str = ""
    db_host: str = ""
    db_port: int = 0
    db_name: str = ""
    db_user: str = ""
    db_password: str = ""
    pgsslmode: str = ""
    backend_host: str = ""
    backend_port: int = 0
    frontend_host: str = ""
    frontend_port: int = 0
    vite_api_url: str = ""
    cors_origins: str = ""
    carecompass_session_secret: str = ""
    carecompass_local_database_only: bool = True
    carecompass_enable_demo_accounts: bool = False
    carecompass_demo_accounts_json: str = ""
    carecompass_enable_automation_scheduler: bool = False
    carecompass_enable_patient_simulator: bool = False
    node_env: str = "development"
    openai_api_key: str = ""
    openai_model: str = "gpt-4.1-mini"
    carecompass_enable_gemini: bool = False
    carecompass_h1_mode: str = "developer_api"
    carecompass_h3_mode: str = "developer_api"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.8-flash"
    confidence_threshold: float = 0.70

    model_config = SettingsConfigDict(
        env_file=REPO_ROOT / ".env", env_file_encoding="utf-8", extra="ignore",
        case_sensitive=False, hide_input_in_errors=True,
    )

    @model_validator(mode="after")
    def require_database_settings(self):
        missing_db = [name for name, value in (
            ("DB_HOST", self.db_host), ("DB_PORT", self.db_port),
            ("DB_NAME", self.db_name), ("DB_USER", self.db_user),
            ("DB_PASSWORD", self.db_password),
        ) if not value]
        if missing_db:
            raise ValueError("Missing required environment variable(s): " + ", ".join(missing_db))
        explicit_database_url = bool(self.database_url.strip())
        if not explicit_database_url:
            self.database_url = (
                f"postgresql://{quote(self.db_user, safe='')}:{quote(self.db_password, safe='')}"
                f"@{_database_url_host(self.db_host)}:{self.db_port}/{quote(self.db_name, safe='')}"
            )
        else:
            self.database_url = self.database_url.strip()
            error = "DATABASE_URL must be a PostgreSQL URL matching DB_HOST, DB_PORT, DB_NAME, DB_USER and DB_PASSWORD."
            try:
                database = urlparse(self.database_url)
                matches = (
                    database.scheme in {"postgres", "postgresql"}
                    and database.hostname == self.db_host
                    and (database.port if database.port is not None else 5432) == self.db_port
                    and unquote(database.path[1:]) == self.db_name
                    and unquote(database.username or "") == self.db_user
                    and unquote(database.password or "") == self.db_password
                )
            except (ValueError, UnicodeDecodeError):
                matches = False
            if not matches:
                raise ValueError(error)
        required = {
            "BACKEND_HOST": self.backend_host, "BACKEND_PORT": self.backend_port,
            "FRONTEND_HOST": self.frontend_host, "FRONTEND_PORT": self.frontend_port,
            "PGSSLMODE": self.pgsslmode,
            "CARECOMPASS_SESSION_SECRET": self.carecompass_session_secret,
        }
        missing = [key for key, value in required.items() if not value]
        if missing:
            raise ValueError("Missing required environment variable(s): " + ", ".join(missing))
        if self.db_password.startswith("replace-with-"):
            raise ValueError("DB_PASSWORD still contains the .env.example placeholder; set a local secret in root .env.")
        if self.carecompass_session_secret.startswith("replace-with-"):
            raise ValueError("CARECOMPASS_SESSION_SECRET still contains the .env.example placeholder; set a local secret in root .env.")
        if not 0.0 <= self.confidence_threshold <= 1.0:
            raise ValueError("CONFIDENCE_THRESHOLD must be between 0 and 1.")
        if self.carecompass_h1_mode not in {"developer_api", "mock"}:
            raise ValueError("CARECOMPASS_H1_MODE must be developer_api or mock.")
        if self.carecompass_h1_mode == "mock" and (
            self.node_env.lower() == "production" or not self.carecompass_local_database_only
        ):
            raise ValueError("CARECOMPASS_H1_MODE=mock is restricted to isolated local development.")
        if self.carecompass_h3_mode not in {"developer_api", "mock"}:
            raise ValueError("CARECOMPASS_H3_MODE must be developer_api or mock.")
        if self.carecompass_h3_mode == "mock" and (
            self.node_env.lower() == "production" or not self.carecompass_local_database_only
        ):
            raise ValueError("CARECOMPASS_H3_MODE=mock is restricted to isolated local development.")
        for name, value in (("DB_PORT", self.db_port), ("BACKEND_PORT", self.backend_port), ("FRONTEND_PORT", self.frontend_port)):
            if not 1 <= value <= 65535:
                raise ValueError(f"{name} must be an integer between 1 and 65535.")
        return self

    @property
    def allowed_origins(self) -> list[str]:
        configured = [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]
        configured.append(f"http://{self.frontend_host}:{self.frontend_port}")
        if self.frontend_host in {"localhost", "127.0.0.1"}:
            configured.extend((f"http://localhost:{self.frontend_port}", f"http://127.0.0.1:{self.frontend_port}"))
        return list(dict.fromkeys(configured))

    @property
    def database(self):
        return urlparse(self.database_url)

    @property
    def gemini_enabled_for_local(self) -> bool:
        return (
            self.carecompass_enable_gemini
            and bool(self.gemini_api_key.strip())
            and self.node_env.lower() != "production"
            and self.carecompass_local_database_only
            and self.is_configured_local_database
        )

    @property
    def is_configured_local_database(self) -> bool:
        db = self.database
        return (
            db.hostname in {"127.0.0.1", "localhost", "::1"}
            and db.hostname == self.db_host
            and db.port == self.db_port
            and db.path.lstrip("/") == self.db_name
        )


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    if settings.carecompass_local_database_only and not settings.is_configured_local_database:
        raise RuntimeError("DATABASE_URL must match DB_HOST, DB_PORT and DB_NAME while CARECOMPASS_LOCAL_DATABASE_ONLY=true.")
    return settings
