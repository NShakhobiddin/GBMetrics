from sqlalchemy import select

from conftest import BACKEND, BOT, client_by, track
from gbmetrics import models as m

PAGES = ["/", "/reports", "/reports/buttons", "/reports/event/bot_button", "/activity", "/clients",
         "/recommendations", "/campaigns", "/campaigns?preset=at_risk", "/tasks", "/integration"]


def seed(api):
    track(api, "bot_start", {"telegram_id": 10}, headers=BOT, properties={"start_param": "src_instagram"},
          traits={"first_name": "Aziz"})
    track(api, "bot_button", {"telegram_id": 10}, headers=BOT, properties={"button": "💪 Narxlar", "type": "reply"})
    track(api, "membership_purchased", {"telegram_id": 10}, properties={"plan": "Standart", "price": 300000})
    track(api, "checkin", {"telegram_id": 10}, properties={"branch": "Chilonzor"})


def test_login_required(api):
    r = api.get("/", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("/login")
    assert api.get("/api/v1/admin/metrics/overview").status_code == 401


def test_wrong_password(api):
    r = api.post("/login", data={"username": "admin", "password": "nope"})
    assert r.status_code == 401


def test_open_redirect_blocked(api):
    r = api.post("/login", data={"username": "admin", "password": "secret", "next": "//evil.com"},
                 follow_redirects=False)
    assert r.headers["location"] == "/"


def test_tampered_session_rejected(api):
    api.cookies.set("gbm_session", "YWRtaW58OTk5OTk5OTk5OXxiYWQ=")
    assert api.get("/", follow_redirects=False).status_code == 303


def test_all_pages_render(admin):
    seed(admin)
    for path in PAGES:
        r = admin.get(path)
        assert r.status_code == 200, (path, r.text[:500])
    c_id = admin.get("/api/v1/admin/clients", headers={}).json()[0]["id"]
    assert admin.get(f"/clients/{c_id}").status_code == 200
    assert "Aziz" in admin.get("/clients").text
    assert "💪 Narxlar" in admin.get("/reports/buttons").text


def test_empty_pages_render(admin):
    for path in PAGES:
        assert admin.get(path).status_code == 200, path


def test_admin_token_api(api):
    seed(api)
    h = {"Authorization": "Bearer admintoken"}
    ov = api.get("/api/v1/admin/metrics/overview?days=7", headers=h).json()
    assert ov["revenue"]["total"] == 300000
    btn = api.get("/api/v1/admin/reports/buttons", headers=h).json()
    assert btn[0]["button"] == "💪 Narxlar"
    csv = api.get("/api/v1/admin/export/events.csv", headers=h)
    assert csv.status_code == 200 and "checkin" in csv.text
    assert api.post("/api/v1/admin/jobs/run", headers=h).json()["refreshed"] == 1


def test_client_actions(admin, db):
    seed(admin)
    c = client_by(db, telegram_id=10)
    admin.post(f"/clients/{c.id}/note", data={"text": "Qo'ng'iroq qildim"})
    admin.post(f"/clients/{c.id}/task", data={"title": "Qayta qo'ng'iroq", "due_date": "", "assignee": "Dilnoza"})
    admin.post(f"/clients/{c.id}/message", data={"text": "Salom, {name}!"})
    admin.post(f"/clients/{c.id}/edit", data={"first_name": "Aziz", "last_name": "Karimov", "phone": "901234567",
                                               "birth_date": "1995-05-01", "tags": "VIP, talaba", "manager": "Dilnoza"})
    admin.post(f"/clients/{c.id}/checkin")
    admin.post(f"/clients/{c.id}/membership", data={"plan": "Premium", "price": "500000", "duration_days": "30"})
    db.expire_all()
    c = client_by(db, telegram_id=10)
    assert c.phone == "+998901234567" and c.tag_list == ["talaba", "vip"] and c.last_name == "Karimov"
    assert c.visits_total == 2 and c.revenue_total == 800000
    assert db.scalar(select(m.Note.text)) == "Qo'ng'iroq qildim"
    assert db.scalar(select(m.Task.assignee)) == "Dilnoza"
    assert db.scalar(select(m.OutgoingMessage.text)) == "Salom, Aziz!"
    assert admin.get("/clients?tag=vip").text.count(f'/clients/{c.id}"') >= 1


def test_campaign_flow(admin, db):
    seed(admin)
    r = admin.post("/campaigns", data={"action": "create", "name": "Test", "message": "Salom {name}",
                                        "stages": ["active", "at_risk"], "goal_event": "checkin", "goal_days": "7"},
                   follow_redirects=False)
    assert r.status_code == 303
    cid = int(r.headers["location"].rsplit("/", 1)[1])
    assert admin.get(f"/campaigns/{cid}").status_code == 200
    admin.post(f"/campaigns/{cid}/send")
    db.expire_all()
    camp = db.get(m.Campaign, cid)
    assert camp.status == "sent" and camp.sent_count == 1


def test_recommendation_actions(admin, db):
    track(admin, "bot_start", {"telegram_id": 20}, headers=BOT)
    track(admin, "membership_purchased", {"telegram_id": 20}, properties={"plan": "S", "price": 1, "duration_days": 3})
    admin.post("/jobs/run")
    rec = db.scalar(select(m.Recommendation).where(m.Recommendation.kind == "expiring_membership"))
    assert rec is not None
    admin.post(f"/recommendations/{rec.id}/send", data={"text": "Uzaytiring!"})
    db.expire_all()
    assert db.get(m.Recommendation, rec.id).status == "sent"
    assert db.scalar(select(m.OutgoingMessage.source)) == "recommendation"


def test_identify_from_backend_with_token(api):
    r = api.post("/api/v1/identify", json={"user": {"external_id": "z", "phone": "+998911112233"},
                                           "traits": {"first_name": "Zarina", "tags": ["vip"]}}, headers=BACKEND)
    assert r.json()["ok"]
