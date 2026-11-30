"""Eventlar katalogi (tracking plan): qaysi harakat qanday nom bilan yuboriladi.

Bir xil nomlash juda muhim: ilova, bot va backend bitta lug'atdan foydalansa,
hisobotlar to'g'ri va solishtiriladigan bo'ladi.
"""
from __future__ import annotations

CATALOG: list[dict] = [
    # --- Ilova (Gymbos app) ---
    {"name": "app_open", "label": "Ilovani ochdi", "channel": "app", "props": ""},
    {"name": "screen_view", "label": "Ekranni ko'rdi", "channel": "app", "props": "screen"},
    {"name": "button_click", "label": "Tugmani bosdi (ilova)", "channel": "app", "props": "button, screen"},
    {"name": "signup", "label": "Ro'yxatdan o'tdi", "channel": "app", "props": "method"},
    {"name": "login", "label": "Kirdi", "channel": "app", "props": "method"},
    {"name": "workout_started", "label": "Mashg'ulotni boshladi", "channel": "app", "props": "type"},
    {"name": "workout_completed", "label": "Mashg'ulotni tugatdi", "channel": "app", "props": "type, duration_min"},
    {"name": "class_booked", "label": "Guruh mashg'ulotiga yozildi", "channel": "app", "props": "class, trainer, time"},
    {"name": "class_cancelled", "label": "Bronni bekor qildi", "channel": "app", "props": "class"},
    {"name": "push_opened", "label": "Push-xabarni ochdi", "channel": "app", "props": "campaign"},
    {"name": "referral_sent", "label": "Do'stini taklif qildi", "channel": "app", "props": "method"},
    # --- GYMbos Mini App (kachok.uz) ---
    {"name": "program_created", "label": "Dastur tuzdi", "channel": "app", "props": "goal, days, method"},
    {"name": "food_logged", "label": "Ovqat yozdi", "channel": "app", "props": "kcal"},
    {"name": "body_logged", "label": "Tana o'lchamini yozdi", "channel": "app", "props": ""},
    {"name": "lesson_completed", "label": "Darsni tugatdi", "channel": "app", "props": "lesson"},
    {"name": "goal_set", "label": "Maqsad qo'ydi", "channel": "app", "props": ""},
    {"name": "account_registered", "label": "Akkaunt ochdi (bulut)", "channel": "app", "props": ""},
    # --- Telegram bot ---
    {"name": "bot_start", "label": "Botni ishga tushirdi (/start)", "channel": "bot", "props": "start_param"},
    {"name": "bot_command", "label": "Buyruq yubordi", "channel": "bot", "props": "command"},
    {"name": "bot_button", "label": "Tugmani bosdi (bot)", "channel": "bot", "props": "button, type (inline|reply)"},
    {"name": "bot_message", "label": "Xabar yozdi", "channel": "bot", "props": "length, kind"},
    {"name": "bot_contact_shared", "label": "Telefon raqamini berdi", "channel": "bot", "props": ""},
    {"name": "bot_blocked", "label": "Botni blokladi", "channel": "bot", "props": ""},
    {"name": "bot_unblocked", "label": "Blokdan chiqardi", "channel": "bot", "props": ""},
    {"name": "bot_reminder_sent", "label": "Bot eslatma yubordi", "channel": "bot", "props": "kind"},
    # --- Backend (zal tizimi, to'lovlar) ---
    {"name": "checkin", "label": "Zalga keldi (check-in)", "channel": "backend", "props": "branch, method"},
    {"name": "trial_visit", "label": "Sinov mashg'ulotiga keldi", "channel": "backend", "props": "branch"},
    {"name": "membership_purchased", "label": "Abonement sotib oldi", "channel": "backend",
     "props": "plan, price, currency, duration_days"},
    {"name": "membership_cancelled", "label": "Abonementni bekor qildi", "channel": "backend", "props": "plan, reason"},
    {"name": "payment_failed", "label": "To'lov o'tmadi", "channel": "backend", "props": "amount, reason"},
    # --- CRM (GBMetrics o'zi yozadi) ---
    {"name": "crm_message_sent", "label": "CRM xabar yubordi", "channel": "crm", "props": "source, ref_id"},
]

EVENT_LABELS = {e["name"]: e["label"] for e in CATALOG}
BUTTON_EVENTS = ("button_click", "bot_button")
CHANNEL_LABELS = {"app": "Ilova", "bot": "Telegram bot", "backend": "Backend", "crm": "CRM"}


def label(name: str) -> str:
    return EVENT_LABELS.get(name, name)
