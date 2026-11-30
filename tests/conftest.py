import os
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "sdk" / "telegram"))
sys.path.insert(0, str(ROOT / "sdk" / "python"))

_tmp = tempfile.mkdtemp(prefix="gbm-test-")
os.environ.update({
    "GBM_ENV_FILE": os.path.join(_tmp, "none.env"),
    # PostgreSQL bilan sinash: GBM_TEST_DATABASE_URL=postgresql+psycopg://... pytest
    "GBM_DATABASE_URL": os.environ.get("GBM_TEST_DATABASE_URL", f"sqlite:///{_tmp}/test.db"),
    "GBM_API_KEYS": "app:pk_test,bot:sk_bot_test,backend:sk_backend_test",
    "GBM_ADMIN_USER": "admin",
    "GBM_ADMIN_PASSWORD": "secret",
    "GBM_ADMIN_TOKEN": "admintoken",
    "GBM_SECRET_KEY": "test-secret",
    "GBM_SCHEDULER_MINUTES": "0",
    "GBM_TELEGRAM_BOT_TOKEN": "",
    "GBM_TELEGRAM_BOT_USERNAME": "gymbos_test_bot",
    "GBM_TIMEZONE": "Asia/Tashkent",
})

from fastapi.testclient import TestClient  # noqa: E402

from gbmetrics import models as m  # noqa: E402
from gbmetrics.config import get_settings  # noqa: E402
from gbmetrics.db import Base, create_all, get_engine, new_session  # noqa: E402
from gbmetrics.main import create_app  # noqa: E402

APP = {"X-Api-Key": "pk_test"}
BOT = {"X-Api-Key": "sk_bot_test"}
BACKEND = {"X-Api-Key": "sk_backend_test"}


@pytest.fixture(autouse=True)
def clean_db():
    create_all()
    engine = get_engine()
    with engine.begin() as conn:
        for table in reversed(Base.metadata.sorted_tables):
            conn.execute(table.delete())
    yield


@pytest.fixture
def settings():
    s = get_settings()
    original = dict(s.__dict__)
    yield s
    s.__dict__.update(original)


@pytest.fixture
def api():
    with TestClient(create_app(start_scheduler=False)) as c:
        yield c


@pytest.fixture
def admin(api):
    r = api.post("/login", data={"username": "admin", "password": "secret", "next": "/"}, follow_redirects=False)
    assert r.status_code == 303
    return api


@pytest.fixture
def db():
    s = new_session()
    yield s
    s.close()


def track(api, event, user, headers=BACKEND, **kw):
    body = {"event": event, "user": user, **kw}
    r = api.post("/api/v1/track", json=body, headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def client_by(db, **kw) -> m.Client:
    from sqlalchemy import select

    col, val = next(iter(kw.items()))
    db.expire_all()
    return db.scalar(select(m.Client).where(getattr(m.Client, col) == val))
