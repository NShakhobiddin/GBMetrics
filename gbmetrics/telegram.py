"""Telegram Bot API orqali mijozlarga xabar yuborish.

Token berilmagan bo'lsa "dry-run" rejimi: xabar yuborilmaydi, faqat jurnalga yoziladi.
"""
from __future__ import annotations

import logging
import string
import time
from datetime import date

import httpx
from sqlalchemy.orm import Session

from . import models as m
from .config import get_settings
from .identity import actor_for
from .models import utcnow
from .scoring import active_membership
from .timeutil import fmt_date, local_date, local_today, to_local

log = logging.getLogger("gbmetrics.telegram")
API = "https://api.telegram.org"
_transport: httpx.BaseTransport | None = None  # testlar uchun almashtiriladi
SEND_INTERVAL = 1 / 25  # Telegram limiti ~30 xabar/soniya


def set_transport(transport: httpx.BaseTransport | None) -> None:
    global _transport
    _transport = transport


class _SafeDict(dict):
    def __missing__(self, key: str) -> str:
        return "{" + key + "}"


def template_vars(client: m.Client, today: date | None = None) -> dict:
    today = today or local_today()
    ms = active_membership(client, today)
    last = local_date(client.last_visit_at)
    return {
        "name": client.first_name or client.display_name,
        "first_name": client.first_name or "",
        "plan": (ms.plan if ms else client.plan) or "",
        "end_date": fmt_date(ms.end_date) if ms else "",
        "days_left": (ms.end_date - today).days if ms else "",
        "days_since_visit": (today - last).days if last else "",
        "visits": client.visits_total or 0,
    }


def render(text: str, client: m.Client) -> str:
    """Matndagi {name}, {plan}, {end_date}, {days_left}, {days_since_visit} ni to'ldiradi."""
    try:
        return string.Formatter().vformat(text, (), _SafeDict(template_vars(client)))
    except (ValueError, IndexError):
        return text


def send_raw(chat_id: int, text: str) -> tuple[str, str | None]:
    """(status, error) qaytaradi: sent | blocked | failed | dry_run."""
    s = get_settings()
    if not s.telegram_enabled:
        log.info("[dry-run] %s <- %s", chat_id, text[:80])
        return "dry_run", None
    url = f"{API}/bot{s.telegram_bot_token}/sendMessage"
    payload = {"chat_id": chat_id, "text": text[:4096], "disable_web_page_preview": True}
    with httpx.Client(timeout=15, transport=_transport) as http:
        for attempt in range(3):
            try:
                r = http.post(url, json=payload)
            except httpx.HTTPError as exc:
                if attempt == 2:
                    return "failed", f"tarmoq xatosi: {exc}"[:300]
                time.sleep(1)
                continue
            data = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
            if r.status_code == 200 and data.get("ok"):
                return "sent", None
            desc = str(data.get("description") or r.text)[:300]
            if r.status_code == 429:
                retry = int((data.get("parameters") or {}).get("retry_after", 1))
                time.sleep(min(retry, 10))
                continue
            if r.status_code == 403:  # bot bloklangan yoki foydalanuvchi o'chirilgan
                return "blocked", desc
            return "failed", desc
    return "failed", "limitdan oshdi (429)"


def send_to_client(
    db: Session, client: m.Client, text: str, *, source: str = "manual", ref_id: int | None = None
) -> m.OutgoingMessage:
    if not client.telegram_id:
        status, error = "failed", "Mijozda Telegram ulanmagan"
    elif client.telegram_blocked:
        status, error = "blocked", "Mijoz botni bloklagan"
    else:
        status, error = send_raw(client.telegram_id, render(text, client))
    if status == "blocked":
        client.telegram_blocked = True
    msg = m.OutgoingMessage(client_id=client.id, text=render(text, client), status=status,
                            error=error, source=source, ref_id=ref_id)
    db.add(msg)
    if status in ("sent", "dry_run"):
        now = utcnow()
        local = to_local(now)
        db.add(m.Event(
            name="crm_message_sent", channel="crm", client_id=client.id,
            actor=actor_for(client.id, None), properties={"source": source, "ref_id": ref_id},
            ts=now, day=local.date(), hour=local.hour, dow=local.weekday(),
        ))
    db.flush()
    return msg
