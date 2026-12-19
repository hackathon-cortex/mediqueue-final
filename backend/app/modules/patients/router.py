"""Patients API endpoints."""

import uuid

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.deps import (
    CurrentUser,
    get_client_ip,
    require_any_permission,
    require_permission,
)
from app.modules.patients import service
from app.modules.patients.schemas import (
    PatientAliasCreate,
    PatientCreate,
    PatientHistoryResponse,
    PatientMergeRead,
    PatientMergeRequest,
    PatientRead,
    PatientRenewalRequest,
    PatientTempCreateRequest,
    PatientUpdate,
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


@router.get("", response_model=list[PatientRead])
async def search_patients(
    phone: str | None = Query(default=None),
    patient_code: str | None = Query(default=None),
    name: str | None = Query(default=None),
    q: str | None = Query(default=None),
    current_user: CurrentUser = Depends(require_any_permission("patients:read", "patients:read_own")),
    db: AsyncSession = Depends(get_db),
) -> list[PatientRead]:
    """Search patients by phone, ID, REG-, name, or alias (patients see only their own records)."""
    rows = await service.search_patients(
        db,
        phone=phone,
        patient_code=patient_code,
        name=name,
        q=q,
        actor=current_user,
    )
    return await service.to_patient_read_list(db, rows)


@router.get("/{patient_id}", response_model=PatientRead)
async def get_patient(
    patient_id: uuid.UUID,
    request: Request,
    current_user: CurrentUser = Depends(require_any_permission("patients:read", "patients:read_own")),
    db: AsyncSession = Depends(get_db),
) -> PatientRead:
    """Get a single patient record (patients can read only their own)."""
    patient = await service.get_patient_by_id(
        db,
        patient_id=patient_id,
        actor=current_user,
        ip_address=get_client_ip(request),
    )
    return await service.to_patient_read(db, patient)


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
