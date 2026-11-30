"""Telegram Mini App (GYMbos @gym_bosbot) integratsiyasi: initData imzosi."""
import json
import time

import pytest
from sqlalchemy import func, select

from conftest import APP, BOT, client_by, track
from gbmetrics import models as m
from gbmetrics.telegram_webapp import InitDataError, sign_init_data, source_from_start_param, verify_init_data

TOKEN = "123456:TEST-TOKEN"


def init_data(tg_id=5005, start_param=None, age=0, token=TOKEN, **user_extra):
    fields = {
        "auth_date": str(int(time.time()) - age),
        "query_id": "AAH",
        "user": json.dumps({"id": tg_id, "first_name": "Sardor", "username": "sardor", "language_code": "uz",
                            **user_extra}, separators=(",", ":")),
    }
    if start_param:
        fields["start_param"] = start_param
    return sign_init_data(fields, token)


@pytest.fixture
def bot_token(settings):
    settings.telegram_bot_token = TOKEN
    return TOKEN


def test_verify_ok_and_fields():
    d = verify_init_data(init_data(start_param="site_hero"), TOKEN)
    assert (d.telegram_id, d.username, d.first_name, d.start_param) == (5005, "sardor", "Sardor", "site_hero")


@pytest.mark.parametrize("mutate,msg", [
    (lambda s: s.replace("Sardor", "Hacker"), "imzosi"),
    (lambda s: s.replace("hash=", "hash=0"), "imzosi"),
    (lambda s: s.split("&hash=")[0], "hash"),
])
def test_verify_rejects_tampering(mutate, msg):
    with pytest.raises(InitDataError, match=msg):
        verify_init_data(mutate(init_data()), TOKEN)


def test_verify_rejects_wrong_token_and_old_data():
    with pytest.raises(InitDataError):
        verify_init_data(init_data(token="999:OTHER"), TOKEN)
    with pytest.raises(InitDataError, match="eskirgan"):
        verify_init_data(init_data(age=3 * 24 * 3600), TOKEN, max_age_seconds=24 * 3600)
    with pytest.raises(InitDataError, match="sozlanmagan"):
        verify_init_data(init_data(), "")


def test_source_from_start_param():
    assert source_from_start_param("src_instagram") == "instagram"
    assert source_from_start_param("site_kkal") == "site_kkal"
    assert source_from_start_param("link_abc") is None
    assert source_from_start_param(None) is None


def test_miniapp_events_link_with_bot_automatically(api, db, bot_token):
    # Avval botga /start
    track(api, "bot_start", {"telegram_id": 5005}, headers=BOT)
    # Keyin gymbos.uz saytidagi tugma orqali Mini App ochildi (startapp=site_hero)
    h = {**APP, "X-Telegram-Init-Data": init_data(start_param="site_hero")}
    r = api.post("/api/v1/batch", headers=h, json={"events": [
        {"event": "app_open", "user": {"anonymous_id": "web-1"}},
        {"event": "button_click", "user": {"anonymous_id": "web-1"},
         "properties": {"button": "Kaloriya kalkulyatori", "screen": "Bosh sahifa"}},
    ]})
    assert r.json()["accepted"] == 2
    db.expire_all()
    assert db.scalar(select(func.count()).select_from(m.Client)) == 1
    c = client_by(db, telegram_id=5005)
    assert c.first_name == "Sardor" and c.telegram_username == "sardor"
    opened = db.scalar(select(m.Event).where(m.Event.name == "app_open"))
    assert opened.properties["start_param"] == "site_hero" and opened.client_id == c.id


def test_miniapp_first_touch_source(api, db, bot_token):
    h = {**APP, "X-Telegram-Init-Data": init_data(tg_id=6006, start_param="site_kkal")}
    track(api, "app_open", {"anonymous_id": "web-2"}, headers=h)
    assert client_by(db, telegram_id=6006).source == "site_kkal"


def test_invalid_init_data_rejected(api, bot_token):
    h = {**APP, "X-Telegram-Init-Data": init_data().replace("Sardor", "Hacker")}
    r = api.post("/api/v1/track", headers=h, json={"event": "app_open", "user": {"anonymous_id": "x"}})
    assert r.status_code == 401 and "initData" in r.json()["detail"]


def test_app_without_init_data_still_cannot_claim_telegram_id(api, db, bot_token):
    track(api, "app_open", {"anonymous_id": "web-3", "telegram_id": 7007}, headers=APP)
    assert client_by(db, telegram_id=7007) is None


def test_identify_with_init_data(api, db, bot_token):
    h = {**APP, "X-Telegram-Init-Data": init_data(tg_id=8008)}
    r = api.post("/api/v1/identify", headers=h, json={"user": {"anonymous_id": "web-4"},
                                                     "traits": {"gender": "m"}})
    assert r.json()["ok"]
    c = client_by(db, telegram_id=8008)
    assert c.gender == "m" and c.first_name == "Sardor"


def test_forget_deletes_client_and_events(api, db):
    track(api, "bot_start", {"telegram_id": 4242}, headers=BOT)
    track(api, "workout_completed", {"telegram_id": 4242}, headers=BOT)
    assert api.post("/api/v1/forget", headers=APP, json={"user": {"telegram_id": 4242}}).status_code == 403
    r = api.post("/api/v1/forget", headers=BOT, json={"user": {"telegram_id": 4242}})
    assert r.json() == {"ok": True, "deleted": True}
    db.expire_all()
    assert client_by(db, telegram_id=4242) is None
    assert db.scalar(select(func.count()).select_from(m.Event)) == 0
    assert api.post("/api/v1/forget", headers=BOT, json={"user": {"telegram_id": 4242}}).json()["deleted"] is False
