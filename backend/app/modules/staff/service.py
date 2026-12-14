"""Staff master service layer."""

import uuid
from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import serialize_model, write_audit
from app.core.deps import CurrentUser
from app.core.ids import next_business_id
from app.modules.auth.service import create_user_account
from app.modules.staff.models import Staff
from app.modules.staff.schemas import StaffCreate, StaffRead, StaffUpdate


async def list_staff(
    db: AsyncSession,
    *,
    role: str | None = None,
    department: str | None = None,
    status_filter: str | None = None,
) -> list[Staff]:
    """List non-deleted staff records with optional filters."""
    stmt = select(Staff).where(Staff.is_deleted.is_(False)).order_by(Staff.staff_code)
    if role:
        stmt = stmt.where(Staff.role_name == role)
    if department:
        stmt = stmt.where(Staff.department == department)
    if status_filter:
        stmt = stmt.where(Staff.status == status_filter)
    return list((await db.execute(stmt)).scalars().all())


async def get_staff_by_id(db: AsyncSession, staff_id: uuid.UUID) -> Staff:
    """Return a single active staff record or raise 404."""
    staff = (
        await db.execute(
            select(Staff).where(Staff.id == staff_id, Staff.is_deleted.is_(False))
        )
    ).scalar_one_or_none()
    if staff is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Staff member not found")
    return staff


async def get_staff_dto(db: AsyncSession, staff_id: uuid.UUID) -> StaffRead:
    """Cross-module safe service returning a Pydantic StaffRead DTO."""
    staff = await get_staff_by_id(db, staff_id)
    return StaffRead.model_validate(staff)


async def list_doctors_dto(
    db: AsyncSession,
    *,
    specialization: str | None = None,
    department: str | None = None,
) -> list[StaffRead]:
    """Cross-module safe service returning active doctor StaffRead DTOs."""
    stmt = select(Staff).where(
        Staff.is_deleted.is_(False),
        Staff.role_name == "doctor",
        Staff.status == "active",
    )
    if specialization:
        stmt = stmt.where(Staff.specialization.ilike(f"%{specialization}%"))
    if department:
        stmt = stmt.where(Staff.department.ilike(f"%{department}%"))
    rows = (await db.execute(stmt.order_by(Staff.full_name))).scalars().all()
    return [StaffRead.model_validate(r) for r in rows]


async def create_staff_member(
    db: AsyncSession,
    *,
    payload: StaffCreate,
    actor: CurrentUser | None,
    ip_address: str,
) -> Staff:
    """Create a new staff record, optionally creating a UserAccount, and audit it."""
    staff_code = await next_business_id(db, "STF")
    staff = Staff(
        staff_code=staff_code,
        full_name=payload.full_name,
        role_name=payload.role_name,
        department=payload.department,
        specialization=payload.specialization,
        registration_number=payload.registration_number,
        phone=payload.phone,
        email=str(payload.email) if payload.email else None,
        joining_date=payload.joining_date,
        status=payload.status,
    )
    db.add(staff)
    await db.flush()

    if payload.username:
        user = await create_user_account(
            db,
            username=payload.username,
            role_name=payload.role_name,
            password=payload.password,
            phone=payload.phone,
            email=str(payload.email) if payload.email else None,
            admin_level=payload.admin_level,
            staff_id=staff.id,
        )
        staff.user_id = user.id
        await db.flush()

    await write_audit(
        db,
        user_id=actor.id if actor else None,
        user_role=actor.role if actor else None,
        action="create",
        entity_type="staff",
        entity_id=staff.id,
        after=serialize_model(staff),
        ip_address=ip_address,
    )
    await db.commit()
    await db.refresh(staff)
    return staff


async def update_staff_member(
    db: AsyncSession,
    *,
    staff_id: uuid.UUID,
    payload: StaffUpdate,
    actor: CurrentUser,
    ip_address: str,
) -> Staff:
    """Update mutable staff attributes and record before/after audit state."""
    staff = await get_staff_by_id(db, staff_id)
    before = serialize_model(staff)

    updates = payload.model_dump(exclude_unset=True)
    for field, value in updates.items():
        if field == "email" and value is not None:
            value = str(value)
        setattr(staff, field, value)

    await db.flush()
    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action="update",
        entity_type="staff",
        entity_id=staff.id,
        before=before,
        after=serialize_model(staff),
        ip_address=ip_address,
    )
    await db.commit()
    await db.refresh(staff)
    return staff


async def soft_delete_staff_member(
    db: AsyncSession,
    *,
    staff_id: uuid.UUID,
    actor: CurrentUser,
    ip_address: str,
) -> Staff:
    """Soft-delete a staff member (hard deletes are never performed)."""
    staff = await get_staff_by_id(db, staff_id)
    before = serialize_model(staff)

    staff.is_deleted = True
    staff.deleted_at = datetime.now(timezone.utc)
    staff.deleted_by = actor.id
    staff.status = "inactive"
    await db.flush()

    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action="delete",
        entity_type="staff",
        entity_id=staff.id,
        before=before,
        after=serialize_model(staff),
        ip_address=ip_address,
    )
    await db.commit()
    return staff
