"""Eventlarni qabul qilish va qayta ishlash."""
from __future__ import annotations

from datetime import date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import models as m
from .config import get_settings
from .identity import (
    LINK_PREFIX,
    PUBLIC_CHANNELS,
    actor_for,
    apply_traits,
    consume_link_token,
    resolve_client,
)
from .models import utcnow
from .schemas import EventIn, MembershipIn, UserRef
from .scoring import active_membership, refresh_client, visit_events
from .telegram_webapp import WebAppData, source_from_start_param
from .timeutil import local_today, to_local, to_utc_naive

REVENUE_KEYS = ("revenue", "price", "amount")
STAGE_EVENTS = {"membership_purchased", "membership_cancelled", "bot_blocked"}  # + visit_events()
# Demo ma'lumot yuklashda tezlik uchun o'chiriladi (oxirida refresh_all chaqiriladi)
REFRESH_ON_INGEST = True
# Ilova (ochiq kalit) o'zgartira olmaydigan xususiyatlar
PUBLIC_BLOCKED_TRAITS = {"manager", "plan", "tags", "telegram_username"}


def _event_time(ts: datetime | None) -> datetime:
    now = utcnow()
    if ts is None:
        return now
    t = to_utc_naive(ts)
    if t > now + timedelta(days=1):  # kelajakdagi vaqt -> hozir
        return now
    return t


def _float(v) -> float | None:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _date(v, default: date) -> date:
    if isinstance(v, str):
        try:
            return date.fromisoformat(v[:10])
        except ValueError:
            pass
    return default


def add_membership(
    db: Session,
    client: m.Client,
    *,
    plan: str,
    price: float,
    currency: str = "UZS",
    start: date | None = None,
    end: date | None = None,
    duration_days: int | None = None,
) -> m.Membership:
    """Abonement qo'shadi. Amaldagi abonement bo'lsa, yangisi uning oxiridan boshlanadi (uzaytirish)."""
    start = start or local_today()
    current = active_membership(client, start)
    if current and current.end_date >= start and end is None:
        start = current.end_date + timedelta(days=1)
    if end is None:
        end = start + timedelta(days=(duration_days or 30) - 1)
    ms = m.Membership(
        client_id=client.id, plan=plan[:100], price=price, currency=currency[:8],
        start_date=start, end_date=end, status="active",
    )
    db.add(ms)
    client.memberships.append(ms)
    client.plan = plan[:100]
    db.flush()
    return ms


def _apply_webapp(user: UserRef, traits: dict, webapp: WebAppData) -> UserRef:
    """Mini App imzosi bilan tasdiqlangan Telegram foydalanuvchisini eventga qo'yadi."""
    user = user.model_copy(update={"telegram_id": webapp.telegram_id,
                                   "telegram_username": webapp.username or user.telegram_username})
    for key, value in (("first_name", webapp.first_name), ("last_name", webapp.last_name),
                       ("language", webapp.language)):
        if value:
            traits.setdefault(key, value)
    return user


def process_event(db: Session, ev: EventIn, channel: str, webapp: WebAppData | None = None,
                  label: str | None = None) -> m.Event | None:
    """Bitta eventni saqlaydi. Takroriy `event_id` bo'lsa None qaytaradi.

    `channel` — kalit kanali (ishonch shunga qarab), `label` — hisobotlarda ko'rinadigan kanal
    (masalan, server orqali uzatilgan Mini App eventlari: channel="bot", label="app").
    `webapp` — Telegram Mini App'dan kelgan va imzosi tekshirilgan foydalanuvchi.
    """
    if ev.event_id and db.scalar(select(m.Event.id).where(m.Event.event_id == ev.event_id)):
        return None

    trusted = channel in get_settings().trusted_channels
    ts = _event_time(ev.timestamp)
    props = dict(ev.properties or {})
    traits = dict(ev.traits or {})
    if channel in PUBLIC_CHANNELS:
        traits = {k: v for k, v in traits.items() if k not in PUBLIC_BLOCKED_TRAITS}
    user = ev.user
    if webapp is not None:
        user = _apply_webapp(user, traits, webapp)
        if ev.event == "app_open" and webapp.start_param:
            props.setdefault("start_param", webapp.start_param)
        webapp_source = source_from_start_param(webapp.start_param)
        if webapp_source:
            traits.setdefault("source", webapp_source)

    client: m.Client | None = None
    start_param = str(props.get("start_param") or "")
    if ev.event == "bot_start" and start_param.startswith(LINK_PREFIX) and user.telegram_id and trusted:
        # Ilova akkauntini Telegram'ga ulash: /start link_<token>
        client = consume_link_token(db, start_param[len(LINK_PREFIX):], user.telegram_id,
                                    user.telegram_username)
        props["linked"] = client is not None
    if client is None:
        client = resolve_client(db, user, channel=channel, seen_at=ts, verified_telegram=webapp is not None)

    # Manba (attribution): deep-link `src_<manba>` / `site_<tugma>` yoki utm_source
    source = source_from_start_param(start_param) or props.get("utm_source")
    if source:
        traits.setdefault("source", str(source))

    if client is not None:
        apply_traits(client, traits)
        if ts > client.last_seen_at:
            client.last_seen_at = ts
        if ts < client.first_seen_at:
            client.first_seen_at = ts

    revenue = None
    if trusted:
        for k in REVENUE_KEYS:
            if k in props:
                revenue = _float(props[k])
                break

    local = to_local(ts)
    event = m.Event(
        event_id=ev.event_id,
        name=ev.event,
        channel=label or channel,
        client_id=client.id if client else None,
        anonymous_id=user.anonymous_id,
        actor=actor_for(client.id if client else None, user.anonymous_id),
        properties=props,
        revenue=revenue,
        currency=str(props.get("currency") or "UZS")[:8] if revenue is not None else None,
        ts=ts,
        day=local.date(),
        hour=local.hour,
        dow=local.weekday(),
    )
    db.add(event)

    if client is not None:
        _side_effects(db, client, event, trusted)
        if (ev.event in STAGE_EVENTS or ev.event in visit_events()) and REFRESH_ON_INGEST:
            refresh_client(db, client)
    db.flush()
    return event


