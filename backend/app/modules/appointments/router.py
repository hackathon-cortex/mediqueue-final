"""Appointments and live consultation queue API endpoints."""

import uuid
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.deps import (
    CurrentUser,
    get_client_ip,
    require_any_permission,
    require_permission,
)
from app.modules.appointments import service
from app.modules.appointments.schemas import (
    AppointmentBookingResponse,
    AppointmentBookRequest,
    AppointmentCancelRequest,
    AppointmentRead,
    CancellationPreviewResponse,
    CancellationSummaryResponse,
    CheckInResponse,
    QueueListResponse,
    QueueReturnRequest,
    QueueTokenRead,
    ReferralCreateRequest,
    ReferralResponse,
    VisitRead,
)

router = APIRouter(tags=["Appointments & Queue"])


@router.get("/visits", response_model=list[VisitRead])
async def list_visits(
    visit_code: str | None = Query(default=None),
    patient_id: uuid.UUID | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    current_user: CurrentUser = Depends(
        require_any_permission("appointments:read", "appointments:read_own")
    ),
    db: AsyncSession = Depends(get_db),
) -> list[VisitRead]:
    """List visits filtered by visit_code, patient_id, or status."""
    rows = await service.list_visits(
        db,
        visit_code=visit_code,
        patient_id=patient_id,
        status_filter=status_filter,
        actor=current_user,
    )
    return await service.enrich_visits(db, rows)


@router.post(
    "/appointments",
    response_model=AppointmentBookingResponse,
    status_code=status.HTTP_201_CREATED,
)
async def book_appointment(
    payload: AppointmentBookRequest,
    request: Request,
    current_user: CurrentUser = Depends(
        require_any_permission("appointments:write", "appointments:write_own")
    ),
    db: AsyncSession = Depends(get_db),
) -> AppointmentBookingResponse:
    """Book an appointment (10-min slot hold), walk-in, or emergency bypass."""
    if payload.booking_mode in ("walk_in", "emergency") and not current_user.has_permission(
        "appointments:write"
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Staff permission required for walk-in or emergency booking",
        )
    return await service.book_appointment(
        db,
        payload=payload,
        actor=current_user,
        ip_address=get_client_ip(request),
    )


@router.post("/appointments/{appointment_id}/cancel", response_model=CancellationSummaryResponse)
async def cancel_appointment(
    appointment_id: uuid.UUID,
    payload: AppointmentCancelRequest,
    request: Request,
    current_user: CurrentUser = Depends(
        require_any_permission("appointments:write", "appointments:write_own")
    ),
    db: AsyncSession = Depends(get_db),
) -> CancellationSummaryResponse:
    """Atomically cancel an appointment and dependent visit records in one transaction."""
    return await service.cancel_appointment(
        db,
        appointment_id=appointment_id,
        reason=payload.reason,
        actor=current_user,
        ip_address=get_client_ip(request),
    )


@router.get("/visits/{visit_id}/cancellation-preview", response_model=CancellationPreviewResponse)
async def cancellation_preview(
    visit_id: uuid.UUID,
    current_user: CurrentUser = Depends(
        require_any_permission("appointments:read", "appointments:read_own")
    ),
    db: AsyncSession = Depends(get_db),
) -> CancellationPreviewResponse:
    """Return read-only refund amount and cancellation eligibility before confirming."""
    return await service.preview_visit_cancellation(
        db,
        visit_id=visit_id,
        actor=current_user,
    )


@router.post("/visits/{visit_id}/cancel", response_model=CancellationSummaryResponse)
async def cancel_visit(
    visit_id: uuid.UUID,
    payload: AppointmentCancelRequest,
    request: Request,
    current_user: CurrentUser = Depends(
        require_any_permission("appointments:write", "appointments:write_own")
    ),
    db: AsyncSession = Depends(get_db),
) -> CancellationSummaryResponse:
    """Atomically cancel a visit and all dependent records in one transaction."""
    return await service.cancel_visit(
        db,
        visit_id=visit_id,
        reason=payload.reason,
        actor=current_user,
        ip_address=get_client_ip(request),
    )


@router.post("/visits/{visit_id}/check-in", response_model=CheckInResponse)
async def check_in_visit(
    visit_id: uuid.UUID,
    request: Request,
    current_user: CurrentUser = Depends(require_permission("appointments:write")),
    db: AsyncSession = Depends(get_db),
) -> CheckInResponse:
    """Mark patient arrival, issue token if missing, and notify nurse station."""
    return await service.check_in_visit(
        db,
        visit_id=visit_id,
        actor=current_user,
        ip_address=get_client_ip(request),
    )


@router.get("/queue", response_model=QueueListResponse)
async def get_queue(
    doctor: uuid.UUID = Query(...),
    queue_date: date | None = Query(default=None, alias="date"),
    current_user: CurrentUser = Depends(require_permission("queue:read")),
    db: AsyncSession = Depends(get_db),
) -> QueueListResponse:
    """Return live priority-ordered queue for a doctor (scoped to own tokens for patients)."""
    queue = await service.get_doctor_queue(db, doctor_id=doctor, queue_date=queue_date)
    if current_user.role == "patient":
        if current_user.patient_id is None:
            queue.items = []
        else:
            queue.items = [
                item for item in queue.items if item.patient_id == current_user.patient_id
            ]
    return queue


@router.post("/doctors/{doctor_id}/next-patient", response_model=QueueTokenRead)
async def call_next_patient(
    doctor_id: uuid.UUID,
    request: Request,
    queue_date: date | None = Query(default=None, alias="date"),
    current_user: CurrentUser = Depends(require_permission("queue:manage")),
    db: AsyncSession = Depends(get_db),
) -> QueueTokenRead:
    """Call the highest-priority waiting patient for the doctor."""
    return await service.call_next_patient(
        db,
        doctor_id=doctor_id,
        queue_date=queue_date,
        actor=current_user,
        ip_address=get_client_ip(request),
    )


@router.post("/queue/{token_id}/return", response_model=QueueTokenRead)
async def return_wrong_assignment(
    token_id: uuid.UUID,
    payload: QueueReturnRequest,
    request: Request,
    current_user: CurrentUser = Depends(
        require_any_permission("consultations:write", "clinical:write")
    ),
    db: AsyncSession = Depends(get_db),
) -> QueueTokenRead:
    """Return a wrongly assigned patient token to reassignment or another doctor."""
    return await service.return_wrong_assignment(
        db,
        token_id=token_id,
        payload=payload,
        actor=current_user,
        ip_address=get_client_ip(request),
    )


@router.post(
    "/visits/{visit_id}/refer",
    response_model=ReferralResponse,
    status_code=status.HTTP_201_CREATED,
)
async def refer_patient(
    visit_id: uuid.UUID,
    payload: ReferralCreateRequest,
    request: Request,
    current_user: CurrentUser = Depends(require_permission("clinical:write")),
    db: AsyncSession = Depends(get_db),
) -> ReferralResponse:
    """Refer an active visit to another doctor/department without creating a duplicate visit."""
    return await service.refer_patient(
        db,
        visit_id=visit_id,
        payload=payload,
        actor=current_user,
        ip_address=get_client_ip(request),
    )
