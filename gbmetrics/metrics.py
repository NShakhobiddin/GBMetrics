"""Metrikalar: faollik, o'sish, daromad, retention, voronka, tashriflar, bot va ilova."""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta

from sqlalchemy import distinct, func, select
from sqlalchemy.orm import Session

from . import models as m
from .config import get_settings
from .scoring import visit_events
from .timeutil import local_date, local_today, to_utc_naive

# Faollik sanalmaydigan eventlar (tizim tomonidan yoki salbiy)
PASSIVE_EVENTS = ("bot_blocked", "membership_cancelled", "campaign_delivered", "crm_message_sent", "bot_reminder_sent")
DEFAULT_FUNNEL = ["bot_start", "signup", "trial_visit", "membership_purchased"]
WEEKDAYS = ["Du", "Se", "Ch", "Pa", "Ju", "Sh", "Ya"]


def _days(start: date, end: date) -> list[date]:
    return [start + timedelta(days=i) for i in range((end - start).days + 1)]


def _active_filter(q):
    return q.where(m.Event.channel != "crm", m.Event.name.not_in(PASSIVE_EVENTS))


def _utc_range(start: date, end: date) -> tuple[datetime, datetime]:
    tz = get_settings().tz
    return (to_utc_naive(datetime.combine(start, time.min, tz)),
            to_utc_naive(datetime.combine(end + timedelta(days=1), time.min, tz)))


# --- Faollik -----------------------------------------------------------------

def unique_active(db: Session, start: date, end: date, channel: str | None = None) -> int:
    q = select(func.count(distinct(m.Event.actor))).where(m.Event.day >= start, m.Event.day <= end)
    if channel:
        q = q.where(m.Event.channel == channel)
    return int(db.scalar(_active_filter(q)) or 0)


def active_series(db: Session, start: date, end: date) -> dict:
    """Har kuni nechta noyob foydalanuvchi faol bo'lgan (jami, ilova, bot)."""
    base = select(m.Event.day, func.count(distinct(m.Event.actor))).where(
        m.Event.day >= start, m.Event.day <= end
    )
    total = dict(db.execute(_active_filter(base).group_by(m.Event.day)).all())
    per_ch: dict[str, dict] = {}
    for ch in ("app", "bot"):
        q = base.where(m.Event.channel == ch)
        per_ch[ch] = dict(db.execute(_active_filter(q).group_by(m.Event.day)).all())
    days = _days(start, end)
    return {
        "labels": [d.isoformat() for d in days],
        "total": [int(total.get(d, 0)) for d in days],
        "app": [int(per_ch["app"].get(d, 0)) for d in days],
        "bot": [int(per_ch["bot"].get(d, 0)) for d in days],
    }


def engagement(db: Session, today: date) -> dict:
    dau = unique_active(db, today, today)
    wau = unique_active(db, today - timedelta(days=6), today)
    mau = unique_active(db, today - timedelta(days=29), today)
    series = active_series(db, today - timedelta(days=29), today)
    avg_dau = sum(series["total"]) / 30
    return {
        "dau": dau, "wau": wau, "mau": mau,
        "stickiness": round(avg_dau / mau * 100, 1) if mau else 0.0,
    }


# --- O'sish ------------------------------------------------------------------

def new_clients(db: Session, start: date, end: date) -> dict:
    lo, hi = _utc_range(start, end)
    rows = db.execute(
        select(m.Client.first_seen_at, m.Client.source).where(
            m.Client.first_seen_at >= lo, m.Client.first_seen_at < hi
        )
    ).all()
    per_day = Counter(local_date(ts) for ts, _ in rows)
    days = _days(start, end)
    return {
        "labels": [d.isoformat() for d in days],
        "values": [per_day.get(d, 0) for d in days],
        "total": len(rows),
    }


