# Integratsiya qo'llanmasi: Gymbos ilovasi + Telegram bot + backend

Bu qo'llanma GBMetrics'ni Gymbos tizimiga qanday ulashni bosqichma-bosqich o'rgatadi.
Har bir bosqichdan keyin dashboardda natijani ko'rib, tekshirib borasiz.

## Mundarija

1. [Umumiy sxema: ma'lumot qayerdan keladi](#1-umumiy-sxema)
2. [Serverni ishga tushirish va kalitlar](#2-serverni-ishga-tushirish-va-kalitlar)
3. [Event nima va qanday yuboriladi](#3-event-nima-va-qanday-yuboriladi)
4. [Telegram botni ulash](#4-telegram-botni-ulash)
5. [Gymbos ilovasini ulash (Flutter / React Native / veb)](#5-gymbos-ilovasini-ulash)
6. [Gymbos backend'ini ulash (check-in, to'lov, abonement)](#6-gymbos-backendini-ulash)
7. [Bot va ilovani BITTA mijozga bog'lash](#7-bot-va-ilovani-bitta-mijozga-boglash) ← eng muhim qism
8. [Reklama manbalarini o'lchash (attribution)](#8-reklama-manbalarini-olchash)
9. [Tugmalarni kuzatish](#9-tugmalarni-kuzatish)
10. [Mijozlarga Telegram orqali yozish](#10-mijozlarga-telegram-orqali-yozish)
11. [Ma'lumotni tashqariga olish (Excel, BI)](#11-malumotni-tashqariga-olish)
12. [Xavfsizlik bo'yicha tekshiruv ro'yxati](#12-xavfsizlik)
13. [Ishga tushirishdan oldingi tekshiruv](#13-tekshiruv-royxati)

---

## 1. Umumiy sxema

```
 ┌──────────────────┐   app kaliti (ochiq)
 │ Gymbos ilovasi   │──────────────────────┐
 │ ekranlar,tugmalar│                      │
 └──────────────────┘                      ▼
 ┌──────────────────┐   bot kaliti     ┌─────────────┐      ┌───────────────────┐
 │ Telegram bot     │─────────────────▶│  GBMetrics  │─────▶│ Dashboard: metrika,│
 │ (middleware)     │                  │  /api/v1/*  │      │ hisobot, CRM,      │
 └──────────────────┘                  └─────────────┘      │ tavsiyalar         │
 ┌──────────────────┐   backend kaliti       │              └───────────────────┘
 │ Gymbos backend   │────────────────────────┘
 │ check-in, to'lov │                        │ Telegram Bot API
 └──────────────────┘                        ▼
                                     mijozlarga eslatma va kampaniyalar
```

Uchta manba bor va har biri o'z ishini qiladi:

| Manba | Nimani yuboradi | Nima uchun aynan u |
|---|---|---|
| **Ilova** | ekranlar, tugmalar, mashg'ulotlar, bron | Foydalanuvchi ilovada nima qilayotganini faqat ilova biladi |
| **Bot** | /start, tugmalar, buyruqlar, telefon, bloklash | Telegram foydalanuvchisini faqat bot biladi |
| **Backend** | check-in (zalga kirish), to'lov, abonement, telefon | Pul va tashrif — ishonchli manbadan kelishi shart |

> **Asosiy qoida:** pul bilan bog'liq hamma narsa (to'lov, abonement) **faqat backend'dan** yuboriladi.
> Ilovadan yuborilgan daromad e'tiborga olinmaydi — chunki ilova ichidagi kalitni har kim topib olishi mumkin.

---

## 2. Serverni ishga tushirish va kalitlar

```bash
git clone <repo> && cd GBMetrics
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env          # va ichini to'ldiring
uvicorn gbmetrics.main:app --host 0.0.0.0 --port 8000
```

`.env` ichida uchta kalit yarating (har biri uzun tasodifiy qator):

```bash
python -c "import secrets; print('pk_app_' + secrets.token_urlsafe(24))"
python -c "import secrets; print('sk_bot_' + secrets.token_urlsafe(24))"
python -c "import secrets; print('sk_backend_' + secrets.token_urlsafe(24))"
```

```ini
GBM_API_KEYS=app:pk_app_...,bot:sk_bot_...,backend:sk_backend_...
```

| Kalit | Qayerga qo'yiladi | Huquqlari |
|---|---|---|
| `app` | Mobil ilova kodi ichiga | Faqat event va `identify` (anonim ID + ilova ID). Telefon, Telegram ID bog'lay olmaydi, daromad hisoblanmaydi |
| `bot` | Bot serveri `.env` | Hammasi: Telegram ID, telefon, `profile` so'rovi |
| `backend` | Gymbos backend `.env` | Hammasi: to'lovlar, abonementlar, `link-token`, `profile` |

Tekshirish: `http://localhost:8000/docs` — barcha API'lar ro'yxati, shu yerning o'zida sinab ko'rish mumkin.

---

## 3. Event nima va qanday yuboriladi

**Event** — bitta harakat: "kim", "nima qildi", "qachon", "qanday tafsilotlar bilan".

```json
{
  "event": "button_click",
  "event_id": "c0a8012e-7f3b-4c1a-9a55-0b1c2d3e4f50",
  "timestamp": "2026-11-30T19:05:12+05:00",
  "user": { "external_id": "12345", "anonymous_id": "dev-8f2a..." },
  "properties": { "button": "Abonement sotib olish", "screen": "Narxlar" },
  "traits": { "first_name": "Aziz" }
}
```

| Maydon | Majburiymi | Izoh |
|---|---|---|
| `event` | ha | Nomi: lotin kichik harf, `snake_case`. Ro'yxat — [EVENTLAR.md](EVENTLAR.md) |
| `user` | ha | Kamida bittasi: `external_id`, `telegram_id`, `phone`, `anonymous_id` |
| `event_id` | tavsiya | Takrorlanmas ID. Bir xil `event_id` ikki marta kelsa, ikkinchisi tashlab yuboriladi (tarmoq xatosidan keyin qayta yuborish xavfsiz bo'ladi) |
| `timestamp` | yo'q | Bo'lmasa — server vaqti. Timezone'siz bo'lsa — `GBM_TIMEZONE` (Toshkent) deb olinadi |
| `properties` | yo'q | Harakat tafsilotlari — hisobotlarda kesim bo'lib chiqadi |
| `traits` | yo'q | Mijoz haqida ma'lumot: `first_name`, `last_name`, `birth_date`, `gender`, `branch`, `tags`... |

Endpointlar:

| Endpoint | Vazifasi |
|---|---|
| `POST /api/v1/track` | Bitta event |
| `POST /api/v1/batch` | Ko'p event: `{"events": [...]}`, 500 tagacha. Bittasi xato bo'lsa, qolganlari saqlanadi |
| `POST /api/v1/identify` | Mijoz ma'lumotini yangilash va identifikatorlarni bog'lash |
| `POST /api/v1/memberships` | Abonement qo'shish (backend) |
| `POST /api/v1/link-token` | Ilova → Telegram ulash havolasi (backend) |
| `GET /api/v1/profile` | Mijoz holati: bosqich, abonement, qolgan kun (bot/backend) |
| `POST /api/v1/forget` | Mijozning barcha ma'lumotini o'chirish (akkaunt o'chirilganda; bot/backend) |

Istalgan tildan (PHP, Go, Java, C#...) oddiy HTTP so'rov bilan yuborsa bo'ladi:

```bash
curl -X POST https://metrics.gymbos.uz/api/v1/track \
  -H "X-Api-Key: sk_backend_..." -H "Content-Type: application/json" \
  -d '{"event":"checkin","user":{"external_id":"12345"},"properties":{"branch":"Chilonzor"}}'
```

---

## 4. Telegram botni ulash

### 4.1. aiogram 3 (Python) — 3 qator

`sdk/telegram/aiogram_middleware.py` faylini botingiz loyihasiga ko'chiring:

```python
from aiogram_middleware import GBMetricsMiddleware

gb = GBMetricsMiddleware(
    base_url="https://metrics.gymbos.uz",
    api_key=os.environ["GBM_BOT_KEY"],
    reply_buttons={"💪 Narxlar", "📍 Manzil", "🎁 Bepul sinov"},   # klaviatura tugmalari matni
)
dp.update.outer_middleware(gb)
dp.shutdown.register(gb.close)
```

Polling'da `my_chat_member` ni yoqing (aks holda bloklashni bilmaysiz):

```python
await dp.start_polling(bot, allowed_updates=["message", "callback_query", "my_chat_member"])
```

Middleware **avtomatik** yuboradi:

| Botdagi harakat | Event | Properties |
|---|---|---|
| `/start` yoki `/start src_instagram` | `bot_start` | `start_param` |
| `/help`, `/abonement`... | `bot_command` | `command` |
| Reply-klaviatura tugmasi | `bot_button` | `button`, `type: reply` |
| Inline tugma | `bot_button` | `button` (`callback_data` ning `:` gacha qismi), `type: inline` |
| O'z telefon raqamini yuborish | `bot_contact_shared` | telefon profilga bog'lanadi |
| Boshqa xabar | `bot_message` | `kind`, `length` (matnning o'zi **yuborilmaydi**) |
| Botni bloklash / blokdan chiqarish | `bot_blocked` / `bot_unblocked` | — |

Qo'shimcha imkoniyatlar:

```python
# O'z eventingiz (masalan, botda guruh mashg'ulotiga yozildi)
await gb.track(message.from_user.id, "class_booked", {"class": "Yoga", "time": "19:00"})

# "Mening abonementim" tugmasi uchun mijoz holati
p = await gb.profile(message.from_user.id)
# -> {"stage": "active", "membership": {"plan": "Standart", "end_date": "2026-12-29", "days_left": 29}, ...}
```

To'liq ishlaydigan misol: [`sdk/telegram/example_bot.py`](../sdk/telegram/example_bot.py).

### 4.2. Node.js (grammY yoki Telegraf)

```js
const { gbmetrics } = require("./node_middleware");
const gb = gbmetrics({ baseUrl: "https://metrics.gymbos.uz", apiKey: process.env.GBM_BOT_KEY,
                       replyButtons: ["💪 Narxlar", "📍 Manzil"] });
bot.use(gb.middleware);
```

### 4.3. Boshqa kutubxonalar (python-telegram-bot, PHP...)

Har bir update kelganda yuqoridagi jadvaldagi eventni `POST /api/v1/batch` ga yuboring.
`event_id` sifatida `tg:<bot_id>:<update_id>` dan foydalaning — shunda bir update ikki marta sanalmaydi.

> ⚠️ **Muhim xavfsizlik qoidasi:** `contact` xabari kelganda `contact.user_id == from_user.id` ekanini tekshiring.
> Aks holda foydalanuvchi **boshqa odamning** kontaktini yuborib, uning profiliga ulanib olishi mumkin.
> Tayyor middleware'lar buni o'zi tekshiradi.

---

## 5. Gymbos ilovasini ulash

### 5.0. Telegram Mini App (GYMbos, @gym_bosbot) — eng oson yo'l

GYMbos ilovasi Telegram ichida Mini App bo'lib ochiladi. Telegram har bir Mini App'ga
`window.Telegram.WebApp.initData` beradi: foydalanuvchi ID'si va **bot tokeni bilan qilingan imzo**.
GBMetrics shu imzoni tekshiradi, shuning uchun:

* Telegram ID soxtalashtirib bo'lmaydi — ochiq `app` kaliti bilan ham ishonchli bog'lanadi;
* Mini App va bot **avtomatik bitta mijoz** bo'ladi (deep-link yoki telefon kerak emas);
* `t.me/gym_bosbot?startapp=site_hero` kabi havolalardagi parametr manba bo'lib yoziladi
  (gymbos.uz saytidagi tugmalar allaqachon shunday) va `app_open` eventida `start_param` bo'lib turadi.

Sozlash:

1. GBMetrics `.env`: `GBM_TELEGRAM_BOT_TOKEN=<@gym_bosbot tokeni>` — imzo shu token bilan tekshiriladi.
2. Mini App sahifasida (Telegram skriptidan keyin):

```html
<script src="https://telegram.org/js/telegram-web-app.js"></script>
<script type="module">
  import { GBMetrics } from "./gbmetrics.js";       // sdk/js/gbmetrics.js
  export const gb = new GBMetrics({ baseUrl: "https://metrics.gymbos.uz", apiKey: "pk_app_..." });
  // initData ni SDK o'zi topadi va har so'rovga X-Telegram-Init-Data sarlavhasi bilan qo'shadi
  gb.screen("Bosh sahifa");
  document.querySelector("#calc-btn").addEventListener("click", () =>
    gb.trackClick("Kaloriya kalkulyatori", "Bosh sahifa"));
</script>
```

3. Tekshirish: Mini App'ni oching → dashboard → Faoliyat jurnali: `app_open` (start_param bilan) va mijoz profilida ✈️ belgisi.

Imzo noto'g'ri yoki eskirgan bo'lsa (`GBM_WEBAPP_MAX_AGE_HOURS`, standart 24 soat), server 401 qaytaradi.
Brauzerda (Telegram'dan tashqarida) ochilganda `initData` bo'sh bo'ladi — eventlar oddiy anonim ilova eventlari bo'lib yoziladi.

#### GYMbos (kachok.uz) — tayyor ulangan

> **Eslatma:** GYMbos'da endi serversiz analitika ham bor — harakatlar Telegram Serverless bazasiga yoziladi va botdagi
> `/admin` buyrug'i hisobotlar sahifasini ochadi (kachok.uz README → "Analitika va mijozlar bilan ishlash").
> Quyidagi GBMetrics ulanishi **ixtiyoriy**: to'liq CRM (kampaniyalar, vazifalar, CSV, API) kerak bo'lganda yoqiladi.

`kachok.uz` repozitoriyida (branch `claude/upbeat-cori-wixuvf`) ulash tayyor: Mini App va bot Telegram Serverless'da
ishlagani uchun eventlar `tgcloud/endpoints/track.js` orqali **bot kaliti** bilan uzatiladi (`"channel": "app"` belgisi
bilan — hisobotda "Ilova" bo'lib ko'rinadi), kalit esa CI orqali GitHub Secrets'dan bazaga yoziladi. Batafsil — o'sha
repodagi README, "GBMetrics" bo'limi. GBMetrics `.env` da GYMbos uchun:

```ini
GBM_TELEGRAM_BOT_TOKEN=<@gym_bosbot tokeni>
GBM_TELEGRAM_BOT_USERNAME=gym_bosbot
GBM_API_KEYS=bot:<uzun tasodifiy kalit>
GBM_FREE_APP=1                       # abonement yo'q: faollik mashg'ulotlar bo'yicha
GBM_VISIT_EVENTS=workout_completed   # "tashrif" = tugatilgan mashg'ulot
```

`GBM_FREE_APP=1` bo'lsa: mashg'ulot qilganlar — "Faol", 10+ kun qilmaganlar — "Xavf ostida" (eslatma tavsiyasi bilan),
45+ kun — "Ketgan". Abonement/to'lov ulanganda (Payme/Click) `membership_purchased` backend'dan yuborilsa, odatdagi
abonement mantiqi ham ishlaydi.

Akkaunt o'chirilganda: `POST /api/v1/forget {"user": {"telegram_id": ...}}` (server kaliti) — mijozning GBMetrics'dagi
barcha ma'lumoti o'chiriladi.

### 5.1. Flutter

`sdk/dart/gbmetrics.dart` ni loyihaga qo'shing, `pubspec.yaml` ga `http` va `shared_preferences`.

```dart
void main() async {
  WidgetsFlutterBinding.ensureInitialized();
  await GBMetrics.init(baseUrl: 'https://metrics.gymbos.uz', apiKey: 'pk_app_...');
  GBMetrics.instance.register({'app_version': '2.4.0', 'platform': Platform.operatingSystem});
  runApp(MaterialApp(navigatorObservers: [GBMetricsObserver()], ...));   // ekranlar avtomatik
}

// Tugma
ElevatedButton(
  onPressed: () {
    GBMetrics.instance.trackClick('Abonement sotib olish', screen: 'Narxlar');
    ...
  },
  child: const Text('Sotib olish'),
);

// Login / ro'yxatdan o'tgandan keyin (MUHIM!)
await GBMetrics.instance.identify(user.id, traits: {'first_name': user.firstName});

// Logout
await GBMetrics.instance.reset();
```

### 5.2. React Native / Expo / veb

```js
import AsyncStorage from "@react-native-async-storage/async-storage";
import { GBMetrics } from "./gbmetrics";

export const gb = new GBMetrics({ baseUrl: "https://metrics.gymbos.uz", apiKey: "pk_app_...", storage: AsyncStorage });

gb.screen("Narxlar");
gb.trackClick("Abonement sotib olish", "Narxlar");
await gb.identify(user.id, { first_name: user.firstName });
```

### 5.3. Native (Kotlin / Swift)

SDK shart emas — oddiy HTTP: navbatga yig'ib, har 5-10 soniyada `POST /api/v1/batch` ga yuboring.
Qurilma uchun bir marta `anonymous_id` (UUID) yarating va saqlang; login'dan keyin `external_id` qo'shing.

### 5.4. `identify` nima uchun muhim

Foydalanuvchi ilovani ochadi → ro'yxatdan o'tmagan → eventlar `anonymous_id` bilan keladi.
Ro'yxatdan o'tgach `identify(external_id)` chaqirilsa, GBMetrics **oldingi barcha anonim harakatlarni**
shu mijozga biriktiradi va reklama manbasini (`utm_source`) ham saqlab qoladi.
Chaqirilmasa — ro'yxatdan o'tishgacha bo'lgan yo'l (qaysi reklamadan kelgan, qaysi ekranlarni ko'rgan) yo'qoladi.

---

## 6. Gymbos backend'ini ulash

Backend — eng ishonchli manba. `sdk/python/gbmetrics_client.py` (faqat standart kutubxona) yoki oddiy HTTP:

```python
from gbmetrics_client import GBMetricsClient
gb = GBMetricsClient("https://metrics.gymbos.uz", api_key=settings.GBM_BACKEND_KEY)
```

| Qachon | Kod |
|---|---|
| Ro'yxatdan o'tganda | `gb.identify(external_id=u.id, phone=u.phone, traits={"first_name": u.first_name, "birth_date": "1995-05-01"})` |
| Turniket / QR orqali zalga kirganda | `gb.track("checkin", external_id=u.id, event_id=f"visit-{visit.id}", properties={"branch": "Chilonzor", "method": "qr"})` |
| Birinchi (sinov) tashrif | `gb.track("trial_visit", external_id=u.id, properties={"branch": "Chilonzor"})` |
| To'lov muvaffaqiyatli | `gb.track("membership_purchased", external_id=u.id, event_id=f"pay-{p.id}", properties={"plan": "Standart", "price": 300000, "duration_days": 30})` |
| Abonement bekor qilinganda | `gb.track("membership_cancelled", external_id=u.id, properties={"plan": "Standart", "reason": "ko'chib ketdi"})` |
| To'lov o'tmaganda | `gb.track("payment_failed", external_id=u.id, properties={"amount": 300000, "reason": "card_declined"})` |

Abonement qoidasi: amaldagi abonement tugamasdan yangisi sotib olinsa, yangisi eskisining oxiridan boshlanadi (uzaytirish).
Aniq sanalar kerak bo'lsa: `"start_date": "2026-12-01", "end_date": "2026-12-31"`.

**Eski ma'lumotlarni yuklash:** mavjud mijozlar va to'lovlar tarixini `POST /api/v1/batch` orqali `timestamp` bilan yuboring
(500 tadan bo'lib). Har biriga `event_id` bering — skriptni qayta ishga tushirsangiz ham dublikat bo'lmaydi.

---

## 7. Bot va ilovani BITTA mijozga bog'lash

Bu — butun tizimning eng muhim qismi. Bog'lanmasa:
* bir odam ikki mijoz bo'lib sanaladi (MAU noto'g'ri);
* "botdan keldi → ilovada ro'yxatdan o'tdi → abonement oldi" voronkasi uziladi;
* ilova foydalanuvchisiga Telegram orqali eslatma yuborib bo'lmaydi.

GBMetrics mijozni 4 ta identifikator bo'yicha taniydi: `external_id` (ilova), `telegram_id`, `phone`, `anonymous_id` (qurilma).
Bitta eventda ikki identifikator kelsa — ular bitta mijozga birlashadi. Uch usul bor:

### Usul A — Deep-link (eng ishonchli, tavsiya etiladi)

```
Ilova: "Telegramni ulash" tugmasi
   │  1. Ilova backend'dan havola so'raydi
   ▼
Backend: POST /api/v1/link-token {"external_id": "12345"}  (backend kaliti bilan)
   │  ← {"url": "https://t.me/gymbos_bot?start=link_Ab12Cd34..."}   (30 daqiqa amal qiladi)
   ▼
Ilova havolani ochadi → Telegram → foydalanuvchi "Start" bosadi
   ▼
Bot: /start link_Ab12Cd34...  → middleware bot_start yuboradi → GBMetrics profillarni birlashtiradi ✅
```

Token bir martalik va qisqa muddatli, shuning uchun begona odam uni ishlatib qo'ya olmaydi.

### Usul B — Telefon raqami

1. Botda `request_contact=True` tugmasi: "📱 Raqamni yuborish".
2. Backend ro'yxatdan o'tishda `identify(external_id=..., phone=...)` yuboradi.
3. Raqamlar mos kelsa — birlashadi. Raqam formati muhim emas (`90 123 45 67`, `+998901234567` — bir xil).

### Usul C — Bot ichida login

Agar bot foydalanuvchini o'zi aniqlasa (masalan, SMS-kod orqali), bot kaliti bilan:

```python
await gb.identify(message.from_user.id, external_id="12345")
```

Natijani tekshirish: dashboard → Umumiy ko'rinish → **"Bot ↔ ilova bog'langan"** ko'rsatkichi. 60%+ — yaxshi.
30% dan past bo'lsa, tizim o'zi tavsiya beradi.

---

## 8. Reklama manbalarini o'lchash

Har bir reklama/post uchun alohida havola:

| Qayerda | Havola |
|---|---|
| Instagram bio | `https://t.me/gymbos_bot?start=src_instagram_bio` |
| Instagram reklama, dekabr | `https://t.me/gymbos_bot?start=src_ig_ads_dek` |
| Telegram kanal posti | `https://t.me/gymbos_bot?start=src_tg_kanal` |
| Zal ichidagi QR | `https://t.me/gymbos_bot?start=src_zal_qr` |
| Sayt / ilova yuklash | `https://gymbos.uz/?utm_source=google&utm_campaign=dek` |

Qoidalar: faqat lotin harf, raqam va `_`, 64 belgigacha (Telegram cheklovi). Birinchi manba saqlanadi (first-touch).
Natija: Umumiy ko'rinish → **Manbalar** jadvali (har manbadan nechta mijoz, nechtasi a'zo bo'ldi, konversiya %).

Dashboard → Integratsiya sahifasida havola generatori bor.

---

## 9. Tugmalarni kuzatish

| Qayerda | Qanday | Hisobotda |
|---|---|---|
| Ilova | `trackClick("Tugma nomi", screen: "Ekran")` → `button_click` | Tugma + ekran + necha marta + nechta odam + eng faol soat |
| Bot, reply tugma | `reply_buttons={...}` ro'yxatiga qo'shing | `bot_button` (`type: reply`) |
| Bot, inline tugma | Avtomatik, `callback_data` dan | `bot_button` (`type: inline`) |

Maslahatlar:
* Tugma nomini **foydalanuvchi ko'radigan matn** bilan bering ("Abonement sotib olish"), kod nomi bilan emas (`btn_buy_2`).
* Inline `callback_data` da ID bo'lsa (`buy:123`), hisobotda `buy` deb guruhlanadi — `callback_label` funksiyasi bilan o'zgartirish mumkin.
* Ilovada bir xil tugma turli ekranlarda bo'lsa — `screen` majburiy bering.

Dashboard'da:
* **Tugmalar** — barcha tugmalar reytingi va top-5 kunma-kun grafigi;
* **Barcha harakatlar → istalgan event** — kunlar, soatlar, hafta×soat issiqlik xaritasi, xususiyatlar kesimi,
  **"bundan oldin / keyin nima qilishgan"** (30 daqiqa ichidagi qo'shni harakat);
* **Faoliyat jurnali** — kim, qachon, qayerda, nima qildi (filtr, qidiruv, CSV).

---

## 10. Mijozlarga Telegram orqali yozish

1. `.env`: `GBM_TELEGRAM_BOT_TOKEN=<@BotFather token>` va `GBM_TELEGRAM_BOT_USERNAME=gymbos_bot`.
   Bu — **o'sha** bot tokeni (mijozlar shu botga /start bosgan bo'lishi kerak, aks holda Telegram yozishga ruxsat bermaydi).
2. Token bo'lmasa "dry-run": hamma narsa ishlaydi, lekin xabar yuborilmaydi — sinash uchun qulay.
3. Xabar matnida o'zgaruvchilar: `{name}`, `{plan}`, `{end_date}`, `{days_left}`, `{days_since_visit}`, `{visits}`.
4. Bot bloklangan bo'lsa (403), mijoz avtomatik "bloklagan" deb belgilanadi va keyingi ro'yxatlardan chiqariladi.
5. Telegram limiti (~30 xabar/soniya) hisobga olingan; 429 javobida kutib qayta yuboriladi.

Avtomatik yuborish (ixtiyoriy): `GBM_AUTOSEND_KINDS=expiring_membership,birthday` — bu turdagi tavsiyalar
menejer tasdig'isiz yuboriladi. Boshida bo'sh qoldirib, matnlarni qo'lda sinab ko'rishni tavsiya qilamiz.

---

## 11. Ma'lumotni tashqariga olish

* Dashboard'da har bir hisobot yonida **⬇ CSV** (Excel'da to'g'ri ochiladi, UTF-8 BOM bilan).
* Admin API (`GBM_ADMIN_TOKEN` bilan):

```bash
curl -H "Authorization: Bearer $TOKEN" "https://metrics.gymbos.uz/api/v1/admin/metrics/overview?days=30"
curl -H "Authorization: Bearer $TOKEN" "https://metrics.gymbos.uz/api/v1/admin/reports/events?days=7"
curl -H "Authorization: Bearer $TOKEN" "https://metrics.gymbos.uz/api/v1/admin/reports/buttons?days=7&channel=app"
curl -H "Authorization: Bearer $TOKEN" "https://metrics.gymbos.uz/api/v1/admin/reports/event/checkin?days=30"
curl -H "Authorization: Bearer $TOKEN" "https://metrics.gymbos.uz/api/v1/admin/activity?q=Aziz&days=90"
curl -H "Authorization: Bearer $TOKEN" "https://metrics.gymbos.uz/api/v1/admin/export/events.csv?days=30" -o events.csv
```

Google Sheets: `IMPORTDATA` HTTP sarlavha yubora olmaydi — Apps Script'da `UrlFetchApp.fetch(url, {headers: {Authorization: "Bearer ..."}})` ishlating.

---

## 12. Xavfsizlik

- [ ] `GBM_SECRET_KEY`, `GBM_ADMIN_PASSWORD`, `GBM_ADMIN_TOKEN` — uzun tasodifiy qiymatlar.
- [ ] Faqat HTTPS (nginx/Caddy orqasida). `GBM_BASE_URL=https://...` bo'lsa, cookie `Secure` bo'ladi.
- [ ] `bot` va `backend` kalitlari hech qachon ilova kodiga yoki git'ga tushmasin.
- [ ] Ilova kaliti oshkor bo'lsa — yangisini qo'shing (`app:yangi,app:eski`), ilova yangilangach eskisini o'chiring.
- [ ] Bot middleware'da `contact.user_id == from_user.id` tekshiruvi bor (tayyor middleware'larda bor).
- [ ] Shaxsiy ma'lumot: xabar matnlari saqlanmaydi (faqat uzunligi). Telefonlar dashboard'da ko'rinadi — admin parolini ehtiyot qiling.
- [ ] Bazani har kuni zaxiralang (`pg_dump` yoki SQLite faylini nusxalash).

---

## 13. Tekshiruv ro'yxati

Ishga tushirishdan oldin har birini dashboardda tekshiring:

- [ ] Botga `/start src_test` yozing → **Faoliyat jurnali**da `bot_start` va `start_param=src_test` ko'rinadi.
- [ ] Botda reply tugmani bosing → **Tugmalar** hisobotida chiqadi.
- [ ] Botda raqamni yuboring → mijoz profilida telefon paydo bo'ladi.
- [ ] Ilovani yangi o'rnatib oching → anonim `app_open`; ro'yxatdan o'ting → o'sha eventlar mijozga biriktiriladi.
- [ ] Ilovada "Telegramni ulash" → profil sahifasida 📱 va ✈️ ikkalasi ham bor.
- [ ] Backend'dan sinov to'lovi → profilda abonement, **Umumiy ko'rinish**da MRR o'zgaradi.
- [ ] QR check-in → "Qachon kelishadi" issiqlik xaritasida paydo bo'ladi.
- [ ] Profil sahifasidan o'zingizga Telegram xabar yuboring → xabar keladi.
- [ ] Botni bloklang → profil "botni bloklagan" deb ko'rsatadi.
