"""API uchun kiruvchi ma'lumotlar sxemalari."""
from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator


class UserRef(BaseModel):
    """Mijozni aniqlovchi identifikatorlar. Kamida bittasi kerak."""

    external_id: str | None = Field(None, max_length=64, description="Gymbos ilovasidagi user ID")
    telegram_id: int | None = Field(None, description="Telegram user ID (from_user.id)")
    phone: str | None = Field(None, max_length=32)
    anonymous_id: str | None = Field(None, max_length=64, description="Ro'yxatdan o'tmagan qurilma ID")
    telegram_username: str | None = Field(None, max_length=64)

    @field_validator("external_id", mode="before")
    @classmethod
    def _to_str(cls, v: Any) -> Any:
        return str(v) if isinstance(v, int) else v

    @model_validator(mode="after")
    def _at_least_one(self) -> UserRef:
        if not (self.external_id or self.telegram_id or self.phone or self.anonymous_id):
            raise ValueError("user: external_id, telegram_id, phone yoki anonymous_id kerak")
        return self


class EventIn(BaseModel):
    event: str = Field(..., pattern=r"^[a-z][a-z0-9_]{1,63}$", examples=["checkin"])
    event_id: str | None = Field(None, max_length=64, description="Takrorlanmas ID (idempotentlik)")
    timestamp: datetime | None = None
    user: UserRef
    properties: dict[str, Any] = Field(default_factory=dict)
    traits: dict[str, Any] = Field(default_factory=dict)


class BatchIn(BaseModel):
    events: list[EventIn] = Field(..., min_length=1, max_length=500)
    channel: Literal["app", "bot", "backend"] | None = Field(
        None,
        description="Eventlar qaysi kanalda sodir bo'lgani (faqat bot/backend kaliti uchun). Masalan, "
                    "Telegram Serverless endpointi Mini App eventlarini server kaliti bilan 'app' deb yuboradi.",
    )


class IdentifyIn(BaseModel):
    user: UserRef
    traits: dict[str, Any] = Field(default_factory=dict)


class LinkTokenIn(BaseModel):
    external_id: str = Field(..., max_length=64)

    @field_validator("external_id", mode="before")
    @classmethod
    def _to_str(cls, v: Any) -> Any:
        return str(v) if isinstance(v, int) else v


class MembershipIn(BaseModel):
    user: UserRef
    plan: str = Field(..., max_length=100)
    price: float = 0
    currency: str = "UZS"
    start_date: str | None = None  # YYYY-MM-DD
    end_date: str | None = None
    duration_days: int | None = Field(None, ge=1, le=3650)
