// GBMetrics SDK — Gymbos ilovasi uchun (veb, React Native, Expo, Ionic).
//
//   import { GBMetrics } from "./gbmetrics";
//   // React Native: import AsyncStorage from "@react-native-async-storage/async-storage";
//   export const gb = new GBMetrics({
//     baseUrl: "https://metrics.gymbos.uz",
//     apiKey: "pk_app_...",          // GBM_API_KEYS dagi app:... kaliti (ochiq kalit)
//     storage: AsyncStorage,          // vebda bermasangiz localStorage ishlatiladi
//   });
//   gb.screen("Narxlar");                                  // ekran ochildi
//   gb.trackClick("Abonement sotib olish", "Narxlar");     // tugma bosildi
//   gb.identify("12345", { first_name: "Aziz" });          // login/ro'yxatdan o'tgandan keyin
//   gb.track("workout_completed", { type: "kuch", duration_min: 55 });
//   gb.reset();                                             // logout
//
// Eslatma: ilova kaliti ochiq bo'lgani uchun telefon, abonement va to'lovlar ilovadan emas,
// Gymbos BACKEND serveridan yuborilishi kerak.
//
// Telegram Mini App (masalan, @gym_bosbot ichidagi GYMbos): SDK `window.Telegram.WebApp.initData`
// ni o'zi topadi va har so'rovga `X-Telegram-Init-Data` sarlavhasi bilan qo'shadi. Server imzoni
// bot tokeni bilan tekshiradi va Telegram ID'ni ishonchli bog'laydi — Mini App va bot avtomatik
// bitta mijoz bo'ladi, `identify` shart emas. `startapp=site_hero` kabi parametr manba bo'lib yoziladi.
// Telegram SDK skripti GBMetrics'dan OLDIN yuklangan bo'lsin:
//   <script src="https://telegram.org/js/telegram-web-app.js"></script>

const ANON_KEY = "gbm_anonymous_id";
const USER_KEY = "gbm_external_id";

function uuid() {
  if (typeof crypto !== "undefined" && crypto.randomUUID) return crypto.randomUUID();
  return "xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx".replace(/[xy]/g, (c) => {
    const r = (Math.random() * 16) | 0;
    return (c === "x" ? r : (r & 0x3) | 0x8).toString(16);
  });
}

function defaultStorage() {
  try {
    if (typeof localStorage !== "undefined") {
      return {
        getItem: async (k) => localStorage.getItem(k),
        setItem: async (k, v) => localStorage.setItem(k, v),
        removeItem: async (k) => localStorage.removeItem(k),
      };
    }
  } catch (e) { /* xususiy rejim */ }
  const mem = {};
  return { getItem: async (k) => mem[k] ?? null, setItem: async (k, v) => { mem[k] = v; }, removeItem: async (k) => { delete mem[k]; } };
}

export class GBMetrics {
  constructor({ baseUrl, apiKey, storage, flushIntervalMs = 5000, batchSize = 50, debug = false, trackAppOpen = true,
                telegramInitData }) {
    this.baseUrl = baseUrl.replace(/\/$/, "");
    this.apiKey = apiKey;
    this.storage = storage || defaultStorage();
    this.flushIntervalMs = flushIntervalMs;
    this.batchSize = batchSize;
    this.debug = debug;
    this.queue = [];
    this.externalId = null;
    this.anonymousId = null;
    this.superProps = {};
    // Telegram Mini App ichida bo'lsa — imzolangan initData (bo'lmasa bo'sh qator)
    this.initData = telegramInitData ?? (typeof window !== "undefined" && window.Telegram?.WebApp?.initData) ?? "";
    this.ready = this._init(trackAppOpen);
    this.timer = setInterval(() => this.flush(), flushIntervalMs);
    if (typeof window !== "undefined" && window.addEventListener) {
      window.addEventListener("pagehide", () => this.flush(true));
    }
  }

  async _init(trackAppOpen) {
    this.anonymousId = await this.storage.getItem(ANON_KEY);
    if (!this.anonymousId) {
      this.anonymousId = uuid();
      await this.storage.setItem(ANON_KEY, this.anonymousId);
    }
    this.externalId = await this.storage.getItem(USER_KEY);
    this._isReady = true;
    if (trackAppOpen) this.track("app_open", this._utm());
  }

  _utm() {
    try {
      const p = new URLSearchParams(window.location.search);
      const out = {};
      ["utm_source", "utm_medium", "utm_campaign"].forEach((k) => p.get(k) && (out[k] = p.get(k)));
      return out;
    } catch (e) {
      return {};
    }
  }

  _user() {
    const u = { anonymous_id: this.anonymousId };
    if (this.externalId) u.external_id = String(this.externalId);
    return u;
  }

  /** Barcha eventlarga qo'shiladigan xususiyatlar (masalan, ilova versiyasi, platforma). */
  register(props) {
    Object.assign(this.superProps, props);
  }

  track(event, properties = {}) {
    const e = {
      event,
      event_id: uuid(),
      timestamp: new Date().toISOString(),
      properties: { ...this.superProps, ...properties },
    };
    const push = () => {
      e.user = this._user();
      this.queue.push(e);
      if (this.debug) console.log("[GBMetrics]", event, e.properties);
      if (this.queue.length >= this.batchSize) this.flush();
    };
    if (this._isReady) push();
    else this.ready.then(push);
  }

  screen(name, properties = {}) {
    this.track("screen_view", { screen: name, ...properties });
  }

  /** Tugma bosilishi — "Tugmalar" hisobotida ko'rinadi. */
  trackClick(button, screen, properties = {}) {
    this.track("button_click", { button, screen, ...properties });
  }

  /** Login yoki ro'yxatdan o'tgandan keyin: anonim harakatlar shu mijozga biriktiriladi. */
  async identify(externalId, traits = {}) {
    await this.ready;
    this.externalId = String(externalId);
    await this.storage.setItem(USER_KEY, this.externalId);
    await this.flush();
    await this._post("/api/v1/identify", { user: this._user(), traits });
  }

  /** Logout: keyingi harakatlar yangi anonim foydalanuvchiga yoziladi. */
  async reset() {
    await this.flush();
    this.externalId = null;
    this.anonymousId = uuid();
    await this.storage.removeItem(USER_KEY);
    await this.storage.setItem(ANON_KEY, this.anonymousId);
  }

  /** Navbatdagi eventlarni yuborish. keepalive=true — sahifa yopilayotganda ham yetib boradi. */
  async flush(keepalive = false) {
    await this.ready;
    if (!this.queue.length || this._flushing) return;
    this._flushing = true;
    try {
      while (this.queue.length) {
        const chunk = this.queue.slice(0, this.batchSize);
        const ok = await this._post("/api/v1/batch", { events: chunk }, keepalive);
        if (!ok) return; // tarmoq yo'q — keyingi urinishda yuboriladi
        this.queue.splice(0, chunk.length);
      }
    } finally {
      this._flushing = false;
    }
  }

  async _post(path, body, keepalive = false) {
    try {
      const r = await fetch(this.baseUrl + path, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-Api-Key": this.apiKey,
          ...(this.initData ? { "X-Telegram-Init-Data": this.initData } : {}),
        },
        body: JSON.stringify(body),
        keepalive,
      });
      if (r.status >= 400 && r.status < 500) {
        if (this.debug) console.warn("[GBMetrics] rad etildi", r.status, await r.text());
        return true; // noto'g'ri ma'lumotni qayta yubormaymiz
      }
      return r.ok;
    } catch (e) {
      return false;
    }
  }
}

export default GBMetrics;
