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
    PatientCreate,
    PatientHistoryResponse,
    PatientRead,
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
    """Register a patient with phone-based family suffix and PAT- ID."""
    patient = await service.register_patient(
        db,
        payload=payload,
        actor=current_user,
        ip_address=get_client_ip(request),
    )
    return PatientRead.model_validate(patient)


@router.get("", response_model=list[PatientRead])
async def search_patients(
    phone: str | None = Query(default=None),
    patient_code: str | None = Query(default=None),
    name: str | None = Query(default=None),
    q: str | None = Query(default=None),
    current_user: CurrentUser = Depends(require_any_permission("patients:read", "patients:read_own")),
    db: AsyncSession = Depends(get_db),
) -> list[PatientRead]:
    """Search patients by phone, ID, or name (patients see only their own records)."""
    rows = await service.search_patients(
        db,
        phone=phone,
        patient_code=patient_code,
        name=name,
        q=q,
        actor=current_user,
    )
    return [PatientRead.model_validate(r) for r in rows]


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
    return PatientRead.model_validate(patient)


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
    """Update patient profile, allergies, chronic conditions, and current medicines."""
    patient = await service.update_patient(
        db,
        patient_id=patient_id,
        payload=payload,
        actor=current_user,
        ip_address=get_client_ip(request),
    )
    return PatientRead.model_validate(patient)
