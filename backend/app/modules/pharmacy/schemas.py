"""Pydantic schemas for pharmacy inventory, dispensing, PO/GRN, and ward doses."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class MedicineCreate(BaseModel):
    """Create or update a medicine catalog entry."""

    code: str = Field(min_length=2, max_length=48)
    name: str = Field(min_length=2, max_length=200)
    generic_name: str = Field(min_length=2, max_length=200)
    category: str = Field(default="tablet", pattern="^(tablet|capsule|syrup|injection|implant|consumable)$")
    unit_price: Decimal = Field(ge=0)
    tax_percent: Decimal = Field(default=Decimal("5.00"), ge=0, le=100)
    reorder_level: int = Field(default=20, ge=0)
    max_daily_dose_mg: int | None = Field(default=None, ge=0)
    allergen_tags: list[str] = Field(default_factory=list)


class MedicineRead(BaseModel):
    """Medicine catalog schema."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    code: str
    name: str
    generic_name: str
    category: str
    unit_price: Decimal
    tax_percent: Decimal
    reorder_level: int
    max_daily_dose_mg: int | None
    allergen_tags: list[str]
    is_active: bool


class StockBatchRead(BaseModel):
    """Batch inventory schema."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    medicine_id: uuid.UUID
    batch_number: str
    expiry_date: date
    quantity_available: int
    cost_price: Decimal
    supplier_name: str


class MedicineStockSummary(BaseModel):
    """Stock summary per medicine with batches and low-stock / near-expiry flags."""

    medicine: MedicineRead
    total_available: int
    low_stock: bool
    near_expiry_batches: list[StockBatchRead]
    batches: list[StockBatchRead]


class PurchaseOrderItemInput(BaseModel):
    """Line item in a purchase order."""

    medicine_id: uuid.UUID
    quantity: int = Field(gt=0)
    unit_cost: Decimal = Field(ge=0)


class PurchaseOrderCreate(BaseModel):
    """Create a pharmacy purchase order."""

    supplier_name: str = Field(min_length=2, max_length=160)
    items: list[PurchaseOrderItemInput] = Field(min_length=1)


class PurchaseOrderReceiveItem(BaseModel):
    """Goods received line item creating a batch."""

    medicine_id: uuid.UUID
    batch_number: str = Field(min_length=1, max_length=64)
    expiry_date: date
    quantity: int = Field(gt=0)
    cost_price: Decimal = Field(ge=0)


class PurchaseOrderReceiveRequest(BaseModel):
    """Goods received entry against a purchase order."""

    items: list[PurchaseOrderReceiveItem] = Field(min_length=1)


class PurchaseOrderRead(BaseModel):
    """Purchase order DTO."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    po_number: str
    supplier_name: str
    status: str
    items_json: list[dict[str, Any]]
    ordered_by: uuid.UUID
    received_at: datetime | None
    created_at: datetime


class DispenseLineRequest(BaseModel):
    """Dispense decision for one prescription line item."""

    item_id: uuid.UUID
    quantity: int = Field(default=0, ge=0)
    propose_substitute: str | None = Field(default=None, max_length=200)
    mark_outside_purchase: bool = False


class DispenseRequest(BaseModel):
    """Pharmacist dispensing payload."""

    lines: list[DispenseLineRequest] = Field(min_length=1)


class DispenseResult(BaseModel):
    """Result after FEFO dispensing."""

    prescription_id: uuid.UUID
    prescription_status: str
    batches_deducted: list[dict[str, Any]]
    billed_amount: Decimal
    alerts: list[str] = Field(default_factory=list)


class StockAdjustmentRequest(BaseModel):
    """Stock return or write-off request."""

    batch_id: uuid.UUID
    quantity: int = Field(gt=0)
    reason: str = Field(min_length=3, max_length=500)


class WalkInSaleItem(BaseModel):
    """Walk-in OTC counter sale line."""

    medicine_id: uuid.UUID
    quantity: int = Field(gt=0)


class WalkInSaleRequest(BaseModel):
    """Walk-in sale without a prescription."""

    patient_id: uuid.UUID | None = None
    items: list[WalkInSaleItem] = Field(min_length=1)
    payment_mode: str = Field(default="cash", pattern="^(cash|card|upi_qr)$")


class WalkInSaleResponse(BaseModel):
    """Walk-in sale receipt summary."""

    sale_reference: str
    total_amount: Decimal
    batches_deducted: list[dict[str, Any]]


class WardMedicationOrderCreate(BaseModel):
    """Doctor inpatient medication order."""

    visit_id: uuid.UUID
    bed_id: uuid.UUID | None = None
    medicine_id: uuid.UUID
    dose: str = Field(min_length=1, max_length=80)
    frequency: str = Field(min_length=1, max_length=80)


class WardMedicationOrderRead(BaseModel):
    """Ward medication order DTO."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    patient_id: uuid.UUID
    visit_id: uuid.UUID
    bed_id: uuid.UUID | None
    medicine_id: uuid.UUID
    medicine_name: str
    dose: str
    frequency: str
    ordered_by: uuid.UUID
    status: str


class WardDoseLogCreate(BaseModel):
    """Nurse medication dose administration entry with mandatory barcode/QR scan verification."""

    quantity: int = Field(default=1, ge=1)
    scanned_patient_code: str = Field(min_length=2, max_length=64)
    scanned_medicine_code: str = Field(min_length=2, max_length=64)
    notes: str | None = Field(default=None, max_length=500)


class WardDoseLogRead(BaseModel):
    """Ward dose log DTO."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    ward_order_id: uuid.UUID
    patient_id: uuid.UUID
    visit_id: uuid.UUID
    medicine_id: uuid.UUID
    quantity: int
    administered_by: uuid.UUID
    administered_at: datetime
    notes: str | None
    scanned_patient_code: str | None = None
    scanned_medicine_code: str | None = None
    scan_verified: bool = False
