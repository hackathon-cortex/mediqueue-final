"""Staff master and operations API endpoints."""

import uuid
from datetime import date
from typing import Any

from fastapi import APIRouter, Depends, Header, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.deps import (
    CurrentUser,
    get_client_ip,
    require_any_permission,
    require_permission,
)
from app.modules.staff import ops_service, service
from app.modules.staff.schemas import (
    BiometricAttendanceRead,
    BiometricPunchRequest,
    StaffCreate,
    StaffLeaveCreate,
    StaffLeaveDecision,
    StaffLeaveRead,
    StaffRead,
    StaffRosterCreate,
    StaffRosterRead,
    StaffUpdate,
)

router = APIRouter(prefix="/staff", tags=["Staff"])
ops_router = APIRouter(tags=["Staff Operations"])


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


@ops_router.post(
    "/attendance/biometric",
    response_model=BiometricAttendanceRead,
    status_code=status.HTTP_201_CREATED,
)
async def biometric_attendance(
    payload: BiometricPunchRequest,
    request: Request,
    x_device_api_key: str | None = Header(default=None),
    db: AsyncSession = Depends(get_db),
) -> BiometricAttendanceRead:
    """Ingest biometric check-in/out event authenticated with X-Device-API-Key."""
    rec = await ops_service.record_biometric_punch(
        db,
        device_api_key=x_device_api_key,
        payload=payload,
        ip_address=get_client_ip(request),
    )
    return BiometricAttendanceRead.model_validate(rec)


@ops_router.get("/attendance/reports")
async def attendance_reports(
    staff_id: uuid.UUID | None = Query(default=None),
    _current_user: CurrentUser = Depends(require_permission("staff:read")),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """View attendance events, worked minutes, and overtime summary."""
    return await ops_service.get_attendance_report(db, staff_id=staff_id)


@ops_router.post("/rosters", response_model=StaffRosterRead, status_code=status.HTTP_201_CREATED)
async def create_roster(
    payload: StaffRosterCreate,
    request: Request,
    current_user: CurrentUser = Depends(require_any_permission("staff:write", "scheduling:write")),
    db: AsyncSession = Depends(get_db),
) -> StaffRosterRead:
    """Assign staff shift and ward (ward-wise nurse roster)."""
    r = await ops_service.create_roster_assignment(
        db, payload=payload, actor=current_user, ip_address=get_client_ip(request)
    )
    return StaffRosterRead.model_validate(r)


@ops_router.get("/rosters", response_model=list[StaffRosterRead])
async def get_rosters(
    roster_date: date | None = Query(default=None),
    ward_name: str | None = Query(default=None),
    _current_user: CurrentUser = Depends(require_permission("staff:read")),
    db: AsyncSession = Depends(get_db),
) -> list[StaffRosterRead]:
    """List shift and ward-wise staff rosters."""
    rows = await ops_service.list_rosters(db, roster_date=roster_date, ward_name=ward_name)
    return [StaffRosterRead.model_validate(r) for r in rows]


@ops_router.post("/staff/leaves", response_model=StaffLeaveRead, status_code=status.HTTP_201_CREATED)
async def submit_leave(
    payload: StaffLeaveCreate,
    request: Request,
    current_user: CurrentUser = Depends(require_permission("staff:read")),
    db: AsyncSession = Depends(get_db),
) -> StaffLeaveRead:
    """Submit a staff leave request."""
    lv = await ops_service.create_leave_request(
        db, payload=payload, actor=current_user, ip_address=get_client_ip(request)
    )
    return StaffLeaveRead.model_validate(lv)


@ops_router.get("/staff/leaves", response_model=list[StaffLeaveRead])
async def get_leaves(
    status_filter: str | None = Query(default=None, alias="status"),
    _current_user: CurrentUser = Depends(require_permission("staff:read")),
    db: AsyncSession = Depends(get_db),
) -> list[StaffLeaveRead]:
    """List staff leave requests."""
    rows = await ops_service.list_leave_requests(db, status_filter=status_filter)
    return [StaffLeaveRead.model_validate(lv) for lv in rows]


@ops_router.get("/staff/leaves/{leave_id}/substitutes", response_model=list[StaffRead])
async def get_leave_substitutes(
    leave_id: uuid.UUID,
    _current_user: CurrentUser = Depends(require_permission("staff:read")),
    db: AsyncSession = Depends(get_db),
) -> list[StaffRead]:
    """Suggest same-role/same-department substitutes for a leave request."""
    return await ops_service.suggest_substitutes_for_leave(db, leave_id=leave_id)


@ops_router.put("/staff/leaves/{leave_id}/decision", response_model=StaffLeaveRead)
async def decide_leave(
    leave_id: uuid.UUID,
    payload: StaffLeaveDecision,
    request: Request,
    current_user: CurrentUser = Depends(require_any_permission("staff:write", "scheduling:write")),
    db: AsyncSession = Depends(get_db),
) -> StaffLeaveRead:
    """Approve or reject staff leave and reassign scheduled patients to substitute."""
    lv = await ops_service.decide_leave_request(
        db, leave_id=leave_id, payload=payload, actor=current_user, ip_address=get_client_ip(request)
    )
    return StaffLeaveRead.model_validate(lv)
