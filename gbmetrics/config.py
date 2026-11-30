"""Sozlamalar: hammasi muhit o'zgaruvchilaridan (.env) o'qiladi."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo


def _load_dotenv(path: Path) -> None:
    """Oddiy .env o'quvchi (qo'shimcha kutubxonasiz). Mavjud o'zgaruvchilarni almashtirmaydi."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def _csv(value: str) -> list[str]:
    return [v.strip() for v in value.split(",") if v.strip()]


def _parse_keys(value: str) -> dict[str, str]:
    """GBM_API_KEYS="app:KALIT1,bot:KALIT2,backend:KALIT3" -> {KALIT: kanal}."""
    keys: dict[str, str] = {}
    for item in _csv(value):
        if ":" not in item:
            continue
        channel, key = item.split(":", 1)
        keys[key.strip()] = channel.strip()
    return keys


@dataclass
class Settings:
    database_url: str = "sqlite:///./gbmetrics.db"
    timezone: str = "Asia/Tashkent"
    secret_key: str = "change-me"
    admin_user: str = "admin"
    admin_password: str = "admin"
    admin_token: str = ""
    # kalit -> kanal (app | bot | backend)
    api_keys: dict[str, str] = field(default_factory=dict)
    # Daromad va a'zolik ma'lumotlariga ishoniladigan kanallar
    trusted_channels: list[str] = field(default_factory=lambda: ["backend", "bot", "crm"])
    telegram_bot_token: str = ""
    telegram_bot_username: str = ""
    # Avtomatik yuboriladigan tavsiya turlari (bo'sh = hech biri)
    autosend_kinds: list[str] = field(default_factory=list)
    scheduler_minutes: int = 30
    # Hayotiy bosqich chegaralari (kunlarda)
    at_risk_days: int = 10
    churn_days: int = 45
    expiring_days: int = 5
    # Mini App initData qancha vaqt amal qiladi (soat)
    webapp_max_age_hours: int = 24
    # "Tashrif" deb hisoblanadigan eventlar (zal: checkin; ilova: workout_completed)
    visit_events: list[str] = field(default_factory=lambda: ["checkin", "trial_visit"])
    # Bepul ilova rejimi: abonement yo'q, faollik tashriflar (mashg'ulotlar) bo'yicha baholanadi
    free_app: bool = False
    base_url: str = "http://localhost:8000"

    @property
    def tz(self) -> ZoneInfo:
        return ZoneInfo(self.timezone)

    @property
    def telegram_enabled(self) -> bool:
        return bool(self.telegram_bot_token)


@lru_cache
def get_settings() -> Settings:
    _load_dotenv(Path(os.environ.get("GBM_ENV_FILE", ".env")))
    env = os.environ.get
    return Settings(
        database_url=env("GBM_DATABASE_URL", "sqlite:///./gbmetrics.db"),
        timezone=env("GBM_TIMEZONE", "Asia/Tashkent"),
        secret_key=env("GBM_SECRET_KEY", "change-me"),
        admin_user=env("GBM_ADMIN_USER", "admin"),
        admin_password=env("GBM_ADMIN_PASSWORD", "admin"),
        admin_token=env("GBM_ADMIN_TOKEN", ""),
        api_keys=_parse_keys(env("GBM_API_KEYS", "")),
        trusted_channels=_csv(env("GBM_TRUSTED_CHANNELS", "backend,bot,crm")),
        telegram_bot_token=env("GBM_TELEGRAM_BOT_TOKEN", ""),
        telegram_bot_username=env("GBM_TELEGRAM_BOT_USERNAME", "").lstrip("@"),
        autosend_kinds=_csv(env("GBM_AUTOSEND_KINDS", "")),
        scheduler_minutes=int(env("GBM_SCHEDULER_MINUTES", "30")),
        at_risk_days=int(env("GBM_AT_RISK_DAYS", "10")),
        churn_days=int(env("GBM_CHURN_DAYS", "45")),
        expiring_days=int(env("GBM_EXPIRING_DAYS", "5")),
        webapp_max_age_hours=int(env("GBM_WEBAPP_MAX_AGE_HOURS", "24")),
        visit_events=_csv(env("GBM_VISIT_EVENTS", "checkin,trial_visit")) or ["checkin", "trial_visit"],
        free_app=env("GBM_FREE_APP", "").strip().lower() in ("1", "true", "yes", "on"),
        base_url=env("GBM_BASE_URL", "http://localhost:8000").rstrip("/"),
    )
