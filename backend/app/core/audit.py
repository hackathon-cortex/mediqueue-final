"""Immutable audit trail model, helper functions, and query endpoint."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy import JSON, DateTime, String, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, UUIDMixin, get_db, utc_now


class AuditLog(Base, UUIDMixin):
    """Append-only audit log recording create, update, delete, and clinical read events."""

    __tablename__ = "audit_logs"

    user_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True, index=True)
    user_role: Mapped[str | None] = mapped_column(String(64), nullable=True)
    action: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    entity_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    entity_id: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    before_data: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    after_data: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    ip_address: Mapped[str | None] = mapped_column(String(64), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(String(256), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        nullable=False,
        index=True,
    )


def _json_safe(value: Any) -> Any:
    """Convert ORM field values into JSON-serializable primitives."""
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, (uuid.UUID, Decimal)):
        return str(value)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    return str(value)


def serialize_model(instance: Any, *, exclude: set[str] | None = None) -> dict[str, Any]:
    """Serialize an ORM model's mapped columns into a JSON-safe dictionary."""
    if instance is None:
        return {}
    skip = {"password_hash", "biometric_token_hash", "otp_hash"} | (exclude or set())
    result: dict[str, Any] = {}
    mapper = getattr(instance.__class__, "__table__", None)
    if mapper is None:
        return {}
    for col in mapper.columns:
        if col.name in skip:
            continue
        result[col.name] = _json_safe(getattr(instance, col.name, None))
    return result


async def write_audit(
    db: AsyncSession,
    *,
    user_id: uuid.UUID | None,
    user_role: str | None,
    action: str,
    entity_type: str,
    entity_id: str | uuid.UUID | None = None,
    before: dict[str, Any] | None = None,
    after: dict[str, Any] | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> AuditLog:
    """Append an entry to audit_logs within the active database session."""
    entry = AuditLog(
        user_id=user_id,
        user_role=user_role,
        action=action,
        entity_type=entity_type,
        entity_id=str(entity_id) if entity_id is not None else None,
        before_data=_json_safe(before) if before is not None else None,
        after_data=_json_safe(after) if after is not None else None,
        ip_address=ip_address,
        user_agent=user_agent[:256] if user_agent else None,
    )
    db.add(entry)
    await db.flush()
    return entry


class AuditLogRead(BaseModel):
    """Public schema for reading audit logs."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    user_id: uuid.UUID | None
    user_role: str | None
    action: str
    entity_type: str
    entity_id: str | None
    before_data: dict[str, Any] | None
    after_data: dict[str, Any] | None
    ip_address: str | None
    user_agent: str | None
    created_at: datetime


audit_router = APIRouter(tags=["Audit"])


def build_audit_router(require_permission_fn: Any) -> APIRouter:
    """Attach GET /audit-logs with permission enforcement."""

    @audit_router.get("/audit-logs", response_model=list[AuditLogRead])
    async def list_audit_logs(
        entity_type: str | None = Query(default=None),
        entity_id: str | None = Query(default=None),
        action: str | None = Query(default=None),
        user_id: uuid.UUID | None = Query(default=None),
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        _current_user: Any = Depends(require_permission_fn("audit:read")),
        db: AsyncSession = Depends(get_db),
    ) -> list[AuditLog]:
        """Return filtered audit trail records."""
        stmt = select(AuditLog).order_by(AuditLog.created_at.desc())
        if entity_type:
            stmt = stmt.where(AuditLog.entity_type == entity_type)
        if entity_id:
            stmt = stmt.where(AuditLog.entity_id == entity_id)
        if action:
            stmt = stmt.where(AuditLog.action == action)
        if user_id:
            stmt = stmt.where(AuditLog.user_id == user_id)
        stmt = stmt.offset(offset).limit(limit)
        result = await db.execute(stmt)
        return list(result.scalars().all())

    return audit_router