def sources(db: Session, start: date, end: date) -> list[dict]:
    """Har bir manba bo'yicha: yangi mijozlar, a'zo bo'lganlar, konversiya, daromad."""
    lo, hi = _utc_range(start, end)
    clients = db.execute(
        select(m.Client.id, m.Client.source, m.Client.revenue_total).where(
            m.Client.first_seen_at >= lo, m.Client.first_seen_at < hi
        )
    ).all()
    ids = [c.id for c in clients]
    members = set()
    for chunk in range(0, len(ids), 500):
        members |= set(db.scalars(
            select(m.Membership.client_id).distinct().where(m.Membership.client_id.in_(ids[chunk:chunk + 500]))
        ))
    agg: dict[str, dict] = defaultdict(lambda: {"clients": 0, "members": 0, "revenue": 0.0})
    for c in clients:
        a = agg[c.source or "noma'lum"]
        a["clients"] += 1
        a["members"] += 1 if c.id in members else 0
        a["revenue"] += c.revenue_total or 0
    out = [
        {"source": k, **v, "conversion": round(v["members"] / v["clients"] * 100, 1) if v["clients"] else 0}
        for k, v in agg.items()
    ]
    return sorted(out, key=lambda r: r["clients"], reverse=True)


def stages(db: Session) -> dict[str, int]:
    rows = dict(db.execute(select(m.Client.stage, func.count()).group_by(m.Client.stage)).all())
    return {s: int(rows.get(s, 0)) for s in m.STAGES}


# --- Daromad -----------------------------------------------------------------

def revenue(db: Session, start: date, end: date, today: date) -> dict:
    rows = dict(db.execute(
        select(m.Event.day, func.sum(m.Event.revenue))
        .where(m.Event.day >= start, m.Event.day <= end, m.Event.revenue.is_not(None))
        .group_by(m.Event.day)
    ).all())
    total = float(sum(v or 0 for v in rows.values()))
    payers = int(db.scalar(
        select(func.count(distinct(m.Event.client_id))).where(
            m.Event.day >= start, m.Event.day <= end, m.Event.revenue > 0
        )
    ) or 0)
    active_users = unique_active(db, start, end)
    active_ms = db.scalars(
        select(m.Membership).where(m.Membership.status == "active", m.Membership.end_date >= today,
                                   m.Membership.start_date <= today)
    ).all()
    mrr = sum(ms.price / ms.duration_days * 30 for ms in active_ms)
    members = len({ms.client_id for ms in active_ms})
    churn = membership_churn(db, today - timedelta(days=30), today - timedelta(days=1), today)
    arpm = mrr / members if members else 0  # bir a'zodan oylik o'rtacha daromad
    ltv = arpm / (churn["rate"] / 100) if churn["rate"] else None
    days = _days(start, end)
    return {
        "labels": [d.isoformat() for d in days],
        "values": [float(rows.get(d) or 0) for d in days],
        "total": total,
        "payers": payers,
        "arpu": total / active_users if active_users else 0,
        "arppu": total / payers if payers else 0,
        "mrr": mrr,
        "active_members": members,
        "arpm": arpm,
        "ltv": ltv,
        "churn": churn,
    }


def membership_churn(db: Session, start: date, end: date, today: date, grace_days: int = 7) -> dict:
    """Davrda tugagan abonementlardan qanchasi `grace_days` ichida yangilanmagan."""
    ended = db.scalars(
        select(m.Membership).where(m.Membership.end_date >= start, m.Membership.end_date <= end)
    ).all()
    if not ended:
        return {"ended": 0, "renewed": 0, "churned": 0, "rate": 0.0}
    client_ids = {ms.client_id for ms in ended}
    all_ms: dict[int, list[m.Membership]] = defaultdict(list)
    for ms in db.scalars(select(m.Membership).where(m.Membership.client_id.in_(client_ids))):
        all_ms[ms.client_id].append(ms)
    renewed = churned = 0
    for ms in ended:
        nxt = [o for o in all_ms[ms.client_id]
               if o.id != ms.id and o.status == "active" and o.end_date > ms.end_date
               and o.start_date <= ms.end_date + timedelta(days=grace_days)]
        if nxt:
            renewed += 1
        elif (today - ms.end_date).days > grace_days or ms.status == "cancelled":
            churned += 1
    decided = renewed + churned
    return {
        "ended": len(ended), "renewed": renewed, "churned": churned,
        "rate": round(churned / decided * 100, 1) if decided else 0.0,
    }


# --- Tashriflar --------------------------------------------------------------

