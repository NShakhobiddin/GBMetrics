"""Mijozning hayotiy bosqichi (stage) va ketib qolish xavfi (risk score)."""
from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from . import models as m
from .config import get_settings
from .timeutil import local_date, local_today



def visit_events() -> tuple[str, ...]:
    """"Tashrif" eventlari: zal uchun checkin/trial_visit, ilova uchun masalan workout_completed (GBM_VISIT_EVENTS)."""
    return tuple(get_settings().visit_events)


def active_membership(client: m.Client, today: date) -> m.Membership | None:
    act = [ms for ms in client.memberships if ms.status == "active" and ms.end_date >= today]
    return min(act, key=lambda ms: ms.start_date) if act else None


def has_renewal(client: m.Client, current: m.Membership) -> bool:
    return any(
        ms.id != current.id and ms.status == "active" and ms.end_date > current.end_date
        for ms in client.memberships
    )


def visit_counts(db: Session, client_id: int, today: date) -> tuple[int, int]:
    """(oxirgi 14 kundagi tashriflar, undan oldingi 42 kundagi tashriflar)."""
    recent_from = today - timedelta(days=13)
    prior_from = today - timedelta(days=55)
    recent, total = db.execute(
        select(
            func.coalesce(func.sum(case((m.Event.day >= recent_from, 1), else_=0)), 0),
            func.count(),
        ).where(
            m.Event.client_id == client_id,
            m.Event.name.in_(visit_events()),
            m.Event.day >= prior_from,
            m.Event.day <= today,
        )
    ).one()
    return int(recent), int(total) - int(recent)


def compute_stage_and_risk(db: Session, client: m.Client, today: date | None = None) -> tuple[str, int]:
    s = get_settings()
    today = today or local_today()
    last_visit = local_date(client.last_visit_at)
    days_since_visit = (today - last_visit).days if last_visit else None
    last_seen_days = (today - (local_date(client.last_seen_at) or today)).days
    current = active_membership(client, today)

    if current is None:
        if client.memberships:
            last_end = max(ms.end_date for ms in client.memberships)
            if (today - last_end).days <= 7:
                return "at_risk", 85
            return "churned", 100
        if client.visits_total > 0:
            if s.free_app and days_since_visit is not None:
                # Bepul ilova: abonement yo'q, faollik mashg'ulotlar bo'yicha
                if days_since_visit >= s.churn_days:
                    return "churned", 100
                risk_i = _activity_risk(db, client, today, days_since_visit)
                inactive = days_since_visit >= s.at_risk_days
                return ("at_risk" if inactive or risk_i >= 60 else "active"), risk_i
            return ("trial", 0) if (days_since_visit or 0) < s.churn_days else ("churned", 100)
        return ("lead", 0) if last_seen_days < s.churn_days else ("churned", 100)

    # Faol abonement bor: xavf ballini hisoblaymiz
    if days_since_visit is None:
        since_start = (today - current.start_date).days
        risk = min(max(since_start, 0) / s.at_risk_days * 40, 50) + (10 if client.telegram_blocked else 0)
    else:
        risk = float(_activity_risk(db, client, today, days_since_visit))
    days_left = (current.end_date - today).days
    if days_left <= s.expiring_days and not has_renewal(client, current):
        risk += 15
    risk_i = int(min(round(risk), 100))

    inactive = (
        days_since_visit is None and (today - current.start_date).days >= s.at_risk_days
    ) or (days_since_visit is not None and days_since_visit >= s.at_risk_days)
    stage = "at_risk" if inactive or risk_i >= 60 else "active"
    return stage, risk_i


def _activity_risk(db: Session, client: m.Client, today: date, days_since_visit: int) -> int:
    """Kelmagan kunlar (50 gacha) + tashriflar kamayishi (25 gacha) + botni bloklagan (10)."""
    s = get_settings()
    risk = min(days_since_visit / s.at_risk_days * 40, 50)
    recent, prior = visit_counts(db, client.id, today)
    prior_per_14 = prior / 3
    if prior_per_14 >= 1:
        risk += max(1 - recent / prior_per_14, 0) * 25
    if client.telegram_blocked:
        risk += 10
    return int(min(round(risk), 100))


def refresh_client(db: Session, client: m.Client, today: date | None = None) -> None:
    client.stage, client.risk_score = compute_stage_and_risk(db, client, today)
    current = active_membership(client, today or local_today())
    if current:
        client.plan = current.plan


def refresh_all(db: Session, today: date | None = None) -> int:
    n = 0
    for client in db.scalars(select(m.Client)):
        refresh_client(db, client, today)
        n += 1
    db.flush()
    return n
