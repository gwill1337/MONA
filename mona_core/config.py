from pathlib import Path
from typing import Literal, Self

from celery import Celery
from pydantic import SecretStr, computed_field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from redis.asyncio import from_url

SECRETS_DIR = Path("/run/secrets/mona")


class Settings(BaseSettings):
    # logger
    log_level: str = "INFO"

    # api
    cors_origins: list[str] = ["http://localhost:30081", "http://localhost:5173"]

    # Security
    app_mode: Literal["local", "lan", "internal"] = "local"
    secure_cookies: bool | None = None
    max_attempts: int = 5
    lockout_seconds: int = 300
    session_ttl: int = 43200
    webhook_urls: list[str] | None = None
    custom_agent_urls: list[str] | None = None
    custom_agent_encryption_key: SecretStr | None = None

    # DB
    redis_url: str = "redis://redis:6379"

    # DON'T TOUCH!!!!
    database_url: str | None = None

    postgres_user: str = ""
    postgres_password: str = ""
    postgres_db: str = ""
    postgres_host: str = ""
    postgres_port: int = 5432

    metrics_rotation_enabled: bool = False
    metrics_raw_days: int = 30
    metrics_5m_days: int = 90
    metrics_30m_days: int = 180
    metrics_retention_days: int = 0

    @model_validator(mode="after")
    def validate_rotation(self) -> Self:
        if (
            not 7
            <= self.metrics_raw_days
            < self.metrics_5m_days
            < self.metrics_30m_days
        ):
            raise ValueError(
                "Require 7 <= METRICS_RAW_DAYS < METRICS_5M_DAYS < METRICS_30M_DAYS"
            )
        if (
            self.metrics_retention_days
            and self.metrics_retention_days <= self.metrics_30m_days
        ):
            raise ValueError(
                "METRICS_RETENTION_DAYS must be 0 or exceed METRICS_30M_DAYS"
            )
        return self

    @model_validator(mode="after")
    def validate_cookie_policy(self) -> Self:
        if self.app_mode == "internal" and self.secure_cookies is False:
            raise ValueError("APP_MODE=internal requires secure cookies")
        return self

    @computed_field  # type: ignore[prop-decorator]
    @property
    def postgres_url(self) -> str:
        if self.database_url:
            return self.database_url
        return (
            f"postgresql://{self.postgres_user}:{self.postgres_password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        secrets_dir=SECRETS_DIR if SECRETS_DIR.is_dir() else None,
        extra="ignore",
        hide_input_in_errors=True,
    )


settings = Settings()

redis_url = settings.redis_url
redis_client = from_url(redis_url, decode_responses=True)
celery_client = Celery("mona", broker=redis_url, backend=redis_url)
celery_client.conf.update(
    task_default_queue="default",
    task_routes={
        "tasks.collect_and_save": {"queue": "collect"},
        "ml.*": {"queue": "ml"},
        "tasks.train_model_task": {"queue": "ml"},
    },
)
