"""Billing, discounts, invoices, payments, shifts, and accounting API endpoints."""

import json
import uuid

from fastapi import APIRouter, Depends, Header, Query, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.deps import (
    CurrentUser,
    get_client_ip,
    require_any_permission,
    require_permission,
)
from app.modules.billing import service
from app.modules.billing.schemas import (
    AccountingSyncLogRead,
    AccountingSyncRequest,
    BedRateOverviewItem,
    BillDetailResponse,
    BillItemCreate,
    BillRead,
    CashierShiftRead,
    CounterPaymentRequest,
    DiscountDecisionRequest,
    DiscountRequestCreate,
    DiscountRequestRead,
    InvoiceCreateRequest,
    InvoiceRead,
    PaymentOrderCreateRequest,
    PaymentOrderCreateResponse,
    PaymentTransactionRead,
    PaymentWebhookPayload,
    RefundCreateRequest,
    RefundRead,
    ShiftCloseRequest,
    TariffItemCreate,
    TariffItemRead,
    TariffPriceVersionCreate,
    TariffPriceVersionRead,
)

router = APIRouter(tags=["Billing & Payments"])


@router.get("/tariffs", response_model=list[TariffItemRead])
async def list_tariffs(
    _current_user: CurrentUser = Depends(require_any_permission("billing:read", "billing:read_own")),
    db: AsyncSession = Depends(get_db),
) -> list[TariffItemRead]:
    """List configurable tariff items with GST rates."""
    rows = await service.list_tariffs(db)
    return [TariffItemRead.model_validate(r) for r in rows]


@router.post("/tariffs", response_model=TariffItemRead, status_code=status.HTTP_201_CREATED)
async def upsert_tariff(
    payload: TariffItemCreate,
    request: Request,
    current_user: CurrentUser = Depends(require_permission("admin:settings")),
    db: AsyncSession = Depends(get_db),
) -> TariffItemRead:
    """Create or update a tariff master entry."""
    item = await service.upsert_tariff_item(
        db,
        payload=payload,
        actor=current_user,
        ip_address=get_client_ip(request),
    )
    return TariffItemRead.model_validate(item)


@router.get("/tariffs/bed-rates", response_model=list[BedRateOverviewItem])
async def get_bed_rates(
    _current_user: CurrentUser = Depends(require_any_permission("billing:read", "admin:settings")),
    db: AsyncSession = Depends(get_db),
) -> list[BedRateOverviewItem]:
    """Show current bed-type tariff rates and open admissions still billed on older prices."""
    return await service.list_bed_rates_with_open_admissions(db)


@router.get("/tariffs/{tariff_id}/prices", response_model=list[TariffPriceVersionRead])
async def get_tariff_price_history(
    tariff_id: uuid.UUID,
    _current_user: CurrentUser = Depends(require_any_permission("billing:read", "admin:settings")),
    db: AsyncSession = Depends(get_db),
) -> list[TariffPriceVersionRead]:
    """List append-only price history for a tariff item."""
    return await service.list_tariff_price_history(db, tariff_id=tariff_id)


@router.post(
    "/tariffs/{tariff_id}/prices",
    response_model=TariffPriceVersionRead,
    status_code=status.HTTP_201_CREATED,
)
async def add_tariff_price_version(
    tariff_id: uuid.UUID,
    payload: TariffPriceVersionCreate,
    request: Request,
    current_user: CurrentUser = Depends(require_permission("admin:settings")),
    db: AsyncSession = Depends(get_db),
) -> TariffPriceVersionRead:
    """Append a new tariff price version (today or future effective_from; never overwrites history)."""
    return await service.create_tariff_price_version(
        db,
        tariff_id=tariff_id,
        payload=payload,
        actor=current_user,
        ip_address=get_client_ip(request),
    )


@router.get("/bills", response_model=list[BillRead])
async def list_bills(
    visit_id: uuid.UUID | None = Query(default=None),
    patient_id: uuid.UUID | None = Query(default=None),
    current_user: CurrentUser = Depends(require_any_permission("billing:read", "billing:read_own")),
    db: AsyncSession = Depends(get_db),
) -> list[BillRead]:
    """List bills (patients see only their own bills)."""
    rows = await service.list_bills(db, visit_id=visit_id, patient_id=patient_id, actor=current_user)
    return [BillRead.model_validate(r) for r in rows]


