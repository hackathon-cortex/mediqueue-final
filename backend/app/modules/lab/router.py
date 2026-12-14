"""Laboratory API endpoints."""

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
from app.modules.lab import service
from app.modules.lab.schemas import (
    LabOrderCreate,
    LabOrderRead,
    LabTestCatalogCreate,
    LabTestCatalogRead,
    LabVerifyRequest,
    RawLabValuesRequest,
    SampleCollectRequest,
)

router = APIRouter(tags=["Laboratory"])


@router.get("/lab/catalog", response_model=list[LabTestCatalogRead])
async def get_catalog(
    _current_user: CurrentUser = Depends(require_any_permission("lab:read", "lab:write")),
    db: AsyncSession = Depends(get_db),
) -> list[LabTestCatalogRead]:
    """List lab tests with configurable reference and critical limits."""
    rows = await service.list_lab_catalog(db)
    return [LabTestCatalogRead.model_validate(r) for r in rows]


@router.post("/lab/catalog", response_model=LabTestCatalogRead, status_code=status.HTTP_201_CREATED)
async def upsert_catalog_test(
    payload: LabTestCatalogCreate,
    request: Request,
    current_user: CurrentUser = Depends(require_permission("admin:settings")),
    db: AsyncSession = Depends(get_db),
) -> LabTestCatalogRead:
    """Create or update a lab test definition."""
    item = await service.upsert_lab_test(
        db, payload=payload, actor=current_user, ip_address=get_client_ip(request)
    )
    return LabTestCatalogRead.model_validate(item)


@router.post("/lab/orders", response_model=LabOrderRead, status_code=status.HTTP_201_CREATED)
async def create_order(
    payload: LabOrderCreate,
    request: Request,
    current_user: CurrentUser = Depends(require_permission("lab:write")),
    db: AsyncSession = Depends(get_db),
) -> LabOrderRead:
    """Doctor orders laboratory tests (generates LAB- ID and posts charges to Bill)."""
    return await service.create_lab_order(
        db, payload=payload, actor=current_user, ip_address=get_client_ip(request)
    )


@router.get("/lab/orders", response_model=list[LabOrderRead])
async def list_orders(
    patient_id: uuid.UUID | None = Query(default=None),
    visit_id: uuid.UUID | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    current_user: CurrentUser = Depends(require_any_permission("lab:read", "lab:read_own")),
    db: AsyncSession = Depends(get_db),
) -> list[LabOrderRead]:
    """List lab orders (patients see only published verified reports)."""
    return await service.list_lab_orders(
        db,
        patient_id=patient_id,
        visit_id=visit_id,
        status_filter=status_filter,
        actor=current_user,
    )


@router.post("/lab/orders/{order_id}/sample", response_model=LabOrderRead)
async def collect_sample(
    order_id: uuid.UUID,
    payload: SampleCollectRequest,
    request: Request,
    current_user: CurrentUser = Depends(require_permission("lab:write")),
    db: AsyncSession = Depends(get_db),
) -> LabOrderRead:
    """Record sample collection for a lab order."""
    return await service.collect_sample(
        db,
        order_id=order_id,
        sample_id=payload.sample_id,
        actor=current_user,
        ip_address=get_client_ip(request),
    )


@router.get("/lab/orders/{order_id}/barcode-pdf")
async def download_barcode_pdf(
    order_id: uuid.UUID,
    _current_user: CurrentUser = Depends(require_permission("lab:read")),
    db: AsyncSession = Depends(get_db),
) -> Response:
    """Generate printable sample barcode label PDF."""
    order_code, pdf_bytes = await service.get_barcode_pdf(db, order_id=order_id)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{order_code}-barcode.pdf"'},
    )


@router.post("/lab/orders/{order_id}/results", response_model=LabOrderRead)
async def enter_raw_results(
    order_id: uuid.UUID,
    payload: RawLabValuesRequest,
    request: Request,
    current_user: CurrentUser = Depends(require_permission("lab:write")),
    db: AsyncSession = Depends(get_db),
) -> LabOrderRead:
    """Enter raw laboratory values only (no calculations)."""
    return await service.enter_raw_results(
        db,
        order_id=order_id,
        raw_values=payload.raw_values,
        actor=current_user,
        ip_address=get_client_ip(request),
    )


@router.post("/lab/orders/{order_id}/verify", response_model=LabOrderRead)
async def verify_results(
    order_id: uuid.UUID,
    payload: LabVerifyRequest,
    request: Request,
    current_user: CurrentUser = Depends(require_permission("lab:verify")),
    db: AsyncSession = Depends(get_db),
) -> LabOrderRead:
    """Lab doctor edits, approves, or rejects lab results."""
    return await service.verify_lab_results(
        db,
        order_id=order_id,
        payload=payload,
        actor=current_user,
        ip_address=get_client_ip(request),
    )


@router.post("/lab/orders/{order_id}/publish", response_model=LabOrderRead)
async def publish_report(
    order_id: uuid.UUID,
    request: Request,
    current_user: CurrentUser = Depends(require_permission("lab:verify")),
    db: AsyncSession = Depends(get_db),
) -> LabOrderRead:
    """Publish verified laboratory report and emit report_published event."""
    return await service.publish_lab_report(
        db,
        order_id=order_id,
        actor=current_user,
        ip_address=get_client_ip(request),
    )