def visits(db: Session, start: date, end: date) -> dict:
    per_day = dict(db.execute(
        select(m.Event.day, func.count())
        .where(m.Event.name.in_(visit_events()), m.Event.day >= start, m.Event.day <= end)
        .group_by(m.Event.day)
    ).all())
    heat = [[0] * 24 for _ in range(7)]
    for dow, hour, cnt in db.execute(
        select(m.Event.dow, m.Event.hour, func.count())
        .where(m.Event.name.in_(visit_events()), m.Event.day >= start, m.Event.day <= end)
        .group_by(m.Event.dow, m.Event.hour)
    ):
        heat[dow][hour] = int(cnt)
    visitors = int(db.scalar(
        select(func.count(distinct(m.Event.client_id))).where(
            m.Event.name.in_(visit_events()), m.Event.day >= start, m.Event.day <= end
        )
    ) or 0)
    total = int(sum(per_day.values()))
    weeks = max(((end - start).days + 1) / 7, 1)
    hour_totals = [sum(heat[d][h] for d in range(7)) for h in range(24)]
    peak_hour = max(range(24), key=lambda h: hour_totals[h]) if total else None
    days = _days(start, end)
    return {
        "labels": [d.isoformat() for d in days],
        "values": [int(per_day.get(d, 0)) for d in days],
        "total": total,
        "visitors": visitors,
        "per_member_week": round(total / visitors / weeks, 2) if visitors else 0,
        "heatmap": heat,
        "hour_totals": hour_totals,
        "peak_hour": peak_hour,
        "weekdays": WEEKDAYS,
    }


# --- Voronka (funnel) --------------------------------------------------------

def funnel(db: Session, steps: list[str], start: date, end: date) -> list[dict]:
    """Ketma-ket voronka: 1-qadamni davrda bajarganlar keyingi qadamlarga qanchalik o'tgan."""
    if not steps:
        return []
    first = dict(db.execute(
        select(m.Event.client_id, func.min(m.Event.ts))
        .where(m.Event.name == steps[0], m.Event.client_id.is_not(None),
               m.Event.day >= start, m.Event.day <= end)
        .group_by(m.Event.client_id)
    ).all())
    reached = first
    out = [{"step": steps[0], "count": len(first), "pct": 100.0 if first else 0.0, "step_pct": 100.0}]
    for step in steps[1:]:
        ids = list(reached)
        times: dict[int, list[datetime]] = defaultdict(list)
        for chunk in range(0, len(ids), 500):
            for cid, ts in db.execute(
                select(m.Event.client_id, m.Event.ts).where(
                    m.Event.name == step, m.Event.client_id.in_(ids[chunk:chunk + 500])
                )
            ):
                times[cid].append(ts)
        nxt = {}
        for cid, t_prev in reached.items():
            later = [t for t in times.get(cid, []) if t >= t_prev]
            if later:
                nxt[cid] = min(later)
        prev_count = len(reached)
        reached = nxt
        out.append({
            "step": step,
            "count": len(nxt),
            "pct": round(len(nxt) / len(first) * 100, 1) if first else 0.0,
            "step_pct": round(len(nxt) / prev_count * 100, 1) if prev_count else 0.0,
        })
    return out


# --- Retention ---------------------------------------------------------------

def retention(db: Session, today: date, weeks: int = 8, visits_only: bool = False) -> list[dict]:
    """Haftalik kogortalar: N-haftada necha foiz mijoz qaytib kelgan."""
    this_monday = today - timedelta(days=today.weekday())
    first_monday = this_monday - timedelta(weeks=weeks - 1)
    lo, _ = _utc_range(first_monday, today)
    cohort_of: dict[int, date] = {}
    for cid, ts in db.execute(select(m.Client.id, m.Client.first_seen_at).where(m.Client.first_seen_at >= lo - timedelta(days=1))):
        d = local_date(ts)
        if d and d >= first_monday:
            cohort_of[cid] = d - timedelta(days=d.weekday())
    q = select(m.Event.client_id, m.Event.day).distinct().where(
        m.Event.client_id.in_(list(cohort_of)) if cohort_of else m.Event.id < 0,
        m.Event.day >= first_monday,
    )
    q = q.where(m.Event.name.in_(visit_events())) if visits_only else _active_filter(q)
    active_weeks: dict[int, set[int]] = defaultdict(set)
    for cid, day in db.execute(q):
        wk = (day - timedelta(days=day.weekday()) - cohort_of[cid]).days // 7
        if wk >= 0:
            active_weeks[cid].add(wk)
    rows = []
    for i in range(weeks):
        monday = first_monday + timedelta(weeks=i)
        members = [cid for cid, w in cohort_of.items() if w == monday]
        max_wk = (this_monday - monday).days // 7
        cells = []
        for k in range(max_wk + 1):
            n = sum(1 for cid in members if k in active_weeks.get(cid, ()))
            cells.append(round(n / len(members) * 100) if members else None)
        rows.append({"week": monday.isoformat(), "size": len(members), "cells": cells})
    return rows