def _side_effects(db: Session, client: m.Client, event: m.Event, trusted: bool) -> None:
    name, props = event.name, event.properties
    if name in visit_events():
        client.visits_total = (client.visits_total or 0) + 1
        if not client.last_visit_at or event.ts > client.last_visit_at:
            client.last_visit_at = event.ts
        if props.get("branch"):
            client.branch = str(props["branch"])[:100]
    elif name == "bot_blocked":
        client.telegram_blocked = True
    elif name in ("bot_start", "bot_unblocked", "bot_message", "bot_command"):
        client.telegram_blocked = False

    if not trusted:
        return
    if event.revenue:
        client.revenue_total = (client.revenue_total or 0) + event.revenue
    if name == "membership_purchased":
        add_membership(
            db, client,
            plan=str(props.get("plan") or "Standart"),
            price=event.revenue or 0.0,
            currency=event.currency or "UZS",
            start=_date(props.get("start_date"), event.day) if props.get("start_date") else event.day,
            end=_date(props.get("end_date"), event.day) if props.get("end_date") else None,
            duration_days=int(props.get("duration_days") or 30),
        )
    elif name == "membership_cancelled":
        today = event.day
        for ms in client.memberships:
            if ms.status == "active" and ms.end_date >= today:
                if not props.get("plan") or props.get("plan") == ms.plan:
                    ms.status = "cancelled"


def identify(db: Session, user: UserRef, traits: dict, channel: str,
             webapp: WebAppData | None = None) -> m.Client | None:
    traits = dict(traits or {})
    if channel in PUBLIC_CHANNELS:
        traits = {k: v for k, v in traits.items() if k not in PUBLIC_BLOCKED_TRAITS}
    if webapp is not None:
        user = _apply_webapp(user, traits, webapp)
    client = resolve_client(db, user, channel=channel, verified_telegram=webapp is not None)
    if client is not None:
        apply_traits(client, traits)
        db.flush()
    return client


def create_membership(db: Session, data: MembershipIn, channel: str) -> m.Membership:
    client = resolve_client(db, data.user, channel=channel)
    if client is None:
        raise ValueError("Mijozni aniqlab bo'lmadi")
    today = local_today()
    ms = add_membership(
        db, client, plan=data.plan, price=data.price, currency=data.currency,
        start=_date(data.start_date, today) if data.start_date else None,
        end=_date(data.end_date, today) if data.end_date else None,
        duration_days=data.duration_days,
    )
    if data.price:
        client.revenue_total = (client.revenue_total or 0) + data.price
        local = to_local(utcnow())
        db.add(m.Event(
            name="membership_purchased", channel=channel, client_id=client.id,
            actor=actor_for(client.id, None),
            properties={"plan": data.plan, "price": data.price, "currency": data.currency,
                        "membership_id": ms.id, "via": "api"},
            revenue=data.price, currency=data.currency, ts=utcnow(),
            day=local.date(), hour=local.hour, dow=local.weekday(),
        ))
    refresh_client(db, client)
    db.flush()
    return ms


def record_for_client(db: Session, client: m.Client, name: str, props: dict, channel: str = "crm") -> m.Event:
    """Dashboarddan (CRM) qo'lda kiritilgan harakat: masalan, kassada sotilgan abonement."""
    now = utcnow()
    local = to_local(now)
    revenue = None
    for k in REVENUE_KEYS:
        if k in props:
            revenue = _float(props[k])
            break
    event = m.Event(
        name=name, channel=channel, client_id=client.id, actor=actor_for(client.id, None),
        properties=props, revenue=revenue, currency="UZS" if revenue is not None else None,
        ts=now, day=local.date(), hour=local.hour, dow=local.weekday(),
    )
    db.add(event)
    client.last_seen_at = max(client.last_seen_at, now)
    _side_effects(db, client, event, trusted=True)
    refresh_client(db, client)
    db.flush()
    return event
