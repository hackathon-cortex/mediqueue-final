"""Pharmacy worklist, FEFO dispensing, inventory, PO/GRN, and ward dose API endpoints."""

import uuid

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.deps import CurrentUser, get_client_ip, require_any_permission, require_permission
from app.modules.pharmacy import service
from app.modules.pharmacy.schemas import (
    DispenseRequest,
    DispenseResult,
    MedicineCreate,
    MedicineRead,
    MedicineStockSummary,
    PurchaseOrderCreate,
    PurchaseOrderRead,
    PurchaseOrderReceiveRequest,
    StockAdjustmentRequest,
    StockBatchRead,
    WalkInSaleRequest,
    WalkInSaleResponse,
    WardDoseLogCreate,
    WardDoseLogRead,
    WardMedicationOrderCreate,
    WardMedicationOrderRead,
)
from app.modules.prescriptions.schemas import PrescriptionRead

router = APIRouter(tags=["Pharmacy & Inventory"])


@router.get("/pharmacy/worklist", response_model=list[PrescriptionRead])
async def pharmacy_worklist(
    q: str | None = Query(default=None),
    _current_user: CurrentUser = Depends(require_permission("pharmacy:read")),
    db: AsyncSession = Depends(get_db),
) -> list[PrescriptionRead]:
    """List pending and partially dispensed prescriptions searchable by Rx ID, Patient ID, or QR."""
    return await service.get_pharmacy_worklist(db, q=q)


@router.post("/prescriptions/{prescription_id}/dispense", response_model=DispenseResult)
async def dispense_prescription(
    prescription_id: uuid.UUID,
    payload: DispenseRequest,
    request: Request,
    current_user: CurrentUser = Depends(require_permission("pharmacy:dispense")),
    db: AsyncSession = Depends(get_db),
) -> DispenseResult:
    """Dispense medicines FEFO inside a transaction, deduct batches, and post to Bill."""
    return await service.dispense_prescription(
        db,
        prescription_id=prescription_id,
        payload=payload,
        actor=current_user,
        ip_address=get_client_ip(request),
    )


@router.get("/inventory/stock", response_model=list[MedicineStockSummary])
async def get_stock(
    q: str | None = Query(default=None),
    _current_user: CurrentUser = Depends(require_any_permission("pharmacy:read", "prescriptions:write")),
    db: AsyncSession = Depends(get_db),
) -> list[MedicineStockSummary]:
    """Return medicine stock, active FEFO batches, low-stock and near-expiry flags."""
    return await service.get_inventory_stock(db, q=q)


@router.post("/inventory/medicines", response_model=MedicineRead, status_code=status.HTTP_201_CREATED)
async def upsert_medicine(
    payload: MedicineCreate,
    request: Request,
    current_user: CurrentUser = Depends(require_permission("pharmacy:inventory")),
    db: AsyncSession = Depends(get_db),
) -> MedicineRead:
    """Create or update a medicine in the catalog."""
    med = await service.upsert_medicine(
        db, payload=payload, actor=current_user, ip_address=get_client_ip(request)
    )
    return MedicineRead.model_validate(med)


@router.get("/inventory/purchase-orders", response_model=list[PurchaseOrderRead])
async def list_pos(
    _current_user: CurrentUser = Depends(require_permission("pharmacy:read")),
    db: AsyncSession = Depends(get_db),
) -> list[PurchaseOrderRead]:
    """List pharmacy purchase orders."""
    rows = await service.list_purchase_orders(db)
    return [PurchaseOrderRead.model_validate(r) for r in rows]


@router.post(
    "/inventory/purchase-orders",
    response_model=PurchaseOrderRead,
    status_code=status.HTTP_201_CREATED,
)
async def create_po(
    payload: PurchaseOrderCreate,
    request: Request,
    current_user: CurrentUser = Depends(require_permission("pharmacy:inventory")),
    db: AsyncSession = Depends(get_db),
) -> PurchaseOrderRead:
    """Create a pharmacy purchase order."""
    po = await service.create_purchase_order(
        db, payload=payload, actor=current_user, ip_address=get_client_ip(request)
    )
    return PurchaseOrderRead.model_validate(po)


