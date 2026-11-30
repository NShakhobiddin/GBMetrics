"""Harakatlar hisobotlari: barcha eventlar, tugmalar, bitta event tahlili, faoliyat jurnali, eksport."""
from __future__ import annotations

import csv
import io
from bisect import bisect_left, bisect_right
import json
from collections import Counter, defaultdict
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from sqlalchemy import String, cast, distinct, func, or_, select
from sqlalchemy.orm import Session

from . import models as m
from .catalog import BUTTON_EVENTS, CHANNEL_LABELS, label
from .metrics import WEEKDAYS, _days
from .timeutil import fmt_dt

PATH_WINDOW = timedelta(minutes=30)  # "keyingi harakat" shu vaqt ichida bo'lsa hisoblanadi


def event_summary(db: Session, start: date, end: date, channel: str | None = None) -> list[dict]:
    """Davrdagi har bir event turi: necha marta, nechta noyob foydalanuvchi, oxirgi marta qachon."""
    q = (
        select(m.Event.name, m.Event.channel, func.count(), func.count(distinct(m.Event.actor)),
               func.max(m.Event.ts))
        .where(m.Event.day >= start, m.Event.day <= end)
        .group_by(m.Event.name, m.Event.channel)
        .order_by(func.count().desc())
    )
    if channel:
        q = q.where(m.Event.channel == channel)
    rows = db.execute(q).all()
    total = sum(r[2] for r in rows) or 1
    return [
        {"name": n, "label": label(n), "channel": ch, "channel_label": CHANNEL_LABELS.get(ch, ch),
         "count": int(c), "users": int(u), "per_user": round(c / u, 1) if u else 0,
         "share": round(c / total * 100, 1), "last": fmt_dt(last)}
        for n, ch, c, u, last in rows
    ]


def _button_name(props: dict) -> str:
    return str(props.get("button") or props.get("data") or props.get("text") or "?")[:80]


def buttons(db: Session, start: date, end: date, channel: str | None = None) -> list[dict]:
    """Qaysi tugma necha marta va nechta odam tomonidan bosilgan (ilova + bot)."""
    q = select(m.Event.channel, m.Event.properties, m.Event.actor, m.Event.hour).where(
        m.Event.name.in_(BUTTON_EVENTS), m.Event.day >= start, m.Event.day <= end
    )
    if channel:
        q = q.where(m.Event.channel == channel)
    agg: dict[tuple, dict] = {}
    for ch, props, actor, hour in db.execute(q):
        props = props or {}
        key = (ch, str(props.get("screen") or ("bot" if ch == "bot" else "—")), _button_name(props))
        a = agg.setdefault(key, {"count": 0, "actors": set(), "hours": Counter()})
        a["count"] += 1
        a["actors"].add(actor)
        a["hours"][hour] += 1
    total = sum(a["count"] for a in agg.values()) or 1
    out = []
    for (ch, screen, button), a in agg.items():
        peak = a["hours"].most_common(1)[0][0] if a["hours"] else None
        out.append({
            "channel": ch, "channel_label": CHANNEL_LABELS.get(ch, ch), "screen": screen, "button": button,
            "count": a["count"], "users": len(a["actors"]), "share": round(a["count"] / total * 100, 1),
            "peak_hour": peak,
        })
    return sorted(out, key=lambda r: r["count"], reverse=True)


def button_series(db: Session, start: date, end: date, top: int = 5) -> dict:
    """Eng ko'p bosilgan tugmalar kunma-kun."""
    top_buttons = buttons(db, start, end)[:top]
    wanted = {(b["channel"], b["button"]) for b in top_buttons}
    per: dict[tuple, Counter] = defaultdict(Counter)
    for ch, props, day in db.execute(select(m.Event.channel, m.Event.properties, m.Event.day).where(
            m.Event.name.in_(BUTTON_EVENTS), m.Event.day >= start, m.Event.day <= end)):
        k = (ch, _button_name(props or {}))
        if k in wanted:
            per[k][day] += 1
    days = _days(start, end)
    return {
        "labels": [d.isoformat() for d in days],
        "series": [{"name": f"{b['button']} ({b['channel_label']})",
                    "values": [per[(b["channel"], b["button"])].get(d, 0) for d in days]} for b in top_buttons],
    }


