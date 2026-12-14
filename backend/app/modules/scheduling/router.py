"""Doctor scheduling API endpoints."""

import uuid
from datetime import date, datetime, timezone

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.deps import CurrentUser, get_client_ip, require_permission
from app.modules.scheduling import service
from app.modules.scheduling.schemas import (
    CoveringDoctorSuggestion,
    DoctorLeaveCreate,
    DoctorLeaveRead,
    DoctorProfileRead,
    DoctorProfileUpsert,
    DoctorRosterCreate,
    DoctorRosterRead,
    DoctorScheduleResponse,
    DutyStatusResponse,
    DutyStatusUpdate,
    SlotRead,
)
from app.modules.staff.schemas import StaffRead
from app.modules.staff.service import list_doctors_dto

router = APIRouter(tags=["Scheduling"])


@router.get("/doctors", response_model=list[StaffRead])
async def list_doctors_public(
    department: str | None = Query(default=None),
    _current_user: CurrentUser = Depends(require_permission("scheduling:read")),
    db: AsyncSession = Depends(get_db),
) -> list[StaffRead]:
    """List active hospital doctors for slot booking and patient portal."""
    return await list_doctors_dto(db, department=department)


@router.get("/doctors/{doctor_id}/schedule", response_model=DoctorScheduleResponse)
async def get_doctor_schedule(
    doctor_id: uuid.UUID,
    _current_user: CurrentUser = Depends(require_permission("scheduling:read")),
    db: AsyncSession = Depends(get_db),
) -> DoctorScheduleResponse:
    """Return a doctor's profile, weekly rosters, and leave windows."""
    return await service.get_doctor_schedule(db, doctor_id)


@router.put("/doctors/{doctor_id}/profile", response_model=DoctorProfileRead)
async def upsert_doctor_profile(
    doctor_id: uuid.UUID,
    payload: DoctorProfileUpsert,
    request: Request,
    current_user: CurrentUser = Depends(require_permission("scheduling:write")),
    db: AsyncSession = Depends(get_db),
) -> DoctorProfileRead:
    """Create or update a doctor's scheduling profile."""
    profile = await service.upsert_doctor_profile(
        db,
        doctor_id=doctor_id,
        payload=payload,
        actor=current_user,
        ip_address=get_client_ip(request),
    )
    return DoctorProfileRead.model_validate(profile)


@router.put("/doctors/{doctor_id}/duty-status", response_model=DutyStatusResponse)
async def set_duty_status(
    doctor_id: uuid.UUID,
    payload: DutyStatusUpdate,
    request: Request,
    current_user: CurrentUser = Depends(require_permission("scheduling:write")),
    db: AsyncSession = Depends(get_db),
) -> DutyStatusResponse:
    """Set doctor duty status (on_duty, off_duty, on_call) and suggest covering doctors if off duty."""
    return await service.update_duty_status(
        db,
        doctor_id=doctor_id,
        duty_status=payload.duty_status,
        actor=current_user,
        ip_address=get_client_ip(request),
    )


@router.post(
    "/doctors/{doctor_id}/rosters",
    response_model=DoctorRosterRead,
    status_code=status.HTTP_201_CREATED,
)
async def create_roster(
    doctor_id: uuid.UUID,
    payload: DoctorRosterCreate,
    request: Request,
    current_user: CurrentUser = Depends(require_permission("scheduling:write")),
    db: AsyncSession = Depends(get_db),
) -> DoctorRosterRead:
    """Add a weekly shift roster entry for a doctor."""
    roster = await service.add_doctor_roster(
        db,
        doctor_id=doctor_id,
        payload=payload,
        actor=current_user,
        ip_address=get_client_ip(request),
    )
    return DoctorRosterRead.model_validate(roster)


@router.post(
    "/doctors/{doctor_id}/leaves",
    response_model=DoctorLeaveRead,
    status_code=status.HTTP_201_CREATED,
)
async def create_leave(
    doctor_id: uuid.UUID,
    payload: DoctorLeaveCreate,
    request: Request,
    current_user: CurrentUser = Depends(require_permission("scheduling:write")),
    db: AsyncSession = Depends(get_db),
) -> DoctorLeaveRead:
    """Record a doctor leave and block slots for the leave range."""
    leave = await service.create_doctor_leave(
        db,
        doctor_id=doctor_id,
        payload=payload,
        actor=current_user,
        ip_address=get_client_ip(request),
    )
    return DoctorLeaveRead.model_validate(leave)


@router.get("/doctors/{doctor_id}/slots", response_model=list[SlotRead])
async def get_available_slots(
    doctor_id: uuid.UUID,
    slot_date: date | None = Query(default=None, alias="date"),
    _current_user: CurrentUser = Depends(require_permission("scheduling:read")),
    db: AsyncSession = Depends(get_db),
) -> list[SlotRead]:
    """Generate and list appointment slots (free, held, booked, blocked) for a date."""
    target = slot_date or datetime.now(timezone.utc).date()
    slots = await service.get_or_generate_slots(db, doctor_id=doctor_id, slot_date=target)
    return [SlotRead.model_validate(s) for s in slots]


@router.get(
    "/doctors/{doctor_id}/covering-suggestion",
    response_model=list[CoveringDoctorSuggestion],
)
async def get_covering_suggestions(
    doctor_id: uuid.UUID,
    target_date: date | None = Query(default=None, alias="date"),
    _current_user: CurrentUser = Depends(require_permission("scheduling:read")),
    db: AsyncSession = Depends(get_db),
) -> list[CoveringDoctorSuggestion]:
    """Suggest available covering doctors matching specialty."""
    return await service.suggest_covering_doctors(
        db, doctor_id=doctor_id, target_date=target_date
    )
