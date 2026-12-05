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
from kaam_saathi.buildinfo import git_sha, short_sha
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
        **extra,
    }


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        yield

    app = FastAPI(title="Kaam-Saathi", version=__version__, lifespan=lifespan)
    app.state.settings = settings
    app.mount("/static", StaticFiles(directory=str(WEB_DIR / "static")), name="static")

    @app.get("/health")
    def health() -> dict[str, Any]:
        return {"status": "ok", "version": __version__, "sha": git_sha(), "mode": settings.mode}

    @app.get("/", response_class=HTMLResponse)
    def technician(request: Request) -> HTMLResponse:
        return templates.TemplateResponse(
            request, "technician.html", page_context(request, settings)
        )

    return app


app = create_app()