@router.post("/inventory/purchase-orders/{po_id}/receive", response_model=PurchaseOrderRead)
async def receive_po(
    po_id: uuid.UUID,
    payload: PurchaseOrderReceiveRequest,
    request: Request,
    current_user: CurrentUser = Depends(require_permission("pharmacy:inventory")),
    db: AsyncSession = Depends(get_db),
) -> PurchaseOrderRead:
    """Receive goods against a purchase order and add stock batches."""
    po = await service.receive_purchase_order(
        db, po_id=po_id, payload=payload, actor=current_user, ip_address=get_client_ip(request)
    )
    return PurchaseOrderRead.model_validate(po)


@router.post("/inventory/returns", response_model=StockBatchRead)
async def stock_return(
    payload: StockAdjustmentRequest,
    request: Request,
    current_user: CurrentUser = Depends(require_permission("pharmacy:inventory")),
    db: AsyncSession = Depends(get_db),
) -> StockBatchRead:
    """Return stock to a batch with reason."""
    batch = await service.adjust_stock(
        db,
        movement_type="return",
        payload=payload,
        actor=current_user,
        ip_address=get_client_ip(request),
    )
    return StockBatchRead.model_validate(batch)


@router.post("/inventory/write-offs", response_model=StockBatchRead)
async def stock_write_off(
    payload: StockAdjustmentRequest,
    request: Request,
    current_user: CurrentUser = Depends(require_permission("pharmacy:inventory")),
    db: AsyncSession = Depends(get_db),
) -> StockBatchRead:
    """Write off damaged/expired stock with mandatory reason."""
    batch = await service.adjust_stock(
        db,
        movement_type="write_off",
        payload=payload,
        actor=current_user,
        ip_address=get_client_ip(request),
    )
    return StockBatchRead.model_validate(batch)


@router.post(
    "/pharmacy/walk-in-sales",
    response_model=WalkInSaleResponse,
    status_code=status.HTTP_201_CREATED,
)
async def walk_in_sale(
    payload: WalkInSaleRequest,
    request: Request,
    current_user: CurrentUser = Depends(require_permission("pharmacy:dispense")),
    db: AsyncSession = Depends(get_db),
) -> WalkInSaleResponse:
    """Process a counter walk-in sale without a prescription."""
    return await service.walk_in_sale(
        db, payload=payload, actor=current_user, ip_address=get_client_ip(request)
    )


@router.post(
    "/pharmacy/ward-orders",
    response_model=WardMedicationOrderRead,
    status_code=status.HTTP_201_CREATED,
)
async def create_ward_order(
    payload: WardMedicationOrderCreate,
    request: Request,
    current_user: CurrentUser = Depends(require_permission("prescriptions:write")),
    db: AsyncSession = Depends(get_db),
) -> WardMedicationOrderRead:
    """Doctor creates an inpatient ward/ICU medication order."""
    order = await service.create_ward_medication_order(
        db, payload=payload, actor=current_user, ip_address=get_client_ip(request)
    )
    return WardMedicationOrderRead.model_validate(order)


@router.post(
    "/pharmacy/ward-orders/{order_id}/dose",
    response_model=WardDoseLogRead,
    status_code=status.HTTP_201_CREATED,
)
async def log_ward_dose(
    order_id: uuid.UUID,
    payload: WardDoseLogCreate,
    request: Request,
    current_user: CurrentUser = Depends(require_permission("pharmacy:dispense")),
    db: AsyncSession = Depends(get_db),
) -> WardDoseLogRead:
    """Nurse logs a ward/ICU medication dose (deducts FEFO stock & posts to Bill)."""
    log = await service.log_ward_dose(
        db, order_id=order_id, payload=payload, actor=current_user, ip_address=get_client_ip(request)
    )
    return WardDoseLogRead.model_validate(log)
