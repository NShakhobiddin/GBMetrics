"""Demo ma'lumotlar: ~120 kunlik sun'iy zal hayoti (bot, ilova, tashriflar, abonementlar).

Ishga tushirish:  python -m scripts.seed_demo --reset
Dashboardni haqiqiy ma'lumotsiz sinab ko'rish uchun. Haqiqiy bazada ishlatmang!
"""
from __future__ import annotations

import argparse
import random
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from gbmetrics import ingest  # noqa: E402
from gbmetrics.config import get_settings  # noqa: E402
from gbmetrics.db import Base, create_all, get_engine, new_session  # noqa: E402
from gbmetrics.identity import create_link_token  # noqa: E402
from gbmetrics.jobs import run_all  # noqa: E402
from gbmetrics.schemas import EventIn, UserRef  # noqa: E402

FIRST = ["Aziz", "Dilnoza", "Jasur", "Malika", "Sardor", "Nigora", "Bekzod", "Madina", "Otabek", "Zarina",
         "Javohir", "Shahnoza", "Rustam", "Kamola", "Sherzod", "Gulnora", "Ulug'bek", "Feruza", "Doston", "Sevara"]
LAST = ["Karimov", "Rahimova", "Toshmatov", "Yusupova", "Aliyev", "Saidova", "Nazarov", "Ergasheva", "Qodirov"]
SOURCES = [("instagram", .35), ("telegram_kanal", .2), ("tavsiya", .15), ("google", .1), ("olx", .1), ("organik", .1)]
PLANS = [("Standart", 300_000, 30, .6), ("Premium", 500_000, 30, .25), ("3 oylik", 800_000, 90, .15)]
BOT_BUTTONS = ["💪 Narxlar", "📍 Manzil", "🕒 Ish vaqti", "🎁 Bepul sinov", "📅 Jadval", "👤 Mening abonementim"]
SCREENS = {
    "Bosh sahifa": ["Mashg'ulotni boshlash", "Jadval", "QR kod"],
    "Jadval": ["Yozilish", "Filtr", "Murabbiy"],
    "Narxlar": ["Abonement sotib olish", "Taqqoslash"],
    "Progress": ["Natijani ulashish", "Vazn qo'shish"],
    "Profil": ["Telegramni ulash", "Do'stni taklif qilish", "Sozlamalar"],
}
BRANCHES = ["Chilonzor", "Yunusobod", "Sergeli"]


