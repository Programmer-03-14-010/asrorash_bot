from __future__ import annotations

from functools import lru_cache

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # Loyiha nomini bu yerdan (yoki APP_NAME env) o'zgartirish mumkin.
    app_name: str = "EXAM SCANNER"
    debug: bool = False
    log_level: str = "INFO"

    bot_token: str
    database_url: str
    redis_url: str = "redis://redis:6379/0"

    jwt_secret: str = Field(min_length=32)
    jwt_ttl_seconds: int = 43200
    initdata_max_age_seconds: int = 86400

    admin_telegram_ids: str = ""

    metrics_token: str = ""
    storage_dir: str = "/app/storage"
    exports_dir: str = "/app/storage/exports"
    max_upload_bytes: int = 8 * 1024 * 1024
    scan_max_side: int = 2200
    webapp_url: str = ""
    tunnel_metrics_url: str = "http://tunnel:2000"

    @field_validator("admin_telegram_ids")
    @classmethod
    def _check_admin_ids(cls, value: str) -> str:
        for token in value.replace(" ", "").split(","):
            if token and not token.lstrip("-").isdigit():
                raise ValueError("ADMIN_TELEGRAM_IDS faqat vergul bilan ajratilgan raqamlar bo'lishi kerak")
        return value

    @property
    def admin_ids(self) -> frozenset[int]:
        return frozenset(int(t) for t in self.admin_telegram_ids.replace(" ", "").split(",") if t)


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
