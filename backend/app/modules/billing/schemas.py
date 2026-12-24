"""Pydantic schemas for billing, tariffs, discounts, invoices, payments, shifts, and accounting."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class TariffItemCreate(BaseModel):
    """Create or update a tariff catalog item."""

    code: str = Field(min_length=2, max_length=48)
    name: str = Field(min_length=2, max_length=200)
    item_type: str = Field(pattern="^(consult|lab|radiology|pharmacy|bed|procedure)$")
    unit_price: Decimal = Field(ge=0)
    tax_percent: Decimal = Field(default=Decimal("0.00"), ge=0, le=100)
    discount_allowed: bool = True
    is_implant: bool = False


class TariffItemRead(BaseModel):
    """Tariff catalog item schema."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    code: str
    name: str
    item_type: str
    unit_price: Decimal
    tax_percent: Decimal
    discount_allowed: bool
    is_implant: bool
    is_active: bool


class BillItemCreate(BaseModel):
    """Add a charge line item to a bill."""

    source: str = Field(pattern="^(consult|lab|radiology|pharmacy|bed|procedure)$")
    tariff_code: str | None = Field(default=None, max_length=48)
    description: str = Field(min_length=2, max_length=255)
    quantity: Decimal = Field(default=Decimal("1.00"), gt=0)
    unit_price: Decimal = Field(ge=0)
    tax_percent: Decimal | None = Field(default=None, ge=0, le=100)
    discount_allowed: bool = True
    is_implant: bool = False
    reference_id: str | None = Field(default=None, max_length=128)


class BillItemRead(BaseModel):
    """Bill line item schema."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    bill_id: uuid.UUID
    visit_id: uuid.UUID
    patient_id: uuid.UUID
    source: str
    reference_id: str | None
    description: str
    quantity: Decimal
    unit_price: Decimal
    tax_percent: Decimal
    tax_amount: Decimal
    line_total: Decimal
    discount_allowed: bool
    is_implant: bool


class BillRead(BaseModel):
    """Summary bill schema."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    bill_code: str
    visit_id: uuid.UUID
    patient_id: uuid.UUID
    status: str
    subtotal: Decimal
    tax_total: Decimal
    discount_total: Decimal
    net_total: Decimal
    paid_total: Decimal
    refunded_total: Decimal
    balance_due: Decimal
    is_emergency: bool
    created_at: datetime


class DiscountRequestCreate(BaseModel):
    """Request a discount on a bill (reason mandatory)."""

    discount_type: str = Field(default="amount", pattern="^(amount|percent)$")
    requested_value: Decimal = Field(gt=0)
    reason: str = Field(min_length=3, max_length=500)
    is_post_emergency: bool = False


class DiscountRequestRead(BaseModel):
    """Discount request schema."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    bill_id: uuid.UUID
    visit_id: uuid.UUID
    patient_id: uuid.UUID
    requested_by: uuid.UUID
    requested_role: str
    discount_type: str
    requested_value: Decimal
    approved_value: Decimal | None
    reason: str
    status: str
    decided_by: uuid.UUID | None
    decided_at: datetime | None
    decision_remarks: str | None
    is_post_emergency: bool
    created_at: datetime


class DiscountDecisionRequest(BaseModel):
    """Admin decision on a pending discount request."""

    decision: str = Field(pattern="^(approve|modify|reject)$")
    approved_value: Decimal | None = Field(default=None, ge=0)
    remarks: str | None = Field(default=None, max_length=500)


class InvoiceCreateRequest(BaseModel):
    """Generate an immutable sequential invoice."""

    invoice_type: str = Field(
        default="OPD",
        pattern="^(OPD|pharmacy|lab|IPD_final|advance_receipt|credit_note|duplicate|supplementary)$",
    )
    parent_invoice_id: uuid.UUID | None = None
    credit_amount: Decimal | None = Field(default=None, gt=0)
    notes: str | None = Field(default=None, max_length=500)
    finalize: bool = True


class InvoiceRead(BaseModel):
    """Immutable sequential invoice schema."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    invoice_number: str
    bill_id: uuid.UUID
    visit_id: uuid.UUID
    patient_id: uuid.UUID
    invoice_type: str
    parent_invoice_id: uuid.UUID | None
    subtotal: Decimal
    tax_total: Decimal
    discount_total: Decimal
    net_total: Decimal
    issued_by: uuid.UUID
    issued_at: datetime
    is_finalized: bool
    notes: str | None


