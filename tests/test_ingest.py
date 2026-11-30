from datetime import timedelta

from sqlalchemy import func, select

from conftest import APP, BACKEND, BOT, client_by, track
from gbmetrics import models as m
from gbmetrics.identity import normalize_phone
from gbmetrics.timeutil import local_today


def test_requires_api_key(api):
    r = api.post("/api/v1/track", json={"event": "app_open", "user": {"anonymous_id": "x"}})
    assert r.status_code == 401
    r = api.post("/api/v1/track", json={"event": "app_open", "user": {"anonymous_id": "x"}},
                 headers={"X-Api-Key": "wrong"})
    assert r.status_code == 401


def test_validation(api):
    r = api.post("/api/v1/track", json={"event": "Bad Name", "user": {"anonymous_id": "x"}}, headers=APP)
    assert r.status_code == 422
    r = api.post("/api/v1/track", json={"event": "app_open", "user": {}}, headers=APP)
    assert r.status_code == 422


def test_phone_normalization():
    assert normalize_phone("90 123-45-67") == "+998901234567"
    assert normalize_phone("+998 (90) 123 45 67") == "+998901234567"
    assert normalize_phone("123") is None


def test_duplicate_event_id_is_ignored(api, db):
    body = {"event_id": "pay-1", "properties": {"plan": "Standart", "price": 300000, "duration_days": 30}}
    track(api, "membership_purchased", {"external_id": "u1"}, **body)
    res = track(api, "membership_purchased", {"external_id": "u1"}, **body)
    assert res["duplicate"] is True
    c = client_by(db, external_id="u1")
    assert len(c.memberships) == 1
    assert c.revenue_total == 300000


def test_batch_reports_counts(api):
    events = [
        {"event": "app_open", "user": {"anonymous_id": "d1"}, "event_id": "e1"},
        {"event": "screen_view", "user": {"anonymous_id": "d1"}, "properties": {"screen": "Narxlar"}},
        {"event": "app_open", "user": {"anonymous_id": "d1"}, "event_id": "e1"},
    ]
    r = api.post("/api/v1/batch", json={"events": events}, headers=APP)
    assert r.json() == {"ok": True, "accepted": 2, "duplicates": 1, "errors": []}


def test_anonymous_events_attach_after_signup(api, db):
    track(api, "app_open", {"anonymous_id": "dev-1"}, headers=APP, properties={"utm_source": "instagram"})
    track(api, "screen_view", {"anonymous_id": "dev-1"}, headers=APP, properties={"screen": "Narxlar"})
    res = track(api, "signup", {"anonymous_id": "dev-1", "external_id": "42"}, headers=APP)
    c = client_by(db, external_id="42")
    assert res["client_id"] == c.id
    n = db.scalar(select(func.count()).where(m.Event.client_id == c.id))
    assert n == 3
    assert c.source == "instagram"
    # Keyingi anonim event ham shu mijozga tushadi
    res = track(api, "app_open", {"anonymous_id": "dev-1"}, headers=APP)
    assert res["client_id"] == c.id


def test_bot_start_source_and_traits(api, db):
    track(api, "bot_start", {"telegram_id": 555, "telegram_username": "@ali"}, headers=BOT,
          properties={"start_param": "src_instagram_dek"}, traits={"first_name": "Ali"})
    c = client_by(db, telegram_id=555)
    assert c.source == "instagram_dek"
    assert c.first_name == "Ali"
    assert c.telegram_username == "ali"
    # Birinchi manba saqlanadi
    track(api, "bot_start", {"telegram_id": 555}, headers=BOT, properties={"start_param": "src_google"})
    assert client_by(db, telegram_id=555).source == "instagram_dek"


