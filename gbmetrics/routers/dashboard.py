"""Veb-dashboard (o'zbek tilida): metrikalar, hisobotlar, mijozlar (CRM), tavsiyalar, kampaniyalar."""
from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import urlencode

from fastapi import APIRouter, BackgroundTasks, Depends, Form, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse, StreamingResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import case, func, or_, select
from sqlalchemy.orm import Session, selectinload

from .. import campaigns as camp
from .. import metrics, reports
from .. import models as m
from ..auth import SESSION_COOKIE, SESSION_TTL, check_password, make_session, require_admin_page
from ..catalog import CATALOG, CHANNEL_LABELS, label
from ..config import get_settings
from ..db import get_db, new_session
from ..identity import LINK_PREFIX, normalize_phone
from ..ingest import record_for_client
from ..jobs import run_all
from ..models import STAGE_LABELS, STAGES, utcnow
from ..recommendations import KIND_LABELS
from ..scoring import active_membership
from ..telegram import render as render_msg
from ..telegram import send_to_client
from ..timeutil import fmt_date, fmt_dt, local_today

router = APIRouter(include_in_schema=False)
templates = Jinja2Templates(directory=Path(__file__).parent.parent / "templates")


def money(v) -> str:
    try:
        return f"{float(v):,.0f}".replace(",", " ")
    except (TypeError, ValueError):
        return "—"


templates.env.filters.update(fmt_dt=fmt_dt, fmt_date=fmt_date, money=money, label=label)
templates.env.globals.update(
    STAGE_LABELS=STAGE_LABELS, STAGES=STAGES, CHANNEL_LABELS=CHANNEL_LABELS, KIND_LABELS=KIND_LABELS,
)

RANGES = [(7, "7 kun"), (30, "30 kun"), (90, "90 kun"), (365, "1 yil")]


def page_range(
    days: int = Query(30, ge=1, le=730),
    from_: date | None = Query(None, alias="from"),
    to: date | None = Query(None),
) -> dict:
    end = to or local_today()
    start = from_ or end - timedelta(days=days - 1)
    if start > end:
        start, end = end, start
    return {"start": start, "end": end, "days": days if not (from_ or to) else None}


def render(request: Request, template: str, admin: str, **ctx) -> HTMLResponse:
    rng = ctx.get("rng")
    ctx.update(request=request, admin=admin, ranges=RANGES, path=request.url.path,
               open_recs=_open_recs_count(), qs=_qs(request))
    if rng:
        ctx["range_label"] = f"{fmt_date(rng['start'])} — {fmt_date(rng['end'])}"
    return templates.TemplateResponse(request, template, ctx)


def _qs(request: Request):
    def build(**overrides) -> str:
        params = dict(request.query_params)
        for k, v in overrides.items():
            if v is None:
                params.pop(k, None)
            else:
                params[k] = v
        return "?" + urlencode(params) if params else ""
    return build


def _open_recs_count() -> int:
    db = new_session()
    try:
        return int(db.scalar(select(func.count()).where(m.Recommendation.status == "new")) or 0)
    finally:
        db.close()


def _back(request: Request, fallback: str) -> RedirectResponse:
    ref = request.headers.get("referer") or ""
    base = str(request.base_url)
    target = ref[len(base) - 1:] if ref.startswith(base) else fallback
    return RedirectResponse(target or fallback, status_code=303)


def _client_or_404(db: Session, client_id: int) -> m.Client:
    client = db.get(m.Client, client_id)
    if client is None:
        raise HTTPException(404, "Mijoz topilmadi")
    return client


# --- Kirish ------------------------------------------------------------------

@router.get("/login", response_class=HTMLResponse)
def login_page(request: Request, next: str = "/", error: str | None = None):
    return templates.TemplateResponse(request, "login.html", {"next": next, "error": error})


@router.post("/login")
def login(request: Request, username: str = Form(...), password: str = Form(...), next: str = Form("/")):
    if not check_password(username, password):
        return templates.TemplateResponse(
            request, "login.html", {"next": next, "error": "Login yoki parol noto'g'ri"}, status_code=401)
    target = next if next.startswith("/") and not next.startswith("//") else "/"
    resp = RedirectResponse(target, status_code=303)
    resp.set_cookie(SESSION_COOKIE, make_session(username), max_age=SESSION_TTL, httponly=True,
                    samesite="lax", secure=get_settings().base_url.startswith("https"))
    return resp