# --- Bot va ilova ------------------------------------------------------------

def bot_stats(db: Session, start: date, end: date) -> dict:
    tg_total = int(db.scalar(select(func.count()).where(m.Client.telegram_id.is_not(None))) or 0)
    blocked = int(db.scalar(select(func.count()).where(m.Client.telegram_blocked.is_(True))) or 0)
    linked = int(db.scalar(select(func.count()).where(
        m.Client.telegram_id.is_not(None), m.Client.external_id.is_not(None))) or 0)
    starts = int(db.scalar(select(func.count(distinct(m.Event.actor))).where(
        m.Event.name == "bot_start", m.Event.day >= start, m.Event.day <= end)) or 0)
    messages = int(db.scalar(select(func.count()).where(
        m.Event.channel == "bot", m.Event.day >= start, m.Event.day <= end)) or 0)
    commands = Counter()
    for (props,) in db.execute(select(m.Event.properties).where(
            m.Event.name.in_(("bot_command", "bot_button")), m.Event.day >= start, m.Event.day <= end)):
        p = props or {}
        commands[str(p.get("command") or p.get("button") or p.get("data") or "?")] += 1
    return {
        "users": tg_total,
        "blocked": blocked,
        "blocked_pct": round(blocked / tg_total * 100, 1) if tg_total else 0,
        "linked": linked,
        "linked_pct": round(linked / tg_total * 100, 1) if tg_total else 0,
        "new_starts": starts,
        "active": unique_active(db, start, end, "bot"),
        "interactions": messages,
        "top_commands": commands.most_common(8),
    }


def app_stats(db: Session, start: date, end: date) -> dict:
    screens = Counter()
    for (props,) in db.execute(select(m.Event.properties).where(
            m.Event.name == "screen_view", m.Event.day >= start, m.Event.day <= end)):
        screens[str((props or {}).get("screen") or "?")] += 1
    top_events = db.execute(
        select(m.Event.name, func.count()).where(
            m.Event.channel == "app", m.Event.day >= start, m.Event.day <= end)
        .group_by(m.Event.name).order_by(func.count().desc()).limit(8)
    ).all()
    app_users = int(db.scalar(select(func.count()).where(m.Client.external_id.is_not(None))) or 0)
    return {
        "users": app_users,
        "active": unique_active(db, start, end, "app"),
        "signups": int(db.scalar(select(func.count(distinct(m.Event.actor))).where(
            m.Event.name == "signup", m.Event.day >= start, m.Event.day <= end)) or 0),
        "top_screens": screens.most_common(8),
        "top_events": [(n, int(c)) for n, c in top_events],
    }


def campaign_stats(db: Session, campaign: m.Campaign) -> dict:
    msgs = db.scalars(select(m.OutgoingMessage).where(
        m.OutgoingMessage.source == "campaign", m.OutgoingMessage.ref_id == campaign.id)).all()
    delivered = [x for x in msgs if x.status in ("sent", "dry_run")]
    converted = 0
    for x in delivered:
        hit = db.scalar(select(m.Event.id).where(
            m.Event.client_id == x.client_id, m.Event.name == campaign.goal_event,
            m.Event.ts >= x.created_at, m.Event.ts <= x.created_at + timedelta(days=campaign.goal_days),
        ).limit(1))
        converted += 1 if hit else 0
    return {
        "recipients": len(msgs),
        "delivered": len(delivered),
        "failed": len(msgs) - len(delivered),
        "converted": converted,
        "conversion": round(converted / len(delivered) * 100, 1) if delivered else 0.0,
    }


def overview(db: Session, start: date, end: date, funnel_steps: list[str] | None = None) -> dict:
    today = min(end, local_today())
    return {
        "range": {"from": start.isoformat(), "to": end.isoformat()},
        "engagement": engagement(db, today),
        "activity": active_series(db, start, end),
        "new_clients": new_clients(db, start, end),
        "sources": sources(db, start, end),
        "stages": stages(db),
        "revenue": revenue(db, start, end, today),
        "visits": visits(db, start, end),
        "funnel": funnel(db, funnel_steps or DEFAULT_FUNNEL, start, end),
        "retention": retention(db, today),
        "bot": bot_stats(db, start, end),
        "app": app_stats(db, start, end),
    }
