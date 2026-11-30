"""Vaqt bilan ishlash: bazada UTC, hisobotlarda mahalliy vaqt (GBM_TIMEZONE)."""
from __future__ import annotations

from datetime import date, datetime, timezone

from .config import get_settings


def to_utc_naive(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        # Timezone ko'rsatilmagan bo'lsa mahalliy vaqt deb qabul qilamiz
        dt = dt.replace(tzinfo=get_settings().tz)
    return dt.astimezone(timezone.utc).replace(tzinfo=None)


def to_local(dt_utc: datetime) -> datetime:
    return dt_utc.replace(tzinfo=timezone.utc).astimezone(get_settings().tz)


def local_date(dt_utc: datetime | None) -> date | None:
    return to_local(dt_utc).date() if dt_utc else None


def local_today() -> date:
    return datetime.now(get_settings().tz).date()


def fmt_dt(dt_utc: datetime | None) -> str:
    return to_local(dt_utc).strftime("%d.%m.%Y %H:%M") if dt_utc else "—"


def fmt_date(d: date | None) -> str:
    return d.strftime("%d.%m.%Y") if d else "—"
