"""Radiology API endpoints."""

import uuid
from datetime import date

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.db import get_db
from app.core.deps import (
    CurrentUser,
    get_client_ip,
    require_any_permission,
    require_permission,
)
from app.modules.radiology import service
from app.modules.radiology.schemas import (
    ArrivalCheckRequest,
    ModalityCreate,
    ModalityRead,
    ModalitySlotRead,
    RadiologyDraftRequest,
    RadiologyOrderCreate,
    RadiologyOrderRead,
    RadiologyScheduleRequest,
    RadiologyVerifyRequest,
)

router = APIRouter(tags=["Radiology & Imaging"])


@router.get("/radiology/modalities", response_model=list[ModalityRead])
async def get_modalities(
    _current_user: CurrentUser = Depends(require_any_permission("radiology:read", "radiology:write")),
    db: AsyncSession = Depends(get_db),
) -> list[ModalityRead]:
    """List configured imaging modalities."""
    rows = await service.list_modalities(db)
    return [ModalityRead.model_validate(r) for r in rows]


@router.post("/radiology/modalities", response_model=ModalityRead, status_code=status.HTTP_201_CREATED)
async def upsert_modality(
    payload: ModalityCreate,
    request: Request,
    current_user: CurrentUser = Depends(require_permission("admin:settings")),
    db: AsyncSession = Depends(get_db),
) -> ModalityRead:
    """Create or update an imaging modality."""
    mod = await service.upsert_modality(
        db, payload=payload, actor=current_user, ip_address=get_client_ip(request)
    )
    return ModalityRead.model_validate(mod)


@router.get("/radiology/slots", response_model=list[ModalitySlotRead])
async def get_modality_slots(
    modality: str = Query(..., min_length=2),
    slot_date: date = Query(default_factory=date.today),
    _current_user: CurrentUser = Depends(require_any_permission("radiology:read", "radiology:write")),
    db: AsyncSession = Depends(get_db),
) -> list[ModalitySlotRead]:
    """View free and booked slots for a radiology modality on a given date."""
    return await service.list_modality_slots(db, modality_code=modality, slot_date=slot_date)


@router.post("/radiology/orders", response_model=RadiologyOrderRead, status_code=status.HTTP_201_CREATED)
async def create_order(
    payload: RadiologyOrderCreate,
    request: Request,
    current_user: CurrentUser = Depends(require_permission("radiology:write")),
    db: AsyncSession = Depends(get_db),
) -> RadiologyOrderRead:
    """Doctor orders imaging study (generates RAD- ID and posts charge to Bill)."""
    return await service.create_radiology_order(
        db, payload=payload, actor=current_user, ip_address=get_client_ip(request)
    )


@router.get("/radiology/orders", response_model=list[RadiologyOrderRead])
async def list_orders(
    patient_id: uuid.UUID | None = Query(default=None),
    visit_id: uuid.UUID | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    current_user: CurrentUser = Depends(require_any_permission("radiology:read", "radiology:read_own")),
    db: AsyncSession = Depends(get_db),
) -> list[RadiologyOrderRead]:
    """List radiology orders (patients see only published verified reports)."""
    return await service.list_radiology_orders(
        db,
        patient_id=patient_id,
        visit_id=visit_id,
        status_filter=status_filter,
        actor=current_user,
    )


@router.post("/radiology/orders/{order_id}/schedule", response_model=RadiologyOrderRead)
async def schedule_order(
    order_id: uuid.UUID,
    payload: RadiologyScheduleRequest,
    request: Request,
    current_user: CurrentUser = Depends(require_permission("radiology:write")),
    db: AsyncSession = Depends(get_db),
) -> RadiologyOrderRead:
    """Book modality machine slot for an imaging order."""
    return await service.schedule_radiology_order(
        db,
        order_id=order_id,
        payload=payload,
        actor=current_user,
        ip_address=get_client_ip(request),
    )


