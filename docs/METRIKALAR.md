# Metrikalar: nima, qanday hisoblanadi, qanday o'qiladi

Har bir ko'rsatkich uchun: **ta'rif → formula → yaxshi qiymat (fitnes klublar uchun taxminiy mo'ljal) → past bo'lsa nima qilish**.
Mo'ljallar — boshlang'ich nuqta; eng yaxshi mo'ljal — o'zingizning o'tgan oyingiz.

## 1. Faollik

| Metrika | Formula | Izoh |
|---|---|---|
| **DAU** | Bugun kamida bitta harakat qilgan noyob odamlar | Ilova + bot + zal. CRM xabarlari va bloklash hisoblanmaydi |
| **WAU / MAU** | Oxirgi 7 / 30 kunda faol noyob odamlar | |
| **Stickiness** | o'rtacha DAU ÷ MAU × 100% | Odamlar oyiga necha kun qaytadi. 20%+ yaxshi, 10% dan past — ilova/bot "bir martalik" |

Grafik "Jami / Ilova / Bot" bo'lib chiqadi — qaysi kanal tirik ekani ko'rinadi.

**Past bo'lsa:** ilova va botga har kungi sabab bering — bugungi mashg'ulot rejasi, guruh jadvali va bron,
progress (vazn, rekordlar), haftalik challenge, murabbiy maslahati.

## 2. O'sish va manbalar

| Metrika | Formula |
|---|---|
| **Yangi mijozlar** | Birinchi harakati davrga tushgan mijozlar |
| **Manba konversiyasi** | shu manbadan kelib abonement olganlar ÷ shu manbadan kelganlar |

Manba — birinchi teginish: botda `start=src_...`, ilova/saytda `utm_source`.
"noma'lum" ko'p bo'lsa — deep-link va UTM'larni hamma reklamaga qo'ying, bot va ilovani bog'lang.

**Qaror:** reklama byudjetini "eng ko'p mijoz" emas, **"eng ko'p a'zo"** bergan manbaga o'tkazing.

## 3. Voronka (funnel)

Standart: `bot_start → signup → trial_visit → membership_purchased`.
Dashboard'da maydonga istalgan eventlarni vergul bilan yozib, o'z voronkangizni quring, masalan:
`screen_view,button_click,membership_purchased` yoki `bot_start,trial_booked,trial_visit`.

* **% (umumiy)** — 1-qadamdan nechtasi shu qadamgacha yetdi;
* **oldingidan %** — oldingi qadamdagilardan nechtasi o'tdi. Eng past "oldingidan %" — eng katta muammo joyi.

| O'tish | Taxminiy mo'ljal | Past bo'lsa |
|---|---|---|
| bot_start → signup | 30–50% | Botda ilovani yuklash havolasi, bepul sinovni botning o'zida bron qilish |
| signup → trial_visit | 40–60% | 24 soat ichida qo'ng'iroq, sinovga eslatma, aniq vaqt taklifi |
| trial_visit → membership | 30–50% | Sinovda murabbiy bilan tanishuv, o'sha kuni amal qiladigan chegirma |

Bot va ilova bog'lanmasa (bot_start bir mijoz, signup boshqa mijoz) — voronka sun'iy uziladi. [INTEGRATSIYA.md §7](INTEGRATSIYA.md#7-bot-va-ilovani-bitta-mijozga-boglash).

## 4. Retention (kogortalar)

Qator — bir haftada kelgan yangi mijozlar guruhi. Ustun — N-haftada ulardan necha foizi qaytib faol bo'lgan.
0-hafta doim 100%. **1-hafta** eng muhim: birinchi haftadan keyin qaytmaganlar odatda umuman qaytmaydi.

* 1-hafta 40%+ — yaxshi onboarding; 25% dan past — yangi mijozlar adashib qolmoqda.
* Diagonal bo'ylab bir hafta hamma qatorlarda pasaygan bo'lsa — o'sha haftada nimadir bo'lgan (bayram, zal yopilgan, ilova xatosi).

**Past bo'lsa:** 14 kunlik onboarding: 1-kun xush kelibsiz xabari + mashg'ulot rejasi, 3-kun "qanday ketyapti?",
7-kun murabbiy bilan bepul uchrashuv, 14-kun progress natijasi.

## 5. Daromad

| Metrika | Formula | Izoh |
|---|---|---|
| **Davr daromadi** | Backend/bot/CRM'dan kelgan `price`/`revenue` yig'indisi | Ilovadan kelgan summa hisoblanmaydi (xavfsizlik) |
| **MRR** | Bugun amaldagi abonementlar: `narx ÷ davomiylik_kun × 30` | 3 oylik 800 000 → oyiga ~266 667 |
| **ARPU** | daromad ÷ davrdagi faol odamlar | |
| **ARPPU** | daromad ÷ to'lov qilganlar | |
| **Faol a'zolar** | Bugun amaldagi abonementi borlar | |
| **Churn (30 kun)** | Oxirgi 30 kunda tugagan abonementlardan 7 kun ichida yangilanmaganlari % | Hali 7 kun o'tmaganlar hisobga olinmaydi |
| **LTV (taxminiy)** | (MRR ÷ faol a'zolar) ÷ churn | Bitta a'zo butun davomida qancha pul olib keladi |

Mo'ljal: oylik churn 5–10% — yaxshi, 15%+ — xavfli.
**LTV ni oshirishning eng arzon yo'li — churn'ni kamaytirish**: churn 20% → 10% bo'lsa, LTV 2 baravar oshadi.

## 6. Tashriflar

* **Tashriflar / a'zo / hafta** — 2+ yaxshi. 1 dan kam — a'zolar pul to'lab kelmayapti → keyingi oy ketadi.
* **Hafta kuni × soat xaritasi** — qachon gavjum. Bitta soatga 15%+ tashrif to'g'ri kelsa — zal to'lib ketadi,
  kunduzgi arzon tarif yoki shu soatga qo'shimcha guruh mashg'uloti qo'ying.

## 7. Telegram bot

| Metrika | Izoh |
|---|---|
| Bot foydalanuvchilari | Telegram ID si bor mijozlar |
| Yangi /start | Davrda botni birinchi marta ishga tushirganlar |
| Bloklaganlar % | 10% gacha normal; 15%+ — xabarlar ko'p yoki foydasiz |
| Bot ↔ ilova bog'langan % | 60%+ maqsad |
| Top tugma/buyruqlar | Qaysi menyu bandi kerak, qaysi biri o'lik |

## 8. Ilova

Faol foydalanuvchilar, ro'yxatdan o'tishlar, eng ko'p ochilgan ekranlar, eng ko'p bajarilgan harakatlar.

## 9. Harakatlar hisobotlari ("qaysi tugma qancha bosildi, kim qachon nima qildi")

| Sahifa | Javob beradigan savol |
|---|---|
| **Barcha harakatlar** | Har bir event: necha marta, nechta noyob odam, bir odamga necha marta, ulush, oxirgi marta qachon. Kanal bo'yicha filtr |
| **Tugmalar** | Har bir tugma (ilova + bot): necha marta, nechta odam, qaysi ekranda, eng faol soat. Top-5 kunma-kun grafigi |
| **Event tahlili** (istalgan event ustiga bosing) | Kunma-kun (jami va noyob), soatlar bo'yicha, hafta×soat xaritasi, har bir `property` qiymatlari reytingi, eng ko'p bajarganlar, **bundan oldin / keyin nima qilishgan** |
| **Faoliyat jurnali** | Har bir harakat vaqt bo'yicha: kim, qachon, ilova yoki bot, tafsilotlar. Filtr: event, kanal, qidiruv (ism, telefon, tugma nomi) |
| **Mijoz profili → Harakatlar tarixi** | Bitta mijozning butun yo'li |
| **CSV eksport** | Har qanday filtrlangan ro'yxatni Excel'ga |

"Bundan keyin nima qilishgan" qanday o'qiladi: masalan, `button_click: "Abonement sotib olish"` dan keyin
40% "chiqib ketdi" (30 daqiqada boshqa harakat yo'q) — to'lov sahifasida muammo bor.

## 10. Mijoz bosqichlari va xavf bali

| Bosqich | Shart |
|---|---|
| **Lid** | Bot/ilovada bor, lekin hali zalga kelmagan |
| **Sinov** | Kelgan (sinov), lekin abonement olmagan |
| **Faol a'zo** | Abonementi bor va muntazam keladi |
| **Xavf ostida** | Abonementi bor, lekin `GBM_AT_RISK_DAYS` (10) kundan beri kelmagan yoki xavf bali 60+; yoki abonementi 7 kundan kam oldin tugagan |
| **Ketgan** | Abonement 7+ kun oldin tugagan yoki `GBM_CHURN_DAYS` (45) kundan beri faollik yo'q |

**Xavf bali (0–100)** = kelmagan kunlar (50 gacha) + tashriflar kamayishi (25 gacha) + abonement tugashiga ≤5 kun (15) + botni bloklagan (10).
Mijozlar ro'yxati standart "Diqqat talab qiladi" tartibida: avval xavf ostidagilar, keyin faol a'zolar xavf bali bo'yicha — menejerning birinchi qo'ng'iroq ro'yxati shu.
