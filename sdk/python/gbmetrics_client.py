"""GBMetrics klienti — Gymbos BACKEND serveri uchun (Django, FastAPI, Flask...). Faqat standart kutubxona.

    from gbmetrics_client import GBMetricsClient
    gb = GBMetricsClient("https://metrics.gymbos.uz", api_key="sk_backend_...")

    # Ro'yxatdan o'tganda: telefon raqami bilan identify -> bot profili bilan birlashadi
    gb.identify(external_id=user.id, phone=user.phone, traits={"first_name": user.first_name})

    # Zalga kirganda (QR / turniket)
    gb.track("checkin", external_id=user.id, properties={"branch": "Chilonzor", "method": "qr"})

    # To'lov o'tganda
    gb.track("membership_purchased", external_id=user.id, event_id=f"pay-{payment.id}",
             properties={"plan": "Standart", "price": 300000, "duration_days": 30})

    # Ilovada "Telegramni ulash" tugmasi uchun havola
    url = gb.link_url(external_id=user.id)   # -> https://t.me/gymbos_bot?start=link_...

Xatolar istisno chiqarmaydi (asosiy biznes jarayoni to'xtab qolmasligi uchun), faqat log yoziladi.
`event_id` bering — tarmoq xatosidan keyin qayta yuborilsa ham ikki marta sanalmaydi.
"""
from __future__ import annotations

import json
import logging
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from typing import Any

log = logging.getLogger("gbmetrics.client")


class GBMetricsClient:
    def __init__(self, base_url: str, api_key: str, timeout: float = 5.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.timeout = timeout

    def _request(self, method: str, path: str, body: dict | None = None, params: dict | None = None) -> Any:
        url = self.base_url + path
        if params:
            url += "?" + urllib.parse.urlencode({k: v for k, v in params.items() if v is not None})
        data = json.dumps(body, ensure_ascii=False, default=str).encode() if body is not None else None
        req = urllib.request.Request(url, data=data, method=method, headers={
            "X-Api-Key": self.api_key, "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                return json.loads(r.read() or b"null")
        except urllib.error.HTTPError as exc:
            if exc.code != 404:
                log.warning("GBMetrics %s %s -> %s %s", method, path, exc.code, exc.read()[:300])
        except (urllib.error.URLError, TimeoutError) as exc:
            log.warning("GBMetrics ishlamayapti: %s", exc)
        return None

    @staticmethod
    def _user(external_id=None, telegram_id=None, phone=None, anonymous_id=None) -> dict:
        u = {"external_id": str(external_id) if external_id is not None else None,
             "telegram_id": telegram_id, "phone": phone, "anonymous_id": anonymous_id}
        return {k: v for k, v in u.items() if v is not None}

    def track(self, event: str, *, external_id=None, telegram_id=None, phone=None, properties: dict | None = None,
              traits: dict | None = None, event_id: str | None = None, timestamp: datetime | None = None):
        body = {
            "event": event,
            "user": self._user(external_id, telegram_id, phone),
            "properties": properties or {},
            "traits": traits or {},
            "timestamp": (timestamp or datetime.now(timezone.utc)).isoformat(),
        }
        if event_id:
            body["event_id"] = str(event_id)
        return self._request("POST", "/api/v1/track", body)

    def batch(self, events: list[dict]):
        """events: [{"event": ..., "user": {...}, "properties": {...}}, ...] — 500 tagacha."""
        return self._request("POST", "/api/v1/batch", {"events": events})

    def identify(self, *, external_id=None, telegram_id=None, phone=None, traits: dict | None = None):
        return self._request("POST", "/api/v1/identify",
                             {"user": self._user(external_id, telegram_id, phone), "traits": traits or {}})

    def membership(self, *, plan: str, price: float, external_id=None, phone=None, duration_days: int = 30,
                   start_date: str | None = None, end_date: str | None = None, currency: str = "UZS"):
        """Abonementni to'g'ridan-to'g'ri qo'shish (membership_purchased eventi o'rniga)."""
        return self._request("POST", "/api/v1/memberships", {
            "user": self._user(external_id, None, phone), "plan": plan, "price": price, "currency": currency,
            "duration_days": duration_days, "start_date": start_date, "end_date": end_date})

    def link_url(self, *, external_id) -> str | None:
        r = self._request("POST", "/api/v1/link-token", {"external_id": str(external_id)})
        return r["url"] if r else None

    def profile(self, *, external_id=None, telegram_id=None, phone=None) -> dict | None:
        return self._request("GET", "/api/v1/profile", params={
            "external_id": external_id, "telegram_id": telegram_id, "phone": phone})
