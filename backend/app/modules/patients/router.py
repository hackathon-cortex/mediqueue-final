"""Patients API endpoints."""

import uuid

from fastapi import APIRouter, Depends, Query, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.deps import (
    CurrentUser,
    get_client_ip,
    require_any_permission,
    require_permission,
)
from app.modules.auth.schemas import OtpResponse
from app.modules.patients import service
from app.modules.patients.schemas import (
    PatientAliasCreate,
    PatientClaimRequest,
    PatientCreate,
    PatientHistoryResponse,
    PatientMergeRead,
    PatientMergeRequest,
    PatientRead,
    PatientRenewalRequest,
    PatientReportedUpdateDecisionRequest,
    PatientReportedUpdateRead,
    PatientSummary,
    PatientTempCreateRequest,
    PatientUpdate,
    PhoneChangeConfirmRequest,
    PhoneChangeRequest,
)

router = APIRouter(prefix="/patients", tags=["Patients"])


@router.post("", response_model=PatientRead, status_code=status.HTTP_201_CREATED)
async def create_patient(
    payload: PatientCreate,
    request: Request,
    current_user: CurrentUser = Depends(require_permission("patients:write")),
    db: AsyncSession = Depends(get_db),
) -> PatientRead:
    """Register a patient with daily PAT- ID and REG- certificate."""
    patient = await service.register_patient(
        db,
        payload=payload,
        actor=current_user,
        ip_address=get_client_ip(request),
    )
    return await service.to_patient_read(db, patient)


@router.post("/temporary", response_model=PatientRead, status_code=status.HTTP_201_CREATED)
async def create_temporary_patient(
    payload: PatientTempCreateRequest,
    request: Request,
    current_user: CurrentUser = Depends(require_permission("patients:write")),
    db: AsyncSession = Depends(get_db),
) -> PatientRead:
    """Create a temporary unknown/emergency patient record (TMP-)."""
    patient = await service.create_temporary_patient(
        db,
        payload=payload,
        actor=current_user,
        ip_address=get_client_ip(request),
    )
    return await service.to_patient_read(db, patient)


@router.post("/merge", response_model=PatientMergeRead)
async def merge_temporary_patient(
    payload: PatientMergeRequest,
    request: Request,
    current_user: CurrentUser = Depends(require_permission("patients:merge")),
    db: AsyncSession = Depends(get_db),
) -> PatientMergeRead:
    """Merge a temporary emergency patient record into a canonical permanent patient."""
    merge_rec = await service.merge_temporary_patient(
        db,
        payload=payload,
        actor=current_user,
        ip_address=get_client_ip(request),
    )
    return PatientMergeRead.model_validate(merge_rec)


@router.get("", response_model=list[PatientRead | PatientSummary])
async def search_patients(
    response: Response,
    request: Request,
    phone: str | None = Query(default=None),
    patient_code: str | None = Query(default=None),
    name: str | None = Query(default=None),
    q: str | None = Query(default=None),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: CurrentUser = Depends(require_any_permission("patients:read", "patients:read_own")),
    db: AsyncSession = Depends(get_db),
) -> list[PatientRead | PatientSummary]:
    """Search patients by phone, ID, REG-, name, or alias with role-based field minimisation."""
    rows, total_count = await service.search_patients(
        db,
        phone=phone,
        patient_code=patient_code,
        name=name,
        q=q,
        limit=limit,
        offset=offset,
        actor=current_user,
        ip_address=get_client_ip(request),
    )
    response.headers["X-Total-Count"] = str(total_count)
    return await service.to_patient_list_for_actor(db, rows, current_user)


@router.get("/reported-updates", response_model=list[PatientReportedUpdateRead])
async def list_reported_updates(
    patient_id: uuid.UUID | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    current_user: CurrentUser = Depends(
        require_any_permission("patients:read", "clinical:read", "patients:read_own")
    ),
    db: AsyncSession = Depends(get_db),
) -> list[PatientReportedUpdateRead]:
    """List staged patient-reported clinical updates (allergies, chronic conditions, medicines)."""
    rows = await service.list_reported_updates(
        db,
        actor=current_user,
        patient_id=patient_id,
        status_filter=status_filter,
    )
    return [PatientReportedUpdateRead.model_validate(r) for r in rows]


@router.post("/reported-updates/{update_id}/decision", response_model=PatientReportedUpdateRead)
async def decide_reported_update(
    update_id: uuid.UUID,
    payload: PatientReportedUpdateDecisionRequest,
    request: Request,
    current_user: CurrentUser = Depends(require_permission("clinical:write")),
    db: AsyncSession = Depends(get_db),
) -> PatientReportedUpdateRead:
    """Clinician accepts or rejects a patient-reported clinical update."""
    row = await service.decide_reported_update(
        db,
        update_id=update_id,
        payload=payload,
        actor=current_user,
        ip_address=get_client_ip(request),
    )
    return PatientReportedUpdateRead.model_validate(row)


