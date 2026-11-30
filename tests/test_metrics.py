from datetime import datetime, time, timedelta

import pytest

from gbmetrics import ingest, metrics, reports
from gbmetrics.config import get_settings
from gbmetrics.schemas import EventIn, UserRef
from gbmetrics.timeutil import local_today

TODAY = local_today()


def at(days_ago: int, hour: int = 10, minute: int = 0) -> datetime:
    return datetime.combine(TODAY - timedelta(days=days_ago), time(hour, minute), get_settings().tz)


def send(db, channel, event, user, ts, props=None, traits=None):
    ingest.process_event(db, EventIn(event=event, user=UserRef(**user), timestamp=ts,
                                     properties=props or {}, traits=traits or {}), channel)


@pytest.fixture
def data(db):
    """3 mijoz: A (bot->app->sinov->abonement), B (bot->app), C (faqat bot)."""
    send(db, "bot", "bot_start", {"telegram_id": 1}, at(10), {"start_param": "src_instagram"})
    send(db, "bot", "bot_button", {"telegram_id": 1}, at(10, 10, 1), {"button": "Narxlar", "type": "reply"})
    send(db, "bot", "bot_contact_shared", {"telegram_id": 1, "phone": "+998900000001"}, at(10, 10, 2))
    send(db, "app", "signup", {"external_id": "A"}, at(9))
    ingest.identify(db, UserRef(external_id="A", phone="+998900000001"), {}, "backend")
    send(db, "backend", "trial_visit", {"external_id": "A"}, at(8, 19))
    send(db, "backend", "membership_purchased", {"external_id": "A"}, at(7, 19),
         {"plan": "Standart", "price": 300000, "duration_days": 30})
    for d in (6, 4, 2, 0):
        send(db, "backend", "checkin", {"external_id": "A"}, at(d, 19))

    send(db, "bot", "bot_start", {"telegram_id": 2}, at(5), {"start_param": "src_google"})
    send(db, "bot", "bot_button", {"telegram_id": 2}, at(5, 10, 1), {"button": "Narxlar", "type": "reply"})
    send(db, "bot", "bot_button", {"telegram_id": 2}, at(5, 10, 2), {"button": "Manzil", "type": "reply"})
    send(db, "bot", "bot_contact_shared", {"telegram_id": 2, "phone": "+998900000002"}, at(5, 10, 3))
    send(db, "app", "signup", {"external_id": "B"}, at(4))
    ingest.identify(db, UserRef(external_id="B", phone="+998900000002"), {}, "backend")
    send(db, "app", "button_click", {"external_id": "B"}, at(4, 10, 5), {"button": "Sotib olish", "screen": "Narxlar"})

    send(db, "bot", "bot_start", {"telegram_id": 3}, at(0), {"start_param": "src_instagram"})
    db.commit()
    return db


def test_engagement(data):
    e = metrics.engagement(data, TODAY)
    assert e["dau"] == 2  # A (checkin) va C (bot_start)
    assert e["mau"] == 3


def test_activity_series_split_by_channel(data):
    s = metrics.active_series(data, TODAY - timedelta(days=10), TODAY)
    i = s["labels"].index((TODAY - timedelta(days=5)).isoformat())
    assert s["bot"][i] == 1 and s["app"][i] == 0


def test_funnel(data):
    f = metrics.funnel(data, metrics.DEFAULT_FUNNEL, TODAY - timedelta(days=29), TODAY)
    assert [x["count"] for x in f] == [3, 2, 1, 1]
    assert f[1]["pct"] == pytest.approx(66.7)
    assert f[2]["step_pct"] == 50.0


def test_funnel_respects_order(data):
    # signup -> bot_start: hech kim signupdan KEYIN bot_start qilmagan
    f = metrics.funnel(data, ["signup", "bot_start"], TODAY - timedelta(days=29), TODAY)
    assert f[1]["count"] == 0


