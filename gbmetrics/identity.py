"""Mijozni aniqlash va profillarni birlashtirish (identity resolution).

Bir odam avval botga /start bosadi (telegram_id), keyin ilovada ro'yxatdan
o'tadi (external_id), keyin telefon raqamini beradi (phone). Bu modul ularni
bitta `Client` yozuviga birlashtiradi, shunda metrikalar to'g'ri sanaladi.
"""
from __future__ import annotations

import re
import secrets
from datetime import date, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from . import models as m
from .models import utcnow
from .schemas import UserRef

KNOWN_TRAITS = {
    "first_name", "last_name", "gender", "birth_date", "branch", "plan",
    "manager", "source", "telegram_username",
}

# Ilova (ochiq kalit) Telegram ID yoki telefon orqali profillarni bog'lay olmaydi:
# aks holda kimdir begona mijozning profiliga o'z Telegramini ulab olishi mumkin.
PUBLIC_CHANNELS = {"app"}


def normalize_phone(raw: str | None) -> str | None:
    if not raw:
        return None
    digits = re.sub(r"\D", "", raw)
    if len(digits) == 9:  # 901234567 -> 998901234567
        digits = "998" + digits
    if len(digits) < 9 or len(digits) > 15:
        return None
    return "+" + digits


def actor_for(client_id: int | None, anonymous_id: str | None) -> str:
    if client_id:
        return f"c:{client_id}"
    return f"a:{anonymous_id or 'unknown'}"


def _parse_date(v) -> date | None:
    if isinstance(v, date):
        return v
    if isinstance(v, str):
        try:
            return date.fromisoformat(v[:10])
        except ValueError:
            return None
    return None


def apply_traits(client: m.Client, traits: dict, *, overwrite: bool = True) -> None:
    """Mijoz xususiyatlarini yangilash. Noma'lum kalitlar `traits` JSON'ga tushadi."""
    if not traits:
        return
    extra = dict(client.traits or {})
    for key, value in traits.items():
        if value is None or value == "":
            continue
        if key == "tags":
            tags = value if isinstance(value, list) else str(value).split(",")
            client.set_tags(client.tag_list + [str(t) for t in tags])
        elif key == "birth_date":
            d = _parse_date(value)
            if d and (overwrite or not client.birth_date):
                client.birth_date = d
        elif key == "source":
            # Birinchi manba (first touch) saqlanadi
            if not client.source:
                client.source = str(value)[:100]
        elif key == "telegram_username":
            client.telegram_username = str(value).lstrip("@")[:64]
        elif key in KNOWN_TRAITS:
            if overwrite or not getattr(client, key):
                setattr(client, key, str(value)[:100])
        else:
            extra[key] = value
    client.traits = extra


def merge_clients(db: Session, keep: m.Client, drop: m.Client) -> m.Client:
    """`drop` profilini `keep` ichiga ko'chiradi va `drop`ni o'chiradi."""
    if keep.id == drop.id:
        return keep
    for model in (m.Event, m.Membership, m.Note, m.Task, m.Recommendation, m.OutgoingMessage, m.LinkToken):
        db.execute(update(model).where(model.client_id == drop.id).values(client_id=keep.id))
    db.execute(update(m.Event).where(m.Event.client_id == keep.id).values(actor=f"c:{keep.id}"))

    keep_had_tg = keep.telegram_id is not None
    ids = {"external_id": drop.external_id, "telegram_id": drop.telegram_id, "phone": drop.phone}
    for k in ids:
        setattr(drop, k, None)
    db.flush()  # unique ustunlarni bo'shatish
    for k, v in ids.items():
        if v and not getattr(keep, k):
            setattr(keep, k, v)
    for k in ("telegram_username", "first_name", "last_name", "gender", "birth_date",
              "source", "branch", "plan", "manager"):
        if not getattr(keep, k) and getattr(drop, k):
            setattr(keep, k, getattr(drop, k))
    keep.set_tags(keep.tag_list + drop.tag_list)
    keep.traits = {**(drop.traits or {}), **(keep.traits or {})}
    keep.first_seen_at = min(keep.first_seen_at, drop.first_seen_at)
    keep.last_seen_at = max(keep.last_seen_at, drop.last_seen_at)
    visits = [v for v in (keep.last_visit_at, drop.last_visit_at) if v]
    keep.last_visit_at = max(visits) if visits else None
    keep.visits_total = (keep.visits_total or 0) + (drop.visits_total or 0)
    keep.revenue_total = (keep.revenue_total or 0) + (drop.revenue_total or 0)
    if not keep_had_tg:
        keep.telegram_blocked = drop.telegram_blocked
    db.delete(drop)
    db.flush()
    return keep


