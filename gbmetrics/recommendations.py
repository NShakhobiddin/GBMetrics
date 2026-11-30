"""Tavsiyalar mexanizmi.

Ikki turdagi tavsiya:
  * Mijozga oid — "kimga, nima uchun va qanday xabar yuborish kerak" (tayyor matn bilan);
  * Biznesga oid — metrikalardagi muammo va uni tuzatish bo'yicha maslahat.

Har bir qoida `dedupe_key` beradi, shuning uchun bir xil tavsiya qayta-qayta yaratilmaydi.
Holati o'zgargan (masalan, mijoz zalga qaytgan) tavsiyalar avtomatik "expired" bo'ladi.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from . import metrics
from . import models as m
from .config import get_settings
from .models import utcnow
from .scoring import active_membership, has_renewal, visit_counts, visit_events
from .telegram import send_to_client
from .timeutil import local_date, local_today

KIND_LABELS = {
    "inactive_member": "Kelmay qo'ygan a'zo",
    "expiring_membership": "Abonement tugayapti",
    "winback": "Qaytarish (win-back)",
    "lead_followup": "Lidni sinovga taklif qilish",
    "trial_no_purchase": "Sinovdan keyin sotuv",
    "upsell": "Qo'shimcha xizmat taklifi",
    "frequency_drop": "Tashriflar kamaydi",
    "birthday": "Tug'ilgan kun",
    "link_telegram": "Telegram ulanmagan",
    "biz": "Biznes tavsiyasi",
}

MESSAGES = {
    "inactive_member": (
        "Assalomu alaykum, {name}! Sizni zalda sog'indik 💪 Oxirgi marta {days_since_visit} kun "
        "oldin kelgan edingiz. Abonementingiz {end_date} gacha amal qiladi — bugun mashg'ulotga "
        "keling, murabbiyimiz sizga yangi dastur tuzib beradi!"
    ),
    "expiring_membership": (
        "{name}, \"{plan}\" abonementingiz {days_left} kundan keyin ({end_date}) tugaydi. "
        "Hozir uzaytirsangiz, mashg'ulotlaringiz uzilmaydi. Uzaytirish uchun shu xabarga javob yozing 🙂"
    ),
    "winback": (
        "{name}, sizni yana zalda ko'rishni juda istaymiz! Shu hafta qaytganlar uchun abonementga "
        "maxsus chegirma bor. Batafsil bilish uchun javob yozing."
    ),
    "lead_followup": (
        "Assalomu alaykum, {name}! Sizni bepul sinov mashg'ulotiga taklif qilamiz. "
        "Qulay kun va vaqtni yozing — joyingizni band qilib qo'yamiz."
    ),
    "trial_no_purchase": (
        "{name}, sinov mashg'uloti yoqdimi? 🙂 Bugun abonement olsangiz, birinchi oy uchun maxsus "
        "narx amal qiladi. Savollaringiz bo'lsa — yozing."
    ),
    "upsell": (
        "{name}, siz haftasiga 3 martadan ko'p shug'ullanyapsiz — zo'r natija! Shaxsiy murabbiy bilan "
        "natijani yanada tezlashtirish mumkin. Bepul konsultatsiya uchun javob yozing."
    ),
    "frequency_drop": (
        "{name}, so'nggi paytda kamroq kelayapsiz — hammasi joyidami? Jadvalni o'zgartirish yoki "
        "murabbiy bilan maslahatlashish kerak bo'lsa, bemalol yozing."
    ),
    "birthday": (
        "{name}, tug'ilgan kuningiz muborak bo'lsin! 🎉 Jamoamizdan sovg'a: shu hafta do'stingizni "
        "bepul mashg'ulotga olib keling."
    ),
}

# Bepul ilova rejimi (GBM_FREE_APP=1): abonement yo'q, "tashrif" = mashg'ulot
MESSAGES_FREE = {
    "inactive_member": (
        "Assalomu alaykum, {name}! {days_since_visit} kundan beri mashg‘ulot yo‘q 💪 Bugungi rejangiz tayyor — "
        "ilovani oching va birinchi setni boshlang. Qisqa mashg‘ulot ham hisobga kiradi!"
    ),
    "lead_followup": (
        "Assalomu alaykum, {name}! Sizga moslangan haftalik reja tayyor 💪 Ilovani oching va birinchi "
        "mashg‘ulotni boshlang — har setda vazn bo‘yicha maslahat beramiz."
    ),
    "frequency_drop": (
        "{name}, so‘nggi ikki haftada mashg‘ulotlar kamaydi — hammasi joyidami? Agar vaqt kam bo‘lsa, "
        "ilovada qisqaroq (30 daqiqalik) dasturga o‘tish mumkin."
    ),
}

PREMIUM_WORDS = ("premium", "vip", "unlim", "gold", "personal")


@dataclass
class Rec:
    kind: str
    dedupe_key: str
    title: str
    body: str
    priority: int = 2
    client_id: int | None = None
    message: str | None = None


def _week(d: date) -> str:
    y, w, _ = d.isocalendar()
    return f"{y}W{w:02d}"


def client_rules(db: Session, client: m.Client, today: date) -> list[Rec]:
    s = get_settings()
    out: list[Rec] = []
    name = client.display_name
    cid = client.id
    ms = active_membership(client, today)
    last_visit = local_date(client.last_visit_at)
    dsv = (today - last_visit).days if last_visit else None
    can_msg = bool(client.telegram_id) and not client.telegram_blocked

    def add(kind: str, key: str, title: str, body: str, prio: int, with_msg: bool = True) -> None:
        out.append(Rec(kind, f"{kind}:{cid}:{key}", title, body, prio, cid,
                       MESSAGES.get(kind) if with_msg and can_msg else None))

    def add_free(kind: str, key: str, title: str, body: str, prio: int) -> None:
        out.append(Rec(kind, f"{kind}:{cid}:{key}", title, body, prio, cid,
                       MESSAGES_FREE.get(kind) if can_msg else None))

    if ms:
        inactive_days = dsv if dsv is not None else (today - ms.start_date).days
        if inactive_days >= s.at_risk_days:
            add("inactive_member", _week(today), f"{name} {inactive_days} kundan beri kelmadi",
                "Faol abonementi bor, lekin zalga kelmayapti. Xabar yuboring yoki qo'ng'iroq qiling — "
                "birinchi 2 haftada kelmay qo'ygan a'zolar ko'pincha abonementni yangilamaydi.", 1)
        else:
            recent, prior = visit_counts(db, cid, today)
            prior_per_14 = prior / 3
            if prior_per_14 >= 3 and recent <= prior_per_14 * 0.5:
                add("frequency_drop", _week(today), f"{name}: tashriflar {round(prior_per_14)} → {recent} (2 hafta)",
                    "Oldin muntazam kelardi, endi ikki baravar kam. Sababini bilish uchun yozing.", 2)
            if recent + prior and (recent + prior) >= 1:
                last28 = recent + _count_between(db, cid, today - timedelta(days=27), today - timedelta(days=14))
                if last28 >= 12 and not any(w in (ms.plan or "").lower() for w in PREMIUM_WORDS):
                    add("upsell", today.strftime("%Y-%m"), f"{name} haftasiga 3+ marta keladi",
                        f"So'nggi 4 haftada {last28} ta tashrif, tarif: \"{ms.plan}\". Premium yoki shaxsiy "
                        "murabbiy taklif qiling.", 3)
        days_left = (ms.end_date - today).days
        if 0 <= days_left <= s.expiring_days and not has_renewal(client, ms):
            add("expiring_membership", f"ms{ms.id}", f"{name}: abonement {days_left} kunda tugaydi",
                f"\"{ms.plan}\" — {ms.end_date.strftime('%d.%m.%Y')}. Uzaytirishni taklif qiling.", 1)
    elif client.memberships:
        last = max(client.memberships, key=lambda x: x.end_date)
        ago = (today - last.end_date).days
        if 1 <= ago <= 30:
            add("winback", f"ms{last.id}", f"{name}: abonement {ago} kun oldin tugagan",
                "Yangilamadi. Chegirma yoki bepul mashg'ulot bilan qaytarishga urinib ko'ring.", 1)
    elif s.free_app:
        # Bepul ilova: abonement yo'q, faollik mashg'ulotlar bo'yicha
        first_seen = local_date(client.first_seen_at) or today
        age = (today - first_seen).days
        if client.visits_total == 0 and 1 <= age <= 14 and client.telegram_id:
            add_free("lead_followup", "once", f"{name}: ilovaga kirdi, lekin hali mashg'ulot qilmadi",
                     f"{age} kun oldin kelgan (manba: {client.source or 'nomaʼlum'}). Birinchi mashg'ulotga undang.", 2)
        elif dsv is not None and s.at_risk_days <= dsv <= s.churn_days:
            add_free("inactive_member", _week(today), f"{name} {dsv} kundan beri mashg'ulot qilmadi",
                     "Oldin mashg'ulot qilardi, endi to'xtagan. Eslatma yuboring — birinchi 2 haftada to'xtaganlar "
                     "odatda butunlay ketib qoladi.", 1)
        elif dsv is not None and dsv < s.at_risk_days:
            recent, prior = visit_counts(db, cid, today)
            prior_per_14 = prior / 3
            if prior_per_14 >= 3 and recent <= prior_per_14 * 0.5:
                add_free("frequency_drop", _week(today), f"{name}: mashg'ulotlar {round(prior_per_14)} → {recent} (2 hafta)",
                         "Oldin muntazam shug'ullanardi, endi ikki baravar kam.", 2)
    else:
        first_seen = local_date(client.first_seen_at) or today
        age = (today - first_seen).days
        if client.visits_total == 0 and 1 <= age <= 14 and (client.telegram_id or client.phone):
            add("lead_followup", "once", f"{name}: qiziqdi, lekin hali kelmadi",
                f"{age} kun oldin bog'langan (manba: {client.source or 'nomaʼlum'}). Bepul sinovga taklif qiling.", 2)
        elif client.visits_total > 0 and dsv is not None and 1 <= dsv <= 10:
            add("trial_no_purchase", "once", f"{name}: sinovdan keyin abonement olmadi",
                f"{dsv} kun oldin kelgan. Sotuv menejeri qo'ng'iroq qilsin yoki maxsus taklif yuboring.", 1)

    if client.birth_date and client.stage != "churned":
        try:
            bday = client.birth_date.replace(year=today.year)
        except ValueError:  # 29-fevral
            bday = date(today.year, 3, 1)
        if 0 <= (bday - today).days <= 3:
            add("birthday", str(today.year), f"{name}: tug'ilgan kuni {bday.strftime('%d.%m')}",
                "Tabriklang — bu sodiqlikni oshiradi.", 2)

    if client.external_id and not client.telegram_id and client.stage in ("active", "trial", "at_risk"):
        add("link_telegram", today.strftime("%Y-%m"), f"{name}: Telegram bot ulanmagan",
            "Ilovada 'Telegramni ulash' tugmasini ko'rsating (link-token API) — shunda eslatmalar yuborish mumkin bo'ladi.",
            3, with_msg=False)
    return out


def _count_between(db: Session, client_id: int, start: date, end: date) -> int:
    from sqlalchemy import func

    return int(db.scalar(select(func.count()).where(
        m.Event.client_id == client_id, m.Event.name.in_(visit_events()),
        m.Event.day >= start, m.Event.day <= end)) or 0)


def business_rules(db: Session, today: date) -> list[Rec]:
    out: list[Rec] = []
    wk = _week(today)
    start = today - timedelta(days=29)

    def add(key: str, title: str, body: str, prio: int = 2) -> None:
        out.append(Rec("biz", f"biz:{key}:{wk}", title, body, prio))

    bot = metrics.bot_stats(db, start, today)
    if bot["users"] >= 20 and bot["linked_pct"] < 30:
        add("link_rate", f"Bot foydalanuvchilarining atigi {bot['linked_pct']}% ilova bilan bog'langan",
            "Bog'lanmagan mijozlar ikki marta sanaladi va voronka noto'g'ri chiqadi. Botda telefon raqamini "
            "so'rang (request_contact tugmasi) va ilovada 'Telegramni ulash' deep-link tugmasini qo'shing.", 1)
    if bot["users"] >= 20 and bot["blocked_pct"] > 15:
        add("blocked", f"Botni bloklaganlar: {bot['blocked_pct']}%",
            "Xabarlar juda ko'p yoki foydasiz bo'lishi mumkin. Ommaviy xabarlarni haftasiga 1-2 tagacha "
            "kamaytiring va faqat segmentlangan (shaxsiy) xabarlar yuboring.", 2)

    fun = metrics.funnel(db, ["trial_visit", "membership_purchased"], start, today)
    if fun and fun[0]["count"] >= 10 and fun[1]["pct"] < 30:
        add("trial_conv", f"Sinovdan abonementga o'tish {fun[1]['pct']}%",
            "Sinov mashg'ulotidan keyin 24 soat ichida menejer qo'ng'irog'i, murabbiy bilan tanishuv va "
            "faqat sinovchilar uchun muddatli chegirma konversiyani oshiradi.", 1)

    ret = metrics.retention(db, today, weeks=6)
    week1 = [r["cells"][1] for r in ret if r["size"] >= 5 and len(r["cells"]) > 1 and r["cells"][1] is not None]
    if week1 and sum(week1) / len(week1) < 40:
        avg = round(sum(week1) / len(week1))
        add("retention", f"Yangi mijozlarning faqat {avg}% ikkinchi haftada qaytadi",
            "Birinchi 14 kun uchun onboarding: 1-kuni xush kelibsiz xabari, 3-kuni mashg'ulot rejasi, "
            "7-kuni murabbiy bilan uchrashuv. Bot orqali avtomatik eslatmalar qo'ying.", 1)

    churn = metrics.membership_churn(db, start, today - timedelta(days=1), today)
    if churn["ended"] >= 10 and churn["rate"] > 15:
        add("churn", f"Oylik churn {churn['rate']}% ({churn['churned']} ta a'zo yangilamadi)",
            "Abonement tugashidan 5 kun oldin eslatma, uzoq muddatli (3-6 oy) tariflarga chegirma va "
            "'xavf ostida' segmentiga shaxsiy qo'ng'iroqlarni yo'lga qo'ying.", 1)

    st = metrics.stages(db)
    members = st["active"] + st["at_risk"]
    if members >= 10 and st["at_risk"] / members > 0.15:
        add("at_risk", f"A'zolarning {round(st['at_risk'] / members * 100)}% xavf ostida ({st['at_risk']} kishi)",
            "Kampaniyalar bo'limida 'Xavf ostida' segmentiga shaxsiy taklif yuboring va natijani kuzating.", 1)

    vis = metrics.visits(db, start, today)
    if vis["total"] >= 100 and vis["peak_hour"] is not None:
        share = vis["hour_totals"][vis["peak_hour"]] / vis["total"]
        if share > 0.15:
            add("peak", f"Eng gavjum soat {vis['peak_hour']}:00 — tashriflarning {round(share * 100)}%",
                "Zal to'lib ketsa mijozlar norozi bo'ladi. Kunduzgi (off-peak) arzon tarif yoki shu soatlarga "
                "guruh mashg'ulotlari qo'ying.", 3)

    srcs = [r for r in metrics.sources(db, today - timedelta(days=89), today)
            if r["clients"] >= 10 and r["source"] != "noma'lum"]
    if len(srcs) >= 2:
        best = max(srcs, key=lambda r: r["conversion"])
        worst = min(srcs, key=lambda r: r["conversion"])
        if best["conversion"] - worst["conversion"] >= 10:
            add("sources", f"Eng samarali manba: {best['source']} ({best['conversion']}% a'zo bo'ladi)",
                f"Eng past: {worst['source']} ({worst['conversion']}%). Reklama byudjetini samarali manbaga "
                "o'tkazing. Har bir reklama uchun alohida deep-link ishlating: t.me/BOT?start=src_<manba>.", 2)

    eng = metrics.engagement(db, today)
    if eng["mau"] >= 30 and eng["stickiness"] < 15:
        add("stickiness", f"Stickiness (DAU/MAU) {eng['stickiness']}%",
            "Mijozlar ilova/botga kam kiradi. Kunlik foydali kontent qo'shing: mashg'ulot rejasi, "
            "progress, guruh mashg'ulotlari jadvali, bron qilish.", 3)
    return out


def generate(db: Session, today: date | None = None) -> dict:
    """Barcha qoidalarni ishga tushiradi. Yangi tavsiyalar sonini qaytaradi."""
    today = today or local_today()
    recs: list[Rec] = []
    clients = db.scalars(select(m.Client).options(selectinload(m.Client.memberships))).all()
    for client in clients:
        recs.extend(client_rules(db, client, today))
    recs.extend(business_rules(db, today))

    current_keys = {r.dedupe_key for r in recs}
    existing = {r.dedupe_key: r for r in db.scalars(select(m.Recommendation).where(
        m.Recommendation.dedupe_key.in_(current_keys))).all()} if current_keys else {}
    created: list[m.Recommendation] = []
    for r in recs:
        if r.dedupe_key in existing:
            continue
        row = m.Recommendation(client_id=r.client_id, kind=r.kind, priority=r.priority, title=r.title,
                               body=r.body, message=r.message, dedupe_key=r.dedupe_key, status="new")
        db.add(row)
        created.append(row)

    expired = 0
    for old in db.scalars(select(m.Recommendation).where(m.Recommendation.status == "new")):
        if old.dedupe_key not in current_keys:
            old.status = "expired"
            old.resolved_at = utcnow()
            expired += 1
    db.flush()

    autosent = 0
    auto_kinds = set(get_settings().autosend_kinds)
    for row in created:
        if row.kind in auto_kinds and row.message and row.client_id:
            client = db.get(m.Client, row.client_id)
            msg = send_to_client(db, client, row.message, source="recommendation", ref_id=row.id)
            if msg.status in ("sent", "dry_run"):
                row.status = "sent"
                row.resolved_at = utcnow()
                autosent += 1
    db.flush()
    return {"created": len(created), "expired": expired, "autosent": autosent}
