# Mijozlar bilan ishlash: tavsiyalar va o'yin rejasi (playbook)

GBMetrics har 30 daqiqada barcha mijozlarni tekshiradi va **Tavsiyalar** sahifasiga "kimga, nima uchun, nima yozish kerak"
ro'yxatini chiqaradi. Bu hujjat — tizim qoidalari va ularni kundalik ishda qanday ishlatish bo'yicha qo'llanma.

## 1. Avtomatik tavsiyalar (mijozga oid)

| Tur | Qachon chiqadi | Muhimlik | Nima qilish |
|---|---|---|---|
| **Kelmay qo'ygan a'zo** | Abonementi bor, 10+ kun kelmagan | 🔴 | Shaxsiy xabar, 2 kun javob bo'lmasa — qo'ng'iroq |
| **Abonement tugayapti** | 0–5 kun qoldi, yangilamagan | 🔴 | Uzaytirish taklifi; uzoq muddatli tarifga chegirma |
| **Qaytarish (win-back)** | Abonement 1–30 kun oldin tugagan | 🔴 | Chegirma yoki bepul hafta, "nega ketdingiz?" so'rovi |
| **Sinovdan keyin sotuv** | Sinovga kelgan (1–10 kun oldin), abonement olmagan | 🔴 | 24 soat ichida qo'ng'iroq + muddatli taklif |
| **Lidni sinovga taklif qilish** | Bot/ilovada 1–14 kun oldin paydo bo'lgan, hali kelmagan | 🟠 | Bepul sinovga aniq vaqt taklif qiling |
| **Tashriflar kamaydi** | Oxirgi 2 haftada odatdagidan 2 baravar kam | 🟠 | "Hammasi joyidami?" — jadval/murabbiy almashtirish taklifi |
| **Tug'ilgan kun** | 0–3 kun ichida | 🟠 | Tabrik + kichik sovg'a (do'st uchun bepul mashg'ulot) |
| **Qo'shimcha xizmat** | Oxirgi 4 haftada 12+ tashrif, oddiy tarif | 🔵 | Premium yoki shaxsiy murabbiy |
| **Telegram ulanmagan** | Ilova akkaunti bor, Telegram yo'q | 🔵 | Ilovada "Telegramni ulash" tugmasini ko'rsatish |

Har bir tavsiyada tayyor xabar matni bor — tahrirlab, bitta tugma bilan Telegram orqali yuborasiz
yoki "📞 Vazifa" bilan menejerga qo'ng'iroq vazifasi yaratasiz.
Holat o'zgarsa (mijoz zalga qaytdi, abonementni yangiladi) tavsiya avtomatik **"Eskirgan"** bo'ladi.

## 2. Avtomatik tavsiyalar (biznesga oid)

Tizim metrikalarni tekshirib, muammo bo'lsa ogohlantiradi:

| Tekshiruv | Chegara | Tavsiya |
|---|---|---|
| Bot ↔ ilova bog'lanishi | < 30% | Deep-link va telefon so'rashni qo'shing |
| Botni bloklaganlar | > 15% | Ommaviy xabarlarni kamaytiring, segmentlang |
| Sinov → abonement | < 30% | Sinov tajribasini yaxshilang |
| 1-hafta retention | < 40% | 14 kunlik onboarding |
| Oylik churn | > 15% | Eslatmalar, uzoq tariflar, xavf segmentiga qo'ng'iroq |
| Xavf ostidagilar | > 15% a'zolar | Kampaniya yuboring |
| Eng gavjum soat | > 15% tashrif | Off-peak tarif, qo'shimcha guruh |
| Manbalar farqi | 10+ foiz punkt | Byudjetni samarali manbaga o'tkazing |
| Stickiness | < 15% | Ilova/botga kundalik kontent |

## 3. Menejerning kundalik tartibi (15–30 daqiqa)

1. **Tavsiyalar → 🔴 qizillar.** Har biriga: xabar yuborish yoki vazifa yaratish. Maqsad — kun oxirida qizil qolmasin.
2. **Vazifalar.** Muddati o'tganlar (qizil sana) — birinchi navbatda. Qo'ng'iroqdan keyin mijoz profiliga **izoh** yozing
   ("ish o'zgardi, kechqurun kela olmaydi → 7:00 dagi guruhni taklif qildim").
3. **Mijozlar → "Diqqat talab qiladi" tartibi.** Yuqoridagi 10 ta — bugungi qo'ng'iroq ro'yxati.

**Haftalik (dushanba, 30 daqiqa):**
* Umumiy ko'rinish: MRR, churn, yangi mijozlar — o'tgan hafta bilan solishtiring.
* Voronka: qaysi qadam eng past?
* Tugmalar: ilova/botdagi qaysi bo'lim ishlatilmayapti?
* Kampaniyalar: o'tgan kampaniyalar konversiyasi — eng yaxshisini qayta ishlating.

## 4. Xabar yozish qoidalari

