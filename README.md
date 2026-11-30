# GBMetrics — Gymbos uchun metrika va mijozlar bilan ishlash tizimi

Gymbos ilovasi, Telegram boti va zal (backend) ma'lumotlarini **bitta joyga** yig'adi:
har bir harakatni o'lchaydi, mijozlarni bitta profilga birlashtiradi, kim ketib qolishi mumkinligini oldindan aytadi
va Telegram orqali to'g'ri odamga to'g'ri xabar yuborishga yordam beradi.

![Umumiy ko'rinish](docs/img/overview.png)

## Nima qila oladi

**Metrikalar**
- DAU / WAU / MAU, stickiness — ilova va bot alohida
- Yangi mijozlar va **manbalar** (qaysi reklama a'zo olib keladi) — bot deep-link `?start=src_...` va UTM
- **Voronka**: bot → ro'yxatdan o'tish → sinov → abonement (istalgan eventlardan o'zingiz tuzasiz)
- **Retention** haftalik kogortalar
- Daromad, **MRR**, ARPU/ARPPU, **churn**, LTV
- Tashriflar: hafta kuni × soat issiqlik xaritasi, eng gavjum soat

**Harakatlar hisobotlari** — "qaysi tugma qancha bosildi, kim qachon nima qildi"
- **Barcha harakatlar**: har bir event necha marta, nechta odam, bir odamga necha marta
- **Tugmalar**: ilova va bot tugmalari reytingi, ekran, eng faol soat, top-5 kunma-kun
- **Event tahlili**: kunlar, soatlar, xususiyatlar kesimi, **bundan oldin / keyin nima qilishgan**
- **Faoliyat jurnali**: kim, qachon, qayerda, nima qildi — filtr, qidiruv, CSV

**Mijozlar bilan ishlash (CRM)**
- Yagona profil: ilova ID + Telegram + telefon + qurilma — avtomatik birlashadi
- Bosqichlar (lid → sinov → faol → xavf ostida → ketgan) va **xavf bali 0–100**
- **Tavsiyalar**: kelmay qo'yganlar, abonementi tugayotganlar, win-back, sinovdan keyin sotuv, upsell, tug'ilgan kun —
  tayyor xabar matni bilan, bitta tugmada Telegram orqali yuborish
- Biznes tavsiyalari: metrikalardagi muammo va nima qilish kerakligi
- **Kampaniyalar**: segmentga Telegram xabar + konversiyani o'lchash
- Izohlar, vazifalar (qo'ng'iroqlar), kassada abonement va qo'lda check-in

| | |
|---|---|
| ![Tugmalar](docs/img/buttons.png) | ![Event tahlili](docs/img/event.png) |
| ![Mijozlar](docs/img/clients.png) | ![Tavsiyalar](docs/img/recommendations.png) |

## Tez boshlash (5 daqiqa, demo ma'lumot bilan)

```bash
python3 -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                                     # parol va kalitlarni o'zgartiring
python -m scripts.seed_demo --reset                      # 120 kunlik sun'iy ma'lumot (faqat sinash uchun!)
uvicorn gbmetrics.main:app --reload
```

Brauzerda: <http://localhost:8000> → `.env` dagi `GBM_ADMIN_USER` / `GBM_ADMIN_PASSWORD`.
API hujjatlari: <http://localhost:8000/docs>.

Haqiqiy ishga tushirishda demo buyrug'ini **ishlatmang** — bazani o'chirib yuboradi.

## Ulash — qisqacha

| Qayerdan | Nima | Qanday |
|---|---|---|
| Telegram bot (aiogram) | Barcha harakatlar avtomatik | `dp.update.outer_middleware(GBMetricsMiddleware(url, bot_kalit, reply_buttons={...}))` — [sdk/telegram](sdk/telegram) |
| Telegram bot (Node.js) | Barcha harakatlar avtomatik | `bot.use(gbmetrics({...}).middleware)` — [node_middleware.js](sdk/telegram/node_middleware.js) |
| Flutter ilova | Ekranlar, tugmalar, identify | [sdk/dart/gbmetrics.dart](sdk/dart/gbmetrics.dart) |
| React Native / veb | Ekranlar, tugmalar, identify | [sdk/js/gbmetrics.js](sdk/js/gbmetrics.js) |
| Gymbos backend | Check-in, to'lov, abonement, telefon | [sdk/python/gbmetrics_client.py](sdk/python/gbmetrics_client.py) yoki oddiy HTTP |

**Batafsil, bosqichma-bosqich:** [docs/INTEGRATSIYA.md](docs/INTEGRATSIYA.md)

## Qo'llanmalar

| Hujjat | Mazmuni |
|---|---|
| [INTEGRATSIYA.md](docs/INTEGRATSIYA.md) | Bot, ilova va backend'ni ulash; bot↔ilova bog'lash usullari; xavfsizlik; tekshiruv ro'yxati |
| [EVENTLAR.md](docs/EVENTLAR.md) | Eventlar katalogi (tracking plan) — qaysi harakat qanday nom bilan yuboriladi |
| [METRIKALAR.md](docs/METRIKALAR.md) | Har bir metrika: formula, qanday o'qish, yaxshi qiymat, past bo'lsa nima qilish |
| [TAVSIYALAR.md](docs/TAVSIYALAR.md) | Mijozlar bilan ishlash o'yin rejasi: kundalik tartib, xabar qoidalari, avtomatlashtirish, 30 kunlik reja |

## Serverga o'rnatish (production)

```bash
cp .env.example .env        # GBM_SECRET_KEY, parol, kalitlar, Telegram token, GBM_BASE_URL=https://...
docker compose up -d --build
```

`docker-compose.yml` PostgreSQL 16 bilan keladi. Oldiga HTTPS uchun nginx yoki Caddy qo'ying (`metrics.gymbos.uz → localhost:8000`).

- **Bitta worker** bilan ishlating — tavsiyalar rejalashtiruvchisi ilova ichida ishlaydi (`GBM_SCHEDULER_MINUTES`, standart 30).
  Bir nechta worker kerak bo'lsa: `GBM_SCHEDULER_MINUTES=0` qiling va cron'ga `python -m gbmetrics.jobs` qo'ying.
- **Zaxira**: `docker compose exec db pg_dump -U gbm gbmetrics > backup.sql` — har kuni.
- **Hajm**: bir necha million eventgacha bitta oddiy VPS (2 CPU / 4 GB) yetadi.

## Loyiha tuzilishi

```
gbmetrics/
  main.py             FastAPI ilova
  config.py           sozlamalar (.env)
  models.py           jadvallar: mijozlar, eventlar, abonementlar, tavsiyalar, kampaniyalar, vazifalar
  ingest.py           eventlarni qabul qilish va qayta ishlash
  identity.py         mijozni aniqlash va profillarni birlashtirish
  scoring.py          bosqich va xavf bali
  metrics.py          metrikalar
  reports.py          harakatlar, tugmalar, faoliyat jurnali, CSV
  recommendations.py  tavsiyalar qoidalari va xabar matnlari
  campaigns.py        segmentlar va kampaniyalar
  telegram.py         Telegram orqali yuborish
  catalog.py          eventlar katalogi
  jobs.py             davriy vazifalar
  routers/            API (ingest, admin) va dashboard
  templates/, static/ dashboard (o'zbek tilida)
sdk/                  bot middleware (aiogram, Node.js), ilova SDK (Flutter, JS), backend klienti (Python)
scripts/seed_demo.py  demo ma'lumot
tests/                testlar
docs/                 qo'llanmalar
```

## Testlar

```bash
pip install -r requirements-dev.txt
pytest
# PostgreSQL bilan:
GBM_TEST_DATABASE_URL=postgresql+psycopg://user:pass@localhost/gbm_test pytest
```
