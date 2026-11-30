"""GBMetrics uchun aiogram 3 middleware: botdagi barcha harakatlarni avtomatik yuboradi.

Ulash (3 qator):

    from aiogram_middleware import GBMetricsMiddleware

    gb = GBMetricsMiddleware(
        base_url="https://metrics.gymbos.uz",
        api_key="sk_bot_...",                       # GBM_API_KEYS dagi bot:... kaliti
        reply_buttons={"💪 Narxlar", "📍 Manzil"},  # reply-klaviatura tugmalari matni
    )
    dp.update.outer_middleware(gb)
    dp.shutdown.register(gb.close)                  # to'xtashda navbatdagi eventlarni yuborib qo'yadi

Avtomatik yuboriladigan eventlar:
    /start [param]     -> bot_start {start_param}   (src_instagram — manba, link_XXXX — ilovaga ulash)
    /buyruq            -> bot_command {command}
    reply tugma matni  -> bot_button {button, type: "reply"}
    inline tugma       -> bot_button {button, type: "inline"}
    o'z kontaktini     -> bot_contact_shared  (telefon raqami profilga bog'lanadi)
    boshqa xabarlar    -> bot_message {kind, length}   (matnning o'zi yuborilmaydi)
    botni bloklash     -> bot_blocked / bot_unblocked

O'zingizning eventlaringiz uchun:  await gb.track(user_id, "class_booked", {"class": "Yoga"})
Mijoz holati uchun:                 await gb.profile(user_id)  -> {"membership": {...}, ...}

Bog'liqliklar: aiogram>=3, httpx
"""
from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable, Iterable
from datetime import datetime, timezone
from typing import Any

import httpx
from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, ChatMemberUpdated, Message, TelegramObject, Update, User

log = logging.getLogger("gbmetrics.bot")


def default_callback_label(data: str) -> str:
    """`buy:123` -> `buy` (ID'lar tugmalar hisobotini bo'lib yubormasligi uchun)."""
    return data.split(":", 1)[0][:80]