@router.get("/bills/{bill_id}", response_model=BillDetailResponse)
async def get_bill(
    bill_id: uuid.UUID,
    current_user: CurrentUser = Depends(require_any_permission("billing:read", "billing:read_own")),
    db: AsyncSession = Depends(get_db),
) -> BillDetailResponse:
    """Get full bill details including items, discounts, payments, and invoices."""
    return await service.get_bill_detail(db, bill_id=bill_id, actor=current_user)


@router.post("/bills/{bill_id}/items", response_model=BillDetailResponse, status_code=status.HTTP_201_CREATED)
async def add_bill_item(
    bill_id: uuid.UUID,
    payload: BillItemCreate,
    request: Request,
    current_user: CurrentUser = Depends(require_permission("billing:write")),
    db: AsyncSession = Depends(get_db),
) -> BillDetailResponse:
    """Add a charge line item to a bill."""
    return await service.add_bill_item_endpoint(
        db,
        bill_id=bill_id,
        payload=payload,
        actor=current_user,
        ip_address=get_client_ip(request),
    )


@router.post(
    "/bills/{bill_id}/discounts",
    response_model=DiscountRequestRead,
    status_code=status.HTTP_201_CREATED,
)
async def request_discount(
    bill_id: uuid.UUID,
    payload: DiscountRequestCreate,
    request: Request,
    current_user: CurrentUser = Depends(require_permission("billing:discount_request")),
    db: AsyncSession = Depends(get_db),
) -> DiscountRequestRead:
    """Raise a discount request with mandatory reason (pending admin approval)."""
    req = await service.request_discount(
        db,
        bill_id=bill_id,
        payload=payload,
        actor=current_user,
        ip_address=get_client_ip(request),
    )
    return DiscountRequestRead.model_validate(req)


@router.get("/admin/approvals", response_model=list[DiscountRequestRead])
async def list_discount_approvals(
    _current_user: CurrentUser = Depends(require_permission("billing:discount_approve")),
    db: AsyncSession = Depends(get_db),
) -> list[DiscountRequestRead]:
    """Return pending discount approval queue for admin."""
    rows = await service.list_pending_approvals(db)
    return [DiscountRequestRead.model_validate(r) for r in rows]


@router.put("/discounts/{discount_id}/decision", response_model=DiscountRequestRead)
async def decide_discount(
    discount_id: uuid.UUID,
    payload: DiscountDecisionRequest,
    request: Request,
    current_user: CurrentUser = Depends(require_permission("billing:discount_approve")),
    db: AsyncSession = Depends(get_db),
) -> DiscountRequestRead:
    """Approve, modify, or reject a pending discount request."""
    req = await service.decide_discount(
        db,
        discount_id=discount_id,
        payload=payload,
        actor=current_user,
        ip_address=get_client_ip(request),
    )
    return DiscountRequestRead.model_validate(req)


@router.post("/bills/{bill_id}/invoice", response_model=InvoiceRead, status_code=status.HTTP_201_CREATED)
async def generate_invoice(
    bill_id: uuid.UUID,
    payload: InvoiceCreateRequest,
    request: Request,
    current_user: CurrentUser = Depends(require_permission("billing:write")),
    db: AsyncSession = Depends(get_db),
) -> InvoiceRead:
    """Generate an immutable sequential invoice or credit note."""
    inv = await service.generate_invoice(
        db,
        bill_id=bill_id,
        payload=payload,
        actor=current_user,
        ip_address=get_client_ip(request),
    )
    return InvoiceRead.model_validate(inv)


@router.get("/invoices/{invoice_id}/pdf")
async def download_invoice_pdf(
    invoice_id: uuid.UUID,
    current_user: CurrentUser = Depends(require_any_permission("billing:read", "billing:read_own")),
    db: AsyncSession = Depends(get_db),
) -> Response:
    """Download PDF invoice."""
    inv_no, pdf_bytes = await service.render_invoice_pdf(db, invoice_id=invoice_id, actor=current_user)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{inv_no}.pdf"'},
    )


