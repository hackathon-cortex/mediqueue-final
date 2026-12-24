"""Beds, admissions, transfers, discharge, housekeeping tasks, and metrics API endpoints."""

import uuid
from datetime import date

from fastapi import APIRouter, Depends, Query, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.deps import (
    CurrentUser,
    get_client_ip,
    require_any_permission,
    require_permission,
)
from app.modules.beds import service
from app.modules.beds.schemas import (
    AdmissionBillingPreviewResponse,
    AdmissionCreate,
    AdmissionRead,
    BedCheckInRequest,
    BedCreate,
    BedMetricsResponse,
    BedRead,
    BedReserveRequest,
    BedStatusUpdateRequest,
    BedTransferRequest,
    DischargeRequest,
    HospitalTaskRead,
    TaskCreate,
    TaskStatusUpdate,
)

router = APIRouter(tags=["Beds & Admissions"])


@router.get("/beds", response_model=list[BedRead])
async def list_beds(
    bed_type: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    _current_user: CurrentUser = Depends(require_permission("beds:read")),
    db: AsyncSession = Depends(get_db),
) -> list[BedRead]:
    """List hospital beds and their live status."""
    rows = await service.list_beds(db, bed_type=bed_type, status_filter=status_filter)
    return [BedRead.model_validate(b) for b in rows]


@router.post("/beds", response_model=BedRead, status_code=status.HTTP_201_CREATED)
async def create_bed(
    payload: BedCreate,
    request: Request,
    current_user: CurrentUser = Depends(require_permission("beds:manage")),
    db: AsyncSession = Depends(get_db),
) -> BedRead:
    """Create a bed in the hospital bed master."""
    bed = await service.create_bed(
        db, payload=payload, actor=current_user, ip_address=get_client_ip(request)
    )
    return BedRead.model_validate(bed)


@router.get("/beds/suggest", response_model=list[BedRead])
async def suggest_beds(
    bed_type: str = Query(default="general"),
    equipment: str | None = Query(default=None),
    _current_user: CurrentUser = Depends(require_permission("beds:read")),
    db: AsyncSession = Depends(get_db),
) -> list[BedRead]:
    """Best-fit bed suggestion by ward type and required equipment."""
    eq_list = [e.strip() for e in (equipment or "").split(",") if e.strip()]
    rows = await service.suggest_best_fit_beds(db, bed_type=bed_type, required_equipment=eq_list)
    return [BedRead.model_validate(b) for b in rows]


@router.get("/beds/waiting-list", response_model=list[AdmissionRead])
async def waiting_list(
    _current_user: CurrentUser = Depends(require_permission("beds:read")),
    db: AsyncSession = Depends(get_db),
) -> list[AdmissionRead]:
    """List admissions waiting for bed assignment."""
    rows = await service.list_admissions(db, status_filter="waiting")
    return [AdmissionRead.model_validate(a) for a in rows]


@router.get("/beds/metrics", response_model=BedMetricsResponse)
async def get_metrics(
    _current_user: CurrentUser = Depends(require_permission("beds:read")),
    db: AsyncSession = Depends(get_db),
) -> BedMetricsResponse:
    """Return occupancy %, average LOS, discharges, and cleaning turnaround minutes."""
    return await service.get_bed_metrics(db)


@router.post("/admissions", response_model=AdmissionRead, status_code=status.HTTP_201_CREATED)
async def create_admission(
    payload: AdmissionCreate,
    request: Request,
    current_user: CurrentUser = Depends(require_any_permission("beds:manage", "clinical:write")),
    db: AsyncSession = Depends(get_db),
) -> AdmissionRead:
    """Create inpatient admission or place patient on bed waiting list."""
    adm = await service.create_admission(
        db, payload=payload, actor=current_user, ip_address=get_client_ip(request)
    )
    return AdmissionRead.model_validate(adm)


@router.get("/admissions", response_model=list[AdmissionRead])
async def list_admissions(
    status_filter: str | None = Query(default=None, alias="status"),
    _current_user: CurrentUser = Depends(require_any_permission("beds:read", "clinical:read")),
    db: AsyncSession = Depends(get_db),
) -> list[AdmissionRead]:
    """List inpatient admissions."""
    rows = await service.list_admissions(db, status_filter=status_filter)
    return [AdmissionRead.model_validate(a) for a in rows]


@router.post("/beds/{bed_id}/reserve", response_model=BedRead)
async def reserve_bed(
    bed_id: uuid.UUID,
    payload: BedReserveRequest,
    request: Request,
    current_user: CurrentUser = Depends(require_permission("beds:manage")),
    db: AsyncSession = Depends(get_db),
) -> BedRead:
    """Reserve a bed for a waiting admission."""
    bed = await service.reserve_bed(
        db, bed_id=bed_id, payload=payload, actor=current_user, ip_address=get_client_ip(request)
    )
    return BedRead.model_validate(bed)


@router.post("/beds/{bed_id}/check-in", response_model=AdmissionRead)
async def check_in_bed(
    bed_id: uuid.UUID,
    payload: BedCheckInRequest,
    request: Request,
    current_user: CurrentUser = Depends(require_any_permission("beds:manage", "icu:write")),
    db: AsyncSession = Depends(get_db),
) -> AdmissionRead:
    """Check inpatient into bed, link Patient ID and monitor ID, and post Day 1 charge."""
    adm = await service.check_in_bed(
        db, bed_id=bed_id, payload=payload, actor=current_user, ip_address=get_client_ip(request)
    )
    return AdmissionRead.model_validate(adm)


