"""Himoya: API kalitlari (ilova/bot/backend) va admin sessiyasi (dashboard)."""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import time

from fastapi import Header, HTTPException, Request, status

from .config import get_settings

SESSION_COOKIE = "gbm_session"
SESSION_TTL = 7 * 24 * 3600


def channel_for_key(api_key: str | None) -> str | None:
    if not api_key:
        return None
    for key, channel in get_settings().api_keys.items():
        if secrets.compare_digest(key, api_key):
            return channel
    return None


def require_api_key(
    x_api_key: str | None = Header(None, alias="X-Api-Key"),
    authorization: str | None = Header(None),
) -> str:
    """Event yuboruvchi uchun: kalit qaysi kanalga tegishli ekanini qaytaradi."""
    key = x_api_key
    if not key and authorization and authorization.lower().startswith("bearer "):
        key = authorization[7:].strip()
    channel = channel_for_key(key)
    if channel is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "API kalit noto'g'ri yoki berilmagan")
    return channel


def require_server_key(channel: str) -> str:
    if channel == "app":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Bu amal faqat server kaliti (backend/bot) bilan")
    return channel


# --- Admin sessiyasi ---------------------------------------------------------

def _sign(payload: str) -> str:
    key = get_settings().secret_key.encode()
    return hmac.new(key, payload.encode(), hashlib.sha256).hexdigest()


def make_session(username: str) -> str:
    payload = f"{username}|{int(time.time()) + SESSION_TTL}"
    raw = f"{payload}|{_sign(payload)}"
    return base64.urlsafe_b64encode(raw.encode()).decode()


def read_session(cookie: str | None) -> str | None:
    if not cookie:
        return None
    try:
        raw = base64.urlsafe_b64decode(cookie.encode()).decode()
        username, expires, sig = raw.rsplit("|", 2)
    except Exception:
        return None
    if not hmac.compare_digest(sig, _sign(f"{username}|{expires}")):
        return None
    if int(expires) < time.time():
        return None
    return username


def check_password(username: str, password: str) -> bool:
    s = get_settings()
    return secrets.compare_digest(username, s.admin_user) and secrets.compare_digest(
        password, s.admin_password
    )


def current_admin(request: Request) -> str | None:
    user = read_session(request.cookies.get(SESSION_COOKIE))
    if user:
        return user
    token = get_settings().admin_token
    auth = request.headers.get("authorization", "")
    if token and auth.lower().startswith("bearer ") and secrets.compare_digest(auth[7:].strip(), token):
        return "api"
    return None


def require_admin(request: Request) -> str:
    user = current_admin(request)
    if not user:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Admin sifatida kiring")
    return user


class LoginRequired(Exception):
    """Dashboard sahifalarida login sahifasiga yo'naltirish uchun."""


def require_admin_page(request: Request) -> str:
    user = current_admin(request)
    if not user:
        raise LoginRequired()
    return user
