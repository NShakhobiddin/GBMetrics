"""Telegram Mini App (WebApp) `initData` imzosini tekshirish.

Mini App ochilganda Telegram unga `window.Telegram.WebApp.initData` beradi: foydalanuvchi
ma'lumoti va bot tokeni bilan qilingan imzo (hash). Imzo to'g'ri bo'lsa, `user.id` ni
soxtalashtirib bo'lmaydi — shuning uchun ilova (ochiq kalit) ham Telegram ID'ni ishonchli
bog'lay oladi va Mini App + bot avtomatik bitta mijozga birlashadi.

Algoritm: https://core.telegram.org/bots/webapps#validating-data-received-via-the-mini-app
"""
from __future__ import annotations

import hashlib
import hmac
import json
import time
from dataclasses import dataclass
from urllib.parse import parse_qsl


@dataclass
class WebAppData:
    telegram_id: int
    username: str | None
    first_name: str | None
    last_name: str | None
    language: str | None
    start_param: str | None
    auth_date: int


class InitDataError(ValueError):
    pass


def _sign(bot_token: str, data_check_string: str) -> str:
    secret = hmac.new(b"WebAppData", bot_token.encode(), hashlib.sha256).digest()
    return hmac.new(secret, data_check_string.encode(), hashlib.sha256).hexdigest()


def sign_init_data(fields: dict[str, str], bot_token: str) -> str:
    """Testlar va lokal sinov uchun: maydonlardan imzolangan initData qatorini yasaydi."""
    from urllib.parse import urlencode

    dcs = "\n".join(f"{k}={v}" for k, v in sorted(fields.items()))
    return urlencode({**fields, "hash": _sign(bot_token, dcs)})


def verify_init_data(init_data: str, bot_token: str, max_age_seconds: int = 24 * 3600) -> WebAppData:
    if not bot_token:
        raise InitDataError("GBM_TELEGRAM_BOT_TOKEN sozlanmagan — Mini App imzosini tekshirib bo'lmaydi")
    if not init_data or len(init_data) > 8192:
        raise InitDataError("initData bo'sh yoki juda uzun")
    pairs = dict(parse_qsl(init_data, keep_blank_values=True, strict_parsing=False))
    received = pairs.pop("hash", "")
    if not received:
        raise InitDataError("initData ichida hash yo'q")
    dcs = "\n".join(f"{k}={v}" for k, v in sorted(pairs.items()))
    if not hmac.compare_digest(_sign(bot_token, dcs), received):
        raise InitDataError("initData imzosi noto'g'ri")
    try:
        auth_date = int(pairs.get("auth_date", "0"))
    except ValueError as exc:
        raise InitDataError("auth_date noto'g'ri") from exc
    if max_age_seconds and time.time() - auth_date > max_age_seconds:
        raise InitDataError("initData eskirgan — Mini App'ni qayta oching")
    try:
        user = json.loads(pairs.get("user", "{}"))
        tg_id = int(user["id"])
    except (ValueError, KeyError, TypeError) as exc:
        raise InitDataError("initData ichida foydalanuvchi yo'q") from exc
    return WebAppData(
        telegram_id=tg_id,
        username=user.get("username"),
        first_name=user.get("first_name"),
        last_name=user.get("last_name"),
        language=user.get("language_code"),
        start_param=pairs.get("start_param") or None,
        auth_date=auth_date,
    )


def source_from_start_param(param: str | None) -> str | None:
    """`src_instagram` -> `instagram`; `site_hero` (gymbos.uz tugmalari) -> `site_hero`; `f_KOD` -> `dost_taklifi`."""
    if not param:
        return None
    if param.startswith("src_"):
        return param[4:][:100] or None
    if param.startswith("site_"):
        return param[:100]
    if param.startswith("f_"):  # do'st taklifi havolasi (t.me/bot?startapp=f_KOD)
        return "dost_taklifi"
    return None
