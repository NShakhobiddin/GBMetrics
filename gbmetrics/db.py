"""Ma'lumotlar bazasi ulanishi (SQLite yoki PostgreSQL)."""
from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import contextmanager

from fastapi import Request
from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from .config import get_settings


class Base(DeclarativeBase):
    pass


_engine: Engine | None = None
_SessionLocal: sessionmaker[Session] | None = None


def init_engine(url: str | None = None) -> Engine:
    """Engine'ni yaratadi (testlarda boshqa URL berish mumkin)."""
    global _engine, _SessionLocal
    url = url or get_settings().database_url
    kwargs: dict = {
        "pool_pre_ping": True,
        # Kirill/o'zbekcha matnlar JSON ichida qidirilishi uchun
        "json_serializer": lambda obj: json.dumps(obj, ensure_ascii=False, default=str),
    }
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False, "timeout": 15}
    _engine = create_engine(url, **kwargs)
    if url.startswith("sqlite"):
        # Bir vaqtda kelgan so'rovlar (bot, Mini App) "database is locked" bermasligi uchun yozuvchi sessiyalar
        # tranzaksiyani BEGIN IMMEDIATE bilan boshlaydi (_writer), band bo'lsa 15 soniyagacha kutadi.
        # Ko'p yuklama uchun PostgreSQL tavsiya etiladi.

        @event.listens_for(_engine, "connect")
        def _sqlite_pragmas(dbapi_conn, _):  # pragma: no cover - oddiy sozlama
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA journal_mode=WAL")
            cur.execute("PRAGMA foreign_keys=ON")
            cur.execute("PRAGMA busy_timeout=15000")
            cur.close()

    _SessionLocal = sessionmaker(bind=_engine, expire_on_commit=False)
    return _engine


def get_engine() -> Engine:
    if _engine is None:
        init_engine()
    assert _engine is not None
    return _engine


def create_all() -> None:
    from . import models  # noqa: F401  (jadvallarni ro'yxatdan o'tkazish)

    Base.metadata.create_all(get_engine())


def new_session() -> Session:
    if _SessionLocal is None:
        init_engine()
    assert _SessionLocal is not None
    return _SessionLocal()


def _writer(db: Session) -> Session:
    """SQLite'da shu sessiya tranzaksiyasini BEGIN IMMEDIATE bilan boshlaydi (o'qib-keyin-yozishda to'qnashuv bo'lmasin)."""
    if db.get_bind().dialect.name == "sqlite":
        # pysqlite o'zi BEGIN qilmaydi (tranzaksiya allaqachon ochiq) — yozish qulfi darhol olinadi
        db.connection().exec_driver_sql("BEGIN IMMEDIATE")
    return db


def get_db(request: Request) -> Iterator[Session]:
    """FastAPI dependency: GET — o'qish sessiyasi, boshqa so'rovlar — yozish sessiyasi."""
    db = new_session()
    try:
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            _writer(db)
        yield db
    finally:
        db.close()


@contextmanager
def session_scope(write: bool = True) -> Iterator[Session]:
    db = new_session()
    if write:
        _writer(db)
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
