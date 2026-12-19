"""Versioned prescriptions API endpoints."""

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
from app.modules.prescriptions import service
from app.modules.prescriptions.schemas import (
    PrescriptionCreate,
    PrescriptionRead,
    PrescriptionReviseRequest,
    SafetyOverrideRequest,
)

router = APIRouter(tags=["Prescriptions"])


@router.post("/prescriptions", response_model=PrescriptionRead, status_code=status.HTTP_201_CREATED)
async def create_prescription(
    payload: PrescriptionCreate,
    request: Request,
    current_user: CurrentUser = Depends(require_permission("prescriptions:write")),
    db: AsyncSession = Depends(get_db),
) -> PrescriptionRead:
    """Create a prescription (doctors only) with automatic allergy/interaction/dose safety checks."""
    return await service.create_prescription(
        db,
        payload=payload,
        actor=current_user,
        ip_address=get_client_ip(request),
    )


@router.post(
    "/prescriptions/{prescription_id}/revise",
    response_model=PrescriptionRead,
    status_code=status.HTTP_201_CREATED,
)
async def revise_prescription(
    prescription_id: uuid.UUID,
    payload: PrescriptionReviseRequest,
    request: Request,
    current_user: CurrentUser = Depends(require_permission("prescriptions:write")),
    db: AsyncSession = Depends(get_db),
) -> PrescriptionRead:
    """Create a revised version of an existing prescription."""
    return await service.revise_prescription(
        db,
        prescription_id=prescription_id,
        payload=payload,
        actor=current_user,
        ip_address=get_client_ip(request),
    )


@router.get("/prescriptions", response_model=list[PrescriptionRead])
async def list_prescriptions(
    patient_id: uuid.UUID | None = Query(default=None),
    visit_id: uuid.UUID | None = Query(default=None),
    prescription_code: str | None = Query(default=None),
    current_user: CurrentUser = Depends(
        require_any_permission("prescriptions:read", "prescriptions:read_own")
    ),
    db: AsyncSession = Depends(get_db),
) -> list[PrescriptionRead]:
    """List prescriptions (patients see only their own)."""
    return await service.list_prescriptions(
        db,
        patient_id=patient_id,
        visit_id=visit_id,
        prescription_code=prescription_code,
        actor=current_user,
    )


@router.post(
    "/prescriptions/{prescription_id}/items/{item_id}/approve-substitute",
    response_model=PrescriptionRead,
)
async def approve_substitute(
    prescription_id: uuid.UUID,
    item_id: uuid.UUID,
    request: Request,
    current_user: CurrentUser = Depends(require_permission("prescriptions:write")),
    db: AsyncSession = Depends(get_db),
) -> PrescriptionRead:
    """Doctor approves a pharmacist-proposed medicine substitute."""
    return await service.approve_substitute(
        db,
        prescription_id=prescription_id,
        item_id=item_id,
        actor=current_user,
        ip_address=get_client_ip(request),
    )


@router.post(
    "/prescriptions/{prescription_id}/override-safety",
    response_model=PrescriptionRead,
)
async def override_prescription_safety(
    prescription_id: uuid.UUID,
    payload: SafetyOverrideRequest,
    request: Request,
    current_user: CurrentUser = Depends(require_permission("prescriptions:write")),
    db: AsyncSession = Depends(get_db),
) -> PrescriptionRead:
    """Doctor overrides blocking prescription safety alerts with a clinical reason."""
    return await service.override_prescription_safety(
        db,
        prescription_id=prescription_id,
        payload=payload,
        actor=current_user,
        ip_address=get_client_ip(request),
    )
