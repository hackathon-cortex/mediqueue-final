"""Staff master API endpoints."""

import uuid

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.deps import CurrentUser, get_client_ip, require_permission
from app.modules.staff import service
from app.modules.staff.schemas import StaffCreate, StaffRead, StaffUpdate

router = APIRouter(prefix="/staff", tags=["Staff"])


@router.get("", response_model=list[StaffRead])
async def list_staff(
    role: str | None = Query(default=None),
    department: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    _current_user: CurrentUser = Depends(require_permission("staff:read")),
    db: AsyncSession = Depends(get_db),
) -> list[StaffRead]:
    """List hospital staff filtered by role, department, or status."""
    rows = await service.list_staff(db, role=role, department=department, status_filter=status_filter)
    return [StaffRead.model_validate(r) for r in rows]


@router.post("", response_model=StaffRead, status_code=status.HTTP_201_CREATED)
async def create_staff(
    payload: StaffCreate,
    request: Request,
    current_user: CurrentUser = Depends(require_permission("staff:write")),
    db: AsyncSession = Depends(get_db),
) -> StaffRead:
    """Create a staff record."""
    staff = await service.create_staff_member(
        db,
        payload=payload,
        actor=current_user,
        ip_address=get_client_ip(request),
    )
    return StaffRead.model_validate(staff)


@router.get("/{staff_id}", response_model=StaffRead)
async def get_staff(
    staff_id: uuid.UUID,
    _current_user: CurrentUser = Depends(require_permission("staff:read")),
    db: AsyncSession = Depends(get_db),
) -> StaffRead:
    """Get a staff record by ID."""
    staff = await service.get_staff_by_id(db, staff_id)
    return StaffRead.model_validate(staff)


@router.patch("/{staff_id}", response_model=StaffRead)
async def update_staff(
    staff_id: uuid.UUID,
    payload: StaffUpdate,
    request: Request,
    current_user: CurrentUser = Depends(require_permission("staff:write")),
    db: AsyncSession = Depends(get_db),
) -> StaffRead:
    """Update a staff record."""
    staff = await service.update_staff_member(
        db,
        staff_id=staff_id,
        payload=payload,
        actor=current_user,
        ip_address=get_client_ip(request),
    )
    return StaffRead.model_validate(staff)


@router.delete("/{staff_id}", response_model=StaffRead)
async def delete_staff(
    staff_id: uuid.UUID,
    request: Request,
    current_user: CurrentUser = Depends(require_permission("staff:delete")),
    db: AsyncSession = Depends(get_db),
) -> StaffRead:
    """Soft-delete a staff record."""
    staff = await service.soft_delete_staff_member(
        db,
        staff_id=staff_id,
        actor=current_user,
        ip_address=get_client_ip(request),
    )
    return StaffRead.model_validate(staff)
