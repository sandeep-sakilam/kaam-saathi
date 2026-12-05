"""K12: deployment helpers (smoke scripts, Cloud Build config, PostgreSQL URL handling)."""

from __future__ import annotations

import argparse
import asyncio
import importlib.util
import socket
import subprocess
import threading
import time
from pathlib import Path
from types import ModuleType

import uvicorn

from kaam_saathi.db import Database, normalise_url
from kaam_saathi.main import create_app
from tests.conftest import make_settings

ROOT = Path(__file__).resolve().parents[1]


def _load(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_smoke_live_scripted_against_a_running_server(db: Database) -> None:
    smoke = _load("smoke_live")
    app = create_app(make_settings(scripted_word_delay=0.01), db=db)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.time() + 20
    while not server.started and time.time() < deadline:
        time.sleep(0.05)
    try:
        args = argparse.Namespace(
            url=f"http://127.0.0.1:{port}", mode="scripted", barge_in_wav=None,
            require_interrupt=False, timeout=15.0,
        )  # fmt: skip
        assert asyncio.run(smoke.run(args)) == 0
    finally:
        server.should_exit = True
        thread.join(10)


def test_ws_url() -> None:
    smoke = _load("smoke_live")
    assert smoke.ws_url("https://ks-abc.a.run.app/") == "wss://ks-abc.a.run.app/ws/live"
    assert smoke.ws_url("http://localhost:8080") == "ws://localhost:8080/ws/live"


def test_smoke_deploy_script_is_valid_bash() -> None:
    subprocess.run(["bash", "-n", str(ROOT / "scripts" / "smoke_deploy.sh")], check=True)


def test_cloudbuild_passes_the_commit_sha() -> None:
    text = (ROOT / "cloudbuild.yaml").read_text()
    assert "--build-arg" in text and "GIT_SHA=$COMMIT_SHA" in text
    code = [
        ln
        for ln in (ROOT / "Dockerfile").read_text().splitlines()
        if not ln.lstrip().startswith("#")
    ]
    assert not any("--mount" in ln for ln in code)


def test_cloud_sql_socket_url_is_normalised() -> None:
    url = "postgresql://kaam:pw@/kaam?host=/cloudsql/proj:asia-south1:ks-db"
    assert (
        normalise_url(url)
        == "postgresql+psycopg://kaam:pw@/kaam?host=/cloudsql/proj:asia-south1:ks-db"
    )
    assert normalise_url("postgres://u:p@h/d").startswith("postgresql+psycopg://")