class Seeder:
    def __init__(self, people: int, days: int, seed: int):
        self.rnd = random.Random(seed)
        self.people = people
        self.days = days
        self.db = new_session()
        self.now = datetime.now(timezone.utc)
        self.n = 0

    def send(self, channel: str, event: str, user: dict, ts: datetime, props=None, traits=None):
        if ts > self.now:
            return
        ev = EventIn(event=event, user=UserRef(**user), timestamp=ts, properties=props or {}, traits=traits or {})
        ingest.process_event(self.db, ev, channel)
        self.n += 1
        if self.n % 1000 == 0:
            self.db.commit()

    def pick(self, items):
        r, acc = self.rnd.random(), 0.0
        for item in items:
            acc += item[-1]
            if r <= acc:
                return item
        return items[-1]

    def at_hour(self, day: datetime, peak: bool = True) -> datetime:
        if peak and self.rnd.random() < .75:
            hour = self.rnd.choice([7, 8, 18, 19, 19, 20, 21])
        else:
            hour = self.rnd.randint(9, 22)
        local = day.replace(hour=hour, minute=self.rnd.randint(0, 59), second=self.rnd.randint(0, 59))
        return local

    def run(self):
        tz = get_settings().tz
        today_local = datetime.now(tz).replace(hour=0, minute=0, second=0, microsecond=0)
        for i in range(self.people):
            ago = int(self.rnd.triangular(0, self.days, self.days * .35))
            join = today_local - timedelta(days=ago)
            self.person(i, join)
        self.db.commit()

    def person(self, i: int, join: datetime):
        rnd = self.rnd
        source = self.pick(SOURCES)[0]
        first, last = rnd.choice(FIRST), rnd.choice(LAST)
        tg_id = 700_000_000 + i
        phone = f"+99890{rnd.randint(1000000, 9999999)}"
        ext = f"gb{10000 + i}"
        anon = f"dev-{i}"
        traits = {"first_name": first, "last_name": last}
        if rnd.random() < .5:
            traits["birth_date"] = f"{rnd.randint(1985, 2006)}-{rnd.randint(1, 12):02d}-{rnd.randint(1, 28):02d}"
        t = self.at_hour(join, peak=False)
        via_bot = rnd.random() < .7
        user_bot = {"telegram_id": tg_id, "telegram_username": f"{first.lower().replace(chr(39), '')}{i}"}
        linked = False

        if via_bot:
            self.send("bot", "bot_start", user_bot, t, {"start_param": f"src_{source}"}, traits)
            for _ in range(rnd.randint(1, 5)):
                t += timedelta(seconds=rnd.randint(5, 120))
                self.send("bot", "bot_button", user_bot, t, {"button": rnd.choice(BOT_BUTTONS), "type": "reply"})
            if rnd.random() < .3:
                self.send("bot", "bot_command", user_bot, t + timedelta(seconds=30), {"command": rnd.choice(["/help", "/abonement", "/jadval"])})
            if rnd.random() < .55:
                t += timedelta(minutes=1)
                self.send("bot", "bot_contact_shared", {**user_bot, "phone": phone}, t)
            if rnd.random() < .08:
                self.send("bot", "bot_blocked", user_bot, t + timedelta(days=rnd.randint(1, 20)))
            if rnd.random() > .62:
                return  # faqat bot bilan qoldi (lid)
            t += timedelta(days=rnd.randint(0, 4), hours=rnd.randint(1, 6))
        else:
            self.send("app", "app_open", {"anonymous_id": anon}, t, {"utm_source": source})
            self.send("app", "screen_view", {"anonymous_id": anon}, t + timedelta(seconds=20), {"screen": "Narxlar"})

        # Ilovada ro'yxatdan o'tish
        app_user = {"anonymous_id": anon, "external_id": ext}
        self.send("app", "signup", app_user, t, {"method": rnd.choice(["phone", "google"])}, traits)
        if via_bot:
            if rnd.random() < .45:
                # Backend telefon raqamini identify qiladi -> bot profili bilan birlashadi
                ingest.identify(self.db, UserRef(external_id=ext, phone=phone), {}, "backend")
                linked = True
            elif rnd.random() < .5:
                client = ingest.resolve_client(self.db, UserRef(external_id=ext), channel="backend")
                lt = create_link_token(self.db, client)
                self.send("app", "button_click", app_user, t + timedelta(minutes=2), {"button": "Telegramni ulash", "screen": "Profil"})
                self.send("bot", "bot_start", {"telegram_id": tg_id}, t + timedelta(minutes=3), {"start_param": f"link_{lt.token}"})
                linked = True
        else:
            ingest.identify(self.db, UserRef(external_id=ext, phone=phone), {}, "backend")

        if rnd.random() > .58:
            self.app_usage(app_user, t, days=rnd.randint(1, 6), per_week=1)
            return  # sinovga kelmadi
        trial = self.at_hour(t + timedelta(days=rnd.randint(1, 6)))
        branch = rnd.choice(BRANCHES)
        self.send("backend", "trial_visit", {"external_id": ext}, trial, {"branch": branch})
        if rnd.random() > .6:
            return  # sinovdan keyin sotib olmadi

        buy = trial + timedelta(days=rnd.randint(0, 3), hours=1)
        loyalty = rnd.random()
        freq = rnd.uniform(1.2, 4.8)  # haftasiga tashrif
        while buy <= self.now:
            plan, price, dur, _ = self.pick(PLANS)
            self.send("backend", "membership_purchased", {"external_id": ext}, buy,
                      {"plan": plan, "price": price, "duration_days": dur, "currency": "UZS"})
            end = buy + timedelta(days=dur)
            fading = loyalty < .3 and rnd.random() < .6  # oxirida kelmay qo'yadi
            self.visits({"external_id": ext}, buy, end, freq, branch, fading)
            self.app_usage(app_user, buy, days=dur, per_week=freq * (1.4 if linked else 1))
            if rnd.random() > (.55 + loyalty * .4) or fading:
                break  # yangilamadi
            buy = end + timedelta(days=rnd.randint(0, 5))

    def visits(self, user, start, end, freq, branch, fading):
        day = start.replace(hour=0, minute=0)
        total = (end - start).days
        k = 0
        while day < end and day <= self.now:
            p = freq / 7
            if fading and k > total * .4:
                p *= .15
            if self.rnd.random() < p:
                self.send("backend", "checkin", user, self.at_hour(day), {"branch": branch, "method": "qr"})
            day += timedelta(days=1)
            k += 1

    def app_usage(self, user, start, days, per_week):
        day = start
        for _ in range(int(days / 7 * per_week) + 1):
            day = day + timedelta(days=self.rnd.uniform(.5, 7 / max(per_week, .5)))
            t = self.at_hour(day.replace(hour=0, minute=0), peak=False)
            self.send("app", "app_open", user, t)
            for _ in range(self.rnd.randint(1, 4)):
                screen = self.rnd.choice(list(SCREENS))
                t += timedelta(seconds=self.rnd.randint(5, 90))
                self.send("app", "screen_view", user, t, {"screen": screen})
                if self.rnd.random() < .6:
                    self.send("app", "button_click", user, t + timedelta(seconds=8),
                              {"button": self.rnd.choice(SCREENS[screen]), "screen": screen})
            if self.rnd.random() < .35:
                self.send("app", "workout_completed", user, t + timedelta(minutes=50),
                          {"type": self.rnd.choice(["kuch", "kardio", "yoga"]), "duration_min": self.rnd.randint(30, 90)})
            if self.rnd.random() < .2:
                self.send("app", "class_booked", user, t + timedelta(minutes=1),
                          {"class": self.rnd.choice(["Yoga", "Crossfit", "Boks", "Pilates"])})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--reset", action="store_true", help="Bazani tozalab, qaytadan yaratish")
    ap.add_argument("--people", type=int, default=450)
    ap.add_argument("--days", type=int, default=120)
    ap.add_argument("--seed", type=int, default=7)
    args = ap.parse_args()
    if args.reset:
        Base.metadata.drop_all(get_engine())
    create_all()
    ingest.REFRESH_ON_INGEST = False
    t0 = time.time()
    s = Seeder(args.people, args.days, args.seed)
    s.run()
    result = run_all(s.db)
    print(f"{s.n} ta event, {time.time() - t0:.1f} s; {result}")


if __name__ == "__main__":
    main()