@router.get("/logout")
def logout():
    resp = RedirectResponse("/login", status_code=303)
    resp.delete_cookie(SESSION_COOKIE)
    return resp


# --- Umumiy ko'rinish --------------------------------------------------------

@router.get("/", response_class=HTMLResponse)
def overview(request: Request, rng=Depends(page_range), funnel: str | None = None,
             admin=Depends(require_admin_page), db: Session = Depends(get_db)):
    steps = [s.strip() for s in funnel.split(",") if s.strip()] if funnel else metrics.DEFAULT_FUNNEL
    data = metrics.overview(db, rng["start"], rng["end"], funnel_steps=steps)
    biz = db.scalars(select(m.Recommendation).where(
        m.Recommendation.status == "new", m.Recommendation.client_id.is_(None))
        .order_by(m.Recommendation.priority).limit(5)).all()
    urgent = int(db.scalar(select(func.count()).where(
        m.Recommendation.status == "new", m.Recommendation.priority == 1,
        m.Recommendation.client_id.is_not(None))) or 0)
    return render(request, "overview.html", admin, rng=rng, d=data, biz=biz, urgent=urgent,
                  funnel_steps=",".join(steps), chart=json.dumps(_chart_payload(data)))


def _chart_payload(d: dict) -> dict:
    return {
        "activity": d["activity"], "new_clients": d["new_clients"],
        "revenue": {"labels": d["revenue"]["labels"], "values": d["revenue"]["values"]},
        "visits": {"labels": d["visits"]["labels"], "values": d["visits"]["values"]},
        "hours": d["visits"]["hour_totals"],
        "stages": {"labels": [STAGE_LABELS[s] for s in STAGES], "values": [d["stages"][s] for s in STAGES]},
    }


# --- Hisobotlar --------------------------------------------------------------

@router.get("/reports", response_class=HTMLResponse)
def reports_page(request: Request, rng=Depends(page_range), channel: str | None = None,
                 admin=Depends(require_admin_page), db: Session = Depends(get_db)):
    rows = reports.event_summary(db, rng["start"], rng["end"], channel=channel or None)
    per_channel: dict[str, int] = {}
    for r in rows:
        per_channel[r["channel_label"]] = per_channel.get(r["channel_label"], 0) + r["count"]
    return render(request, "reports.html", admin, rng=rng, rows=rows, channel=channel,
                  per_channel=per_channel, total=sum(r["count"] for r in rows))


@router.get("/reports/buttons", response_class=HTMLResponse)
def buttons_page(request: Request, rng=Depends(page_range), channel: str | None = None,
                 admin=Depends(require_admin_page), db: Session = Depends(get_db)):
    rows = reports.buttons(db, rng["start"], rng["end"], channel=channel or None)
    series = reports.button_series(db, rng["start"], rng["end"])
    return render(request, "buttons.html", admin, rng=rng, rows=rows, channel=channel,
                  total=sum(r["count"] for r in rows), chart=json.dumps(series))


@router.get("/reports/event/{name}", response_class=HTMLResponse)
def event_page(request: Request, name: str, rng=Depends(page_range), channel: str | None = None,
               admin=Depends(require_admin_page), db: Session = Depends(get_db)):
    d = reports.event_detail(db, name, rng["start"], rng["end"], channel=channel or None)
    recent = reports.activity_log(db, reports.LogFilter(start=rng["start"], end=rng["end"], name=name,
                                                        channel=channel or None), 1, 20)
    chart = {"labels": d["labels"], "values": d["values"], "unique": d["unique"], "hours": d["hour_totals"]}
    return render(request, "event.html", admin, rng=rng, d=d, recent=recent, channel=channel,
                  chart=json.dumps(chart))


@router.get("/activity", response_class=HTMLResponse)
def activity_page(request: Request, rng=Depends(page_range), name: str | None = None,
                  channel: str | None = None, q: str | None = None, page: int = 1,
                  admin=Depends(require_admin_page), db: Session = Depends(get_db)):
    f = reports.LogFilter(start=rng["start"], end=rng["end"], name=name or None, channel=channel or None,
                          q=q or None)
    log = reports.activity_log(db, f, page, 50)
    names = [n for (n,) in db.execute(select(m.Event.name).distinct().order_by(m.Event.name))]
    return render(request, "activity.html", admin, rng=rng, log=log, names=names, name=name,
                  channel=channel, q=q or "")


