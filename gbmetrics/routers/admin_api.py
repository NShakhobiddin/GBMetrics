"""Admin JSON API: metrikalar va hisobotlarni boshqa tizimlarga (BI, Google Sheets, Power BI) berish.

Kirish: dashboard sessiyasi yoki `Authorization: Bearer <GBM_ADMIN_TOKEN>`.
"""
from __future__ import annotations

from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import metrics, reports
from .. import models as m
from ..auth import require_admin
from ..db import get_db
from ..jobs import run_all
from ..timeutil import local_today

router = APIRouter(prefix="/api/v1/admin", tags=["admin"], dependencies=[Depends(require_admin)])


def date_range(
    from_: date | None = Query(None, alias="from"),
    to: date | None = Query(None),
    days: int = Query(30, ge=1, le=730),
) -> tuple[date, date]:
    end = to or local_today()
    start = from_ or end - timedelta(days=days - 1)
    if start > end:
        raise HTTPException(400, "'from' sanasi 'to' dan keyin bo'lmasin")
    return start, end


@router.get("/metrics/overview")
def overview(rng=Depends(date_range), funnel: str | None = None, db: Session = Depends(get_db)):
    steps = [s.strip() for s in funnel.split(",") if s.strip()] if funnel else None
    return metrics.overview(db, *rng, funnel_steps=steps)


@router.get("/reports/events")
def events_report(rng=Depends(date_range), channel: str | None = None, db: Session = Depends(get_db)):
    return reports.event_summary(db, *rng, channel=channel)


@router.get("/reports/buttons")
def buttons_report(rng=Depends(date_range), channel: str | None = None, db: Session = Depends(get_db)):
    return reports.buttons(db, *rng, channel=channel)


@router.get("/reports/event/{name}")
def event_report(name: str, rng=Depends(date_range), channel: str | None = None, db: Session = Depends(get_db)):
    return reports.event_detail(db, name, *rng, channel=channel)


@router.get("/activity")
def activity(
    rng=Depends(date_range), name: str | None = None, channel: str | None = None,
    client_id: int | None = None, q: str | None = None, page: int = 1, per_page: int = Query(50, le=500),
    db: Session = Depends(get_db),
):
    f = reports.LogFilter(start=rng[0], end=rng[1], name=name, channel=channel, client_id=client_id, q=q)
    return reports.activity_log(db, f, page, per_page)


@router.get("/export/events.csv")
def export_events(rng=Depends(date_range), name: str | None = None, channel: str | None = None,
                  client_id: int | None = None, q: str | None = None, db: Session = Depends(get_db)):
    f = reports.LogFilter(start=rng[0], end=rng[1], name=name, channel=channel, client_id=client_id, q=q)
    return StreamingResponse(reports.export_csv(db, f), media_type="text/csv; charset=utf-8",
                             headers={"Content-Disposition": "attachment; filename=events.csv"})


@router.get("/clients")
def clients(stage: str | None = None, limit: int = Query(100, le=1000), offset: int = 0,
            db: Session = Depends(get_db)):
    q = select(m.Client).order_by(m.Client.risk_score.desc(), m.Client.id)
    if stage:
        q = q.where(m.Client.stage == stage)
    return [{
        "id": c.id, "name": c.display_name, "stage": c.stage, "risk_score": c.risk_score,
        "external_id": c.external_id, "telegram_id": c.telegram_id, "phone": c.phone,
        "plan": c.plan, "source": c.source, "visits_total": c.visits_total,
        "last_visit_at": c.last_visit_at, "revenue_total": c.revenue_total, "tags": c.tag_list,
    } for c in db.scalars(q.offset(offset).limit(limit))]


@router.get("/recommendations")
def recommendations(status: str = "new", db: Session = Depends(get_db)):
    rows = db.scalars(select(m.Recommendation).where(m.Recommendation.status == status)
                      .order_by(m.Recommendation.priority, m.Recommendation.created_at.desc())).all()
    return [{"id": r.id, "kind": r.kind, "priority": r.priority, "client_id": r.client_id,
             "title": r.title, "body": r.body, "message": r.message, "created_at": r.created_at} for r in rows]


@router.post("/jobs/run")
def run_jobs(db: Session = Depends(get_db)):
    return run_all(db)
