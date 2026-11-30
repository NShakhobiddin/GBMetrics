"""Namuna: Gymbos Telegram boti GBMetrics bilan (aiogram 3).

Ishga tushirish:
    pip install aiogram httpx
    export BOT_TOKEN=...  GBM_URL=http://localhost:8000  GBM_BOT_KEY=sk_bot_...
    python example_bot.py

Nimalarni ko'rsatadi:
  * middleware ulash (barcha harakatlar avtomatik yuboriladi);
  * reply-klaviatura tugmalari (Tugmalar hisobotida ko'rinadi);
  * telefon raqamini so'rash (ilova profili bilan bog'lash uchun);
  * "Mening abonementim" — GBMetrics'dan mijoz holatini olish;
  * o'z eventingizni yuborish (guruh mashg'ulotiga yozilish).
"""
from __future__ import annotations

import asyncio
import logging
import os

from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    Message,
    ReplyKeyboardMarkup,
)

from aiogram_middleware import GBMetricsMiddleware

BTN_PRICES = "💪 Narxlar"
BTN_TRIAL = "🎁 Bepul sinov"
BTN_MY = "👤 Mening abonementim"
BTN_SCHEDULE = "📅 Jadval"
BTN_PHONE = "📱 Raqamni yuborish"

menu = ReplyKeyboardMarkup(resize_keyboard=True, keyboard=[
    [KeyboardButton(text=BTN_PRICES), KeyboardButton(text=BTN_TRIAL)],
    [KeyboardButton(text=BTN_SCHEDULE), KeyboardButton(text=BTN_MY)],
    [KeyboardButton(text=BTN_PHONE, request_contact=True)],
])

gb = GBMetricsMiddleware(
    base_url=os.environ.get("GBM_URL", "http://localhost:8000"),
    api_key=os.environ["GBM_BOT_KEY"],
    reply_buttons={BTN_PRICES, BTN_TRIAL, BTN_MY, BTN_SCHEDULE},
)
dp = Dispatcher()
dp.update.outer_middleware(gb)


@dp.message(CommandStart())
async def start(message: Message) -> None:
    # /start link_XXXX bo'lsa GBMetrics profilni ilova akkauntiga o'zi bog'laydi
    if message.text and " link_" in message.text:
        await message.answer("✅ Telegram Gymbos ilovangizga ulandi! Endi eslatmalarni shu yerda olasiz.",
                             reply_markup=menu)
        return
    await message.answer("Assalomu alaykum! Gymbos fitnes klubiga xush kelibsiz 💪", reply_markup=menu)


@dp.message(F.contact)
async def contact(message: Message) -> None:
    await message.answer("Rahmat! Raqamingiz saqlandi.", reply_markup=menu)


@dp.message(F.text == BTN_PRICES)
async def prices(message: Message) -> None:
    await message.answer("Standart — 300 000 so'm/oy\nPremium — 500 000 so'm/oy\n3 oylik — 800 000 so'm")


@dp.message(F.text == BTN_TRIAL)
async def trial(message: Message) -> None:
    kb = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="Ertaga 18:00", callback_data="trial:tomorrow_18"),
        InlineKeyboardButton(text="Shanba 10:00", callback_data="trial:sat_10"),
    ]])
    await message.answer("Bepul sinov uchun vaqtni tanlang:", reply_markup=kb)


@dp.callback_query(F.data.startswith("trial:"))
async def trial_slot(cq: CallbackQuery) -> None:
    # Inline tugma avtomatik "trial" nomi bilan yoziladi; aniq vaqtni o'zimiz yuboramiz
    await gb.track(cq.from_user.id, "trial_booked", {"slot": cq.data.split(":", 1)[1]})
    await cq.message.answer("✅ Yozib qo'ydik! Manzil: Chilonzor, 9-kvartal.")
    await cq.answer()


@dp.message(F.text == BTN_MY)
async def my_membership(message: Message) -> None:
    p = await gb.profile(message.from_user.id)
    if not p or not p.get("membership"):
        await message.answer("Sizda faol abonement yo'q. 🎁 Bepul sinovga yoziling!")
        return
    ms = p["membership"]
    await message.answer(f"Tarif: {ms['plan']}\nAmal qiladi: {ms['end_date']} gacha ({ms['days_left']} kun qoldi)\n"
                         f"Jami tashriflar: {p['visits_total']}")


@dp.message(F.text == BTN_SCHEDULE)
async def schedule(message: Message) -> None:
    await message.answer("Du/Ch/Ju 19:00 — Crossfit\nSe/Pa 18:00 — Yoga\nSh 10:00 — Boks")


async def main() -> None:
    logging.basicConfig(level=logging.INFO)
    bot = Bot(os.environ["BOT_TOKEN"])
    try:
        # my_chat_member — bloklashni bilish uchun kerak
        await dp.start_polling(bot, allowed_updates=["message", "callback_query", "my_chat_member"])
    finally:
        await gb.close()


if __name__ == "__main__":
    asyncio.run(main())
