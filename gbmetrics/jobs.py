"""Davriy vazifalar: bosqichlarni yangilash va tavsiyalar yaratish.

Qo'lda yoki cron orqali ishga tushirish:  python -m gbmetrics.jobs
"""
from __future__ import annotations

import asyncio
import logging

from sqlalchemy.orm import Session

from .config import get_settings
from .db import create_all, session_scope
from .recommendations import generate
from .scoring import refresh_all

log = logging.getLogger("gbmetrics.jobs")


def run_all(db: Session) -> dict:
    refreshed = refresh_all(db)
    result = generate(db)
    db.commit()
    return {"refreshed": refreshed, **result}


def run_once() -> dict:
    with session_scope() as db:
        return run_all(db)


async def scheduler_loop() -> None:
    minutes = get_settings().scheduler_minutes
    if minutes <= 0:
        return
    while True:
        try:
            result = await asyncio.to_thread(run_once)
            log.info("rejalashtirilgan ish: %s", result)
        except Exception:  # pragma: no cover
            log.exception("rejalashtirilgan ishda xato")
        await asyncio.sleep(minutes * 60)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    create_all()
    print(run_once())
