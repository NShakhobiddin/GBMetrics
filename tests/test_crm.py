"""Tavsiyalar, Telegram yuborish va kampaniyalar."""
import json
from datetime import datetime, time, timedelta

import httpx
import pytest
from sqlalchemy import select

from conftest import client_by
from gbmetrics import campaigns, ingest, recommendations, telegram
from gbmetrics import models as m
from gbmetrics.config import get_settings
from gbmetrics.schemas import EventIn, UserRef
from gbmetrics.scoring import refresh_all
from gbmetrics.timeutil import local_today

TODAY = local_today()


def at(days_ago: int, hour: int = 19) -> datetime:
    return datetime.combine(TODAY - timedelta(days=days_ago), time(hour), get_settings().tz)


def send(db, channel, event, user, ts, props=None, traits=None):
    ingest.process_event(db, EventIn(event=event, user=UserRef(**user), timestamp=ts,
                                     properties=props or {}, traits=traits or {}), channel)


def member(db, tg: int, *, bought_days_ago: int, visits: list[int], duration=30, name="Ali"):
    send(db, "bot", "bot_start", {"telegram_id": tg}, at(bought_days_ago + 1), traits={"first_name": name})
    send(db, "bot", "membership_purchased", {"telegram_id": tg}, at(bought_days_ago),
         {"plan": "Standart", "price": 300000, "duration_days": duration})
    for d in visits:
        send(db, "backend", "checkin", {"telegram_id": tg}, at(d))


@pytest.fixture
def tg_mock(settings):
    """Telegram API'ni soxtalashtirish: chat_id 666 -> bloklagan, qolganlari OK."""
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        calls.append(body)
        if body["chat_id"] == 666:
            return httpx.Response(403, json={"ok": False, "description": "Forbidden: bot was blocked by the user"})
        return httpx.Response(200, json={"ok": True, "result": {}})

    settings.telegram_bot_token = "123:TEST"
    telegram.set_transport(httpx.MockTransport(handler))
    yield calls
    telegram.set_transport(None)


def test_stages_and_risk(db):
    member(db, 1, bought_days_ago=20, visits=[18, 14, 13])           # 13 kun kelmagan -> xavf ostida
    member(db, 2, bought_days_ago=20, visits=[19, 15, 10, 5, 1])      # muntazam -> faol
    member(db, 3, bought_days_ago=80, visits=[79, 70])                # tugagan -> ketgan
    send(db, "bot", "bot_start", {"telegram_id": 4}, at(3))           # lid
    refresh_all(db)
    db.commit()
    assert client_by(db, telegram_id=1).stage == "at_risk"
    assert client_by(db, telegram_id=1).risk_score >= 50
    assert client_by(db, telegram_id=2).stage == "active"
    assert client_by(db, telegram_id=2).risk_score < 30
    assert client_by(db, telegram_id=3).stage == "churned"
    assert client_by(db, telegram_id=4).stage == "lead"


def test_recommendations_generated_and_deduped(db):
    member(db, 1, bought_days_ago=20, visits=[15])                    # kelmay qo'ygan
    member(db, 2, bought_days_ago=27, visits=[3, 1])                  # 2 kunda tugaydi
    member(db, 3, bought_days_ago=40, visits=[35, 20])                # 10 kun oldin tugagan
    send(db, "bot", "bot_start", {"telegram_id": 4}, at(3))           # lid
    refresh_all(db)
    first = recommendations.generate(db)
    db.commit()
    kinds = {r.kind: r for r in db.scalars(select(m.Recommendation))}
    assert {"inactive_member", "expiring_membership", "winback", "lead_followup"} <= set(kinds)
    assert "{name}" in kinds["inactive_member"].message
    assert first["created"] == len(kinds)
    # Qayta ishga tushirish dublikat yaratmaydi
    assert recommendations.generate(db)["created"] == 0


def test_recommendation_expires_when_client_returns(db):
    member(db, 1, bought_days_ago=20, visits=[15])
    refresh_all(db)
    recommendations.generate(db)
    db.commit()
    send(db, "backend", "checkin", {"telegram_id": 1}, at(0))
    refresh_all(db)
    res = recommendations.generate(db)
    db.commit()
    rec = db.scalar(select(m.Recommendation).where(m.Recommendation.kind == "inactive_member"))
    assert rec.status == "expired" and res["expired"] >= 1


def test_autosend_in_dry_run(db, settings):
    settings.autosend_kinds = ["expiring_membership"]
    member(db, 2, bought_days_ago=27, visits=[3, 1], name="Malika")
    refresh_all(db)
    res = recommendations.generate(db)
    db.commit()
    assert res["autosent"] == 1
    msg = db.scalar(select(m.OutgoingMessage))
    assert msg.status == "dry_run"
    assert msg.text.startswith("Malika, \"Standart\" abonementingiz 2 kundan keyin")


def test_send_message_and_blocked_detection(db, tg_mock):
    send(db, "bot", "bot_start", {"telegram_id": 555}, at(1), traits={"first_name": "Aziz"})
    send(db, "bot", "bot_start", {"telegram_id": 666}, at(1))
    db.commit()
    ok = telegram.send_to_client(db, client_by(db, telegram_id=555), "Salom, {name}! {unknown}")
    assert ok.status == "sent"
    assert tg_mock[-1] == {"chat_id": 555, "text": "Salom, Aziz! {unknown}", "disable_web_page_preview": True}
    bad = telegram.send_to_client(db, client_by(db, telegram_id=666), "Salom")
    db.commit()
    assert bad.status == "blocked"
    assert client_by(db, telegram_id=666).telegram_blocked is True


def test_rate_limit_retry(db, settings):
    attempts = []

    def handler(request):
        attempts.append(1)
        if len(attempts) == 1:
            return httpx.Response(429, json={"ok": False, "parameters": {"retry_after": 0}})
        return httpx.Response(200, json={"ok": True})

    settings.telegram_bot_token = "123:TEST"
    telegram.set_transport(httpx.MockTransport(handler))
    try:
        assert telegram.send_raw(1, "x") == ("sent", None)
        assert len(attempts) == 2
    finally:
        telegram.set_transport(None)


def test_campaign_segment_send_and_conversion(db, tg_mock):
    member(db, 1, bought_days_ago=20, visits=[15])                    # xavf ostida
    member(db, 2, bought_days_ago=20, visits=[19, 12, 6, 2])          # faol
    member(db, 666, bought_days_ago=20, visits=[16])                  # xavf ostida, lekin bloklagan
    refresh_all(db)
    db.commit()
    seg = {"stages": ["at_risk"]}
    assert campaigns.preview(db, seg)["count"] == 2
    c = m.Campaign(name="Qaytish", segment=seg, message="{name}, sizni kutyapmiz!", goal_event="checkin", goal_days=7)
    db.add(c)
    db.commit()
    campaigns.send_campaign(db, c, throttle=False)
    assert (c.status, c.sent_count, c.failed_count) == ("sent", 1, 1)
    # Xabardan keyin mijoz zalga keldi -> konversiya
    send(db, "backend", "checkin", {"telegram_id": 1}, datetime.now(get_settings().tz) + timedelta(minutes=1))
    db.commit()
    from gbmetrics.metrics import campaign_stats
    st = campaign_stats(db, c)
    assert st["delivered"] == 1 and st["converted"] == 1 and st["conversion"] == 100.0
    # Qaytgan mijoz endi "faol", bloklagan mijoz esa segmentlardan chiqariladi
    assert client_by(db, telegram_id=1).stage == "active"
    assert client_by(db, telegram_id=666).telegram_blocked is True
    assert campaigns.preview(db, seg)["count"] == 0
