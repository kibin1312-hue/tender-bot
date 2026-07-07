"""
Application configuration using pydantic-settings.

Reads from .env and environment variables.
Never logs secret values.

# ДОПУЩЕНИЕ: Все чувствительные данные только из env / .env.
# Для production используй secret manager или docker secrets.
"""

from __future__ import annotations

import os
from typing import List, Optional

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Database
    # ДОПУЩЕНИЕ: SQLite для локальной разработки/MVP, Postgres в docker-compose.
    # Переключение тривиально через DATABASE_URL.
    DATABASE_URL: str = "sqlite+aiosqlite:///./tenders.db"  # async sqlite fallback; prod uses postgresql+asyncpg or sync psycopg

    # Tender source selection
    # api | scraper
    TENDER_SOURCE_MODE: str = "scraper"

    # EIS official API token (from EIS open data / integration portal)
    EIS_API_TOKEN: Optional[str] = None

    # Telegram
    TG_BOT_TOKEN: str = ""
    TG_CHAT_ID: str = ""  # personal or group chat id for notifications

    # Email (SMTP) - optional channel
    SMTP_HOST: Optional[str] = None
    SMTP_PORT: int = 587
    SMTP_USER: Optional[str] = None
    SMTP_PASSWORD: Optional[str] = None
    SMTP_FROM: Optional[str] = None
    SMTP_TO: Optional[str] = None  # fallback recipient if no contact email

    # LLM for proposal text (OpenAI-compatible)
    # ДОПУЩЕНИЕ: Используем OpenAI-совместимый API (можно подставить любой провайдер).
    # Ключ обязателен для генерации our_proposal_text.
    LLM_API_KEY: str = ""
    LLM_API_BASE_URL: str = "https://api.openai.com/v1"
    LLM_MODEL: str = "gpt-4o-mini"

    # Default filters (can be overridden by DB filters table)
    # ДОПУЩЕНИЕ: Начальный список релевантен VR/интерактив/мультимедиа.
    # В реальности нужно откорректировать вручную под компанию.
    DEFAULT_KEYWORDS: List[str] = Field(
        default=[
            "VR",
            "виртуальная реальность",
            "интерактивн",
            "мультимедийн",
            "иммерсивн",
            "проекционн",
            "сенсорн",
            "выставочн оборудование",
            "цифровая экспозиция",
            "AR",
            "дополненная реальность",
            "видеостена",
            "интерактивный стол",
            "мультимедийная инсталляция",
        ]
    )
    DEFAULT_PRICE_MIN: Optional[float] = None
    DEFAULT_PRICE_MAX: Optional[float] = None  # None = no upper bound
    DEFAULT_REGION: Optional[str] = None  # None = all Russia

    # Scheduler
    FETCH_INTERVAL_HOURS: int = 24  # daily
    FETCH_TIME: str = "09:00"  # local time for daily run (APScheduler)

    # Misc
    LOG_LEVEL: str = "INFO"
    MAX_TENDERS_PER_RUN: int = 50

    @field_validator("TG_BOT_TOKEN", "TG_CHAT_ID", mode="before")
    @classmethod
    def _validate_required_for_prod(cls, v: Optional[str], info):
        # Not strict fail in MVP; warnings issued at runtime if empty
        return v or ""

    def get_keywords(self) -> List[str]:
        """Return active keywords (extendable)."""
        return self.DEFAULT_KEYWORDS

    def is_email_configured(self) -> bool:
        return bool(self.SMTP_HOST and self.SMTP_USER and self.SMTP_PASSWORD)


settings = Settings()


def get_settings() -> Settings:
    return settings