@router.post("/radiology/orders/{order_id}/arrival-check", response_model=RadiologyOrderRead)
async def arrival_check(
    order_id: uuid.UUID,
    payload: ArrivalCheckRequest,
    request: Request,
    current_user: CurrentUser = Depends(require_permission("radiology:write")),
    db: AsyncSession = Depends(get_db),
) -> RadiologyOrderRead:
    """Perform mandatory patient identity, contrast allergy, and pregnancy arrival check."""
    return await service.record_arrival_check(
        db,
        order_id=order_id,
        payload=payload,
        actor=current_user,
        ip_address=get_client_ip(request),
    )


@router.post("/radiology/orders/{order_id}/scan", response_model=RadiologyOrderRead)
async def mark_scanned(
    order_id: uuid.UUID,
    request: Request,
    current_user: CurrentUser = Depends(require_permission("radiology:write")),
    db: AsyncSession = Depends(get_db),
) -> RadiologyOrderRead:
    """Mark scan complete and generate unique Accession ID."""
    return await service.complete_scan(
        db, order_id=order_id, actor=current_user, ip_address=get_client_ip(request)
    )


@router.post("/radiology/orders/{order_id}/images", response_model=RadiologyOrderRead)
async def upload_image(
    order_id: uuid.UUID,
    request: Request,
    file: UploadFile = File(...),
    current_user: CurrentUser = Depends(require_permission("radiology:write")),
    db: AsyncSession = Depends(get_db),
) -> RadiologyOrderRead:
    """Upload imaging file reference with streaming size cap and magic-byte validation."""
    max_bytes = max(1024, int(settings.MAX_UPLOAD_BYTES))
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await file.read(65536)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail=f"Uploaded file exceeds maximum allowed size ({max_bytes} bytes)",
            )
        chunks.append(chunk)
    data = b"".join(chunks)
    return await service.upload_radiology_image(
        db,
        order_id=order_id,
        filename=file.filename or "study",
        content_type=file.content_type or "application/octet-stream",
        content_bytes=data,
        actor=current_user,
        ip_address=get_client_ip(request),
    )


@router.post("/radiology/orders/{order_id}/report-draft", response_model=RadiologyOrderRead)
async def submit_draft(
    order_id: uuid.UUID,
    payload: RadiologyDraftRequest,
    request: Request,
    current_user: CurrentUser = Depends(require_any_permission("radiology:write", "radiology:verify")),
    db: AsyncSession = Depends(get_db),
) -> RadiologyOrderRead:
    """Save imaging report draft with AI measurement assistance and urgent alerts."""
    return await service.draft_radiology_report(
        db,
        order_id=order_id,
        payload=payload,
        actor=current_user,
        ip_address=get_client_ip(request),
    )


@router.post("/radiology/orders/{order_id}/verify", response_model=RadiologyOrderRead)
async def verify_report(
    order_id: uuid.UUID,
    payload: RadiologyVerifyRequest,
    request: Request,
    current_user: CurrentUser = Depends(require_permission("radiology:verify")),
    db: AsyncSession = Depends(get_db),
) -> RadiologyOrderRead:
    """Radiologist approves, edits & approves, or rejects a draft imaging report."""
    return await service.verify_radiology_report(
        db,
        order_id=order_id,
        payload=payload,
        actor=current_user,
        ip_address=get_client_ip(request),
    )


@router.post("/radiology/orders/{order_id}/publish", response_model=RadiologyOrderRead)
async def publish_report(
    order_id: uuid.UUID,
    request: Request,
    current_user: CurrentUser = Depends(require_permission("radiology:verify")),
    db: AsyncSession = Depends(get_db),
) -> RadiologyOrderRead:
    """Publish verified imaging report and emit report_published event."""
    return await service.publish_radiology_report(
        db,
        order_id=order_id,
        actor=current_user,
        ip_address=get_client_ip(request),
    )
