from functools import lru_cache

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
        enable_decoding=False,
    )

    app_name: str = "Control Fiscal Backend"
    app_env: str = "development"
    api_v1_prefix: str = "/api/v1"
    database_url: str = "mysql+pymysql://root:password@localhost/control_fiscal"
    sql_echo: bool = False
    auto_create_tables: bool = False
    enable_background_schedulers: bool = True
    session_secret: str = "control-fiscal-dev-session-secret"
    session_cookie_name: str = "control_fiscal_session"
    session_max_age_seconds: int = 43200
    session_https_only: bool = False
    session_same_site: str = "lax"
    auth_max_failed_attempts: int = 5
    auth_lock_minutes: int = 15
    alert_warning_days: int = 30
    alert_critical_days: int = 7
    alert_default_limit: int = 100
    app_public_base_url: str = "http://127.0.0.1:8001"
    trusted_hosts: list[str] = Field(default_factory=lambda: ["127.0.0.1", "localhost"])
    smtp_enabled: bool = False
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_username: str | None = None
    smtp_password: str | None = None
    smtp_use_tls: bool = True
    smtp_use_ssl: bool = False
    smtp_timeout_seconds: int = 20
    smtp_from_email: str | None = None
    smtp_from_name: str = "Control Fiscal"
    notifications_default_recipient: str | None = None
    backup_storage_dir: str = "storage/backups"
    backup_default_interval_hours: int = 24
    backup_default_retention_files: int = 14
    backup_fetch_batch_size: int = 300
    database_pool_size: int = 20
    database_max_overflow: int = 40
    database_pool_timeout: int = 30
    database_pool_recycle: int = 1800
    cors_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:3000", "http://localhost:5173"]
    )

    @field_validator("cors_origins", mode="before")
    @classmethod
    def split_cors_origins(cls, value: str | list[str]) -> list[str]:
        if isinstance(value, list):
            return value
        if not value:
            return []
        return [item.strip() for item in value.split(",") if item.strip()]

    @field_validator("trusted_hosts", mode="before")
    @classmethod
    def split_trusted_hosts(cls, value: str | list[str]) -> list[str]:
        if isinstance(value, list):
            return value
        if not value:
            return []
        return [item.strip() for item in value.split(",") if item.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