class GBMetricsMiddleware(BaseMiddleware):
    def __init__(
        self,
        base_url: str,
        api_key: str,
        *,
        reply_buttons: Iterable[str] = (),
        callback_label: Callable[[str], str] = default_callback_label,
        flush_interval: float = 2.0,
        batch_size: int = 100,
        max_queue: int = 10_000,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.reply_buttons = set(reply_buttons)
        self.callback_label = callback_label
        self.flush_interval = flush_interval
        self.batch_size = batch_size
        self.max_queue = max_queue
        self._buffer: list[dict] = []
        self._lock = asyncio.Lock()
        self._task: asyncio.Task | None = None
        self._http = httpx.AsyncClient(
            base_url=self.base_url, timeout=10, transport=transport,
            headers={"X-Api-Key": api_key, "Content-Type": "application/json"},
        )

    # --- aiogram middleware ---------------------------------------------------

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        try:
            if isinstance(event, Update):
                bot = data.get("bot")
                for ev in self.events_from_update(event, bot.id if bot else 0):
                    self._enqueue(ev)
        except Exception:  # metrika hech qachon botni buzmasligi kerak
            log.exception("GBMetrics: update qayta ishlanmadi")
        return await handler(event, data)

    # --- Update -> eventlar --------------------------------------------------

    def events_from_update(self, update: Update, bot_id: int = 0) -> list[dict]:
        uid = f"tg:{bot_id}:{update.update_id}"
        if update.message:
            return self._from_message(update.message, uid)
        if update.callback_query:
            return self._from_callback(update.callback_query, uid)
        if update.my_chat_member:
            return self._from_member(update.my_chat_member, uid)
        return []

    @staticmethod
    def _user(u: User) -> dict:
        ref = {"telegram_id": u.id}
        if u.username:
            ref["telegram_username"] = u.username
        return ref

    @staticmethod
    def _traits(u: User) -> dict:
        t = {"first_name": u.first_name, "last_name": u.last_name, "language": u.language_code}
        return {k: v for k, v in t.items() if v}

    @staticmethod
    def _ts(dt: datetime | None) -> str:
        return (dt or datetime.now(timezone.utc)).isoformat()

    def _ev(self, name: str, u: User, uid: str, ts: datetime | None, props: dict | None = None,
            traits: dict | None = None, extra_user: dict | None = None) -> dict:
        return {
            "event": name, "event_id": uid, "timestamp": self._ts(ts),
            "user": {**self._user(u), **(extra_user or {})},
            "properties": props or {}, "traits": traits or {},
        }

    def _from_message(self, msg: Message, uid: str) -> list[dict]:
        u = msg.from_user
        if u is None or u.is_bot or msg.chat.type != "private":
            return []
        text = msg.text or ""
        if text.startswith("/start"):
            parts = text.split(maxsplit=1)
            props = {"start_param": parts[1].strip()} if len(parts) > 1 else {}
            return [self._ev("bot_start", u, uid, msg.date, props, self._traits(u))]
        if text.startswith("/"):
            cmd = text.split()[0].split("@")[0].lower()
            return [self._ev("bot_command", u, uid, msg.date, {"command": cmd})]
        if msg.contact:
            # Faqat foydalanuvchining O'Z raqami (boshqa odamning kontaktini yuborishi mumkin!)
            if msg.contact.user_id == u.id and msg.contact.phone_number:
                return [self._ev("bot_contact_shared", u, uid, msg.date,
                                 extra_user={"phone": msg.contact.phone_number})]
            return [self._ev("bot_message", u, uid, msg.date, {"kind": "foreign_contact"})]
        if text and text in self.reply_buttons:
            return [self._ev("bot_button", u, uid, msg.date, {"button": text, "type": "reply"})]
        kind = msg.content_type if isinstance(msg.content_type, str) else str(msg.content_type)
        props = {"kind": kind.replace("ContentType.", "").lower()}
        if text:
            props["length"] = len(text)
        return [self._ev("bot_message", u, uid, msg.date, props)]

    def _from_callback(self, cq: CallbackQuery, uid: str) -> list[dict]:
        if cq.from_user is None or cq.from_user.is_bot:
            return []
        props = {"button": self.callback_label(cq.data or "?"), "type": "inline"}
        return [self._ev("bot_button", cq.from_user, uid, None, props)]

    def _from_member(self, upd: ChatMemberUpdated, uid: str) -> list[dict]:
        if upd.chat.type != "private":
            return []
        new, old = upd.new_chat_member.status, upd.old_chat_member.status
        if new == "kicked":
            return [self._ev("bot_blocked", upd.from_user, uid, upd.date)]
        if old == "kicked" and new == "member":
            return [self._ev("bot_unblocked", upd.from_user, uid, upd.date)]
        return []

    # --- Yuborish ------------------------------------------------------------

    def _enqueue(self, event: dict) -> None:
        if len(self._buffer) >= self.max_queue:
            self._buffer.pop(0)  # server uzoq vaqt ishlamasa eng eskisini tashlaymiz
        self._buffer.append(event)
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._loop())

    async def _loop(self) -> None:
        while self._buffer:
            await asyncio.sleep(self.flush_interval)
            await self.flush()

    async def flush(self) -> None:
        async with self._lock:
            while self._buffer:
                chunk = self._buffer[: self.batch_size]
                try:
                    r = await self._http.post("/api/v1/batch", json={"events": chunk})
                    if r.status_code >= 500:
                        raise httpx.HTTPStatusError("server xatosi", request=r.request, response=r)
                    if r.status_code >= 400:
                        log.error("GBMetrics rad etdi (%s): %s", r.status_code, r.text[:300])
                except httpx.HTTPError as exc:
                    log.warning("GBMetrics vaqtincha ishlamayapti, keyinroq qayta urinamiz: %s", exc)
                    return
                del self._buffer[: len(chunk)]

    async def close(self) -> None:
        await self.flush()
        await self._http.aclose()

    # --- Qo'lda chaqiriladigan yordamchilar ----------------------------------

    async def track(self, telegram_id: int, event: str, properties: dict | None = None,
                    traits: dict | None = None) -> None:
        """Handler ichidan o'z eventingizni yuborish (masalan, botda guruh mashg'ulotiga yozilish)."""
        self._enqueue({
            "event": event, "timestamp": self._ts(None), "user": {"telegram_id": telegram_id},
            "properties": properties or {}, "traits": traits or {},
        })

    async def identify(self, telegram_id: int, *, external_id: str | None = None, phone: str | None = None,
                       traits: dict | None = None) -> None:
        """Bot foydalanuvchini o'zi aniqlasa (login), Gymbos ID yoki telefonini bog'lash."""
        user: dict = {"telegram_id": telegram_id}
        if external_id:
            user["external_id"] = external_id
        if phone:
            user["phone"] = phone
        try:
            await self._http.post("/api/v1/identify", json={"user": user, "traits": traits or {}})
        except httpx.HTTPError as exc:
            log.warning("identify yuborilmadi: %s", exc)

    async def profile(self, telegram_id: int) -> dict | None:
        """Mijoz holati: bosqich, abonement, qolgan kunlar. Topilmasa None."""
        try:
            r = await self._http.get("/api/v1/profile", params={"telegram_id": telegram_id})
        except httpx.HTTPError:
            return None
        return r.json() if r.status_code == 200 else None