@router.post(
    "/payments/create-order",
    response_model=PaymentOrderCreateResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_payment_order(
    payload: PaymentOrderCreateRequest,
    request: Request,
    current_user: CurrentUser = Depends(require_any_permission("billing:write", "billing:pay")),
    db: AsyncSession = Depends(get_db),
) -> PaymentOrderCreateResponse:
    """Start an online payment order through the configured PaymentGateway."""
    return await service.create_payment_order(
        db,
        payload=payload,
        actor=current_user,
        ip_address=get_client_ip(request),
    )


@router.post("/payments/webhook")
async def payment_webhook(
    request: Request,
    x_webhook_signature: str = Header(default="", alias="X-Webhook-Signature"),
    x_razorpay_signature: str = Header(default="", alias="X-Razorpay-Signature"),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    """Signed, idempotent gateway webhook confirming or failing online payments."""
    raw_body = await request.body()
    payload = PaymentWebhookPayload.model_validate(json.loads(raw_body.decode("utf-8")))
    sig = x_razorpay_signature or x_webhook_signature
    return await service.process_payment_webhook(
        db,
        raw_body=raw_body,
        signature=sig,
        payload=payload,
        ip_address=get_client_ip(request),
    )


@router.post(
    "/payments/cash",
    response_model=PaymentTransactionRead,
    status_code=status.HTTP_201_CREATED,
)
async def record_counter_payment(
    payload: CounterPaymentRequest,
    request: Request,
    current_user: CurrentUser = Depends(require_permission("billing:write")),
    db: AsyncSession = Depends(get_db),
) -> PaymentTransactionRead:
    """Record a cash, card terminal, or UPI QR counter payment."""
    tx = await service.record_counter_payment(
        db,
        payload=payload,
        actor=current_user,
        ip_address=get_client_ip(request),
    )
    return PaymentTransactionRead.model_validate(tx)


@router.post(
    "/bills/{bill_id}/refund",
    response_model=RefundRead,
    status_code=status.HTTP_201_CREATED,
)
async def create_refund(
    bill_id: uuid.UUID,
    payload: RefundCreateRequest,
    request: Request,
    current_user: CurrentUser = Depends(require_permission("billing:refund")),
    db: AsyncSession = Depends(get_db),
) -> RefundRead:
    """Process a refund against a Bill ID."""
    refund = await service.process_refund(
        db,
        bill_id=bill_id,
        payload=payload,
        actor=current_user,
        ip_address=get_client_ip(request),
    )
    return RefundRead.model_validate(refund)


@router.post("/shifts/open", response_model=CashierShiftRead, status_code=status.HTTP_201_CREATED)
async def open_shift(
    request: Request,
    current_user: CurrentUser = Depends(require_permission("billing:write")),
    db: AsyncSession = Depends(get_db),
) -> CashierShiftRead:
    """Open a cashier collection shift."""
    shift = await service.open_cashier_shift(db, actor=current_user, ip_address=get_client_ip(request))
    return CashierShiftRead.model_validate(shift)


@router.post("/shifts/close", response_model=CashierShiftRead)
async def close_shift(
    payload: ShiftCloseRequest,
    request: Request,
    current_user: CurrentUser = Depends(require_permission("billing:write")),
    db: AsyncSession = Depends(get_db),
) -> CashierShiftRead:
    """Close cashier shift and reconcile declared vs expected collections."""
    shift = await service.close_cashier_shift(
        db,
        payload=payload,
        actor=current_user,
        ip_address=get_client_ip(request),
    )
    return CashierShiftRead.model_validate(shift)


@router.get("/shifts", response_model=list[CashierShiftRead])
async def list_shifts(
    _current_user: CurrentUser = Depends(require_permission("billing:read")),
    db: AsyncSession = Depends(get_db),
) -> list[CashierShiftRead]:
    """List cashier shifts and mismatches."""
    rows = await service.list_cashier_shifts(db)
    return [CashierShiftRead.model_validate(r) for r in rows]


@router.post("/accounting/sync", response_model=list[AccountingSyncLogRead])
async def accounting_sync(
    payload: AccountingSyncRequest,
    request: Request,
    current_user: CurrentUser = Depends(require_permission("billing:write")),
    db: AsyncSession = Depends(get_db),
) -> list[AccountingSyncLogRead]:
    """Push invoices/payments to accounting software stub or retry failed syncs."""
    rows = await service.sync_accounting(
        db,
        payload=payload,
        actor=current_user,
        ip_address=get_client_ip(request),
    )
    return [AccountingSyncLogRead.model_validate(r) for r in rows]