def event_detail(db: Session, name: str, start: date, end: date, channel: str | None = None) -> dict:
    """Bitta event chuqur tahlili: kunlar, soatlar, xususiyatlar, oldin/keyin nima qilingan."""
    base = select(m.Event).where(m.Event.name == name, m.Event.day >= start, m.Event.day <= end)
    if channel:
        base = base.where(m.Event.channel == channel)
    rows = db.scalars(base.order_by(m.Event.ts.desc()).limit(20000)).all()

    per_day: Counter = Counter()
    users_day: dict[date, set] = defaultdict(set)
    heat = [[0] * 24 for _ in range(7)]
    channels: Counter = Counter()
    prop_values: dict[str, Counter] = defaultdict(Counter)
    who: Counter = Counter()
    for e in rows:
        per_day[e.day] += 1
        users_day[e.day].add(e.actor)
        heat[e.dow][e.hour] += 1
        channels[e.channel] += 1
        if e.client_id:
            who[e.client_id] += 1
        for k, v in (e.properties or {}).items():
            if isinstance(v, (dict, list)):
                v = json.dumps(v, ensure_ascii=False)
            prop_values[k][str(v)[:60]] += 1
    props = sorted(
        ({"key": k, "distinct": len(c), "top": c.most_common(10)} for k, c in prop_values.items()),
        key=lambda p: sum(x[1] for x in p["top"]), reverse=True,
    )[:8]
    top_clients = []
    if who:
        names = {c.id: c for c in db.scalars(select(m.Client).where(m.Client.id.in_([k for k, _ in who.most_common(10)])))}
        top_clients = [{"id": cid, "name": names[cid].display_name, "count": n}
                       for cid, n in who.most_common(10) if cid in names]

    before, after = _neighbours(db, name, rows[:1000])
    days = _days(start, end)
    hour_totals = [sum(heat[d][h] for d in range(7)) for h in range(24)]
    return {
        "name": name, "label": label(name), "total": len(rows),
        "users": len({e.actor for e in rows}),
        "labels": [d.isoformat() for d in days],
        "values": [per_day.get(d, 0) for d in days],
        "unique": [len(users_day.get(d, ())) for d in days],
        "heatmap": heat, "hour_totals": hour_totals, "weekdays": WEEKDAYS,
        "peak_hour": max(range(24), key=lambda h: hour_totals[h]) if rows else None,
        "channels": [(CHANNEL_LABELS.get(k, k), v) for k, v in channels.most_common()],
        "properties": props,
        "top_clients": top_clients,
        "before": before, "after": after,
        "truncated": len(rows) >= 20000,
    }


def _neighbours(db: Session, name: str, sample: list[m.Event]) -> tuple[list, list]:
    """Shu harakatdan oldin va keyin (30 daqiqa ichida) eng ko'p qilingan harakatlar."""
    if not sample:
        return [], []
    by_actor: dict[str, list[m.Event]] = defaultdict(list)
    for e in sample:
        by_actor[e.actor].append(e)
    lo = min(e.ts for e in sample) - PATH_WINDOW
    hi = max(e.ts for e in sample) + PATH_WINDOW
    timeline: dict[str, list[tuple[datetime, str]]] = defaultdict(list)
    actors = list(by_actor)
    for i in range(0, len(actors), 500):
        for actor, ts, ev_name in db.execute(
            select(m.Event.actor, m.Event.ts, m.Event.name).where(
                m.Event.actor.in_(actors[i:i + 500]), m.Event.ts >= lo, m.Event.ts <= hi,
                m.Event.channel != "crm",
            ).order_by(m.Event.ts)
        ):
            timeline[actor].append((ts, ev_name))
    before: Counter = Counter()
    after: Counter = Counter()
    for actor, events in by_actor.items():
        tl = timeline.get(actor, [])
        times = [t for t, _ in tl]
        for e in events:
            prev_name = next_name = None
            i = bisect_left(times, e.ts) - 1
            while i >= 0 and times[i] >= e.ts - PATH_WINDOW:
                if tl[i][1] != name:
                    prev_name = tl[i][1]
                    break
                i -= 1
            j = bisect_right(times, e.ts)
            while j < len(tl) and times[j] <= e.ts + PATH_WINDOW:
                if tl[j][1] != name:
                    next_name = tl[j][1]
                    break
                j += 1
            before[prev_name or "— (birinchi harakat)"] += 1
            after[next_name or "— (chiqib ketdi)"] += 1
    total = len(sample)

    def fmt(c: Counter) -> list:
        return [{"name": n, "label": label(n), "count": v, "pct": round(v / total * 100, 1)}
                for n, v in c.most_common(8)]

    return fmt(before), fmt(after)


