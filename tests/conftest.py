from __future__ import annotations

import os
from collections.abc import Iterator

os.environ.setdefault("APP_ENV", "test")
os.environ["GEMINI_API_KEY"] = ""

import pytest
from fastapi.testclient import TestClient

from kaam_saathi.db import Database
from kaam_saathi.demo.seed import seed_if_empty
from kaam_saathi.main import create_app
from kaam_saathi.settings import Settings

# Set TEST_DATABASE_URL (e.g. postgresql+psycopg://kaam:kaam@localhost/kaam_test)
# to run the suite on PostgreSQL.
TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL", "sqlite://")


def make_settings(**overrides: object) -> Settings:
    base: dict[str, object] = {
        "gemini_api_key": "",
        "gemini_vertex_project": "",
        "database_url": TEST_DATABASE_URL,
    }
    base.update(overrides)
    return Settings(**base)  # type: ignore[arg-type]


_TEMPLATE: Database | None = None


def _template() -> Database:
    """A seeded and indexed in-memory SQLite database, copied into each test (fast)."""
    global _TEMPLATE
    if _TEMPLATE is None:
        from kaam_saathi.knowledge.embeddings import MockEmbedder
        from kaam_saathi.knowledge.service import KnowledgeService

        _TEMPLATE = Database("sqlite://")
        _TEMPLATE.create_all()
        seed_if_empty(_TEMPLATE)
        ks = KnowledgeService(_TEMPLATE, MockEmbedder())
        ks.ensure_indexed()
        ks.embed_missing()
    return _TEMPLATE


@pytest.fixture
def db() -> Iterator[Database]:
    if TEST_DATABASE_URL.startswith("sqlite"):
        database = Database("sqlite://")
        src = _template().engine.raw_connection()
        dst = database.engine.raw_connection()
        try:
            src.driver_connection.backup(dst.driver_connection)  # type: ignore[union-attr]
        finally:
            src.close()
            dst.close()
    else:
        database = Database(TEST_DATABASE_URL)
        database.drop_all()
        database.create_all()
        seed_if_empty(database)
    yield database
    database.engine.dispose()


@pytest.fixture
def client(db: Database) -> Iterator[TestClient]:
    app = create_app(make_settings(), db=db)
    with TestClient(app) as c:
        yield c
