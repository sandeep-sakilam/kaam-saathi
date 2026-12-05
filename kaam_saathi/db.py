"""Database engine and sessions (SQLAlchemy 2; SQLite by default, PostgreSQL via DATABASE_URL)."""

from __future__ import annotations

import contextlib
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.pool import StaticPool


class Base(DeclarativeBase):
    pass


def utcnow() -> datetime:
    return datetime.now(UTC)


def as_utc(value: datetime | None) -> datetime | None:
    """SQLite drops the timezone; treat naive values read back as UTC."""
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def normalise_url(url: str) -> str:
    """Accept the common PostgreSQL URL spellings and use the psycopg 3 driver."""
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://") :]
    if url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://") :]
    return url


class Database:
    """Owns the engine and the session factory for one app instance."""

    def __init__(self, url: str) -> None:
        self.url = normalise_url(url)
        self.engine = self._make_engine(self.url)
        self.sessionmaker = sessionmaker(self.engine, expire_on_commit=False)
        # In-memory SQLite is one shared connection: serialise units of work across threads
        # (tool calls run in worker threads, several live sessions at once). File SQLite and
        # PostgreSQL have a connection pool and need no lock.
        self._lock: threading.RLock | None = (
            threading.RLock() if self.url in ("sqlite://", "sqlite:///:memory:") else None
        )

    @property
    def dialect(self) -> str:
        return self.engine.dialect.name

    @staticmethod
    def _make_engine(url: str) -> Engine:
        if url.startswith("sqlite"):
            in_memory = url in ("sqlite://", "sqlite:///:memory:")
            if not in_memory:
                path = url.split("sqlite:///", 1)[-1]
                if path:
                    Path(path).parent.mkdir(parents=True, exist_ok=True)
            engine = create_engine(
                url,
                connect_args={"check_same_thread": False},
                poolclass=StaticPool if in_memory else None,
            )

            @event.listens_for(engine, "connect")
            def _sqlite_pragmas(dbapi_conn, _record):  # type: ignore[no-untyped-def]
                cur = dbapi_conn.cursor()
                cur.execute("PRAGMA foreign_keys=ON")
                if not in_memory:
                    cur.execute("PRAGMA journal_mode=WAL")
                    cur.execute("PRAGMA busy_timeout=5000")
                cur.close()

            return engine
        return create_engine(url, pool_pre_ping=True, pool_size=5, max_overflow=5)

    def create_all(self) -> None:
        from kaam_saathi import models  # noqa: F401  (register tables)

        Base.metadata.create_all(self.engine)

    def drop_all(self) -> None:
        from kaam_saathi import models  # noqa: F401

        Base.metadata.drop_all(self.engine)

    @contextmanager
    def session(self) -> Iterator[Session]:
        """A unit of work: commits on success, rolls back on error."""
        lock = self._lock or contextlib.nullcontext()
        with lock:
            s = self.sessionmaker()
            try:
                yield s
                s.commit()
            except BaseException:
                s.rollback()
                raise
            finally:
                s.close()