@router.get("/export/events.csv")
def export_events(rng=Depends(page_range), name: str | None = None, channel: str | None = None,
                  q: str | None = None, client_id: int | None = None,
                  admin=Depends(require_admin_page), db: Session = Depends(get_db)):
    f = reports.LogFilter(start=rng["start"], end=rng["end"], name=name or None, channel=channel or None,
                          q=q or None, client_id=client_id)
    fname = f"gbmetrics_events_{rng['start']}_{rng['end']}.csv"
    return StreamingResponse(reports.export_csv(db, f), media_type="text/csv; charset=utf-8",
                             headers={"Content-Disposition": f"attachment; filename={fname}"})


@router.get("/export/clients.csv")
def export_clients(admin=Depends(require_admin_page), db: Session = Depends(get_db)):
    return StreamingResponse(reports.clients_csv(db), media_type="text/csv; charset=utf-8",
                             headers={"Content-Disposition": "attachment; filename=gbmetrics_clients.csv"})


# --- Mijozlar (CRM) ----------------------------------------------------------

# "Diqqat talab qiladi": avval xavf ostidagilar, keyin faol a'zolar (xavf bali bo'yicha), ketganlar oxirida
STAGE_ORDER = case({"at_risk": 0, "active": 1, "trial": 2, "lead": 3, "churned": 4}, value=m.Client.stage, else_=5)
SORTS = {
    "risk": (STAGE_ORDER, m.Client.risk_score.desc(), m.Client.id),
    "recent": (m.Client.last_seen_at.desc(),),
    "new": (m.Client.first_seen_at.desc(),),
    "revenue": (m.Client.revenue_total.desc(),),
    "visits": (m.Client.visits_total.desc(),),
}