def test_link_token_merges_bot_and_app_profiles(api, db):
    track(api, "bot_start", {"telegram_id": 777}, headers=BOT, properties={"start_param": "src_olx"})
    track(api, "bot_button", {"telegram_id": 777}, headers=BOT, properties={"button": "Narxlar"})
    track(api, "signup", {"external_id": "u77"}, headers=APP)
    assert db.scalar(select(func.count()).select_from(m.Client)) == 2

    r = api.post("/api/v1/link-token", json={"external_id": "u77"}, headers=APP)
    assert r.status_code == 403  # ochiq kalit bilan mumkin emas
    r = api.post("/api/v1/link-token", json={"external_id": "u77"}, headers=BACKEND)
    data = r.json()
    assert data["url"].startswith("https://t.me/gymbos_test_bot?start=link_")

    track(api, "bot_start", {"telegram_id": 777}, headers=BOT, properties={"start_param": data["start_param"]})
    db.expire_all()
    clients = db.scalars(select(m.Client)).all()
    assert len(clients) == 1
    c = clients[0]
    assert (c.external_id, c.telegram_id, c.source) == ("u77", 777, "olx")
    assert db.scalar(select(func.count()).where(m.Event.client_id == c.id)) == 4
    assert db.scalar(select(func.count()).where(m.Event.actor != f"c:{c.id}")) == 0

    # Token ikkinchi marta ishlamaydi
    track(api, "bot_start", {"telegram_id": 888}, headers=BOT, properties={"start_param": data["start_param"]})
    assert client_by(db, telegram_id=888).external_id is None


def test_phone_merges_bot_contact_with_backend_identify(api, db):
    track(api, "bot_contact_shared", {"telegram_id": 901, "phone": "+998 90 111 22 33"}, headers=BOT)
    track(api, "signup", {"external_id": "u901"}, headers=APP)
    r = api.post("/api/v1/identify", json={"user": {"external_id": "u901", "phone": "901112233"}}, headers=BACKEND)
    assert r.json()["ok"]
    db.expire_all()
    assert db.scalar(select(func.count()).select_from(m.Client)) == 1
    c = client_by(db, external_id="u901")
    assert c.telegram_id == 901 and c.phone == "+998901112233"


def test_public_app_key_cannot_link_telegram_or_phone(api, db):
    track(api, "bot_start", {"telegram_id": 1001}, headers=BOT)
    # Hujumchi ilova kaliti bilan begona Telegram'ni o'z akkauntiga ulamoqchi
    track(api, "signup", {"external_id": "attacker", "telegram_id": 1001, "phone": "+998901234567"}, headers=APP)
    attacker = client_by(db, external_id="attacker")
    assert attacker.telegram_id is None and attacker.phone is None
    assert client_by(db, telegram_id=1001).external_id is None


def test_revenue_from_app_is_not_trusted(api, db):
    track(api, "membership_purchased", {"external_id": "u5"}, headers=APP, properties={"plan": "VIP", "price": 999})
    c = client_by(db, external_id="u5")
    assert c.revenue_total == 0 and c.memberships == []
    assert db.scalar(select(m.Event.revenue).where(m.Event.client_id == c.id)) is None


def test_membership_extension_and_stage(api, db):
    p = {"plan": "Standart", "price": 300000, "duration_days": 30}
    track(api, "membership_purchased", {"external_id": "u9"}, properties=p)
    track(api, "membership_purchased", {"external_id": "u9"}, properties=p)
    c = client_by(db, external_id="u9")
    first, second = sorted(c.memberships, key=lambda x: x.start_date)
    assert first.end_date - first.start_date == timedelta(days=29)
    assert second.start_date == first.end_date + timedelta(days=1)
    assert c.stage == "active"
    track(api, "checkin", {"external_id": "u9"}, properties={"branch": "Chilonzor"})
    c = client_by(db, external_id="u9")
    assert c.visits_total == 1 and c.branch == "Chilonzor" and c.last_visit_at is not None


def test_membership_api_and_profile(api):
    r = api.post("/api/v1/memberships", headers=BACKEND, json={
        "user": {"external_id": "u10"}, "plan": "3 oylik", "price": 800000, "duration_days": 90})
    assert r.status_code == 200
    r = api.get("/api/v1/profile", params={"external_id": "u10"}, headers=BOT)
    data = r.json()
    assert data["membership"]["plan"] == "3 oylik"
    assert data["membership"]["days_left"] == 89
    assert data["membership"]["end_date"] == (local_today() + timedelta(days=89)).isoformat()
    assert api.get("/api/v1/profile", params={"external_id": "nope"}, headers=BOT).status_code == 404
    assert api.get("/api/v1/profile", params={"external_id": "u10"}, headers=APP).status_code == 403


def test_bot_blocked_flag(api, db):
    track(api, "bot_start", {"telegram_id": 31}, headers=BOT)
    track(api, "bot_blocked", {"telegram_id": 31}, headers=BOT)
    assert client_by(db, telegram_id=31).telegram_blocked is True
    track(api, "bot_unblocked", {"telegram_id": 31}, headers=BOT)
    assert client_by(db, telegram_id=31).telegram_blocked is False
