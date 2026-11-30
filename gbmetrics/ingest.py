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
from .scoring import VISIT_EVENTS, active_membership, refresh_client
from .timeutil import local_today, to_local, to_utc_naive

REVENUE_KEYS = ("revenue", "price", "amount")
STAGE_EVENTS = set(VISIT_EVENTS) | {"membership_purchased", "membership_cancelled", "bot_blocked"}
# Demo ma'lumot yuklashda tezlik uchun o'chiriladi (oxirida refresh_all chaqiriladi)
REFRESH_ON_INGEST = True
# Ilova (ochiq kalit) o'zgartira olmaydigan xususiyatlar
PUBLIC_BLOCKED_TRAITS = {"manager", "plan", "tags"}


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


def process_event(db: Session, ev: EventIn, channel: str) -> m.Event | None:
    """Bitta eventni saqlaydi. Takroriy `event_id` bo'lsa None qaytaradi."""
    if ev.event_id and db.scalar(select(m.Event.id).where(m.Event.event_id == ev.event_id)):
        return None

    trusted = channel in get_settings().trusted_channels
    ts = _event_time(ev.timestamp)
    props = dict(ev.properties or {})
    traits = dict(ev.traits or {})
    if channel in PUBLIC_CHANNELS:
        traits = {k: v for k, v in traits.items() if k not in PUBLIC_BLOCKED_TRAITS}

    client: m.Client | None = None
    start_param = str(props.get("start_param") or "")
    if ev.event == "bot_start" and start_param.startswith(LINK_PREFIX) and ev.user.telegram_id and trusted:
        # Ilova akkauntini Telegram'ga ulash: /start link_<token>
        client = consume_link_token(db, start_param[len(LINK_PREFIX):], ev.user.telegram_id,
                                    ev.user.telegram_username)
        props["linked"] = client is not None
    if client is None:
        client = resolve_client(db, ev.user, channel=channel, seen_at=ts)

    # Manba (attribution): bot deep-link `src_<manba>` yoki utm_source
    source = props.get("utm_source")
    if start_param.startswith("src_"):
        source = start_param[4:]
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
        channel=channel,
        client_id=client.id if client else None,
        anonymous_id=ev.user.anonymous_id,
        actor=actor_for(client.id if client else None, ev.user.anonymous_id),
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
        if ev.event in STAGE_EVENTS and REFRESH_ON_INGEST:
            refresh_client(db, client)
    db.flush()
    return event


def _side_effects(db: Session, client: m.Client, event: m.Event, trusted: bool) -> None:
    name, props = event.name, event.properties
    if name in VISIT_EVENTS:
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


def identify(db: Session, user: UserRef, traits: dict, channel: str) -> m.Client | None:
    if channel in PUBLIC_CHANNELS:
        traits = {k: v for k, v in traits.items() if k not in PUBLIC_BLOCKED_TRAITS}
    client = resolve_client(db, user, channel=channel)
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