class PaymentOrderCreateRequest(BaseModel):
    """Start an online payment order for a visit or bill."""

    visit_id: uuid.UUID
    amount: Decimal | None = Field(default=None, gt=0)
    payment_mode: str = Field(default="upi", pattern="^(upi|card|net_banking)$")
    is_advance: bool = False


class PaymentOrderCreateResponse(BaseModel):
    """Gateway order payload returned to frontend checkout."""

    transaction_id: uuid.UUID
    bill_id: uuid.UUID
    provider: str
    gateway_order_id: str
    amount_paise: int
    currency: str
    key_id: str


class PaymentWebhookPayload(BaseModel):
    """Signed payment gateway webhook payload."""

    event: str = Field(pattern="^(payment\\.captured|payment\\.failed)$")
    gateway_order_id: str
    gateway_payment_id: str
    idempotency_key: str | None = None


class CounterPaymentRequest(BaseModel):
    """Record a counter payment (cash, card machine ref, UPI QR ref, insurance)."""

    visit_id: uuid.UUID
    amount: Decimal = Field(gt=0)
    payment_mode: str = Field(pattern="^(cash|card|upi_qr|insurance)$")
    reference_number: str | None = Field(default=None, max_length=128)
    is_advance: bool = False


class PaymentTransactionRead(BaseModel):
    """Payment transaction record (no card numbers stored)."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    bill_id: uuid.UUID
    visit_id: uuid.UUID
    patient_id: uuid.UUID
    channel: str
    payment_mode: str
    amount: Decimal
    is_advance: bool
    status: str
    provider: str
    gateway_order_id: str | None
    gateway_payment_id: str | None
    reference_number: str | None
    late_payment_action: str | None = None
    refund_flagged_at: datetime | None = None
    created_at: datetime


class RefundCreateRequest(BaseModel):
    """Process a refund against a bill."""

    amount: Decimal = Field(gt=0)
    reason: str = Field(min_length=3, max_length=500)
    payment_id: uuid.UUID | None = None


class RefundRead(BaseModel):
    """Refund record schema."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    bill_id: uuid.UUID
    payment_id: uuid.UUID | None
    amount: Decimal
    reason: str
    status: str
    gateway_refund_id: str | None
    processed_at: datetime


class ShiftCloseRequest(BaseModel):
    """Close cashier shift with declared cash amount."""

    declared_cash: Decimal = Field(ge=0)
    notes: str | None = Field(default=None, max_length=500)


class CashierShiftRead(BaseModel):
    """Cashier shift reconciliation schema."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    cashier_id: uuid.UUID
    opened_at: datetime
    closed_at: datetime | None
    status: str
    expected_cash: Decimal
    expected_card: Decimal
    expected_upi: Decimal
    declared_cash: Decimal | None
    mismatch_amount: Decimal | None
    notes: str | None


class AccountingSyncRequest(BaseModel):
    """Trigger accounting export/sync or retry failed entries."""

    target_system: str = Field(default="tally", pattern="^(tally|zoho_books)$")
    bill_id: uuid.UUID | None = None
    retry_failed: bool = False
    simulate_failure: bool = False


class AccountingSyncLogRead(BaseModel):
    """Accounting sync log schema."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    entity_type: str
    entity_id: str
    target_system: str
    status: str
    attempts: int
    error_message: str | None
    payload_json: dict[str, Any]
    last_synced_at: datetime | None


class BillDetailResponse(BaseModel):
    """Full bill breakdown including line items, discounts, payments, and invoices."""

    bill: BillRead
    items: list[BillItemRead]
    discounts: list[DiscountRequestRead]
    payments: list[PaymentTransactionRead]
    invoices: list[InvoiceRead]
    refunds: list[RefundRead]


class TariffPriceVersionCreate(BaseModel):
    """Append a new price version for a tariff item (today or future effective date)."""

    unit_price: Decimal = Field(ge=0)
    tax_percent: Decimal = Field(default=Decimal("0.00"), ge=0, le=100)
    effective_from: date
    reason: str = Field(min_length=2, max_length=500)


class TariffPriceVersionRead(BaseModel):
    """Price version history entry."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tariff_item_id: uuid.UUID
    unit_price: Decimal
    tax_percent: Decimal
    effective_from: date
    created_by: uuid.UUID | None
    reason: str
    created_at: datetime


class BedRateOverviewItem(BaseModel):
    """Current bed-type tariff rate plus open admissions still billed on an older price."""

    bed_type: str
    tariff_item_id: uuid.UUID
    code: str
    name: str
    current_unit_price: Decimal
    current_tax_percent: Decimal
    effective_from: date
    open_admissions_on_old_price: list[dict[str, Any]] = Field(default_factory=list)
