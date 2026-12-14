"""Clinical API endpoints: vitals, consultations, and visit summaries."""

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.deps import (
    CurrentUser,
    get_client_ip,
    require_any_permission,
    require_permission,
)
from app.modules.clinical import review_service, service
from app.modules.clinical.schemas import (
    ConsultationCreate,
    ConsultationRead,
    ReportReviewActionRequest,
    ReportReviewRead,
    ReportTrendResponse,
    VisitSummaryResponse,
    VitalCreate,
    VitalRead,
)

router = APIRouter(tags=["Clinical"])


@router.post(
    "/visits/{visit_id}/vitals",
    response_model=VitalRead,
    status_code=status.HTTP_201_CREATED,
)
async def record_vitals(
    visit_id: uuid.UUID,
    payload: VitalCreate,
    request: Request,
    current_user: CurrentUser = Depends(require_permission("clinical:write")),
    db: AsyncSession = Depends(get_db),
) -> VitalRead:
    """Record OPD/ICU vitals (nurses only); critical ranges raise alert and bump queue priority."""
    record = await service.record_vitals(
        db,
        visit_id=visit_id,
        payload=payload,
        actor=current_user,
        ip_address=get_client_ip(request),
    )
    return VitalRead.model_validate(record)


@router.get("/visits/{visit_id}/vitals", response_model=list[VitalRead])
async def get_vitals(
    visit_id: uuid.UUID,
    request: Request,
    current_user: CurrentUser = Depends(require_any_permission("clinical:read", "clinical:read_own")),
    db: AsyncSession = Depends(get_db),
) -> list[VitalRead]:
    """Read vitals recorded for a visit."""
    rows = await service.list_visit_vitals(
        db,
        visit_id=visit_id,
        actor=current_user,
        ip_address=get_client_ip(request),
    )
    return [VitalRead.model_validate(r) for r in rows]


@router.post(
    "/consultations",
    response_model=ConsultationRead,
    status_code=status.HTTP_201_CREATED,
)
async def create_consultation(
    payload: ConsultationCreate,
    request: Request,
    current_user: CurrentUser = Depends(require_permission("clinical:write")),
    db: AsyncSession = Depends(get_db),
) -> ConsultationRead:
    """Save doctor diagnosis, notes, and multiple orders; posts consultation fee to bill."""
    consult = await service.create_consultation(
        db,
        payload=payload,
        actor=current_user,
        ip_address=get_client_ip(request),
    )
    return ConsultationRead.model_validate(consult)


@router.get("/visits/{visit_id}/summary", response_model=VisitSummaryResponse)
async def get_visit_summary(
    visit_id: uuid.UUID,
    request: Request,
    current_user: CurrentUser = Depends(require_any_permission("clinical:read", "clinical:read_own")),
    db: AsyncSession = Depends(get_db),
) -> VisitSummaryResponse:
    """Return full clinical visit summary (visit, patient, vitals, consultations, bill)."""
    return await service.get_visit_summary(
        db,
        visit_id=visit_id,
        actor=current_user,
        ip_address=get_client_ip(request),
    )


@router.get("/review-queue", response_model=list[ReportReviewRead])
async def get_review_queue(
    doctor: uuid.UUID | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    _current_user: CurrentUser = Depends(require_any_permission("clinical:read", "clinical:write")),
    db: AsyncSession = Depends(get_db),
) -> list[ReportReviewRead]:
    """List post-publication Section 9 report reviews ordered with critical alerts first."""
    rows = await review_service.list_review_queue(
        db, doctor_id=doctor, status_filter=status_filter
    )
    return [ReportReviewRead.model_validate(r) for r in rows]


@router.post("/reports/{report_id}/review", response_model=ReportReviewRead)
async def review_report(
    report_id: uuid.UUID,
    payload: ReportReviewActionRequest,
    request: Request,
    current_user: CurrentUser = Depends(require_permission("clinical:write")),
    db: AsyncSession = Depends(get_db),
) -> ReportReviewRead:
    """Doctor marks a published lab/radiology report as reviewed."""
    row = await review_service.mark_report_reviewed(
        db,
        report_id=report_id,
        review_notes=payload.review_notes,
        actor=current_user,
        ip_address=get_client_ip(request),
    )
    return ReportReviewRead.model_validate(row)


@router.get("/reports/trends", response_model=ReportTrendResponse)
async def get_report_trends(
    patient_id: uuid.UUID = Query(...),
    current_user: CurrentUser = Depends(require_any_permission("clinical:read", "clinical:read_own")),
    db: AsyncSession = Depends(get_db),
) -> ReportTrendResponse:
    """Compare longitudinal lab values and radiology studies for a patient."""
    if current_user.role == "patient" and current_user.patient_id != patient_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Patients can view only their own report trends",
        )
    return await review_service.compare_patient_report_trends(db, patient_id=patient_id)
