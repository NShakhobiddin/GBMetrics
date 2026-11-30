"""Segmentlar va ommaviy Telegram kampaniyalari."""
from __future__ import annotations

import logging
import time
from datetime import timedelta

from sqlalchemy import exists, func, or_, select
from sqlalchemy.orm import Session

from . import models as m
from .identity import normalize_phone
from .models import utcnow
from .telegram import SEND_INTERVAL, send_to_client
from .timeutil import local_today

log = logging.getLogger("gbmetrics.campaigns")

# Tayyor segmentlar (dashboardda tanlash uchun)
PRESETS = {
    "at_risk": {"label": "Xavf ostidagi a'zolar", "segment": {"stages": ["at_risk"]}},
    "expiring": {"label": "Abonementi 7 kunda tugaydiganlar", "segment": {"expires_within_days": 7}},
    "churned_recent": {"label": "Ketganlar", "segment": {"stages": ["churned"]}},
    "leads": {"label": "Lidlar (hali kelmagan)", "segment": {"stages": ["lead"]}},
    "trial": {"label": "Sinovdan o'tganlar", "segment": {"stages": ["trial"]}},
    "inactive14": {"label": "14+ kun kelmagan faol a'zolar",
                   "segment": {"stages": ["active", "at_risk"], "inactive_days_min": 14}},
    "all_active": {"label": "Barcha faol a'zolar", "segment": {"stages": ["active", "at_risk"]}},
}


def segment_query(seg: dict):
    today = local_today()
    q = select(m.Client)
    if seg.get("stages"):
        q = q.where(m.Client.stage.in_(seg["stages"]))
    for tag in seg.get("tags") or []:
        q = q.where(m.Client.tags.like(f"%,{tag.strip().lower()},%"))
    if seg.get("source"):
        q = q.where(m.Client.source == seg["source"])
    if seg.get("plan"):
        q = q.where(m.Client.plan == seg["plan"])
    if seg.get("branch"):
        q = q.where(m.Client.branch == seg["branch"])
    if seg.get("min_visits"):
        q = q.where(m.Client.visits_total >= int(seg["min_visits"]))
    if seg.get("min_risk"):
        q = q.where(m.Client.risk_score >= int(seg["min_risk"]))
    if seg.get("inactive_days_min"):
        cutoff = utcnow() - timedelta(days=int(seg["inactive_days_min"]))
        q = q.where(or_(m.Client.last_visit_at.is_(None), m.Client.last_visit_at < cutoff))
    if seg.get("expires_within_days") is not None and seg.get("expires_within_days") != "":
        until = today + timedelta(days=int(seg["expires_within_days"]))
        q = q.where(exists().where(
            m.Membership.client_id == m.Client.id, m.Membership.status == "active",
            m.Membership.end_date >= today, m.Membership.end_date <= until,
        ))
    if seg.get("q"):
        like = f"%{seg['q']}%"
        phone = normalize_phone(seg["q"])
        conds = [m.Client.first_name.ilike(like), m.Client.last_name.ilike(like),
                 m.Client.telegram_username.ilike(like)]
        if phone:
            conds.append(m.Client.phone == phone)
        q = q.where(or_(*conds))
    if seg.get("has_telegram", True):
        q = q.where(m.Client.telegram_id.is_not(None), m.Client.telegram_blocked.is_(False))
    return q


def preview(db: Session, seg: dict, limit: int = 10) -> dict:
    q = segment_query(seg)
    count = int(db.scalar(select(func.count()).select_from(q.subquery())) or 0)
    sample = db.scalars(q.order_by(m.Client.risk_score.desc()).limit(limit)).all()
    return {"count": count, "sample": sample}


def send_campaign(db: Session, campaign: m.Campaign, throttle: bool = True) -> m.Campaign:
    if campaign.status == "sent":
        return campaign
    recipients = db.scalars(segment_query({**campaign.segment, "has_telegram": True})).all()
    sent = failed = 0
    for client in recipients:
        msg = send_to_client(db, client, campaign.message, source="campaign", ref_id=campaign.id)
        if msg.status in ("sent", "dry_run"):
            sent += 1
        else:
            failed += 1
        db.commit()
        if throttle:
            time.sleep(SEND_INTERVAL)
    campaign.status = "sent"
    campaign.sent_at = utcnow()
    campaign.sent_count = sent
    campaign.failed_count = failed
    db.commit()
    log.info("kampaniya %s: %s yuborildi, %s xato", campaign.id, sent, failed)
    return campaign
