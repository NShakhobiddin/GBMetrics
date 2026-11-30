// GBMetrics middleware — Node.js botlar uchun (grammY yoki Telegraf).
//
//   const { gbmetrics } = require("./node_middleware");
//   const gb = gbmetrics({ baseUrl: "https://metrics.gymbos.uz", apiKey: process.env.GBM_BOT_KEY,
//                          replyButtons: ["💪 Narxlar", "📍 Manzil"] });
//   bot.use(gb.middleware);
//   // o'z eventingiz:  gb.track(ctx.from.id, "class_booked", { class: "Yoga" });
//   // to'xtashda:      await gb.flush();
//
// Node 18+ (global fetch). Eventlar navbatga yig'iladi va har 2 soniyada /api/v1/batch ga yuboriladi.

function gbmetrics({ baseUrl, apiKey, replyButtons = [], flushIntervalMs = 2000, batchSize = 100,
                     callbackLabel = (d) => String(d).split(":")[0].slice(0, 80) }) {
  const buttons = new Set(replyButtons);
  const queue = [];
  let timer = null;

  const user = (u) => (u.username ? { telegram_id: u.id, telegram_username: u.username } : { telegram_id: u.id });
  const ts = (unix) => new Date(unix ? unix * 1000 : Date.now()).toISOString();
  const ev = (name, u, id, date, properties = {}, traits = {}, extra = {}) =>
    ({ event: name, event_id: id, timestamp: ts(date), user: { ...user(u), ...extra }, properties, traits });

  function fromUpdate(upd, botId) {
    const id = `tg:${botId}:${upd.update_id}`;
    const m = upd.message;
    if (m && m.from && !m.from.is_bot && m.chat.type === "private") {
      const u = m.from, text = m.text || "";
      if (text.startsWith("/start")) {
        const param = text.split(/\s+/)[1];
        const traits = { first_name: u.first_name, last_name: u.last_name, language: u.language_code };
        return [ev("bot_start", u, id, m.date, param ? { start_param: param } : {}, traits)];
      }
      if (text.startsWith("/")) return [ev("bot_command", u, id, m.date, { command: text.split(/\s+/)[0].split("@")[0].toLowerCase() })];
      if (m.contact) {
        // Faqat O'Z raqami — begona kontakt bilan profilni egallab olishning oldini oladi
        if (m.contact.user_id === u.id) return [ev("bot_contact_shared", u, id, m.date, {}, {}, { phone: m.contact.phone_number })];
        return [ev("bot_message", u, id, m.date, { kind: "foreign_contact" })];
      }
      if (text && buttons.has(text)) return [ev("bot_button", u, id, m.date, { button: text, type: "reply" })];
      return [ev("bot_message", u, id, m.date, text ? { kind: "text", length: text.length } : { kind: "other" })];
    }
    const cq = upd.callback_query;
    if (cq && cq.from && !cq.from.is_bot) return [ev("bot_button", cq.from, id, null, { button: callbackLabel(cq.data || "?"), type: "inline" })];
    const cm = upd.my_chat_member;
    if (cm && cm.chat.type === "private") {
      if (cm.new_chat_member.status === "kicked") return [ev("bot_blocked", cm.from, id, cm.date)];
      if (cm.old_chat_member.status === "kicked" && cm.new_chat_member.status === "member") return [ev("bot_unblocked", cm.from, id, cm.date)];
    }
    return [];
  }

  let inflight = null;
  async function sendAll() {
    while (queue.length) {
      const chunk = queue.slice(0, batchSize);
      try {
        const r = await fetch(baseUrl.replace(/\/$/, "") + "/api/v1/batch", {
          method: "POST", headers: { "Content-Type": "application/json", "X-Api-Key": apiKey },
          body: JSON.stringify({ events: chunk }),
        });
        if (r.status >= 500) return; // server vaqtincha ishlamayapti — keyinroq qayta urinamiz
        if (r.status >= 400) console.error("GBMetrics rad etdi:", r.status, await r.text());
      } catch (e) {
        return; // tarmoq xatosi — navbat saqlanadi
      }
      queue.splice(0, chunk.length);
    }
  }
  function flush() {
    if (!inflight) inflight = sendAll().finally(() => { inflight = null; });
    return inflight;
  }

  function schedule() {
    if (timer) return;
    timer = setTimeout(async () => {
      await flush();
      timer = null;
      if (queue.length) schedule();
    }, flushIntervalMs);
  }

  function push(e) {
    if (queue.length >= 10000) queue.shift(); // server uzoq ishlamasa eng eskisini tashlaymiz
    queue.push(e);
    schedule();
  }

  return {
    middleware: async (ctx, next) => {
      try { fromUpdate(ctx.update, ctx.me?.id || ctx.botInfo?.id || 0).forEach(push); } catch (e) { console.error("GBMetrics:", e); }
      return next();
    },
    track: (telegramId, event, properties = {}) =>
      push({ event, timestamp: new Date().toISOString(), user: { telegram_id: telegramId }, properties }),
    flush,
  };
}

module.exports = { gbmetrics };