* **Ism bilan** (`{name}`) va **aniq fakt bilan**: "12 kundan beri kelmadingiz" > "sizni sog'indik".
* **Bitta aniq harakat** so'rang: "javob yozing", "ertaga 19:00 ga yozib qo'yaymi?".
* **Qisqa**: 2–3 jumla. Emoji — 1–2 ta.
* **Vaqt**: 10:00–20:00. Kechasi va erta tongda yozmang.
* **Chastota**: bir mijozga haftasiga 1–2 tadan ko'p ommaviy xabar yubormang — bloklash oshadi.
  Shaxsiy (tavsiya asosidagi) xabarlar bundan mustasno, lekin ular ham kuniga 1 tadan oshmasin.
* **Natijani o'lchang**: har kampaniyaga maqsad qo'ying (`checkin` 7 kun ichida) va konversiyani solishtiring.

Namunalar (tizimda tayyor):

> **Kelmay qo'ygan:** Assalomu alaykum, {name}! Sizni zalda sog'indik 💪 Oxirgi marta {days_since_visit} kun oldin
> kelgan edingiz. Abonementingiz {end_date} gacha amal qiladi — bugun mashg'ulotga keling, murabbiyimiz sizga yangi dastur tuzib beradi!

> **Abonement tugayapti:** {name}, "{plan}" abonementingiz {days_left} kundan keyin ({end_date}) tugaydi.
> Hozir uzaytirsangiz, mashg'ulotlaringiz uzilmaydi. Uzaytirish uchun shu xabarga javob yozing 🙂

Matnlarni o'zgartirish: `gbmetrics/recommendations.py` → `MESSAGES`.

## 5. Avtomatlashtirish bosqichlari

1. **1–2 hafta:** hammasi qo'lda. Menejer har bir xabarni o'qib, tahrirlab yuboradi. Qaysi matnlar javob olayotganini kuzating.
2. **3-hafta:** eng xavfsiz turlarni avtomatlashtiring:
   `GBM_AUTOSEND_KINDS=expiring_membership,birthday`
3. **Keyin:** natija yaxshi bo'lsa — `lead_followup`, `inactive_member`. `winback` va `upsell` ni qo'lda qoldirish tavsiya etiladi
   (ular shaxsiy yondashuvni talab qiladi).

## 6. O'sish uchun tavsiyalar (bot + ilova)

### Telegram bot
* **Bot — sotuv bo'limi.** Menyuda: 💪 Narxlar, 🎁 Bepul sinov (vaqtni shu yerning o'zida tanlash), 📅 Jadval, 📍 Manzil, 👤 Mening abonementim.
* **Har bir reklamaga alohida deep-link** (`?start=src_...`) — qaysi reklama pul keltirayotganini bilasiz.
* **Telefon so'rang** (bitta tugma) — ilova bilan bog'lash va qo'ng'iroq uchun.
* **"Mening abonementim"** — `profile` API orqali qolgan kunlar va tashriflar. Mijoz botga qayta-qayta qaytadi.
* **Bloklashni kuzating** — kampaniyadan keyin bloklash keskin oshsa, o'sha matnni boshqa ishlatmang.

### Gymbos ilovasi
* **Login'dan keyin `identify`** — busiz ro'yxatdan o'tishgacha bo'lgan yo'l yo'qoladi.
* **Muhim tugmalarni `trackClick` qiling**: sotib olish, bron, taklif qilish, Telegramni ulash. Hamma tugmani emas — 15–30 ta muhimini.
* **"Telegramni ulash"** banneri — profil sahifasida va birinchi mashg'ulotdan keyin.
* **Progress va odatlar**: mashg'ulot tarixi, haftalik maqsad (3 marta), seriya (streak) — stickiness'ni oshiradi.
* **Referral**: "Do'stingizni olib keling — ikkalangizga 1 hafta bepul" → `referral_sent` eventi bilan o'lchang.

### Zal (backend)
* **Har bir kirish — `checkin`** (QR/turniket). Tashrif ma'lumoti bo'lmasa, xavf bali va "kelmay qo'ygan" tavsiyalari ishlamaydi.
* **Sinov tashrifini alohida belgilang** (`trial_visit`) — sotuv voronkasining eng muhim nuqtasi.
* **Uzoq muddatli tariflar** (3–6–12 oy) churn'ni kamaytiradi; ularni "Abonement tugayapti" xabarida taklif qiling.

## 7. Birinchi 30 kunlik reja

| Hafta | Ish | Natija |
|---|---|---|
| 1 | Serverni o'rnatish, bot middleware, backend `checkin` + `membership_purchased` + `identify(phone)` | Dashboard'da haqiqiy ma'lumot |
| 2 | Ilova SDK: `identify`, ekranlar, 15–30 muhim tugma, "Telegramni ulash". Reklamalarga deep-link | Tugmalar hisoboti, manbalar |
| 3 | Kundalik tavsiyalar tartibi, birinchi kampaniya ("Xavf ostidagilar"), avtomatik `expiring_membership` | Birinchi qaytgan mijozlar |
| 4 | Haftalik tahlil: voronka va retention bo'yicha 1 ta o'zgarish (masalan, sinovdan keyin 24 soatda qo'ng'iroq) | Konversiya o'sishi |
