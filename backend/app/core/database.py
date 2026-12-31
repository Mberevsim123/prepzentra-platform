"""Async database engine, session factory and declarative base.

The application talks to PostgreSQL through SQLAlchemy's asyncio extension (psycopg 3 in async mode), so request
handlers never block the event loop on database I/O. Only Alembic migrations use a synchronous engine (they run
outside the event loop, see alembic/env.py).
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from datetime import datetime

from sqlalchemy import DateTime, MetaData, event
from sqlalchemy.ext.asyncio import (
    AsyncAttrs,
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column
from sqlalchemy.pool import NullPool

from app.core.config import settings
from app.core.time import utcnow

NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(AsyncAttrs, DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)
    type_annotation_map = {datetime: DateTime(timezone=True)}


def check_in(column: str, values: tuple[str, ...] | list[str]) -> str:
    """SQL for a CHECK constraint restricting a column to an enumerated set of codes."""
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


class UUIDPk:
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)


class Timestamps:
    created_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow, nullable=False)


def _make_engine(url: str) -> AsyncEngine:
    connect_args = {"options": f"-c statement_timeout={settings.DB_STATEMENT_TIMEOUT_MS} -c timezone=UTC",
                    **settings.database_connect_args}
    if settings.DB_NULL_POOL:
        return create_async_engine(url, poolclass=NullPool, connect_args=connect_args)
    return create_async_engine(
        url,
        pool_size=settings.DB_POOL_SIZE,
        max_overflow=settings.DB_MAX_OVERFLOW,
        pool_timeout=settings.DB_POOL_TIMEOUT_SECONDS,
        pool_pre_ping=True,
        pool_recycle=1800,
        connect_args=connect_args,
    )


engine = _make_engine(settings.DATABASE_URL)
# expire_on_commit=False: objects stay readable after commit without an implicit (and, under asyncio, illegal)
# lazy refresh. Relationships that are read after loading are declared lazy="selectin".
SessionLocal = async_sessionmaker(bind=engine, autoflush=True, expire_on_commit=False)


@event.listens_for(Session, "after_rollback")
def _noop_after_rollback(session: Session) -> None:  # pragma: no cover - hook point for metrics
    return None


async def get_db() -> AsyncIterator[AsyncSession]:
    async with SessionLocal() as db:
        try:
            yield db
        finally:
            if db.in_transaction():
                await db.rollback()
