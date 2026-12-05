"""FastAPI application factory."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from kaam_saathi import __version__
from kaam_saathi.api import cmms as cmms_api
from kaam_saathi.api import console as console_api
from kaam_saathi.api import knowledge as knowledge_api
from kaam_saathi.api import live_ws
from kaam_saathi.api import plant as plant_api
from kaam_saathi.buildinfo import git_sha, short_sha
from kaam_saathi.db import Database
from kaam_saathi.demo.plant import POLICY
from kaam_saathi.demo.seed import seed_if_empty
from kaam_saathi.services import build_services, start_indexing
from kaam_saathi.settings import Settings, get_settings

WEB_DIR = Path(__file__).resolve().parent / "web"
templates = Jinja2Templates(directory=str(WEB_DIR / "templates"))


def page_context(request: Request, settings: Settings, **extra: Any) -> dict[str, Any]:
    """Common context for every page: mode banner and build identity footer."""
    return {
        "request": request,
        "mode": settings.mode,
        "sha": git_sha(),
        "short_sha": short_sha(),
        "version": __version__,
        "live_model": settings.gemini_live_model if settings.gemini_key_set else "scripted-demo",
        "console_url": "/console",
        **extra,
    }


def create_app(settings: Settings | None = None, db: Database | None = None) -> FastAPI:
    settings = settings or get_settings()
    database = db or Database(settings.database_url)
    services = build_services(settings, database)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        database.create_all()
        if settings.seed_demo:
            seed_if_empty(database)
        start_indexing(services, background=settings.app_env != "test")
        yield

    app = FastAPI(title="Kaam-Saathi", version=__version__, lifespan=lifespan)
    app.state.settings = settings
    app.state.db = database
    app.state.services = services
    app.include_router(plant_api.router)
    app.include_router(knowledge_api.router)
    app.include_router(cmms_api.router)
    app.include_router(live_ws.router)
    app.include_router(console_api.router)
    app.mount("/static", StaticFiles(directory=str(WEB_DIR / "static")), name="static")

    @app.get("/health")
    def health() -> dict[str, Any]:
        return {"status": "ok", "version": __version__, "sha": git_sha(), "mode": settings.mode}

    @app.get("/api/status")
    def status() -> dict[str, Any]:
        return {
            "mode": settings.mode,
            "version": __version__,
            "sha": git_sha(),
            "adapters": services.adapters(),
            "knowledge": {
                "chunks": len(services.knowledge.chunks),
                "index_version": services.knowledge.version,
            },
        }

    @app.get("/", response_class=HTMLResponse)
    def technician(request: Request) -> HTMLResponse:
        return templates.TemplateResponse(
            request, "technician.html", page_context(request, settings)
        )

    @app.get("/console", response_class=HTMLResponse)
    def console(request: Request) -> HTMLResponse:
        return templates.TemplateResponse(
            request, "console.html", page_context(request, settings, policy=vars(POLICY))
        )

    return app


app = create_app()
