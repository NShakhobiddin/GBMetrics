"""Tashqi integratsiya API: ilova, bot va backend shu yerga ma'lumot yuboradi."""
from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from .. import models as m
from ..auth import require_api_key, require_server_key
from ..config import get_settings
from ..db import get_db
from ..identity import LINK_PREFIX, create_link_token, normalize_phone
from ..ingest import create_membership, identify, process_event
from ..schemas import BatchIn, EventIn, IdentifyIn, LinkTokenIn, MembershipIn, UserRef
from ..scoring import active_membership
from ..telegram_webapp import InitDataError, WebAppData, verify_init_data
from ..timeutil import local_today

log = logging.getLogger("gbmetrics.ingest")
router = APIRouter(prefix="/api/v1", tags=["integratsiya"])


def webapp_user(
    init_data: str | None = Header(None, alias="X-Telegram-Init-Data",
                                   description="Telegram Mini App: window.Telegram.WebApp.initData"),
) -> WebAppData | None:
    """Mini App'dan kelgan so'rov: Telegram imzosini tekshiradi va foydalanuvchini qaytaradi."""
    if not init_data:
        return None
    s = get_settings()
    try:
        return verify_init_data(init_data, s.telegram_bot_token, s.webapp_max_age_hours * 3600)
    except InitDataError as exc:
        raise HTTPException(401, f"Telegram initData: {exc}") from exc


@router.post("/track", summary="Bitta event yuborish")
def track(ev: EventIn, channel: str = Depends(require_api_key), db: Session = Depends(get_db),
          webapp: WebAppData | None = Depends(webapp_user)):
    event = process_event(db, ev, channel, webapp)
    db.commit()
    return {"ok": True, "duplicate": event is None, "client_id": event.client_id if event else None}


@router.post("/batch", summary="Bir nechta eventni birdan yuborish (500 tagacha)")
def batch(data: BatchIn, channel: str = Depends(require_api_key), db: Session = Depends(get_db),
          webapp: WebAppData | None = Depends(webapp_user)):
    accepted = duplicates = 0
    errors: list[dict] = []
    # Server kaliti eventlarning haqiqiy kanalini ko'rsatishi mumkin (ishonch kalit bo'yicha qoladi)
    label = data.channel if data.channel and channel != "app" else None
    for i, ev in enumerate(data.events):
        try:
            with db.begin_nested():
                if process_event(db, ev, channel, webapp, label=label) is None:
                    duplicates += 1
                else:
                    accepted += 1
        except Exception as exc:  # bitta xato butun paketni to'xtatmaydi
            log.exception("event %s qayta ishlanmadi", i)
            errors.append({"index": i, "error": str(exc)[:200]})
    db.commit()
    return {"ok": not errors, "accepted": accepted, "duplicates": duplicates, "errors": errors}


@router.post("/identify", summary="Mijoz ma'lumotlarini yangilash / identifikatorlarni bog'lash")
def identify_ep(data: IdentifyIn, channel: str = Depends(require_api_key), db: Session = Depends(get_db),
                webapp: WebAppData | None = Depends(webapp_user)):
    client = identify(db, data.user, data.traits, channel, webapp)
    db.commit()
    return {"ok": client is not None, "client_id": client.id if client else None}


@router.post("/link-token", summary="Ilova akkauntini Telegram botga ulash havolasi")
def link_token(data: LinkTokenIn, channel: str = Depends(require_api_key), db: Session = Depends(get_db)):
    require_server_key(channel)
    client = db.scalar(select(m.Client).where(m.Client.external_id == data.external_id))
    if client is None:
        client = m.Client(external_id=data.external_id, tags="", traits={})
        db.add(client)
        db.flush()
    lt = create_link_token(db, client)
    db.commit()
    username = get_settings().telegram_bot_username or "YOUR_BOT"
    return {
        "token": lt.token,
        "start_param": LINK_PREFIX + lt.token,
        "url": f"https://t.me/{username}?start={LINK_PREFIX}{lt.token}",
        "expires_at": lt.expires_at.isoformat() + "Z",
    }


@router.post("/memberships", summary="Abonement qo'shish (backend)")
def add_membership_ep(data: MembershipIn, channel: str = Depends(require_api_key), db: Session = Depends(get_db)):
    require_server_key(channel)
    try:
        ms = create_membership(db, data, channel)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    db.commit()
    return {"ok": True, "membership_id": ms.id, "start_date": ms.start_date.isoformat(),
            "end_date": ms.end_date.isoformat()}


class ForgetIn(BaseModel):
    user: UserRef


@router.post("/forget", summary="Mijozning barcha ma'lumotini o'chirish (akkaunt o'chirilganda)")
def forget(data: ForgetIn, channel: str = Depends(require_api_key), db: Session = Depends(get_db)):
    require_server_key(channel)
    u = data.user
    q = None
    if u.external_id:
        q = select(m.Client).where(m.Client.external_id == u.external_id)
    elif u.telegram_id:
        q = select(m.Client).where(m.Client.telegram_id == u.telegram_id)
    elif u.phone:
        q = select(m.Client).where(m.Client.phone == normalize_phone(u.phone))
    client = db.scalar(q) if q is not None else None
    if client is None:
        return {"ok": True, "deleted": False}
    cid = client.id
    for model in (m.Event, m.Membership, m.Note, m.Task, m.Recommendation, m.OutgoingMessage, m.LinkToken):
        db.execute(delete(model).where(model.client_id == cid))
    db.execute(delete(m.Client).where(m.Client.id == cid))
    db.commit()
    return {"ok": True, "deleted": True}


@router.get("/profile", summary="Mijoz holati (bot shaxsiy javob berishi uchun)")
def profile(
    telegram_id: int | None = Query(None),
    external_id: str | None = Query(None),
    phone: str | None = Query(None),
    channel: str = Depends(require_api_key),
    db: Session = Depends(get_db),
):
    require_server_key(channel)
    q = None
    if telegram_id:
        q = select(m.Client).where(m.Client.telegram_id == telegram_id)
    elif external_id:
        q = select(m.Client).where(m.Client.external_id == external_id)
    elif phone:
        q = select(m.Client).where(m.Client.phone == normalize_phone(phone))
    client = db.scalar(q) if q is not None else None
    if client is None:
        raise HTTPException(404, "Mijoz topilmadi")
    today = local_today()
    ms = active_membership(client, today)
    return {
        "client_id": client.id,
        "name": client.display_name,
        "stage": client.stage,
        "risk_score": client.risk_score,
        "visits_total": client.visits_total,
        "last_visit_at": client.last_visit_at.isoformat() + "Z" if client.last_visit_at else None,
        "membership": {
            "plan": ms.plan,
            "end_date": ms.end_date.isoformat(),
            "days_left": (ms.end_date - today).days,
        } if ms else None,
        "linked": {"app": bool(client.external_id), "telegram": bool(client.telegram_id),
                   "phone": bool(client.phone)},
    }