@dataclass
class LogFilter:
    start: date | None = None
    end: date | None = None
    name: str | None = None
    channel: str | None = None
    client_id: int | None = None
    q: str | None = None  # mijoz ismi / telefon / username / xususiyat matni bo'yicha qidiruv
    names: list[str] = field(default_factory=list)


def _log_query(f: LogFilter):
    q = select(m.Event, m.Client).outerjoin(m.Client, m.Client.id == m.Event.client_id)
    if f.start:
        q = q.where(m.Event.day >= f.start)
    if f.end:
        q = q.where(m.Event.day <= f.end)
    if f.name:
        q = q.where(m.Event.name == f.name)
    if f.names:
        q = q.where(m.Event.name.in_(f.names))
    if f.channel:
        q = q.where(m.Event.channel == f.channel)
    if f.client_id:
        q = q.where(m.Event.client_id == f.client_id)
    if f.q:
        like = f"%{f.q.strip()}%"
        q = q.where(or_(
            m.Client.first_name.ilike(like), m.Client.last_name.ilike(like), m.Client.phone.ilike(like),
            m.Client.telegram_username.ilike(like), m.Client.external_id.ilike(like),
            cast(m.Event.properties, String).ilike(like),
        ))
    return q


def activity_log(db: Session, f: LogFilter, page: int = 1, per_page: int = 50) -> dict:
    """Kim, qachon, qayerda (ilova/bot), nima qildi — vaqt bo'yicha teskari tartibda."""
    page = max(page, 1)
    total = int(db.scalar(select(func.count()).select_from(_log_query(f).subquery())) or 0)
    rows = db.execute(
        _log_query(f).order_by(m.Event.ts.desc(), m.Event.id.desc())
        .offset((page - 1) * per_page).limit(per_page)
    ).all()
    items = [{
        "id": e.id, "time": fmt_dt(e.ts), "name": e.name, "label": label(e.name),
        "channel": e.channel, "channel_label": CHANNEL_LABELS.get(e.channel, e.channel),
        "client_id": c.id if c else None, "client": c.display_name if c else f"anonim ({(e.anonymous_id or '')[:8]})",
        "properties": e.properties or {}, "revenue": e.revenue,
    } for e, c in rows]
    return {"items": items, "total": total, "page": page, "pages": max((total + per_page - 1) // per_page, 1)}


def export_csv(db: Session, f: LogFilter) -> Iterator[str]:
    """Filtrlangan eventlarni CSV qilib oqim bilan beradi (Excel uchun UTF-8 BOM bilan)."""
    buf = io.StringIO()
    w = csv.writer(buf)
    yield "﻿"
    w.writerow(["vaqt", "event", "nomi", "kanal", "client_id", "mijoz", "telefon", "telegram_id",
                "external_id", "daromad", "xususiyatlar"])
    yield buf.getvalue()
    offset, step = 0, 2000
    while True:
        rows = db.execute(_log_query(f).order_by(m.Event.ts).offset(offset).limit(step)).all()
        if not rows:
            break
        for e, c in rows:
            buf.seek(0)
            buf.truncate()
            w.writerow([
                fmt_dt(e.ts), e.name, label(e.name), e.channel, e.client_id or "",
                c.display_name if c else "", (c.phone or "") if c else "", (c.telegram_id or "") if c else "",
                (c.external_id or "") if c else "", e.revenue or "",
                json.dumps(e.properties or {}, ensure_ascii=False),
            ])
            yield buf.getvalue()
        offset += step


def clients_csv(db: Session) -> Iterator[str]:
    buf = io.StringIO()
    w = csv.writer(buf)
    yield "﻿"
    w.writerow(["id", "ism", "telefon", "telegram_id", "telegram_username", "external_id", "bosqich",
                "xavf", "tarif", "manba", "tashriflar", "oxirgi_tashrif", "daromad", "teglar"])
    yield buf.getvalue()
    for c in db.scalars(select(m.Client).order_by(m.Client.id)):
        buf.seek(0)
        buf.truncate()
        w.writerow([c.id, c.display_name, c.phone or "", c.telegram_id or "", c.telegram_username or "",
                    c.external_id or "", c.stage_label, c.risk_score, c.plan or "", c.source or "",
                    c.visits_total, fmt_dt(c.last_visit_at), c.revenue_total, ",".join(c.tag_list)])
        yield buf.getvalue()