def test_revenue_and_mrr(data):
    r = metrics.revenue(data, TODAY - timedelta(days=29), TODAY, TODAY)
    assert r["total"] == 300000
    assert r["payers"] == 1
    assert r["active_members"] == 1
    assert r["mrr"] == pytest.approx(300000)


def test_visits_and_heatmap(data):
    v = metrics.visits(data, TODAY - timedelta(days=29), TODAY)
    assert v["total"] == 5  # sinov + 4 check-in
    assert v["peak_hour"] == 19
    assert sum(sum(r) for r in v["heatmap"]) == 5


def test_sources(data):
    rows = {r["source"]: r for r in metrics.sources(data, TODAY - timedelta(days=29), TODAY)}
    assert rows["instagram"]["clients"] == 2 and rows["instagram"]["members"] == 1
    assert rows["google"]["clients"] == 1


def test_retention_week0_is_full(data):
    rows = metrics.retention(data, TODAY, weeks=3)
    assert all(r["cells"][0] == 100 for r in rows if r["size"])


def test_bot_stats(data):
    b = metrics.bot_stats(data, TODAY - timedelta(days=29), TODAY)
    assert b["users"] == 3 and b["linked"] == 2
    assert dict(b["top_commands"])["Narxlar"] == 2


def test_buttons_report(data):
    rows = reports.buttons(data, TODAY - timedelta(days=29), TODAY)
    by = {(r["channel"], r["button"]): r for r in rows}
    assert by[("bot", "Narxlar")]["count"] == 2 and by[("bot", "Narxlar")]["users"] == 2
    assert by[("app", "Sotib olish")]["screen"] == "Narxlar"
    assert sum(r["count"] for r in rows) == 4


def test_event_summary(data):
    rows = {r["name"]: r for r in reports.event_summary(data, TODAY - timedelta(days=29), TODAY)}
    assert rows["checkin"]["count"] == 4 and rows["checkin"]["users"] == 1
    assert rows["bot_start"]["users"] == 3


def test_event_detail_paths(data):
    d = reports.event_detail(data, "bot_button", TODAY - timedelta(days=29), TODAY)
    assert d["total"] == 3
    before = {x["name"]: x["count"] for x in d["before"]}
    after = {x["name"]: x["count"] for x in d["after"]}
    assert before["bot_start"] == 3
    assert after["bot_contact_shared"] == 3
    keys = {p["key"] for p in d["properties"]}
    assert {"button", "type"} <= keys


def test_activity_log_filters_and_search(data):
    log = reports.activity_log(data, reports.LogFilter(name="checkin"))
    assert log["total"] == 4
    log = reports.activity_log(data, reports.LogFilter(q="Manzil"))
    assert log["total"] == 1
    log = reports.activity_log(data, reports.LogFilter(channel="bot"), per_page=2)
    assert log["pages"] == 4  # 7 bot eventi + 1 link bo'lmagan


def test_csv_export(data):
    out = "".join(reports.export_csv(data, reports.LogFilter(name="checkin")))
    lines = out.strip().splitlines()
    assert lines[0].lstrip("﻿").startswith("vaqt,event")
    assert len(lines) == 5


def test_churn(db):
    # Abonement 40 kun oldin tugagan va yangilanmagan
    send(db, "backend", "membership_purchased", {"external_id": "X"}, at(70),
         {"plan": "Standart", "price": 1, "duration_days": 30})
    # Yangilagan mijoz
    send(db, "backend", "membership_purchased", {"external_id": "Y"}, at(70),
         {"plan": "Standart", "price": 1, "duration_days": 30})
    send(db, "backend", "membership_purchased", {"external_id": "Y"}, at(41),
         {"plan": "Standart", "price": 1, "duration_days": 30})
    db.commit()
    c = metrics.membership_churn(db, TODAY - timedelta(days=60), TODAY - timedelta(days=30), TODAY)
    assert c["ended"] == 2 and c["renewed"] == 1 and c["churned"] == 1 and c["rate"] == 50.0
