# Eventlar katalogi (tracking plan)

Barcha jamoa (ilova, bot, backend dasturchilari) **bitta lug'atdan** foydalanishi kerak.
Bir harakat ikki xil nom bilan yuborilsa (`buy_click` va `purchase_button`), hisobotlar bo'linib ketadi.

**Nomlash qoidalari**
* lotin kichik harf, so'zlar `_` bilan: `class_booked`, `workout_completed`;
* fe'l o'tgan zamonda (nima **bo'ldi**): `_started`, `_completed`, `_booked`, `_purchased`;
* tafsilotlar nomga emas, `properties` ga: ❌ `click_buy_premium` → ✅ `button_click {button: "Premium olish"}`;
* yangi event qo'shishdan oldin shu faylga yozing.

Dashboard → **Integratsiya** sahifasida ham shu ro'yxat bor. Ro'yxatda yo'q eventlar ham qabul qilinadi
va "Barcha harakatlar" hisobotida avtomatik chiqadi.

## Ilova (`app` kaliti)

| Event | Qachon | Properties | Misol |
|---|---|---|---|
| `app_open` | Ilova ochilganda (SDK o'zi) | `utm_source`, `utm_campaign` | |
| `screen_view` | Ekran ochilganda | `screen` | `{"screen": "Narxlar"}` |
| `button_click` | Muhim tugma bosilganda | `button`, `screen` | `{"button": "Abonement sotib olish", "screen": "Narxlar"}` |
| `signup` | Ro'yxatdan o'tganda | `method` (phone, google, apple) | |
| `login` | Kirganda | `method` | |
| `workout_started` | Mashg'ulot boshlandi | `type`, `program` | `{"type": "kuch"}` |
| `workout_completed` | Mashg'ulot tugadi | `type`, `duration_min`, `calories` | `{"type": "kardio", "duration_min": 45}` |
| `class_booked` | Guruh mashg'ulotiga yozildi | `class`, `trainer`, `time` | `{"class": "Yoga", "trainer": "Madina"}` |
| `class_cancelled` | Bronni bekor qildi | `class`, `reason` | |
| `push_opened` | Push-bildirishnoma ochildi | `campaign` | |
| `referral_sent` | Do'stini taklif qildi | `method` (telegram, sms) | |

## Telegram bot (`bot` kaliti, middleware avtomatik yuboradi)

| Event | Qachon | Properties |
|---|---|---|
| `bot_start` | `/start` | `start_param` (`src_...` — manba, `link_...` — ilovaga ulash) |
| `bot_command` | `/buyruq` | `command` |
| `bot_button` | Tugma | `button`, `type` (`reply` / `inline`) |
| `bot_message` | Boshqa xabar | `kind` (text, photo, voice...), `length` |
| `bot_contact_shared` | O'z raqamini yubordi | — (telefon `user.phone` da) |
| `bot_blocked` / `bot_unblocked` | Bloklash / qaytarish | — |
| `trial_booked` *(misol)* | Botda sinovga yozildi | `slot` |

## Backend (`backend` kaliti) — pul va tashriflar

| Event | Qachon | Properties | Ta'siri |
|---|---|---|---|
| `checkin` | Zalga kirdi (QR, turniket, karta) | `branch`, `method` | Tashrif soni, oxirgi tashrif, xavf bali |
| `trial_visit` | Sinov mashg'uloti | `branch` | Mijoz "Sinov" bosqichiga o'tadi |
| `membership_purchased` | To'lov o'tdi | `plan`, `price`, `currency`, `duration_days` yoki `start_date`/`end_date` | Abonement, daromad, MRR |
| `membership_cancelled` | Bekor qilindi | `plan`, `reason` | Abonement to'xtaydi, churn |
| `payment_failed` | To'lov o'tmadi | `amount`, `reason` | |

`price` / `revenue` / `amount` maydoni bo'lgan har qanday backend eventi daromad sifatida hisoblanadi
(masalan, `pt_session_purchased {price: 150000}` — shaxsiy murabbiy mashg'uloti).

## Mijoz xususiyatlari (`traits`)

| Trait | Izoh |
|---|---|
| `first_name`, `last_name` | Ism (xabarlarda `{name}`) |
| `birth_date` | `YYYY-MM-DD` — tug'ilgan kun tavsiyasi uchun |
| `gender` | `m` / `f` |
| `branch` | Asosiy filial |
| `tags` | Ro'yxat: `["vip", "talaba"]` — segmentlar uchun (ilova kaliti bilan o'zgartirib bo'lmaydi) |
| `manager` | Mas'ul menejer (faqat backend/CRM) |
| boshqa har qanday kalit | Profilda "qo'shimcha" bo'lib ko'rinadi |

## To'liq misol: bitta mijozning yo'li

```
19:02  bot      bot_start           start_param=src_instagram     ← Instagram reklamadan keldi
19:02  bot      bot_button          button=💪 Narxlar
19:03  bot      bot_button          button=🎁 Bepul sinov
19:03  bot      bot_contact_shared                                ← telefon bog'landi
20:10  app      app_open                                          ← ilovani yukladi (anonim)
20:11  app      signup              method=phone                  ← identify → bot profili bilan birlashdi
+1 kun backend  trial_visit         branch=Chilonzor
+1 kun backend  membership_purchased plan=Standart price=300000
+2 kun backend  checkin             branch=Chilonzor
+2 kun app      workout_completed   type=kuch duration_min=55
```

Dashboard → Mijozlar → mijoz profili → **"Harakatlar tarixi"** aynan shu ko'rinishda chiqadi.
