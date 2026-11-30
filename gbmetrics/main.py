"""GBMetrics — Gymbos ilovasi va Telegram boti uchun metrika + CRM servisi.

Ishga tushirish:  uvicorn gbmetrics.main:app --reload
"""
from __future__ import annotations

import asyncio
import contextlib
import logging
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles

from .auth import LoginRequired
from .db import create_all
from .jobs import scheduler_loop
from .routers import admin_api, dashboard, ingest

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
BASE = Path(__file__).parent


def create_app(start_scheduler: bool = True) -> FastAPI:
    @contextlib.asynccontextmanager
    async def lifespan(_: FastAPI):
        create_all()
        task = asyncio.create_task(scheduler_loop()) if start_scheduler else None
        yield
        if task:
            task.cancel()

    app = FastAPI(
        title="GBMetrics API",
        description="Gymbos ilovasi va Telegram boti uchun metrika, CRM va tavsiyalar",
        version="1.0.0",
        lifespan=lifespan,
    )
    # Veb-ilova (brauzer) to'g'ridan-to'g'ri /api/v1/track ga yubora olishi uchun
    app.add_middleware(
        CORSMiddleware, allow_origins=["*"], allow_methods=["POST", "GET"],
        allow_headers=["X-Api-Key", "Content-Type", "Authorization", "X-Telegram-Init-Data"],
    )
    app.mount("/static", StaticFiles(directory=BASE / "static"), name="static")
    app.include_router(ingest.router)
    app.include_router(admin_api.router)
    app.include_router(dashboard.router)

    @app.exception_handler(LoginRequired)
    async def _login_redirect(request: Request, _exc: LoginRequired):
        return RedirectResponse(f"/login?next={request.url.path}", status_code=303)

    @app.get("/health", include_in_schema=False)
    def health():
        return {"ok": True}

    return app


app = create_app()