@router.post("/beds/transfer", response_model=AdmissionRead)
async def transfer_bed(
    payload: BedTransferRequest,
    request: Request,
    current_user: CurrentUser = Depends(require_permission("beds:manage")),
    db: AsyncSession = Depends(get_db),
) -> AdmissionRead:
    """Transfer inpatient to another bed with split charges."""
    adm = await service.transfer_bed(
        db, payload=payload, actor=current_user, ip_address=get_client_ip(request)
    )
    return AdmissionRead.model_validate(adm)


@router.put("/beds/{bed_id}/status", response_model=BedRead)
async def update_bed_status(
    bed_id: uuid.UUID,
    payload: BedStatusUpdateRequest,
    request: Request,
    current_user: CurrentUser = Depends(
        require_any_permission("beds:manage", "housekeeping:tasks", "icu:write")
    ),
    db: AsyncSession = Depends(get_db),
) -> BedRead:
    """Transition bed state; cleaning -> available requires housekeeping completion + nurse verify."""
    bed = await service.update_bed_status(
        db, bed_id=bed_id, payload=payload, actor=current_user, ip_address=get_client_ip(request)
    )
    return BedRead.model_validate(bed)


@router.get("/admissions/{admission_id}/billing-preview", response_model=AdmissionBillingPreviewResponse)
async def get_admission_billing_preview(
    admission_id: uuid.UUID,
    _current_user: CurrentUser = Depends(require_any_permission("beds:read", "billing:read")),
    db: AsyncSession = Depends(get_db),
) -> AdmissionBillingPreviewResponse:
    """Return read-only IPD/ICU running charges and bed-stay segments (not an invoice)."""
    data = await service.get_admission_billing_preview(db, admission_id=admission_id)
    return AdmissionBillingPreviewResponse(**data)


@router.post("/admissions/{admission_id}/discharge", response_model=AdmissionRead)
async def discharge_admission(
    admission_id: uuid.UUID,
    payload: DischargeRequest,
    request: Request,
    current_user: CurrentUser = Depends(require_any_permission("beds:manage", "clinical:write")),
    db: AsyncSession = Depends(get_db),
) -> AdmissionRead:
    """Discharge inpatient after billing clearance and trigger bed cleaning."""
    adm = await service.discharge_admission(
        db,
        admission_id=admission_id,
        payload=payload,
        actor=current_user,
        ip_address=get_client_ip(request),
    )
    return AdmissionRead.model_validate(adm)


@router.get("/admissions/{admission_id}/discharge-pdf")
async def download_discharge_pdf(
    admission_id: uuid.UUID,
    _current_user: CurrentUser = Depends(require_any_permission("beds:read", "clinical:read")),
    db: AsyncSession = Depends(get_db),
) -> Response:
    """Download Discharge Summary PDF."""
    code, pdf_bytes = await service.get_discharge_pdf(db, admission_id=admission_id)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{code}-discharge.pdf"'},
    )


@router.post("/tasks", response_model=HospitalTaskRead, status_code=status.HTTP_201_CREATED)
async def create_task(
    payload: TaskCreate,
    request: Request,
    current_user: CurrentUser = Depends(
        require_any_permission("beds:manage", "housekeeping:tasks")
    ),
    db: AsyncSession = Depends(get_db),
) -> HospitalTaskRead:
    """Create housekeeping cleaning or porter transport task."""
    t = await service.create_hospital_task(
        db, payload=payload, actor=current_user, ip_address=get_client_ip(request)
    )
    return HospitalTaskRead.model_validate(t)


@router.get("/tasks", response_model=list[HospitalTaskRead])
async def list_tasks(
    task_type: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    _current_user: CurrentUser = Depends(
        require_any_permission("beds:read", "housekeeping:tasks")
    ),
    db: AsyncSession = Depends(get_db),
) -> list[HospitalTaskRead]:
    """List housekeeping and porter tasks."""
    rows = await service.list_hospital_tasks(db, task_type=task_type, status_filter=status_filter)
    return [HospitalTaskRead.model_validate(t) for t in rows]


@router.put("/tasks/{task_id}/status", response_model=HospitalTaskRead)
async def update_task_status(
    task_id: uuid.UUID,
    payload: TaskStatusUpdate,
    request: Request,
    current_user: CurrentUser = Depends(
        require_any_permission("housekeeping:tasks", "beds:manage", "icu:write")
    ),
    db: AsyncSession = Depends(get_db),
) -> HospitalTaskRead:
    """Update cleaning or porter task status."""
    t = await service.update_hospital_task_status(
        db, task_id=task_id, payload=payload, actor=current_user, ip_address=get_client_ip(request)
    )
    return HospitalTaskRead.model_validate(t)


@router.post("/beds/run-daily-charges")
async def trigger_daily_charges(
    target_date: date | None = Query(default=None),
    _current_user: CurrentUser = Depends(require_any_permission("admin:settings", "beds:manage")),
    db: AsyncSession = Depends(get_db),
) -> dict[str, int]:
    """Trigger daily bed-charge accrual job."""
    charged = await service.bill_daily_bed_charges(db, target_date=target_date)
    return {"charged_admissions": charged}