@router.post("/claim", response_model=PatientRead)
async def claim_patient_record(
    payload: PatientClaimRequest,
    request: Request,
    current_user: CurrentUser = Depends(require_permission("patients:read_own")),
    db: AsyncSession = Depends(get_db),
) -> PatientRead:
    """Link an existing PAT- record to the authenticated patient account after verified OTP claim."""
    patient = await service.claim_patient_record(
        db,
        payload=payload,
        actor=current_user,
        ip_address=get_client_ip(request),
    )
    return await service.to_patient_read(db, patient)


@router.get("/{patient_id}", response_model=PatientRead | PatientSummary)
async def get_patient(
    patient_id: uuid.UUID,
    request: Request,
    current_user: CurrentUser = Depends(require_any_permission("patients:read", "patients:read_own")),
    db: AsyncSession = Depends(get_db),
) -> PatientRead | PatientSummary:
    """Get a single patient record (patients see own; support roles receive PatientSummary)."""
    patient = await service.get_patient_by_id(
        db,
        patient_id=patient_id,
        actor=current_user,
        ip_address=get_client_ip(request),
    )
    return await service.to_patient_for_actor(db, patient, current_user)


@router.get("/{patient_id}/history", response_model=PatientHistoryResponse)
async def get_patient_history(
    patient_id: uuid.UUID,
    request: Request,
    current_user: CurrentUser = Depends(require_any_permission("patients:read", "patients:read_own")),
    db: AsyncSession = Depends(get_db),
) -> PatientHistoryResponse:
    """Get aggregated patient medical history with mandatory clinical read audit."""
    return await service.get_patient_history(
        db,
        patient_id=patient_id,
        actor=current_user,
        ip_address=get_client_ip(request),
    )


@router.patch("/{patient_id}", response_model=PatientRead)
async def update_patient(
    patient_id: uuid.UUID,
    payload: PatientUpdate,
    request: Request,
    current_user: CurrentUser = Depends(require_any_permission("patients:write", "patients:write_own")),
    db: AsyncSession = Depends(get_db),
) -> PatientRead:
    """Update patient profile, phone, allergies, chronic conditions, and current medicines."""
    patient = await service.update_patient(
        db,
        patient_id=patient_id,
        payload=payload,
        actor=current_user,
        ip_address=get_client_ip(request),
    )
    return await service.to_patient_read(db, patient)


@router.post("/{patient_id}/renew", response_model=PatientRead)
async def renew_patient_registration(
    patient_id: uuid.UUID,
    payload: PatientRenewalRequest,
    request: Request,
    current_user: CurrentUser = Depends(require_permission("patients:write")),
    db: AsyncSession = Depends(get_db),
) -> PatientRead:
    """Renew an expired or expiring patient registration with reconfirmation of key fields."""
    patient = await service.renew_patient_registration(
        db,
        patient_id=patient_id,
        payload=payload,
        actor=current_user,
        ip_address=get_client_ip(request),
    )
    return await service.to_patient_read(db, patient)


@router.post("/{patient_id}/aliases", response_model=PatientRead, status_code=status.HTTP_201_CREATED)
async def add_patient_alias(
    patient_id: uuid.UUID,
    payload: PatientAliasCreate,
    request: Request,
    current_user: CurrentUser = Depends(require_permission("patients:write")),
    db: AsyncSession = Depends(get_db),
) -> PatientRead:
    """Attach an alternate/legacy/merged code alias to a patient without moving medical history."""
    await service.add_patient_alias(
        db,
        patient_id=patient_id,
        payload=payload,
        actor=current_user,
        ip_address=get_client_ip(request),
    )
    return await service.get_patient_dto(db, patient_id)


@router.post("/{patient_id}/phone-change/request", response_model=OtpResponse)
async def request_phone_change(
    patient_id: uuid.UUID,
    payload: PhoneChangeRequest,
    request: Request,
    current_user: CurrentUser = Depends(require_any_permission("patients:write", "patients:write_own")),
    db: AsyncSession = Depends(get_db),
) -> OtpResponse:
    """Step 1 of two-step phone change: send OTP to the new phone number."""
    return await service.request_phone_change(
        db,
        patient_id=patient_id,
        new_phone=payload.new_phone,
        actor=current_user,
        ip_address=get_client_ip(request),
    )


@router.post("/{patient_id}/phone-change/confirm", response_model=PatientRead)
async def confirm_phone_change(
    patient_id: uuid.UUID,
    payload: PhoneChangeConfirmRequest,
    request: Request,
    current_user: CurrentUser = Depends(require_any_permission("patients:write", "patients:write_own")),
    db: AsyncSession = Depends(get_db),
) -> PatientRead:
    """Step 2 of two-step phone change: verify OTP and update Patient + UserAccount phone atomically."""
    patient = await service.confirm_phone_change(
        db,
        patient_id=patient_id,
        new_phone=payload.new_phone,
        otp=payload.otp,
        actor=current_user,
        ip_address=get_client_ip(request),
    )
    return await service.to_patient_read(db, patient)
