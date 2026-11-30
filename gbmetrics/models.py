"""Ma'lumotlar modeli: mijozlar, eventlar, a'zoliklar va CRM obyektlari."""
from __future__ import annotations

from datetime import date, datetime, timezone

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def utcnow() -> datetime:
    """Bazada vaqt UTC'da, timezone'siz saqlanadi."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


# Mijozning hayotiy bosqichlari
STAGES = ["lead", "trial", "active", "at_risk", "churned"]
STAGE_LABELS = {
    "lead": "Lid (qiziqqan)",
    "trial": "Sinov",
    "active": "Faol a'zo",
    "at_risk": "Xavf ostida",
    "churned": "Ketgan",
}


class Client(Base):
    """Yagona mijoz profili: ilova + Telegram bot + backend ma'lumotlari birlashadi."""

    __tablename__ = "clients"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    external_id: Mapped[str | None] = mapped_column(String(64), unique=True, index=True)
    telegram_id: Mapped[int | None] = mapped_column(BigInteger, unique=True, index=True)
    telegram_username: Mapped[str | None] = mapped_column(String(64))
    phone: Mapped[str | None] = mapped_column(String(20), unique=True, index=True)
    first_name: Mapped[str | None] = mapped_column(String(100))
    last_name: Mapped[str | None] = mapped_column(String(100))
    gender: Mapped[str | None] = mapped_column(String(10))
    birth_date: Mapped[date | None] = mapped_column(Date)
    source: Mapped[str | None] = mapped_column(String(100), index=True)
    branch: Mapped[str | None] = mapped_column(String(100))
    plan: Mapped[str | None] = mapped_column(String(100))
    tags: Mapped[str] = mapped_column(String(500), default="")  # ",vip,talaba,"
    traits: Mapped[dict] = mapped_column(JSON, default=dict)
    stage: Mapped[str] = mapped_column(String(20), default="lead", index=True)
    risk_score: Mapped[int] = mapped_column(Integer, default=0)
    manager: Mapped[str | None] = mapped_column(String(100))
    telegram_blocked: Mapped[bool] = mapped_column(Boolean, default=False)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    last_visit_at: Mapped[datetime | None] = mapped_column(DateTime)
    visits_total: Mapped[int] = mapped_column(Integer, default=0)
    revenue_total: Mapped[float] = mapped_column(Float, default=0.0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    memberships: Mapped[list[Membership]] = relationship(
        back_populates="client", order_by="Membership.end_date.desc()"
    )

    @property
    def display_name(self) -> str:
        name = " ".join(p for p in [self.first_name, self.last_name] if p)
        if name:
            return name
        if self.telegram_username:
            return "@" + self.telegram_username
        if self.phone:
            return self.phone
        return f"Mijoz #{self.id}"

    @property
    def tag_list(self) -> list[str]:
        return [t for t in (self.tags or "").split(",") if t]

    def set_tags(self, tags: list[str]) -> None:
        clean = sorted({t.strip().lower().replace(",", " ") for t in tags if t and t.strip()})
        self.tags = ("," + ",".join(clean) + ",") if clean else ""

    @property
    def stage_label(self) -> str:
        return STAGE_LABELS.get(self.stage, self.stage)


class Event(Base):
    """Har bir harakat: ilovada, botda yoki backendda sodir bo'lgan voqea."""

    __tablename__ = "events"
    __table_args__ = (
        Index("ix_events_name_day", "name", "day"),
        Index("ix_events_actor_day", "actor", "day"),
        Index("ix_events_client_ts", "client_id", "ts"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    event_id: Mapped[str | None] = mapped_column(String(64), unique=True)  # takrorlanishdan himoya
    name: Mapped[str] = mapped_column(String(64), index=True)
    channel: Mapped[str] = mapped_column(String(16), index=True)  # app | bot | backend | crm
    client_id: Mapped[int | None] = mapped_column(
        ForeignKey("clients.id", ondelete="SET NULL"), index=True
    )
    anonymous_id: Mapped[str | None] = mapped_column(String(64), index=True)
    # Faol foydalanuvchini sanash kaliti: "c:<client_id>" yoki "a:<anonymous_id>"
    actor: Mapped[str] = mapped_column(String(80))
    properties: Mapped[dict] = mapped_column(JSON, default=dict)
    revenue: Mapped[float | None] = mapped_column(Float)
    currency: Mapped[str | None] = mapped_column(String(8))
    ts: Mapped[datetime] = mapped_column(DateTime, index=True)  # UTC
    day: Mapped[date] = mapped_column(Date, index=True)  # mahalliy sana (GBM_TIMEZONE)
    hour: Mapped[int] = mapped_column(Integer)  # mahalliy soat 0-23
    dow: Mapped[int] = mapped_column(Integer)  # hafta kuni 0=Dushanba
    received_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Membership(Base):
    """Abonement (a'zolik)."""

    __tablename__ = "memberships"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    client_id: Mapped[int] = mapped_column(ForeignKey("clients.id", ondelete="CASCADE"), index=True)
    plan: Mapped[str] = mapped_column(String(100))
    price: Mapped[float] = mapped_column(Float, default=0.0)
    currency: Mapped[str] = mapped_column(String(8), default="UZS")
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date] = mapped_column(Date, index=True)
    status: Mapped[str] = mapped_column(String(16), default="active")  # active | cancelled
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    client: Mapped[Client] = relationship(back_populates="memberships")

    @property
    def duration_days(self) -> int:
        return max((self.end_date - self.start_date).days + 1, 1)


class Note(Base):
    __tablename__ = "notes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    client_id: Mapped[int] = mapped_column(ForeignKey("clients.id", ondelete="CASCADE"), index=True)
    author: Mapped[str] = mapped_column(String(100))
    text: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Task(Base):
    """Menejer uchun vazifa (masalan: mijozga qo'ng'iroq qilish)."""

    __tablename__ = "tasks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    client_id: Mapped[int | None] = mapped_column(
        ForeignKey("clients.id", ondelete="CASCADE"), index=True
    )
    title: Mapped[str] = mapped_column(String(300))
    due_date: Mapped[date | None] = mapped_column(Date)
    done: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    assignee: Mapped[str | None] = mapped_column(String(100))
    created_by: Mapped[str] = mapped_column(String(100), default="system")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Recommendation(Base):
    """Tizim tavsiyasi: mijozga oid (client_id bor) yoki biznesga oid (client_id yo'q)."""

    __tablename__ = "recommendations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    client_id: Mapped[int | None] = mapped_column(
        ForeignKey("clients.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[str] = mapped_column(String(40), index=True)
    priority: Mapped[int] = mapped_column(Integer, default=2)  # 1 = yuqori, 3 = past
    title: Mapped[str] = mapped_column(String(300))
    body: Mapped[str] = mapped_column(Text, default="")
    message: Mapped[str | None] = mapped_column(Text)  # Telegram uchun tayyor matn
    status: Mapped[str] = mapped_column(String(16), default="new", index=True)
    dedupe_key: Mapped[str] = mapped_column(String(200), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime)

    client: Mapped[Client | None] = relationship()


class Campaign(Base):
    """Segmentga ommaviy Telegram xabar va uning natijasi."""

    __tablename__ = "campaigns"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    segment: Mapped[dict] = mapped_column(JSON, default=dict)
    message: Mapped[str] = mapped_column(Text)
    goal_event: Mapped[str] = mapped_column(String(64), default="checkin")
    goal_days: Mapped[int] = mapped_column(Integer, default=7)
    status: Mapped[str] = mapped_column(String(16), default="draft")  # draft | sent
    sent_count: Mapped[int] = mapped_column(Integer, default=0)
    failed_count: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime)


class OutgoingMessage(Base):
    """Bot orqali yuborilgan har bir xabar jurnali."""

    __tablename__ = "outgoing_messages"
    __table_args__ = (Index("ix_outgoing_source_ref", "source", "ref_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    client_id: Mapped[int] = mapped_column(ForeignKey("clients.id", ondelete="CASCADE"), index=True)
    text: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16))  # sent | failed | blocked | dry_run
    error: Mapped[str | None] = mapped_column(String(300))
    source: Mapped[str] = mapped_column(String(20))  # manual | recommendation | campaign
    ref_id: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class LinkToken(Base):
    """Ilova akkauntini Telegram'ga bog'lash uchun bir martalik kod."""

    __tablename__ = "link_tokens"
    __table_args__ = (UniqueConstraint("token"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    token: Mapped[str] = mapped_column(String(64), index=True)
    client_id: Mapped[int] = mapped_column(ForeignKey("clients.id", ondelete="CASCADE"))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    used_at: Mapped[datetime | None] = mapped_column(DateTime)