def resolve_client(
    db: Session,
    user: UserRef,
    *,
    channel: str,
    create: bool = True,
    seen_at: datetime | None = None,
    verified_telegram: bool = False,
) -> m.Client | None:
    """Identifikatorlar bo'yicha mijozni topadi, kerak bo'lsa yaratadi yoki birlashtiradi.

    `verified_telegram=True` — Telegram ID Mini App imzosi (initData) bilan tasdiqlangan,
    shuning uchun ochiq kanaldan kelgan bo'lsa ham ishoniladi.
    """
    trusted_ids = channel not in PUBLIC_CHANNELS
    phone = normalize_phone(user.phone) if trusted_ids else None
    telegram_id = user.telegram_id if (trusted_ids or verified_telegram) else None
    external_id = user.external_id

    found: list[m.Client] = []
    for col, val in ((m.Client.external_id, external_id),
                     (m.Client.telegram_id, telegram_id),
                     (m.Client.phone, phone)):
        if val:
            c = db.scalar(select(m.Client).where(col == val))
            if c and c not in found:
                found.append(c)

    if not found and not (external_id or telegram_id or phone):
        # Faqat anonymous_id: avval shu qurilma bilan bog'langan mijoz bormi?
        if user.anonymous_id:
            cid = db.scalar(
                select(m.Event.client_id)
                .where(m.Event.anonymous_id == user.anonymous_id, m.Event.client_id.is_not(None))
                .order_by(m.Event.ts.desc())
                .limit(1)
            )
            if cid:
                return db.get(m.Client, cid)
        return None

    now = seen_at or utcnow()
    conflicts: list[m.Client] = []
    if found:
        # external_id bo'yicha topilgan profil ustun, aks holda eng eskisi
        by_ext = [c for c in found if external_id and c.external_id == external_id]
        client = by_ext[0] if by_ext else min(found, key=lambda c: c.first_seen_at)
        for other in found:
            if other.id == client.id:
                continue
            # Ziddiyat: ikkala profilda turli external_id bo'lsa birlashtirmaymiz
            if other.external_id and client.external_id and other.external_id != client.external_id:
                conflicts.append(other)
                continue
            client = merge_clients(db, client, other)
    elif create:
        client = m.Client(first_seen_at=now, last_seen_at=now, tags="", traits={})
        db.add(client)
    else:
        return None

    taken_tg = {c.telegram_id for c in conflicts}
    taken_phone = {c.phone for c in conflicts}
    if external_id and not client.external_id:
        client.external_id = external_id
    if telegram_id and not client.telegram_id and telegram_id not in taken_tg:
        client.telegram_id = telegram_id
    if phone and not client.phone and phone not in taken_phone:
        client.phone = phone
    if user.telegram_username and (trusted_ids or verified_telegram):
        client.telegram_username = user.telegram_username.lstrip("@")
    db.flush()

    # Shu qurilmaning anonim eventlarini mijozga biriktirish
    if user.anonymous_id:
        orphan = db.execute(
            select(m.Event.ts, m.Event.properties)
            .where(m.Event.anonymous_id == user.anonymous_id, m.Event.client_id.is_(None))
            .order_by(m.Event.ts).limit(20)
        ).all()
        if orphan:
            db.execute(
                update(m.Event)
                .where(m.Event.anonymous_id == user.anonymous_id, m.Event.client_id.is_(None))
                .values(client_id=client.id, actor=f"c:{client.id}")
            )
            if orphan[0].ts < client.first_seen_at:
                client.first_seen_at = orphan[0].ts
            # Ro'yxatdan oldingi manba (utm_source) yo'qolmasligi uchun
            if not client.source:
                for _, props in orphan:
                    if (props or {}).get("utm_source"):
                        client.source = str(props["utm_source"])[:100]
                        break
    return client


# --- Ilova akkauntini Telegram'ga bog'lash -----------------------------------

LINK_PREFIX = "link_"


def create_link_token(db: Session, client: m.Client, ttl_minutes: int = 30) -> m.LinkToken:
    token = secrets.token_urlsafe(16).replace("-", "").replace("_", "")[:24]
    lt = m.LinkToken(token=token, client_id=client.id, expires_at=utcnow() + timedelta(minutes=ttl_minutes))
    db.add(lt)
    db.flush()
    return lt


def consume_link_token(db: Session, token: str, telegram_id: int, username: str | None) -> m.Client | None:
    """Bot `/start link_<token>` olganda chaqiriladi: Telegram'ni ilova profiliga ulaydi."""
    lt = db.scalar(select(m.LinkToken).where(m.LinkToken.token == token))
    if not lt or lt.used_at or lt.expires_at < utcnow():
        return None
    client = db.get(m.Client, lt.client_id)
    if client is None:
        return None
    other = db.scalar(select(m.Client).where(m.Client.telegram_id == telegram_id))
    if other and other.id != client.id:
        if other.external_id and other.external_id != client.external_id:
            return None  # bu Telegram boshqa ilova akkauntiga ulangan
        client = merge_clients(db, client, other)
    client.telegram_id = telegram_id
    if username:
        client.telegram_username = username.lstrip("@")
    client.telegram_blocked = False
    lt.used_at = utcnow()
    db.flush()
    return client
