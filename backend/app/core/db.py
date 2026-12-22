"""Async SQLAlchemy engine, session factory, declarative base, and common model mixins."""

import uuid
from collections.abc import AsyncGenerator
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import Boolean, DateTime, ForeignKey, Uuid
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, declared_attr, mapped_column

from app.core.config import settings

IST = ZoneInfo("Asia/Kolkata")


def utc_now() -> datetime:
    """Return current UTC timezone-aware datetime."""
    return datetime.now(timezone.utc)


def ist_now() -> datetime:
    """Return current IST (Asia/Kolkata) timezone-aware datetime."""
    return datetime.now(IST)


def ist_today() -> date:
    """Return current date in IST (Asia/Kolkata)."""
    return datetime.now(IST).date()


class Base(DeclarativeBase):
    """Base declarative class for all HMS ORM models."""


class UUIDMixin:
    """Primary key UUIDv4 mixin."""

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )


class TimestampMixin:
    """UTC created_at and updated_at timestamp mixin."""

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        onupdate=utc_now,
        nullable=False,
    )


class SoftDeleteMixin:
    """Soft-delete mixin. Hard deletes are prohibited across all domain models."""

    is_deleted: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    deleted_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)


class BaseModelMixin(UUIDMixin, TimestampMixin, SoftDeleteMixin):
    """Standard mixin combining UUID PK, UTC timestamps, and soft delete."""


class ClinicalRecordMixin:
    """Mixin ensuring every clinical entity carries patient_id and visit_id."""

    @declared_attr
    def patient_id(cls) -> Mapped[uuid.UUID]:
        return mapped_column(
            Uuid(as_uuid=True),
            ForeignKey(
                "patients.id",
                name=f"fk_{cls.__tablename__}_patient_id",
                ondelete="RESTRICT",
            ),
            nullable=False,
            index=True,
        )

    @declared_attr
    def visit_id(cls) -> Mapped[uuid.UUID]:
        return mapped_column(
            Uuid(as_uuid=True),
            ForeignKey(
                "visits.id",
                name=f"fk_{cls.__tablename__}_visit_id",
                ondelete="RESTRICT",
            ),
            nullable=False,
            index=True,
        )


_engine_kwargs: dict[str, object] = {
    "echo": False,
    "pool_pre_ping": True,
}
if not settings.DATABASE_URL.startswith("sqlite"):
    _engine_kwargs.update(
        {
            "pool_size": settings.DB_POOL_SIZE,
            "max_overflow": settings.DB_MAX_OVERFLOW,
            "pool_timeout": settings.DB_POOL_TIMEOUT,
            "pool_recycle": settings.DB_POOL_RECYCLE,
        }
    )

engine = create_async_engine(settings.DATABASE_URL, **_engine_kwargs)

AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False,
)

_session_factory_override: async_sessionmaker[AsyncSession] | None = None


def set_session_factory_override(factory: async_sessionmaker[AsyncSession] | None) -> None:
    """Allow isolated tests to route event-bus DB writes to the active test session factory."""
    global _session_factory_override
    _session_factory_override = factory


def get_active_session_factory() -> async_sessionmaker[AsyncSession]:
    """Return active async session factory (prod or test override)."""
    return _session_factory_override or AsyncSessionLocal


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """Yield an async database session."""
    async with AsyncSessionLocal() as session:
        yield session
