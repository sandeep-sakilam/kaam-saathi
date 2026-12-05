"""Browser tests: a real server on a free port (scripted mode) driven by Chromium."""

from __future__ import annotations

import os
import socket
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
import uvicorn

from kaam_saathi.db import Database
from kaam_saathi.main import create_app
from tests.conftest import make_settings

# The cloud build sandbox ships its own Chromium; CI uses `playwright install chromium`.
SANDBOX_CHROMIUM = "/opt/pw-browsers/chromium"


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest.fixture(scope="session")
def base_url(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    db_path = tmp_path_factory.mktemp("e2e") / "e2e.db"
    settings = make_settings(database_url=f"sqlite:///{db_path}", scripted_word_delay=0.04)
    app = create_app(settings, db=Database(settings.database_url))
    port = _free_port()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.time() + 30
    while not server.started:
        if time.time() > deadline:
            raise RuntimeError("e2e server did not start")
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(timeout=10)


@pytest.fixture(scope="session")
def browser() -> Iterator[Any]:
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        kwargs: dict[str, Any] = {}
        exe = os.environ.get("PLAYWRIGHT_CHROMIUM_EXECUTABLE")
        if exe or Path(SANDBOX_CHROMIUM).exists():
            kwargs["executable_path"] = exe or SANDBOX_CHROMIUM
        b = p.chromium.launch(**kwargs)
        yield b
        b.close()


@pytest.fixture
def page(browser: Any, base_url: str) -> Iterator[Any]:
    """A fresh desktop page on reset demo data; fails the test on JavaScript errors."""
    ctx = browser.new_context(viewport={"width": 1280, "height": 900})
    pg = ctx.new_page()
    errors: list[str] = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.request.post(f"{base_url}/api/demo/reset")
    pg.goto(base_url + "/")
    yield pg
    ctx.close()
    assert not errors, errors
