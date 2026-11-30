"""Bepul ilova rejimi (GYMbos): abonement yo'q, "tashrif" = workout_completed."""
from datetime import datetime, time, timedelta

import pytest
from sqlalchemy import select

from conftest import BOT, client_by
from gbmetrics import ingest, metrics, recommendations
from gbmetrics import models as m
from gbmetrics.config import get_settings
from gbmetrics.schemas import EventIn, UserRef
from gbmetrics.scoring import refresh_all
from gbmetrics.timeutil import local_today

TODAY = local_today()


def at(days_ago: int, hour: int = 19) -> datetime:
    return datetime.combine(TODAY - timedelta(days=days_ago), time(hour), get_settings().tz)


def send(db, channel, event, user, ts, props=None, traits=None, label=None):
    ingest.process_event(db, EventIn(event=event, user=UserRef(**user), timestamp=ts,
                                     properties=props or {}, traits=traits or {}), channel, label=label)


@pytest.fixture
def free_app(settings):
    settings.free_app = True
    settings.visit_events = ["workout_completed"]
    return settings


def trainer(db, tg, workouts, name="Ali"):
    send(db, "bot", "bot_start", {"telegram_id": tg}, at(max(workouts + [0]) + 1), traits={"first_name": name})
    for d in workouts:
        send(db, "bot", "workout_completed", {"telegram_id": tg}, at(d), {"duration_min": 50}, label="app")


def test_stages_in_free_app(db, free_app):
    trainer(db, 1, [20, 16, 12, 9, 5, 2])         # muntazam -> faol
    trainer(db, 2, [30, 25, 20, 15])               # 15 kun mashg'ulot yo'q -> xavf ostida
    trainer(db, 3, [80, 70])                       # 70 kun -> ketgan
    send(db, "bot", "bot_start", {"telegram_id": 4}, at(2))  # hali mashg'ulot yo'q -> lid
    refresh_all(db)
    db.commit()
    assert client_by(db, telegram_id=1).stage == "active"
    assert client_by(db, telegram_id=2).stage == "at_risk"
    assert client_by(db, telegram_id=3).stage == "churned"
    assert client_by(db, telegram_id=4).stage == "lead"
    c1 = client_by(db, telegram_id=1)
    assert c1.visits_total == 6 and c1.last_visit_at is not None


def test_free_app_recommendations(db, free_app):
    trainer(db, 2, [30, 25, 20, 15], name="Malika")
    send(db, "bot", "bot_start", {"telegram_id": 4}, at(3), traits={"first_name": "Bek"})
    refresh_all(db)
    recommendations.generate(db)
    db.commit()
    recs = {r.kind: r for r in db.scalars(select(m.Recommendation).where(m.Recommendation.client_id.is_not(None)))}
    assert "mashg‘ulot yo‘q" in recs["inactive_member"].message
    assert "end_date" not in recs["inactive_member"].message
    assert "birinchi" in recs["lead_followup"].message
    assert "trial_no_purchase" not in recs


def test_visit_metrics_use_configured_events(db, free_app):
    trainer(db, 1, [3, 2, 1])
    send(db, "backend", "checkin", {"telegram_id": 1}, at(1))  # sozlamada yo'q -> tashrif emas
    db.commit()
    v = metrics.visits(db, TODAY - timedelta(days=6), TODAY)
    assert v["total"] == 3


def test_channel_label_for_proxied_miniapp_events(api, db):
    r = api.post("/api/v1/batch", headers=BOT, json={"channel": "app", "events": [
        {"event": "screen_view", "user": {"telegram_id": 77}, "properties": {"screen": "Bugun"}},
    ]})
    assert r.json()["accepted"] == 1
    e = db.scalar(select(m.Event))
    assert e.channel == "app"
    assert client_by(db, telegram_id=77) is not None  # bot kaliti -> Telegram ID ishonchli


def test_app_key_cannot_relabel(api, db):
    api.post("/api/v1/batch", headers={"X-Api-Key": "pk_test"}, json={"channel": "bot", "events": [
        {"event": "app_open", "user": {"anonymous_id": "z"}}]})
    assert db.scalar(select(m.Event.channel)) == "app"


def test_friend_invite_source(api, db):
    api.post("/api/v1/track", headers=BOT, json={"event": "bot_start", "user": {"telegram_id": 91},
                                                 "properties": {"start_param": "f_AB12CD"}})
    assert client_by(db, telegram_id=91).source == "dost_taklifi"
