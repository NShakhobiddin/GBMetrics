"""SDK'lar: aiogram middleware (aiogram o'rnatilgan bo'lsa) va backend Python klienti."""
import asyncio
import json
from datetime import datetime, timezone

import httpx
import pytest


def test_python_client_builds_requests(monkeypatch):
    import gbmetrics_client

    sent = []

    class Resp:
        def __init__(self, body):
            self.body = body

        def read(self):
            return json.dumps(self.body).encode()

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def fake_urlopen(req, timeout):
        sent.append((req.get_method(), req.full_url, req.headers, json.loads(req.data) if req.data else None))
        return Resp({"ok": True, "url": "https://t.me/x?start=link_abc"})

    monkeypatch.setattr(gbmetrics_client.urllib.request, "urlopen", fake_urlopen)
    gb = gbmetrics_client.GBMetricsClient("http://gbm/", "sk_backend")
    gb.track("checkin", external_id=5, properties={"branch": "A"}, event_id="c-1")
    assert gb.link_url(external_id=5) == "https://t.me/x?start=link_abc"
    gb.profile(telegram_id=7)
    method, url, headers, body = sent[0]
    assert (method, url) == ("POST", "http://gbm/api/v1/track")
    assert headers["X-api-key"] == "sk_backend"
    assert body["user"] == {"external_id": "5"} and body["event_id"] == "c-1"
    assert sent[2][1] == "http://gbm/api/v1/profile?telegram_id=7"


aiogram = pytest.importorskip("aiogram")


def _update(**kw):
    from aiogram.types import Update

    return Update.model_validate({"update_id": kw.pop("update_id", 1), **kw})


def _msg(text=None, **extra):
    m = {"message_id": 1, "date": int(datetime(2026, 11, 30, tzinfo=timezone.utc).timestamp()),
         "chat": {"id": 5, "type": "private"},
         "from": {"id": 5, "is_bot": False, "first_name": "Ali", "username": "ali"}}
    if text is not None:
        m["text"] = text
    m.update(extra)
    return m


def test_aiogram_middleware_events():
    from aiogram_middleware import GBMetricsMiddleware

    mw = GBMetricsMiddleware("http://gbm", "k", reply_buttons={"💪 Narxlar"})
    ev = lambda u: mw.events_from_update(u, bot_id=9)  # noqa: E731

    e = ev(_update(message=_msg("/start src_instagram")))[0]
    assert e["event"] == "bot_start" and e["properties"] == {"start_param": "src_instagram"}
    assert e["user"] == {"telegram_id": 5, "telegram_username": "ali"} and e["event_id"] == "tg:9:1"
    assert e["traits"]["first_name"] == "Ali"

    assert ev(_update(message=_msg("/help@gymbos_bot")))[0]["properties"] == {"command": "/help"}
    assert ev(_update(message=_msg("💪 Narxlar")))[0]["properties"] == {"button": "💪 Narxlar", "type": "reply"}
    assert ev(_update(message=_msg("salom")))[0]["properties"] == {"kind": "text", "length": 5}

    own = _msg(contact={"phone_number": "+998901112233", "first_name": "Ali", "user_id": 5})
    e = ev(_update(message=own))[0]
    assert e["event"] == "bot_contact_shared" and e["user"]["phone"] == "+998901112233"
    foreign = _msg(contact={"phone_number": "+998909999999", "first_name": "X", "user_id": 77})
    e = ev(_update(message=foreign))[0]
    assert e["event"] == "bot_message" and "phone" not in e["user"]

    cq = {"id": "1", "from": {"id": 5, "is_bot": False, "first_name": "Ali"}, "chat_instance": "c", "data": "buy:42"}
    assert ev(_update(callback_query=cq))[0]["properties"] == {"button": "buy", "type": "inline"}

    member = {"chat": {"id": 5, "type": "private"}, "from": {"id": 5, "is_bot": False, "first_name": "Ali"},
              "date": 1700000000,
              "old_chat_member": {"status": "member", "user": {"id": 9, "is_bot": True, "first_name": "B"}},
              "new_chat_member": {"status": "kicked", "until_date": 0,
                                  "user": {"id": 9, "is_bot": True, "first_name": "B"}}}
    assert ev(_update(my_chat_member=member))[0]["event"] == "bot_blocked"

    group = _msg("salom")
    group["chat"] = {"id": -100, "type": "group"}
    assert ev(_update(message=group)) == []


def test_aiogram_middleware_sends_batches(api):
    """Middleware -> haqiqiy GBMetrics API (TestClient orqali)."""
    from aiogram_middleware import GBMetricsMiddleware

    class Bridge(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request):
            r = api.request(request.method, str(request.url.path), content=request.content,
                            headers=dict(request.headers))
            return httpx.Response(r.status_code, content=r.content, headers=r.headers)

    async def run():
        mw = GBMetricsMiddleware("http://testserver", "sk_bot_test", reply_buttons={"💪 Narxlar"},
                                 transport=Bridge(), flush_interval=0.01)

        async def handler(event, data):
            return "ok"

        class FakeBot:
            id = 9

        assert await mw(handler, _update(update_id=1, message=_msg("/start src_tg")), {"bot": FakeBot()}) == "ok"
        await mw(handler, _update(update_id=2, message=_msg("💪 Narxlar")), {"bot": FakeBot()})
        await mw(handler, _update(update_id=2, message=_msg("💪 Narxlar")), {"bot": FakeBot()})  # dublikat
        await mw.track(5, "class_booked", {"class": "Yoga"})
        await mw.close()
        return await_profile()

    def await_profile():
        return api.get("/api/v1/profile", params={"telegram_id": 5}, headers={"X-Api-Key": "sk_bot_test"}).json()

    profile = asyncio.run(run())
    assert profile["name"] == "Ali"
    from gbmetrics.db import new_session
    from gbmetrics import models as m
    from sqlalchemy import select

    with new_session() as db:
        names = sorted(db.scalars(select(m.Event.name)))
    assert names == ["bot_button", "bot_start", "class_booked"]