@router.get("/clients", response_class=HTMLResponse)
def clients_page(request: Request, stage: str | None = None, q: str | None = None, tag: str | None = None,
                 source: str | None = None, sort: str = "risk", page: int = 1,
                 admin=Depends(require_admin_page), db: Session = Depends(get_db)):
    query = select(m.Client)
    if stage:
        query = query.where(m.Client.stage == stage)
    if tag:
        query = query.where(m.Client.tags.like(f"%,{tag.lower()},%"))
    if source:
        query = query.where(m.Client.source == source)
    if q:
        like = f"%{q.strip()}%"
        conds = [m.Client.first_name.ilike(like), m.Client.last_name.ilike(like),
                 m.Client.telegram_username.ilike(like), m.Client.external_id.ilike(like)]
        if normalize_phone(q):
            conds.append(m.Client.phone == normalize_phone(q))
        query = query.where(or_(*conds))
    total = int(db.scalar(select(func.count()).select_from(query.subquery())) or 0)
    per = 50
    page = max(page, 1)
    rows = db.scalars(query.order_by(*SORTS.get(sort, SORTS["risk"])).offset((page - 1) * per).limit(per)).all()
    counts = metrics.stages(db)
    srcs = [s for (s,) in db.execute(select(m.Client.source).where(m.Client.source.is_not(None)).distinct())]
    return render(request, "clients.html", admin, rows=rows, total=total, page=page,
                  pages=max((total + per - 1) // per, 1), stage=stage, q=q or "", tag=tag or "",
                  source=source or "", sort=sort, counts=counts, sources=sorted(srcs))


@router.get("/clients/{client_id}", response_class=HTMLResponse)
def client_page(request: Request, client_id: int, page: int = 1, admin=Depends(require_admin_page),
                db: Session = Depends(get_db)):
    client = db.scalar(select(m.Client).options(selectinload(m.Client.memberships))
                       .where(m.Client.id == client_id))
    if client is None:
        raise HTTPException(404, "Mijoz topilmadi")
    timeline = reports.activity_log(db, reports.LogFilter(client_id=client_id), page, 30)
    notes = db.scalars(select(m.Note).where(m.Note.client_id == client_id).order_by(m.Note.created_at.desc())).all()
    tasks = db.scalars(select(m.Task).where(m.Task.client_id == client_id).order_by(m.Task.done, m.Task.due_date)).all()
    recs = db.scalars(select(m.Recommendation).where(m.Recommendation.client_id == client_id)
                      .order_by(m.Recommendation.created_at.desc()).limit(20)).all()
    msgs = db.scalars(select(m.OutgoingMessage).where(m.OutgoingMessage.client_id == client_id)
                      .order_by(m.OutgoingMessage.created_at.desc()).limit(20)).all()
    today = local_today()
    usage = dict(db.execute(select(m.Event.name, func.count()).where(m.Event.client_id == client_id)
                            .group_by(m.Event.name).order_by(func.count().desc()).limit(12)).all())
    return render(request, "client.html", admin, c=client, timeline=timeline, notes=notes, tasks=tasks,
                  recs=recs, msgs=msgs, ms=active_membership(client, today), today=today, usage=usage,
                  bot_username=get_settings().telegram_bot_username)


@router.post("/clients/{client_id}/note")
def add_note(request: Request, client_id: int, text: str = Form(...), admin=Depends(require_admin_page),
             db: Session = Depends(get_db)):
    _client_or_404(db, client_id)
    if text.strip():
        db.add(m.Note(client_id=client_id, author=admin, text=text.strip()[:5000]))
        db.commit()
    return _back(request, f"/clients/{client_id}")


@router.post("/clients/{client_id}/message")
def send_message(request: Request, client_id: int, text: str = Form(...), admin=Depends(require_admin_page),
                 db: Session = Depends(get_db)):
    client = _client_or_404(db, client_id)
    if text.strip():
        send_to_client(db, client, text.strip(), source="manual")
        db.commit()
    return _back(request, f"/clients/{client_id}")


@router.post("/clients/{client_id}/task")
def add_task(request: Request, client_id: int, title: str = Form(...), due_date: str = Form(""),
             assignee: str = Form(""), admin=Depends(require_admin_page), db: Session = Depends(get_db)):
    _client_or_404(db, client_id)
    db.add(m.Task(client_id=client_id, title=title.strip()[:300], created_by=admin,
                  due_date=date.fromisoformat(due_date) if due_date else None, assignee=assignee or None))
    db.commit()
    return _back(request, f"/clients/{client_id}")


@router.post("/clients/{client_id}/edit")
def edit_client(request: Request, client_id: int, first_name: str = Form(""), last_name: str = Form(""),
                phone: str = Form(""), birth_date: str = Form(""), tags: str = Form(""), manager: str = Form(""),
                admin=Depends(require_admin_page), db: Session = Depends(get_db)):
    client = _client_or_404(db, client_id)
    client.first_name = first_name.strip() or None
    client.last_name = last_name.strip() or None
    client.manager = manager.strip() or None
    client.set_tags(tags.split(","))
    try:
        client.birth_date = date.fromisoformat(birth_date) if birth_date else None
    except ValueError:
        pass
    new_phone = normalize_phone(phone)
    if new_phone != client.phone:
        taken = db.scalar(select(m.Client.id).where(m.Client.phone == new_phone, m.Client.id != client.id)) if new_phone else None
        if not taken:
            client.phone = new_phone
    db.commit()
    return _back(request, f"/clients/{client_id}")


@router.post("/clients/{client_id}/membership")
def add_membership(request: Request, client_id: int, plan: str = Form(...), price: float = Form(0),
                   duration_days: int = Form(30), admin=Depends(require_admin_page), db: Session = Depends(get_db)):
    client = db.scalar(select(m.Client).options(selectinload(m.Client.memberships)).where(m.Client.id == client_id))
    if client is None:
        raise HTTPException(404)
    record_for_client(db, client, "membership_purchased",
                      {"plan": plan, "price": price, "duration_days": duration_days, "by": admin})
    db.commit()
    return _back(request, f"/clients/{client_id}")


@router.post("/clients/{client_id}/checkin")
def manual_checkin(request: Request, client_id: int, admin=Depends(require_admin_page), db: Session = Depends(get_db)):
    client = db.scalar(select(m.Client).options(selectinload(m.Client.memberships)).where(m.Client.id == client_id))
    if client is None:
        raise HTTPException(404)
    record_for_client(db, client, "checkin", {"method": "manual", "by": admin})
    db.commit()
    return _back(request, f"/clients/{client_id}")


# --- Tavsiyalar --------------------------------------------------------------

@router.get("/recommendations", response_class=HTMLResponse)
def recs_page(request: Request, status: str = "new", kind: str | None = None, admin=Depends(require_admin_page),
              db: Session = Depends(get_db)):
    q = select(m.Recommendation).options(selectinload(m.Recommendation.client)).where(m.Recommendation.status == status)
    if kind:
        q = q.where(m.Recommendation.kind == kind)
    rows = db.scalars(q.order_by(m.Recommendation.priority, m.Recommendation.created_at.desc()).limit(300)).all()
    kinds = dict(db.execute(select(m.Recommendation.kind, func.count()).where(m.Recommendation.status == status)
                            .group_by(m.Recommendation.kind)).all())
    biz = [r for r in rows if r.client_id is None]
    client_recs = [r for r in rows if r.client_id is not None]
    previews = {r.id: render_msg(r.message, r.client) for r in client_recs if r.message and r.client}
    return render(request, "recommendations.html", admin, biz=biz, recs=client_recs, previews=previews,
                  status=status, kind=kind, kinds=kinds)


@router.post("/recommendations/{rec_id}/send")
def rec_send(request: Request, rec_id: int, text: str = Form(...), admin=Depends(require_admin_page),
             db: Session = Depends(get_db)):
    rec = db.get(m.Recommendation, rec_id)
    if rec is None or rec.client_id is None:
        raise HTTPException(404)
    msg = send_to_client(db, db.get(m.Client, rec.client_id), text, source="recommendation", ref_id=rec.id)
    if msg.status in ("sent", "dry_run"):
        rec.status, rec.resolved_at = "sent", utcnow()
    db.commit()
    return _back(request, "/recommendations")


@router.post("/recommendations/{rec_id}/status")
def rec_status(request: Request, rec_id: int, status: str = Form(...), admin=Depends(require_admin_page),
               db: Session = Depends(get_db)):
    rec = db.get(m.Recommendation, rec_id)
    if rec is None or status not in ("done", "dismissed", "new"):
        raise HTTPException(400)
    rec.status = status
    rec.resolved_at = utcnow() if status != "new" else None
    db.commit()
    return _back(request, "/recommendations")


@router.post("/recommendations/{rec_id}/task")
def rec_task(request: Request, rec_id: int, admin=Depends(require_admin_page), db: Session = Depends(get_db)):
    rec = db.get(m.Recommendation, rec_id)
    if rec is None:
        raise HTTPException(404)
    db.add(m.Task(client_id=rec.client_id, title=rec.title, created_by=admin,
                  due_date=local_today() + timedelta(days=1)))
    rec.status, rec.resolved_at = "done", utcnow()
    db.commit()
    return _back(request, "/recommendations")


@router.post("/jobs/run")
def jobs_run(request: Request, admin=Depends(require_admin_page), db: Session = Depends(get_db)):
    run_all(db)
    return _back(request, "/recommendations")


# --- Kampaniyalar ------------------------------------------------------------

def _segment_from_form(stages: list[str], tags: str, source: str, plan: str, inactive_days_min: str,
                       expires_within_days: str, min_visits: str, min_risk: str) -> dict:
    seg: dict = {}
    if stages:
        seg["stages"] = stages
    if tags.strip():
        seg["tags"] = [t.strip() for t in tags.split(",") if t.strip()]
    for k, v in (("source", source), ("plan", plan)):
        if v.strip():
            seg[k] = v.strip()
    for k, v in (("inactive_days_min", inactive_days_min), ("expires_within_days", expires_within_days),
                 ("min_visits", min_visits), ("min_risk", min_risk)):
        if v.strip().isdigit():
            seg[k] = int(v)
    return seg


@router.get("/campaigns", response_class=HTMLResponse)
def campaigns_page(request: Request, preset: str | None = None, admin=Depends(require_admin_page),
                   db: Session = Depends(get_db)):
    rows = db.scalars(select(m.Campaign).order_by(m.Campaign.created_at.desc())).all()
    stats = {c.id: metrics.campaign_stats(db, c) for c in rows if c.status == "sent"}
    seg = camp.PRESETS[preset]["segment"] if preset in camp.PRESETS else {}
    pv = camp.preview(db, seg) if preset else None
    return render(request, "campaigns.html", admin, rows=rows, stats=stats, presets=camp.PRESETS,
                  preset=preset, seg=seg, pv=pv, events=[e["name"] for e in CATALOG])


@router.post("/campaigns", response_class=HTMLResponse)
def create_campaign(request: Request, action: str = Form("preview"), name: str = Form(""), message: str = Form(""),
                    goal_event: str = Form("checkin"), goal_days: int = Form(7), stages: list[str] = Form([]),
                    tags: str = Form(""), source: str = Form(""), plan: str = Form(""),
                    inactive_days_min: str = Form(""), expires_within_days: str = Form(""),
                    min_visits: str = Form(""), min_risk: str = Form(""),
                    admin=Depends(require_admin_page), db: Session = Depends(get_db)):
    seg = _segment_from_form(stages, tags, source, plan, inactive_days_min, expires_within_days, min_visits, min_risk)
    if action == "create" and name.strip() and message.strip():
        c = m.Campaign(name=name.strip()[:200], message=message.strip(), segment=seg,
                       goal_event=goal_event, goal_days=goal_days)
        db.add(c)
        db.commit()
        return RedirectResponse(f"/campaigns/{c.id}", status_code=303)
    rows = db.scalars(select(m.Campaign).order_by(m.Campaign.created_at.desc())).all()
    stats = {c.id: metrics.campaign_stats(db, c) for c in rows if c.status == "sent"}
    return render(request, "campaigns.html", admin, rows=rows, stats=stats, presets=camp.PRESETS, preset=None,
                  seg=seg, pv=camp.preview(db, seg), events=[e["name"] for e in CATALOG],
                  form={"name": name, "message": message, "goal_event": goal_event, "goal_days": goal_days})


@router.get("/campaigns/{cid}", response_class=HTMLResponse)
def campaign_page(request: Request, cid: int, admin=Depends(require_admin_page), db: Session = Depends(get_db)):
    c = db.get(m.Campaign, cid)
    if c is None:
        raise HTTPException(404)
    pv = camp.preview(db, c.segment)
    stats = metrics.campaign_stats(db, c) if c.status == "sent" else None
    msgs = db.scalars(select(m.OutgoingMessage).where(m.OutgoingMessage.source == "campaign",
                                                      m.OutgoingMessage.ref_id == cid).limit(200)).all()
    sample_text = render_msg(c.message, pv["sample"][0]) if pv["sample"] else c.message
    return render(request, "campaign.html", admin, c=c, pv=pv, stats=stats, msgs=msgs, sample_text=sample_text,
                  telegram_enabled=get_settings().telegram_enabled)


def _send_in_background(cid: int) -> None:
    db = new_session()
    try:
        c = db.get(m.Campaign, cid)
        if c:
            camp.send_campaign(db, c)
    finally:
        db.close()


@router.post("/campaigns/{cid}/send")
def campaign_send(cid: int, background: BackgroundTasks, admin=Depends(require_admin_page),
                  db: Session = Depends(get_db)):
    c = db.get(m.Campaign, cid)
    if c is None:
        raise HTTPException(404)
    if c.status == "draft":
        c.status = "sending"
        db.commit()
        background.add_task(_send_in_background, cid)
    return RedirectResponse(f"/campaigns/{cid}", status_code=303)


# --- Vazifalar ---------------------------------------------------------------

@router.get("/tasks", response_class=HTMLResponse)
def tasks_page(request: Request, show: str = "open", admin=Depends(require_admin_page), db: Session = Depends(get_db)):
    q = select(m.Task, m.Client).outerjoin(m.Client, m.Client.id == m.Task.client_id)
    q = q.where(m.Task.done.is_(show == "done"))
    rows = db.execute(q.order_by(m.Task.due_date.is_(None), m.Task.due_date, m.Task.created_at.desc()).limit(300)).all()
    return render(request, "tasks.html", admin, rows=rows, show=show, today=local_today())


@router.post("/tasks/{task_id}/done")
def task_done(request: Request, task_id: int, admin=Depends(require_admin_page), db: Session = Depends(get_db)):
    t = db.get(m.Task, task_id)
    if t is None:
        raise HTTPException(404)
    t.done = not t.done
    db.commit()
    return _back(request, "/tasks")


# --- Integratsiya qo'llanmasi ------------------------------------------------

@router.get("/integration", response_class=HTMLResponse)
def integration_page(request: Request, admin=Depends(require_admin_page)):
    s = get_settings()
    keys = [{"channel": ch, "masked": k[:4] + "…" + k[-2:] if len(k) > 8 else "…"} for k, ch in s.api_keys.items()]
    return render(request, "integration.html", admin, keys=keys, base_url=s.base_url,
                  bot_username=s.telegram_bot_username or "YOUR_BOT", catalog=CATALOG,
                  telegram_enabled=s.telegram_enabled, link_prefix=LINK_PREFIX, trusted=s.trusted_channels)
