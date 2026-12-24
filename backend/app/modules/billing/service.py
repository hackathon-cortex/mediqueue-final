"""Billing & Payments service layer."""

import uuid
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import serialize_model, write_audit
from app.core.config import settings
from app.core.deps import CurrentUser
from app.core.events import event_bus
from app.core.ids import next_business_id
from app.modules.appointments.service import (
    confirm_appointment_payment,
    fail_appointment_payment,
    get_visit_dto,
)
from app.modules.billing.accounting import default_accounting_provider
from app.modules.billing.gateway import get_payment_gateway
from app.modules.billing.models import (
    AccountingSyncLog,
    Bill,
    BillItem,
    CashierShift,
    DiscountRequest,
    DiscountRule,
    Invoice,
    PaymentTransaction,
    RefundRequest,
    TariffItem,
    TariffPriceVersion,
)
from app.modules.billing.pdf import generate_invoice_pdf_bytes
from app.modules.billing.schemas import (
    AccountingSyncRequest,
    BedRateOverviewItem,
    BillDetailResponse,
    BillItemCreate,
    BillRead,
    CounterPaymentRequest,
    DiscountDecisionRequest,
    DiscountRequestCreate,
    InvoiceCreateRequest,
    PaymentOrderCreateRequest,
    PaymentOrderCreateResponse,
    PaymentWebhookPayload,
    RefundCreateRequest,
    ShiftCloseRequest,
    TariffItemCreate,
    TariffPriceVersionCreate,
    TariffPriceVersionRead,
)
from app.modules.patients.service import get_patient_dto
from app.modules.scheduling.service import ensure_doctor_profile

DEFAULT_ROLE_DISCOUNT_LIMITS: dict[str, Decimal] = {
    "front_desk": Decimal("10.00"),
    "doctor": Decimal("15.00"),
    "billing": Decimal("25.00"),
    "admin": Decimal("100.00"),
}


def _q2(val: Decimal) -> Decimal:
    return val.quantize(Decimal("0.01"))


def _for_update(stmt: Any, db: AsyncSession) -> Any:
    """Apply SELECT ... FOR UPDATE row lock when running on PostgreSQL."""
    if db.bind is not None and db.bind.dialect.name == "postgresql":
        return stmt.with_for_update()
    return stmt


async def _recalculate_bill(db: AsyncSession, bill: Bill) -> None:
    items = (
        await db.execute(
            select(BillItem).where(BillItem.bill_id == bill.id, BillItem.is_deleted.is_(False))
        )
    ).scalars().all()
    subtotal = sum((_q2(i.unit_price * i.quantity) for i in items), Decimal("0.00"))
    tax_total = sum((_q2(i.tax_amount) for i in items), Decimal("0.00"))

    payments = (
        await db.execute(
            select(PaymentTransaction).where(
                PaymentTransaction.bill_id == bill.id,
                PaymentTransaction.status == "paid",
                PaymentTransaction.is_deleted.is_(False),
            )
        )
    ).scalars().all()
    paid_total = sum((_q2(p.amount) for p in payments), Decimal("0.00"))

    refunds = (
        await db.execute(
            select(RefundRequest).where(
                RefundRequest.bill_id == bill.id,
                RefundRequest.status == "processed",
                RefundRequest.is_deleted.is_(False),
            )
        )
    ).scalars().all()
    refunded_total = sum((_q2(r.amount) for r in refunds), Decimal("0.00"))

    bill.subtotal = _q2(subtotal)
    bill.tax_total = _q2(tax_total)
    bill.net_total = max(Decimal("0.00"), _q2(bill.subtotal + bill.tax_total - bill.discount_total))
    bill.paid_total = _q2(paid_total)
    bill.refunded_total = _q2(refunded_total)
    net_collected = bill.paid_total - bill.refunded_total
    bill.balance_due = max(Decimal("0.00"), _q2(bill.net_total - net_collected))

    if bill.status != "finalized":
        if bill.net_total > 0 and bill.balance_due == Decimal("0.00"):
            bill.status = "paid"
        elif net_collected > Decimal("0.00"):
            bill.status = "partially_paid"
        else:
            bill.status = "open"
    await db.flush()


async def get_visit_bill_summary(db: AsyncSession, visit_id: uuid.UUID) -> dict | None:
    """Cross-module service returning summary dict of a visit's bill if present."""
    bill = (
        await db.execute(
            select(Bill).where(Bill.visit_id == visit_id, Bill.is_deleted.is_(False))
        )
    ).scalar_one_or_none()
    if bill is None:
        return None
    return BillRead.model_validate(bill).model_dump(mode="json")


async def ensure_consult_charge_for_visit(
    db: AsyncSession,
    *,
    visit_id: uuid.UUID,
    patient_id: uuid.UUID,
    description: str,
    unit_price: Decimal,
    actor_id: uuid.UUID | None,
    actor_role: str | None,
    ip_address: str,
) -> BillRead:
    """Post consultation charge once per visit if not already billed."""
    existing = (
        await db.execute(
            select(BillItem).where(
                BillItem.visit_id == visit_id,
                BillItem.source == "consult",
                BillItem.is_deleted.is_(False),
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        bill = await get_or_create_bill_for_visit(db, visit_id=visit_id, patient_id=patient_id)
        return BillRead.model_validate(bill)
    return await add_charge(
        db,
        visit_id=visit_id,
        patient_id=patient_id,
        source="consult",
        description=description,
        unit_price=unit_price,
        actor_id=actor_id,
        actor_role=actor_role,
        ip_address=ip_address,
    )


async def get_or_create_bill_for_visit(
    db: AsyncSession,
    *,
    visit_id: uuid.UUID,
    patient_id: uuid.UUID,
    is_emergency: bool = False,
) -> Bill:
    """Fetch existing Bill for visit or create one on first charge."""
    bill = (
        await db.execute(
            select(Bill).where(Bill.visit_id == visit_id, Bill.is_deleted.is_(False))
        )
    ).scalar_one_or_none()
    if bill is not None:
        return bill

    bill_code = await next_business_id(db, "BILL")
    bill = Bill(
        bill_code=bill_code,
        visit_id=visit_id,
        patient_id=patient_id,
        status="open",
        is_emergency=is_emergency,
    )
    db.add(bill)
    await db.flush()
    return bill


async def add_charge(
    db: AsyncSession,
    *,
    visit_id: uuid.UUID,
    patient_id: uuid.UUID,
    source: str,
    description: str,
    unit_price: Decimal,
    quantity: Decimal = Decimal("1.00"),
    tariff_code: str | None = None,
    tax_percent: Decimal | None = None,
    discount_allowed: bool = True,
    is_implant: bool = False,
    reference_id: str | None = None,
    is_emergency: bool = False,
    actor_id: uuid.UUID | None = None,
    actor_role: str | None = None,
    ip_address: str = "internal",
) -> BillRead:
    """Cross-module service used by all departments to post charges onto a visit's Bill."""
    bill = await get_or_create_bill_for_visit(
        db, visit_id=visit_id, patient_id=patient_id, is_emergency=is_emergency
    )
    if bill.status == "finalized":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Bill already finalized; post-invoice changes require a credit note",
        )

    eff_price = _q2(unit_price)
    eff_tax = tax_percent if tax_percent is not None else Decimal("0.00")
    eff_discount_allowed = discount_allowed and source != "pharmacy"
    eff_is_implant = is_implant

    if tariff_code:
        tariff = (
            await db.execute(
                select(TariffItem).where(
                    TariffItem.code == tariff_code,
                    TariffItem.is_deleted.is_(False),
                    TariffItem.is_active.is_(True),
                )
            )
        ).scalar_one_or_none()
        if tariff is not None:
            eff_price = _q2(tariff.unit_price)
            if tax_percent is None:
                eff_tax = tariff.tax_percent
            eff_discount_allowed = tariff.discount_allowed
            eff_is_implant = tariff.is_implant

    base_amt = _q2(eff_price * quantity)
    tax_amt = _q2(base_amt * eff_tax / Decimal("100.00"))
    line_total = _q2(base_amt + tax_amt)

    item = BillItem(
        bill_id=bill.id,
        visit_id=visit_id,
        patient_id=patient_id,
        source=source,
        reference_id=reference_id,
        description=description,
        quantity=_q2(quantity),
        unit_price=eff_price,
        tax_percent=_q2(eff_tax),
        tax_amount=tax_amt,
        line_total=line_total,
        discount_allowed=eff_discount_allowed and not eff_is_implant,
        is_implant=eff_is_implant,
    )
    db.add(item)
    await db.flush()
    await _recalculate_bill(db, bill)

    await write_audit(
        db,
        user_id=actor_id,
        user_role=actor_role,
        action="create",
        entity_type="bill_item",
        entity_id=item.id,
        after=serialize_model(item),
        ip_address=ip_address,
    )
    return BillRead.model_validate(bill)


async def upsert_tariff_item(
    db: AsyncSession,
    *,
    payload: TariffItemCreate,
    actor: CurrentUser,
    ip_address: str,
) -> TariffItem:
    """Create or update a tariff master entry, appending a TariffPriceVersion on price changes."""
    today = datetime.now(timezone.utc).date()
    existing = (
        await db.execute(
            select(TariffItem).where(
                TariffItem.code == payload.code,
                TariffItem.is_deleted.is_(False),
            )
        )
    ).scalar_one_or_none()

    if existing is None:
        tariff = TariffItem(
            code=payload.code,
            name=payload.name,
            item_type=payload.item_type,
            unit_price=_q2(payload.unit_price),
            tax_percent=_q2(payload.tax_percent),
            discount_allowed=payload.discount_allowed,
            is_implant=payload.is_implant,
        )
        db.add(tariff)
        await db.flush()
        db.add(
            TariffPriceVersion(
                tariff_item_id=tariff.id,
                unit_price=tariff.unit_price,
                tax_percent=tariff.tax_percent,
                effective_from=today,
                created_by=actor.id,
                reason="Initial tariff version",
            )
        )
        await write_audit(
            db,
            user_id=actor.id,
            user_role=actor.role,
            action="create",
            entity_type="tariff_item",
            entity_id=tariff.id,
            after=serialize_model(tariff),
            ip_address=ip_address,
        )
    else:
        before = serialize_model(existing)
        price_changed = (
            _q2(existing.unit_price) != _q2(payload.unit_price)
            or _q2(existing.tax_percent) != _q2(payload.tax_percent)
        )
        existing.name = payload.name
        existing.item_type = payload.item_type
        existing.unit_price = _q2(payload.unit_price)
        existing.tax_percent = _q2(payload.tax_percent)
        existing.discount_allowed = payload.discount_allowed
        existing.is_implant = payload.is_implant
        tariff = existing
        await db.flush()
        if price_changed:
            db.add(
                TariffPriceVersion(
                    tariff_item_id=tariff.id,
                    unit_price=tariff.unit_price,
                    tax_percent=tariff.tax_percent,
                    effective_from=today,
                    created_by=actor.id,
                    reason="Tariff updated via upsert",
                )
            )
        await write_audit(
            db,
            user_id=actor.id,
            user_role=actor.role,
            action="update",
            entity_type="tariff_item",
            entity_id=tariff.id,
            before=before,
            after=serialize_model(tariff),
            ip_address=ip_address,
        )
    await db.commit()
    await db.refresh(tariff)
    return tariff


async def price_for(
    db: AsyncSession,
    item_or_code: TariffItem | str,
    on_date: date | None = None,
) -> tuple[Decimal, Decimal]:
    """Return (unit_price, tax_percent) in force on on_date from append-only price history."""
    lookup_date = on_date or datetime.now(timezone.utc).date()
    if isinstance(item_or_code, str):
        item = (
            await db.execute(
                select(TariffItem).where(
                    TariffItem.code == item_or_code,
                    TariffItem.is_deleted.is_(False),
                )
            )
        ).scalar_one_or_none()
        if item is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Tariff item '{item_or_code}' not found",
            )
    else:
        item = item_or_code

    version = (
        await db.execute(
            select(TariffPriceVersion)
            .where(
                TariffPriceVersion.tariff_item_id == item.id,
                TariffPriceVersion.effective_from <= lookup_date,
                TariffPriceVersion.is_deleted.is_(False),
            )
            .order_by(
                TariffPriceVersion.effective_from.desc(),
                TariffPriceVersion.created_at.desc(),
            )
        )
    ).scalars().first()
    if version is not None:
        return _q2(version.unit_price), _q2(version.tax_percent)
    return _q2(item.unit_price), _q2(item.tax_percent)


async def get_bed_rate_snapshot(
    db: AsyncSession,
    on_date: date | None = None,
) -> dict[str, Any]:
    """Build admission-day price snapshot for every bed-type tariff."""
    snap_date = on_date or datetime.now(timezone.utc).date()
    items = (
        await db.execute(
            select(TariffItem).where(
                TariffItem.item_type == "bed",
                TariffItem.is_deleted.is_(False),
                TariffItem.is_active.is_(True),
            )
        )
    ).scalars().all()
    bed_rates: dict[str, dict[str, str]] = {}
    for item in items:
        bed_type = item.code.removeprefix("TAR-BED-").lower()
        unit_price, tax_pct = await price_for(db, item, snap_date)
        bed_rates[bed_type] = {
            "unit_price": str(unit_price),
            "tax_percent": str(tax_pct),
            "code": item.code,
        }
    return {"bed_rates": bed_rates, "snapshot_date": snap_date.isoformat()}


async def list_tariff_price_history(
    db: AsyncSession,
    *,
    tariff_id: uuid.UUID,
) -> list[TariffPriceVersionRead]:
    """List append-only price history for a tariff item (newest effective_from first)."""
    item = await db.get(TariffItem, tariff_id)
    if item is None or item.is_deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tariff item not found")
    rows = (
        await db.execute(
            select(TariffPriceVersion)
            .where(
                TariffPriceVersion.tariff_item_id == tariff_id,
                TariffPriceVersion.is_deleted.is_(False),
            )
            .order_by(
                TariffPriceVersion.effective_from.desc(),
                TariffPriceVersion.created_at.desc(),
            )
        )
    ).scalars().all()
    return [TariffPriceVersionRead.model_validate(r) for r in rows]


async def create_tariff_price_version(
    db: AsyncSession,
    *,
    tariff_id: uuid.UUID,
    payload: TariffPriceVersionCreate,
    actor: CurrentUser,
    ip_address: str,
) -> TariffPriceVersionRead:
    """Append a new price version (effective_from must be today or future)."""
    today = datetime.now(timezone.utc).date()
    if payload.effective_from < today:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="effective_from cannot be in the past",
        )
    item = await db.get(TariffItem, tariff_id)
    if item is None or item.is_deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tariff item not found")

    ver = TariffPriceVersion(
        tariff_item_id=item.id,
        unit_price=_q2(payload.unit_price),
        tax_percent=_q2(payload.tax_percent),
        effective_from=payload.effective_from,
        created_by=actor.id,
        reason=payload.reason.strip(),
    )
    db.add(ver)
    if payload.effective_from <= today:
        item.unit_price = _q2(payload.unit_price)
        item.tax_percent = _q2(payload.tax_percent)
    await db.flush()
    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action="create",
        entity_type="tariff_price_version",
        entity_id=ver.id,
        after=serialize_model(ver),
        ip_address=ip_address,
    )
    await db.commit()
    await db.refresh(ver)
    return TariffPriceVersionRead.model_validate(ver)


async def list_bed_rates_with_open_admissions(db: AsyncSession) -> list[BedRateOverviewItem]:
    """Show current bed-type tariff rates and open admissions still billed on older rates."""
    from app.modules.beds.service import list_open_admissions_snapshots

    today = datetime.now(timezone.utc).date()
    items = (
        await db.execute(
            select(TariffItem)
            .where(
                TariffItem.item_type == "bed",
                TariffItem.is_deleted.is_(False),
                TariffItem.is_active.is_(True),
            )
            .order_by(TariffItem.code)
        )
    ).scalars().all()
    open_adms = await list_open_admissions_snapshots(db)

    out: list[BedRateOverviewItem] = []
    for item in items:
        bed_type = item.code.removeprefix("TAR-BED-").lower()
        curr_price, curr_tax = await price_for(db, item, today)
        eff_row = (
            await db.execute(
                select(TariffPriceVersion)
                .where(
                    TariffPriceVersion.tariff_item_id == item.id,
                    TariffPriceVersion.effective_from <= today,
                    TariffPriceVersion.is_deleted.is_(False),
                )
                .order_by(
                    TariffPriceVersion.effective_from.desc(),
                    TariffPriceVersion.created_at.desc(),
                )
            )
        ).scalars().first()
        eff_date = eff_row.effective_from if eff_row is not None else today

        older: list[dict[str, Any]] = []
        for adm in open_adms:
            snap_rates = (adm.get("price_snapshot") or {}).get("bed_rates") or {}
            entry = snap_rates.get(bed_type)
            if entry is not None and _q2(Decimal(str(entry["unit_price"]))) != curr_price:
                older.append(
                    {
                        "admission_id": adm["id"],
                        "admission_code": adm["admission_code"],
                        "admitted_price_date": adm.get("admitted_price_date"),
                        "snapshot_unit_price": entry["unit_price"],
                    }
                )
        out.append(
            BedRateOverviewItem(
                bed_type=bed_type,
                tariff_item_id=item.id,
                code=item.code,
                name=item.name,
                current_unit_price=curr_price,
                current_tax_percent=curr_tax,
                effective_from=eff_date,
                open_admissions_on_old_price=older,
            )
        )
    return out


async def list_tariffs(db: AsyncSession) -> list[TariffItem]:
    """List active tariff items."""
    stmt = (
        select(TariffItem)
        .where(TariffItem.is_deleted.is_(False), TariffItem.is_active.is_(True))
        .order_by(TariffItem.item_type, TariffItem.code)
    )
    return list((await db.execute(stmt)).scalars().all())


async def get_bill_by_id(
    db: AsyncSession,
    *,
    bill_id: uuid.UUID,
    actor: CurrentUser,
) -> Bill:
    """Fetch bill and enforce patient self-scope."""
    bill = (
        await db.execute(select(Bill).where(Bill.id == bill_id, Bill.is_deleted.is_(False)))
    ).scalar_one_or_none()
    if bill is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Bill not found")
    if actor.role == "patient" and actor.patient_id != bill.patient_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")
    return bill


async def get_bill_detail(
    db: AsyncSession,
    *,
    bill_id: uuid.UUID,
    actor: CurrentUser,
) -> BillDetailResponse:
    """Return full bill breakdown."""
    bill = await get_bill_by_id(db, bill_id=bill_id, actor=actor)
    items = (
        await db.execute(
            select(BillItem)
            .where(BillItem.bill_id == bill.id, BillItem.is_deleted.is_(False))
            .order_by(BillItem.created_at)
        )
    ).scalars().all()
    discounts = (
        await db.execute(
            select(DiscountRequest)
            .where(DiscountRequest.bill_id == bill.id, DiscountRequest.is_deleted.is_(False))
            .order_by(DiscountRequest.created_at.desc())
        )
    ).scalars().all()
    payments = (
        await db.execute(
            select(PaymentTransaction)
            .where(
                PaymentTransaction.bill_id == bill.id,
                PaymentTransaction.is_deleted.is_(False),
            )
            .order_by(PaymentTransaction.created_at.desc())
        )
    ).scalars().all()
    invoices = (
        await db.execute(
            select(Invoice)
            .where(Invoice.bill_id == bill.id, Invoice.is_deleted.is_(False))
            .order_by(Invoice.issued_at.desc())
        )
    ).scalars().all()
    refunds = (
        await db.execute(
            select(RefundRequest)
            .where(RefundRequest.bill_id == bill.id, RefundRequest.is_deleted.is_(False))
            .order_by(RefundRequest.processed_at.desc())
        )
    ).scalars().all()
    return BillDetailResponse(
        bill=BillRead.model_validate(bill),
        items=list(items),
        discounts=list(discounts),
        payments=list(payments),
        invoices=list(invoices),
        refunds=list(refunds),
    )


async def list_bills(
    db: AsyncSession,
    *,
    visit_id: uuid.UUID | None = None,
    patient_id: uuid.UUID | None = None,
    actor: CurrentUser,
) -> list[Bill]:
    """List bills filtered by visit or patient (patients see only own)."""
    stmt = select(Bill).where(Bill.is_deleted.is_(False))
    if actor.role == "patient":
        if actor.patient_id is None:
            return []
        stmt = stmt.where(Bill.patient_id == actor.patient_id)
    if visit_id is not None:
        stmt = stmt.where(Bill.visit_id == visit_id)
    if patient_id is not None:
        stmt = stmt.where(Bill.patient_id == patient_id)
    stmt = stmt.order_by(Bill.created_at.desc()).limit(100)
    return list((await db.execute(stmt)).scalars().all())


async def add_bill_item_endpoint(
    db: AsyncSession,
    *,
    bill_id: uuid.UUID,
    payload: BillItemCreate,
    actor: CurrentUser,
    ip_address: str,
) -> BillDetailResponse:
    """Add a charge line item to an existing bill."""
    bill = await get_bill_by_id(db, bill_id=bill_id, actor=actor)
    await add_charge(
        db,
        visit_id=bill.visit_id,
        patient_id=bill.patient_id,
        source=payload.source,
        description=payload.description,
        unit_price=payload.unit_price,
        quantity=payload.quantity,
        tariff_code=payload.tariff_code,
        tax_percent=payload.tax_percent,
        discount_allowed=payload.discount_allowed,
        is_implant=payload.is_implant,
        reference_id=payload.reference_id,
        actor_id=actor.id,
        actor_role=actor.role,
        ip_address=ip_address,
    )
    await db.commit()
    return await get_bill_detail(db, bill_id=bill.id, actor=actor)


async def _compute_discountable_base(db: AsyncSession, bill: Bill) -> Decimal:
    items = (
        await db.execute(
            select(BillItem).where(BillItem.bill_id == bill.id, BillItem.is_deleted.is_(False))
        )
    ).scalars().all()
    eligible = sum(
        (_q2(i.line_total) for i in items if i.discount_allowed and not i.is_implant),
        Decimal("0.00"),
    )
    return _q2(eligible)


async def request_discount(
    db: AsyncSession,
    *,
    bill_id: uuid.UUID,
    payload: DiscountRequestCreate,
    actor: CurrentUser,
    ip_address: str,
) -> DiscountRequest:
    """Submit a discount request (never applied until admin approves)."""
    bill = await get_bill_by_id(db, bill_id=bill_id, actor=actor)
    if bill.status == "finalized" and not payload.is_post_emergency:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Bill is finalized; adjustments require a credit note",
        )

    eligible_base = await _compute_discountable_base(db, bill)
    if eligible_base <= Decimal("0.00"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No discount-eligible items on this bill (medicines/implants excluded)",
        )

    req = DiscountRequest(
        bill_id=bill.id,
        visit_id=bill.visit_id,
        patient_id=bill.patient_id,
        requested_by=actor.id,
        requested_role=actor.role,
        discount_type=payload.discount_type,
        requested_value=_q2(payload.requested_value),
        reason=payload.reason,
        status="pending",
        is_post_emergency=payload.is_post_emergency,
    )
    db.add(req)
    await db.flush()
    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action="create",
        entity_type="discount_request",
        entity_id=req.id,
        after=serialize_model(req),
        ip_address=ip_address,
    )
    await db.commit()
    await db.refresh(req)
    await event_bus.publish(
        "discount_pending_approval",
        {"discount_id": str(req.id), "bill_id": str(req.bill_id)},
    )
    return req


async def list_pending_approvals(db: AsyncSession) -> list[DiscountRequest]:
    """Return pending discount approval queue."""
    stmt = (
        select(DiscountRequest)
        .where(
            DiscountRequest.status == "pending",
            DiscountRequest.is_deleted.is_(False),
        )
        .order_by(DiscountRequest.created_at.asc())
    )
    return list((await db.execute(stmt)).scalars().all())


async def decide_discount(
    db: AsyncSession,
    *,
    discount_id: uuid.UUID,
    payload: DiscountDecisionRequest,
    actor: CurrentUser,
    ip_address: str,
) -> DiscountRequest:
    """Admin approves, modifies, or rejects a discount request with audit logging."""
    req = (
        await db.execute(
            select(DiscountRequest).where(
                DiscountRequest.id == discount_id,
                DiscountRequest.is_deleted.is_(False),
            )
        )
    ).scalar_one_or_none()
    if req is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Discount request not found")
    if req.status != "pending":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Discount request already decided",
        )

    if payload.decision == "reject" and not (payload.remarks and payload.remarks.strip()):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Remarks are required when rejecting a discount request",
        )

    before = serialize_model(req)
    now = datetime.now(timezone.utc)
    req.decided_by = actor.id
    req.decided_at = now
    req.decision_remarks = payload.remarks

    if payload.decision == "reject":
        req.status = "rejected"
    else:
        bill = await get_bill_by_id(db, bill_id=req.bill_id, actor=actor)
        eligible_base = await _compute_discountable_base(db, bill)

        raw_val = payload.approved_value if (
            payload.decision == "modify" and payload.approved_value is not None
        ) else req.requested_value

        if req.discount_type == "percent":
            discount_amount = _q2(eligible_base * raw_val / Decimal("100.00"))
            effective_pct = raw_val
        else:
            discount_amount = _q2(raw_val)
            effective_pct = (
                (discount_amount / eligible_base * Decimal("100.00"))
                if eligible_base > 0
                else Decimal("100.00")
            )

        # Check configured DiscountRule for requester role (admin can override up to 100%)
        rule = (
            await db.execute(
                select(DiscountRule).where(
                    DiscountRule.role_name == req.requested_role,
                    DiscountRule.is_deleted.is_(False),
                )
            )
        ).scalar_one_or_none()
        role_limit = rule.max_percent if rule else DEFAULT_ROLE_DISCOUNT_LIMITS.get(
            req.requested_role, Decimal("10.00")
        )
        if actor.role != "admin" and effective_pct > role_limit:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Discount exceeds role limit ({role_limit}%)",
            )

        discount_amount = min(discount_amount, eligible_base)
        req.approved_value = discount_amount
        req.status = "modified" if payload.decision == "modify" else "approved"

        bill.discount_total = _q2(bill.discount_total + discount_amount)
        await _recalculate_bill(db, bill)

    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action="update",
        entity_type="discount_request",
        entity_id=req.id,
        before=before,
        after=serialize_model(req),
        ip_address=ip_address,
    )
    await db.commit()
    await db.refresh(req)
    return req


async def generate_invoice(
    db: AsyncSession,
    *,
    bill_id: uuid.UUID,
    payload: InvoiceCreateRequest,
    actor: CurrentUser,
    ip_address: str,
    commit: bool = True,
) -> Invoice:
    """Generate an immutable sequential invoice (idempotent for final OPD/IPD invoices)."""
    bill = await get_bill_by_id(db, bill_id=bill_id, actor=actor)
    if bill.status == "void":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot generate an invoice for a void/cancelled bill",
        )

    now = datetime.now(timezone.utc)

    if payload.invoice_type == "IPD_final":
        from app.modules.beds.service import get_admission_status_for_visit

        adm_status = await get_admission_status_for_visit(db, bill.visit_id)
        if adm_status is not None and adm_status != "discharged":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Cannot create final IPD invoice before discharge",
            )

    if payload.finalize and payload.invoice_type in ("OPD", "IPD_final"):
        existing_final = (
            await db.execute(
                select(Invoice).where(
                    Invoice.bill_id == bill.id,
                    Invoice.invoice_type == payload.invoice_type,
                    Invoice.is_finalized.is_(True),
                    Invoice.is_deleted.is_(False),
                )
            )
        ).scalar_one_or_none()
        if existing_final is not None:
            return existing_final

    if payload.invoice_type == "credit_note":
        if payload.parent_invoice_id is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="parent_invoice_id is required for a credit note",
            )
        credit_amt = _q2(payload.credit_amount or bill.net_total)
        inv = Invoice(
            invoice_number=await next_business_id(db, "INV"),
            bill_id=bill.id,
            visit_id=bill.visit_id,
            patient_id=bill.patient_id,
            invoice_type="credit_note",
            parent_invoice_id=payload.parent_invoice_id,
            subtotal=-credit_amt,
            tax_total=Decimal("0.00"),
            discount_total=Decimal("0.00"),
            net_total=-credit_amt,
            issued_by=actor.id,
            issued_at=now,
            is_finalized=True,
            notes=payload.notes,
        )
    elif payload.invoice_type == "supplementary":
        prev_invs = (
            await db.execute(
                select(Invoice).where(
                    Invoice.bill_id == bill.id,
                    Invoice.invoice_type.in_(["OPD", "IPD_final", "supplementary"]),
                    Invoice.is_finalized.is_(True),
                    Invoice.is_deleted.is_(False),
                )
            )
        ).scalars().all()
        invoiced_sub = sum((_q2(i.subtotal) for i in prev_invs), Decimal("0.00"))
        invoiced_tax = sum((_q2(i.tax_total) for i in prev_invs), Decimal("0.00"))
        invoiced_net = sum((_q2(i.net_total) for i in prev_invs), Decimal("0.00"))
        delta_sub = max(Decimal("0.00"), _q2(bill.subtotal - invoiced_sub))
        delta_tax = max(Decimal("0.00"), _q2(bill.tax_total - invoiced_tax))
        delta_net = max(Decimal("0.00"), _q2(bill.net_total - invoiced_net))
        if delta_net <= Decimal("0.00"):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="No additional unbilled charges found for a supplementary invoice",
            )
        inv = Invoice(
            invoice_number=await next_business_id(db, "INV"),
            bill_id=bill.id,
            visit_id=bill.visit_id,
            patient_id=bill.patient_id,
            invoice_type="supplementary",
            parent_invoice_id=payload.parent_invoice_id or (prev_invs[0].id if prev_invs else None),
            subtotal=delta_sub,
            tax_total=delta_tax,
            discount_total=Decimal("0.00"),
            net_total=delta_net,
            issued_by=actor.id,
            issued_at=now,
            is_finalized=True,
            notes=payload.notes,
        )
    else:
        inv = Invoice(
            invoice_number=await next_business_id(db, "INV"),
            bill_id=bill.id,
            visit_id=bill.visit_id,
            patient_id=bill.patient_id,
            invoice_type=payload.invoice_type,
            parent_invoice_id=payload.parent_invoice_id,
            subtotal=bill.subtotal,
            tax_total=bill.tax_total,
            discount_total=bill.discount_total,
            net_total=bill.net_total,
            issued_by=actor.id,
            issued_at=now,
            is_finalized=payload.finalize,
            notes=payload.notes,
        )
        if payload.finalize and payload.invoice_type in ("OPD", "IPD_final"):
            bill.status = "finalized"

    db.add(inv)
    await db.flush()
    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action="create",
        entity_type="invoice",
        entity_id=inv.id,
        after=serialize_model(inv),
        ip_address=ip_address,
    )
    if commit:
        await db.commit()
        await db.refresh(inv)
    return inv


async def generate_ipd_final_invoice_inline(
    db: AsyncSession,
    *,
    visit_id: uuid.UUID,
    notes: str | None,
    actor: CurrentUser,
    ip_address: str,
) -> Invoice | None:
    """Create the single idempotent IPD_final invoice for a discharged visit (no commit)."""
    bill = (
        await db.execute(
            select(Bill).where(Bill.visit_id == visit_id, Bill.is_deleted.is_(False))
        )
    ).scalar_one_or_none()
    if bill is None or bill.status == "void":
        return None
    return await generate_invoice(
        db,
        bill_id=bill.id,
        payload=InvoiceCreateRequest(invoice_type="IPD_final", notes=notes, finalize=True),
        actor=actor,
        ip_address=ip_address,
        commit=False,
    )


async def render_invoice_pdf(
    db: AsyncSession,
    *,
    invoice_id: uuid.UUID,
    actor: CurrentUser,
) -> tuple[str, bytes]:
    """Render PDF bytes for an invoice, enforcing patient self-scope."""
    inv = (
        await db.execute(select(Invoice).where(Invoice.id == invoice_id, Invoice.is_deleted.is_(False)))
    ).scalar_one_or_none()
    if inv is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invoice not found")
    if actor.role == "patient" and actor.patient_id != inv.patient_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")

    bill = await get_bill_by_id(db, bill_id=inv.bill_id, actor=actor)
    patient = await get_patient_dto(db, inv.patient_id)
    items = (
        await db.execute(
            select(BillItem).where(BillItem.bill_id == bill.id, BillItem.is_deleted.is_(False))
        )
    ).scalars().all()
    pdf_bytes = generate_invoice_pdf_bytes(
        invoice_number=inv.invoice_number,
        invoice_type=inv.invoice_type,
        bill_code=bill.bill_code,
        patient_name=patient.full_name,
        patient_code=patient.patient_code,
        issued_at_str=inv.issued_at.strftime("%Y-%m-%d %H:%M UTC"),
        items=[
            {
                "description": it.description,
                "quantity": str(it.quantity),
                "unit_price": str(it.unit_price),
                "tax_amount": str(it.tax_amount),
                "line_total": str(it.line_total),
            }
            for it in items
        ],
        subtotal=str(inv.subtotal),
        tax_total=str(inv.tax_total),
        discount_total=str(inv.discount_total),
        net_total=str(inv.net_total),
        paid_total=str(bill.paid_total),
        balance_due=str(bill.balance_due),
    )
    return inv.invoice_number, pdf_bytes


async def _get_or_create_locked_consult_bill(
    db: AsyncSession,
    *,
    visit: Any,
    actor: CurrentUser,
    ip_address: str,
) -> Bill:
    """Fetch and lock a visit's Bill, auto-creating consultation charge if none exists yet."""
    bill = (
        await db.execute(
            _for_update(
                select(Bill).where(Bill.visit_id == visit.id, Bill.is_deleted.is_(False)),
                db,
            )
        )
    ).scalar_one_or_none()
    if bill is not None:
        return bill

    consult_fee = Decimal("500.00")
    if visit.doctor_id is not None:
        prof = await ensure_doctor_profile(db, visit.doctor_id)
        consult_fee = prof.consultation_fee
    await add_charge(
        db,
        visit_id=visit.id,
        patient_id=visit.patient_id,
        source="consult",
        description=f"OPD Consultation ({visit.visit_code})",
        unit_price=consult_fee,
        actor_id=actor.id,
        actor_role=actor.role,
        ip_address=ip_address,
    )
    return (
        await db.execute(
            _for_update(
                select(Bill).where(Bill.visit_id == visit.id, Bill.is_deleted.is_(False)),
                db,
            )
        )
    ).scalar_one()


def _validate_bill_payment_guard(
    bill: Bill,
    *,
    is_advance: bool,
    amount: Decimal | None = None,
) -> None:
    """Reject payments on already-paid bills or amounts exceeding balance_due."""
    if is_advance:
        return
    if bill.status == "paid" or bill.balance_due <= Decimal("0.00"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Bill is already paid",
        )
    if amount is not None and amount > bill.balance_due:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Payment amount exceeds remaining balance",
        )


async def _apply_appointment_confirm_result(
    db: AsyncSession,
    *,
    tx: PaymentTransaction,
    bill: Bill,
    confirm_res: Any,
    actor_id: uuid.UUID | None,
    actor_role: str,
    ip_address: str,
) -> RefundRequest | None:
    """Record late-payment outcome (rebooked or refund_required) from appointment confirmation."""
    if confirm_res is None:
        return None
    confirm_status = getattr(confirm_res, "status", None)
    if confirm_status == "rebooked":
        tx.late_payment_action = "rebooked"
        return None
    if confirm_status != "refund_required":
        return None

    now = datetime.now(timezone.utc)
    tx.late_payment_action = "refund_required"
    tx.refund_flagged_at = now
    reason = getattr(confirm_res, "reason", None) or "Late payment received after slot expiry"
    refund_req = RefundRequest(
        bill_id=bill.id,
        payment_id=tx.id,
        amount=tx.amount,
        reason=reason,
        status="pending_refund",
        processed_by=tx.collected_by or bill.patient_id,
        processed_at=now,
    )
    db.add(refund_req)
    await db.flush()
    await write_audit(
        db,
        user_id=actor_id,
        user_role=actor_role,
        action="create",
        entity_type="refund_request",
        entity_id=refund_req.id,
        after=serialize_model(refund_req),
        ip_address=ip_address,
    )
    return refund_req


async def create_payment_order(
    db: AsyncSession,
    *,
    payload: PaymentOrderCreateRequest,
    actor: CurrentUser,
    ip_address: str,
) -> PaymentOrderCreateResponse:
    """Create an online payment order; auto-creates consultation bill if none exists yet."""
    visit = await get_visit_dto(db, payload.visit_id)
    if actor.role == "patient" and actor.patient_id != visit.patient_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")

    bill = await _get_or_create_locked_consult_bill(
        db, visit=visit, actor=actor, ip_address=ip_address
    )
    _validate_bill_payment_guard(bill, is_advance=payload.is_advance)

    charge_amount = _q2(payload.amount if payload.amount is not None else bill.balance_due)
    if charge_amount <= Decimal("0.00"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Payment amount must be positive",
        )
    _validate_bill_payment_guard(bill, is_advance=payload.is_advance, amount=charge_amount)

    gateway = get_payment_gateway()
    order = await gateway.create_order(
        amount=charge_amount,
        currency=settings.DEFAULT_CURRENCY,
        receipt=bill.bill_code,
    )
    tx = PaymentTransaction(
        bill_id=bill.id,
        visit_id=visit.id,
        patient_id=visit.patient_id,
        channel="online",
        payment_mode=payload.payment_mode,
        amount=charge_amount,
        is_advance=payload.is_advance,
        status="created",
        provider=order.provider,
        gateway_order_id=order.order_id,
    )
    db.add(tx)
    await db.flush()
    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action="create",
        entity_type="payment_order",
        entity_id=tx.id,
        after=serialize_model(tx),
        ip_address=ip_address,
    )
    await db.commit()
    return PaymentOrderCreateResponse(
        transaction_id=tx.id,
        bill_id=bill.id,
        provider=order.provider,
        gateway_order_id=order.order_id,
        amount_paise=order.amount_paise,
        currency=order.currency,
        key_id=order.key_id,
    )


async def _idempotent_webhook_response(
    db: AsyncSession, tx: PaymentTransaction
) -> dict[str, str]:
    bill = (
        await db.execute(select(Bill).where(Bill.id == tx.bill_id, Bill.is_deleted.is_(False)))
    ).scalar_one_or_none()
    return {
        "status": "idempotent_ok",
        "payment_id": str(tx.id),
        "transaction_id": str(tx.id),
        "bill_status": bill.status if bill is not None else "unknown",
    }


async def process_payment_webhook(
    db: AsyncSession,
    *,
    raw_body: bytes,
    signature: str,
    payload: PaymentWebhookPayload,
    ip_address: str,
) -> dict[str, str]:
    """Verify HMAC signature, enforce idempotency, and confirm or release appointment."""
    gateway = get_payment_gateway()
    if not gateway.verify_webhook_signature(payload_bytes=raw_body, signature=signature):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid payment webhook signature",
        )

    idem_key = payload.idempotency_key or payload.gateway_payment_id
    existing = (
        await db.execute(
            _for_update(
                select(PaymentTransaction).where(
                    PaymentTransaction.idempotency_key == idem_key,
                    PaymentTransaction.is_deleted.is_(False),
                ),
                db,
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        return await _idempotent_webhook_response(db, existing)

    tx = (
        await db.execute(
            _for_update(
                select(PaymentTransaction).where(
                    PaymentTransaction.gateway_order_id == payload.gateway_order_id,
                    PaymentTransaction.is_deleted.is_(False),
                ),
                db,
            )
        )
    ).scalar_one_or_none()
    if tx is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found")

    if tx.status in ("paid", "failed", "refund_required"):
        return {
            "status": "idempotent_ok",
            "payment_id": str(tx.id),
            "transaction_id": str(tx.id),
        }

    before = serialize_model(tx)
    is_paid = payload.event == "payment.captured"
    bill: Bill | None = None
    refund_req: RefundRequest | None = None

    try:
        tx.gateway_payment_id = payload.gateway_payment_id
        tx.idempotency_key = idem_key

        if is_paid:
            tx.status = "paid"
            await db.flush()
            bill = (
                await db.execute(_for_update(select(Bill).where(Bill.id == tx.bill_id), db))
            ).scalar_one()
            await _recalculate_bill(db, bill)
            confirm_res = await confirm_appointment_payment(db, visit_id=tx.visit_id)
            refund_req = await _apply_appointment_confirm_result(
                db,
                tx=tx,
                bill=bill,
                confirm_res=confirm_res,
                actor_id=None,
                actor_role="gateway_webhook",
                ip_address=ip_address,
            )
        else:
            tx.status = "failed"
            await db.flush()
            await fail_appointment_payment(db, visit_id=tx.visit_id)

        await write_audit(
            db,
            user_id=None,
            user_role="gateway_webhook",
            action="update",
            entity_type="payment_transaction",
            entity_id=tx.id,
            before=before,
            after=serialize_model(tx),
            ip_address=ip_address,
        )
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raced = (
            await db.execute(
                select(PaymentTransaction).where(
                    PaymentTransaction.idempotency_key == idem_key,
                    PaymentTransaction.is_deleted.is_(False),
                )
            )
        ).scalar_one_or_none()
        if raced is not None:
            return await _idempotent_webhook_response(db, raced)
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Payment webhook conflict",
        ) from exc

    if is_paid and bill is not None:
        patient_dto = await get_patient_dto(db, tx.patient_id)
        await event_bus.publish(
            "payment_receipt",
            {
                "patient_id": str(tx.patient_id),
                "phone": patient_dto.phone,
                "amount": str(tx.amount),
                "bill_code": bill.bill_code,
            },
        )
        if refund_req is not None:
            await event_bus.publish(
                "payment_refund_required",
                {
                    "bill_id": str(bill.id),
                    "bill_code": bill.bill_code,
                    "payment_id": str(tx.id),
                    "refund_request_id": str(refund_req.id),
                    "visit_id": str(tx.visit_id),
                    "patient_id": str(tx.patient_id),
                    "amount": str(tx.amount),
                    "reason": refund_req.reason,
                },
            )
        else:
            await event_bus.publish(
                "booking_confirmed",
                {
                    "patient_id": str(tx.patient_id),
                    "phone": patient_dto.phone,
                    "visit_code": str(tx.visit_id),
                    "token_display": "Confirmed",
                },
            )

    resp: dict[str, str] = {
        "status": tx.status,
        "payment_id": str(tx.id),
        "transaction_id": str(tx.id),
    }
    if tx.late_payment_action:
        resp["late_payment_action"] = tx.late_payment_action
    return resp


async def record_counter_payment(
    db: AsyncSession,
    *,
    payload: CounterPaymentRequest,
    actor: CurrentUser,
    ip_address: str,
) -> PaymentTransaction:
    """Record cash, card-terminal ref, or UPI QR counter payment (no card numbers)."""
    visit = await get_visit_dto(db, payload.visit_id)
    bill = await _get_or_create_locked_consult_bill(
        db, visit=visit, actor=actor, ip_address=ip_address
    )
    charge_amount = _q2(payload.amount)
    _validate_bill_payment_guard(bill, is_advance=payload.is_advance, amount=charge_amount)

    open_shift = (
        await db.execute(
            select(CashierShift).where(
                CashierShift.cashier_id == actor.id,
                CashierShift.status == "open",
                CashierShift.is_deleted.is_(False),
            )
        )
    ).scalar_one_or_none()

    tx = PaymentTransaction(
        bill_id=bill.id,
        visit_id=visit.id,
        patient_id=visit.patient_id,
        channel="counter",
        payment_mode=payload.payment_mode,
        amount=charge_amount,
        is_advance=payload.is_advance,
        status="paid",
        provider="counter",
        reference_number=payload.reference_number,
        shift_id=open_shift.id if open_shift else None,
        collected_by=actor.id,
    )
    db.add(tx)
    await db.flush()
    await _recalculate_bill(db, bill)
    confirm_res = await confirm_appointment_payment(db, visit_id=visit.id)
    refund_req = await _apply_appointment_confirm_result(
        db,
        tx=tx,
        bill=bill,
        confirm_res=confirm_res,
        actor_id=actor.id,
        actor_role=actor.role,
        ip_address=ip_address,
    )

    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action="create",
        entity_type="payment_transaction",
        entity_id=tx.id,
        after=serialize_model(tx),
        ip_address=ip_address,
    )
    await db.commit()
    await db.refresh(tx)

    if refund_req is not None:
        await event_bus.publish(
            "payment_refund_required",
            {
                "bill_id": str(bill.id),
                "bill_code": bill.bill_code,
                "payment_id": str(tx.id),
                "refund_request_id": str(refund_req.id),
                "visit_id": str(tx.visit_id),
                "patient_id": str(tx.patient_id),
                "amount": str(tx.amount),
                "reason": refund_req.reason,
            },
        )
    return tx


async def process_refund(
    db: AsyncSession,
    *,
    bill_id: uuid.UUID,
    payload: RefundCreateRequest,
    actor: CurrentUser,
    ip_address: str,
) -> RefundRequest:
    """Process a refund against a Bill ID and update bill balance."""
    bill = await get_bill_by_id(db, bill_id=bill_id, actor=actor)
    refundable = _q2(bill.paid_total - bill.refunded_total)
    if payload.amount > refundable:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Refund amount exceeds net paid amount ({refundable})",
        )

    gw_refund_id = None
    if payload.payment_id is not None:
        pay_tx = (
            await db.execute(
                select(PaymentTransaction).where(
                    PaymentTransaction.id == payload.payment_id,
                    PaymentTransaction.bill_id == bill.id,
                )
            )
        ).scalar_one_or_none()
        if pay_tx is not None and pay_tx.gateway_payment_id:
            gw_res = await get_payment_gateway().refund_payment(
                gateway_payment_id=pay_tx.gateway_payment_id, amount=payload.amount
            )
            gw_refund_id = gw_res.refund_id

    refund = RefundRequest(
        bill_id=bill.id,
        payment_id=payload.payment_id,
        amount=_q2(payload.amount),
        reason=payload.reason,
        status="processed",
        gateway_refund_id=gw_refund_id,
        processed_by=actor.id,
        processed_at=datetime.now(timezone.utc),
    )
    db.add(refund)
    await db.flush()
    await _recalculate_bill(db, bill)

    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action="create",
        entity_type="refund_request",
        entity_id=refund.id,
        after=serialize_model(refund),
        ip_address=ip_address,
    )
    await db.commit()
    await db.refresh(refund)
    return refund


async def open_cashier_shift(
    db: AsyncSession,
    *,
    actor: CurrentUser,
    ip_address: str,
) -> CashierShift:
    """Open a cashier collection shift."""
    existing = (
        await db.execute(
            select(CashierShift).where(
                CashierShift.cashier_id == actor.id,
                CashierShift.status == "open",
                CashierShift.is_deleted.is_(False),
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        return existing

    shift = CashierShift(
        cashier_id=actor.id,
        opened_at=datetime.now(timezone.utc),
        status="open",
    )
    db.add(shift)
    await db.flush()
    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action="create",
        entity_type="cashier_shift",
        entity_id=shift.id,
        after=serialize_model(shift),
        ip_address=ip_address,
    )
    await db.commit()
    await db.refresh(shift)
    return shift


async def close_cashier_shift(
    db: AsyncSession,
    *,
    payload: ShiftCloseRequest,
    actor: CurrentUser,
    ip_address: str,
) -> CashierShift:
    """Reconcile cashier collections for the current open shift and record any mismatch."""
    shift = (
        await db.execute(
            select(CashierShift).where(
                CashierShift.cashier_id == actor.id,
                CashierShift.status == "open",
                CashierShift.is_deleted.is_(False),
            )
        )
    ).scalar_one_or_none()
    if shift is None:
        shift = CashierShift(
            cashier_id=actor.id,
            opened_at=datetime.now(timezone.utc),
            status="open",
        )
        db.add(shift)
        await db.flush()

    txs = (
        await db.execute(
            select(PaymentTransaction).where(
                PaymentTransaction.shift_id == shift.id,
                PaymentTransaction.status == "paid",
                PaymentTransaction.is_deleted.is_(False),
            )
        )
    ).scalars().all()

    exp_cash = sum((_q2(t.amount) for t in txs if t.payment_mode == "cash"), Decimal("0.00"))
    exp_card = sum((_q2(t.amount) for t in txs if t.payment_mode == "card"), Decimal("0.00"))
    exp_upi = sum((_q2(t.amount) for t in txs if t.payment_mode in ("upi", "upi_qr")), Decimal("0.00"))

    cash_tx_ids = [t.id for t in txs if t.payment_mode == "cash"]
    cash_refunds_due = Decimal("0.00")
    if cash_tx_ids:
        refund_rows = (
            await db.execute(
                select(RefundRequest).where(
                    RefundRequest.payment_id.in_(cash_tx_ids),
                    RefundRequest.status.in_(["pending_cash_refund", "processed"]),
                    RefundRequest.is_deleted.is_(False),
                )
            )
        ).scalars().all()
        cash_refunds_due = sum((_q2(r.amount) for r in refund_rows), Decimal("0.00"))
    exp_cash = max(Decimal("0.00"), _q2(exp_cash - cash_refunds_due))

    before = serialize_model(shift)
    shift.closed_at = datetime.now(timezone.utc)
    shift.expected_cash = _q2(exp_cash)
    shift.expected_card = _q2(exp_card)
    shift.expected_upi = _q2(exp_upi)
    shift.declared_cash = _q2(payload.declared_cash)
    shift.mismatch_amount = _q2(payload.declared_cash - exp_cash)
    shift.notes = payload.notes
    shift.status = "closed"

    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action="update",
        entity_type="cashier_shift",
        entity_id=shift.id,
        before=before,
        after=serialize_model(shift),
        ip_address=ip_address,
    )
    await db.commit()
    await db.refresh(shift)
    return shift


async def list_cashier_shifts(db: AsyncSession) -> list[CashierShift]:
    """List cashier shift closing records."""
    stmt = (
        select(CashierShift)
        .where(CashierShift.is_deleted.is_(False))
        .order_by(CashierShift.opened_at.desc())
        .limit(50)
    )
    return list((await db.execute(stmt)).scalars().all())


async def sync_accounting(
    db: AsyncSession,
    *,
    payload: AccountingSyncRequest,
    actor: CurrentUser,
    ip_address: str,
) -> list[AccountingSyncLog]:
    """Push invoices/payments to accounting stub and retry failed logs."""
    logs: list[AccountingSyncLog] = []
    now = datetime.now(timezone.utc)

    if payload.retry_failed:
        failed_logs = (
            await db.execute(
                select(AccountingSyncLog).where(
                    AccountingSyncLog.status == "failed",
                    AccountingSyncLog.is_deleted.is_(False),
                )
            )
        ).scalars().all()
        for log in failed_logs:
            res = await default_accounting_provider.push_voucher(
                target_system=log.target_system,
                entity_type=log.entity_type,
                payload=log.payload_json,
                simulate_failure=payload.simulate_failure,
            )
            log.attempts += 1
            log.last_synced_at = now
            log.status = "synced" if res.success else "failed"
            log.error_message = res.error_message
            logs.append(log)

    stmt = select(Invoice).where(Invoice.is_deleted.is_(False))
    if payload.bill_id is not None:
        stmt = stmt.where(Invoice.bill_id == payload.bill_id)
    invoices = (await db.execute(stmt.order_by(Invoice.issued_at.desc()).limit(25))).scalars().all()

    for inv in invoices:
        voucher_payload = {
            "invoice_number": inv.invoice_number,
            "invoice_type": inv.invoice_type,
            "net_total": str(inv.net_total),
        }
        res = await default_accounting_provider.push_voucher(
            target_system=payload.target_system,
            entity_type="invoice",
            payload=voucher_payload,
            simulate_failure=payload.simulate_failure,
        )
        entry = AccountingSyncLog(
            entity_type="invoice",
            entity_id=inv.invoice_number,
            target_system=payload.target_system,
            status="synced" if res.success else "failed",
            attempts=1,
            error_message=res.error_message,
            payload_json=voucher_payload,
            last_synced_at=now,
        )
        db.add(entry)
        logs.append(entry)

    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action="create",
        entity_type="accounting_sync",
        entity_id=str(payload.bill_id or "batch"),
        after={"count": len(logs), "target_system": payload.target_system},
        ip_address=ip_address,
    )
    await db.commit()
    for log in logs:
        await db.refresh(log)
    return logs


async def get_visit_billing_balance(db: AsyncSession, *, visit_id: uuid.UUID) -> Decimal:
    """Cross-module service: return current unpaid balance for a visit (0.00 if no bill yet)."""
    bill = (
        await db.execute(
            select(Bill).where(Bill.visit_id == visit_id, Bill.is_deleted.is_(False))
        )
    ).scalar_one_or_none()
    if bill is None:
        return Decimal("0.00")
    return _q2(bill.balance_due)


async def get_finance_analytics_summary(db: AsyncSession) -> dict[str, Any]:
    """Cross-module service returning hospital-wide billing and collection KPIs for analytics."""
    bills = (await db.execute(select(Bill).where(Bill.is_deleted.is_(False)))).scalars().all()
    items = (await db.execute(select(BillItem).where(BillItem.is_deleted.is_(False)))).scalars().all()
    by_source: dict[str, float] = {}
    for it in items:
        by_source[it.source] = round(by_source.get(it.source, 0.0) + float(it.line_total), 2)
    net_billed = round(sum(float(b.net_total) for b in bills), 2)
    collected = round(sum(float(b.paid_total) for b in bills), 2)
    outstanding = round(sum(float(b.balance_due) for b in bills), 2)
    return {
        "total_bills": len(bills),
        "net_billed_inr": net_billed,
        "collected_inr": collected,
        "outstanding_inr": outstanding,
        "revenue_by_source": by_source,
    }


async def relink_patient_records(
    db: AsyncSession,
    *,
    source_patient_id: uuid.UUID,
    target_patient_id: uuid.UUID,
    target_patient_code: str,
) -> dict[str, int]:
    """Relink bills, bill items, discount requests, invoices, and payments during patient merge."""
    del target_patient_code
    bills = (
        await db.execute(select(Bill).where(Bill.patient_id == source_patient_id))
    ).scalars().all()
    for row in bills:
        row.patient_id = target_patient_id

    items = (
        await db.execute(select(BillItem).where(BillItem.patient_id == source_patient_id))
    ).scalars().all()
    for row in items:
        row.patient_id = target_patient_id

    discounts = (
        await db.execute(
            select(DiscountRequest).where(DiscountRequest.patient_id == source_patient_id)
        )
    ).scalars().all()
    for row in discounts:
        row.patient_id = target_patient_id

    invoices = (
        await db.execute(select(Invoice).where(Invoice.patient_id == source_patient_id))
    ).scalars().all()
    for row in invoices:
        row.patient_id = target_patient_id

    payments = (
        await db.execute(
            select(PaymentTransaction).where(PaymentTransaction.patient_id == source_patient_id)
        )
    ).scalars().all()
    for row in payments:
        row.patient_id = target_patient_id

    await db.flush()
    return {
        "bills": len(bills),
        "bill_items": len(items),
        "discount_requests": len(discounts),
        "invoices": len(invoices),
        "payment_transactions": len(payments),
    }


async def _compute_cancellation_refund_percent(
    db: AsyncSession,
    *,
    scheduled_dt: datetime | None,
    now: datetime,
) -> tuple[int, dict[str, int]]:
    """Compute refund percent from admin cancellation_policy setting."""
    from app.modules.admin.service import get_cancellation_policy_config

    policy = await get_cancellation_policy_config(db)
    cutoff_hours = policy["refund_cutoff_hours"]
    if scheduled_dt is None:
        return policy["refund_percent_before_cutoff"], policy
    sched_aware = scheduled_dt if scheduled_dt.tzinfo else scheduled_dt.replace(tzinfo=timezone.utc)
    hours_until = (sched_aware - now).total_seconds() / 3600.0
    if hours_until >= cutoff_hours:
        return policy["refund_percent_before_cutoff"], policy
    return policy["refund_percent_after_cutoff"], policy


async def preview_visit_cancellation(
    db: AsyncSession,
    *,
    visit_id: uuid.UUID,
    scheduled_dt: datetime | None,
    kept_order_refs: set[str] | None = None,
) -> dict[str, Any]:
    """Read-only refund preview strictly scoped to a single visit_id."""
    now = datetime.now(timezone.utc)
    refund_pct, policy = await _compute_cancellation_refund_percent(
        db, scheduled_dt=scheduled_dt, now=now
    )
    bill = (
        await db.execute(
            select(Bill).where(Bill.visit_id == visit_id, Bill.is_deleted.is_(False))
        )
    ).scalar_one_or_none()
    if bill is None:
        return {
            "bill_status": None,
            "paid_total": Decimal("0.00"),
            "refund_percent": refund_pct,
            "refund_amount": Decimal("0.00"),
            "policy_status": "REQUIRES HOSPITAL DECISION",
            "refund_cutoff_hours": policy["refund_cutoff_hours"],
        }

    payments = (
        await db.execute(
            select(PaymentTransaction).where(
                PaymentTransaction.bill_id == bill.id,
                PaymentTransaction.visit_id == visit_id,
                PaymentTransaction.status == "paid",
                PaymentTransaction.is_deleted.is_(False),
            )
        )
    ).scalars().all()
    paid_total = sum((_q2(p.amount) for p in payments), Decimal("0.00"))

    kept_total = Decimal("0.00")
    if kept_order_refs:
        kept_items = (
            await db.execute(
                select(BillItem).where(
                    BillItem.bill_id == bill.id,
                    BillItem.visit_id == visit_id,
                    BillItem.reference_id.in_(list(kept_order_refs)),
                    BillItem.is_deleted.is_(False),
                )
            )
        ).scalars().all()
        kept_total = sum((_q2(it.line_total) for it in kept_items), Decimal("0.00"))

    refundable_base = max(Decimal("0.00"), _q2(paid_total - kept_total))
    refund_amount = _q2(refundable_base * Decimal(refund_pct) / Decimal("100"))
    return {
        "bill_status": bill.status,
        "paid_total": paid_total,
        "refund_percent": refund_pct,
        "refund_amount": refund_amount,
        "policy_status": "REQUIRES HOSPITAL DECISION",
        "refund_cutoff_hours": policy["refund_cutoff_hours"],
    }


async def cancel_visit_billing(
    db: AsyncSession,
    *,
    visit_id: uuid.UUID,
    reason: str,
    scheduled_dt: datetime | None,
    kept_order_refs: set[str] | None,
    actor: CurrentUser,
    ip_address: str,
) -> dict[str, Any]:
    """Cancel billing records strictly for one visit_id (NO commit). Audited, never hard-deleted."""
    now = datetime.now(timezone.utc)
    kept_refs = kept_order_refs or set()

    bill = (
        await db.execute(
            _for_update(
                select(Bill).where(Bill.visit_id == visit_id, Bill.is_deleted.is_(False)),
                db,
            )
        )
    ).scalar_one_or_none()
    if bill is None:
        return {
            "bill_status": None,
            "refund_amount": Decimal("0.00"),
            "refund_status": None,
            "refund_percent": 0,
            "credit_note_number": None,
            "discounts_cancelled": 0,
        }

    # 1. Cancel pending discounts strictly for THIS bill & visit
    pending_discounts = (
        await db.execute(
            select(DiscountRequest).where(
                DiscountRequest.bill_id == bill.id,
                DiscountRequest.visit_id == visit_id,
                DiscountRequest.status == "pending",
                DiscountRequest.is_deleted.is_(False),
            )
        )
    ).scalars().all()
    for disc in pending_discounts:
        before_d = serialize_model(disc)
        disc.status = "cancelled"
        disc.decided_by = actor.id
        disc.decided_at = now
        disc.decision_remarks = f"Visit cancelled: {reason}"[:500]
        await write_audit(
            db,
            user_id=actor.id,
            user_role=actor.role,
            action="update",
            entity_type="discount_request",
            entity_id=disc.id,
            before=before_d,
            after=serialize_model(disc),
            ip_address=ip_address,
        )

    # 2. Check paid transactions strictly for THIS bill & visit
    payments = (
        await db.execute(
            select(PaymentTransaction).where(
                PaymentTransaction.bill_id == bill.id,
                PaymentTransaction.visit_id == visit_id,
                PaymentTransaction.status == "paid",
                PaymentTransaction.is_deleted.is_(False),
            )
        )
    ).scalars().all()
    paid_total = sum((_q2(p.amount) for p in payments), Decimal("0.00"))

    # 3. Inspect bill items strictly for THIS bill & visit
    items = (
        await db.execute(
            select(BillItem).where(
                BillItem.bill_id == bill.id,
                BillItem.visit_id == visit_id,
                BillItem.is_deleted.is_(False),
            )
        )
    ).scalars().all()
    kept_items = [it for it in items if it.reference_id and it.reference_id in kept_refs]
    cancellable_items = [it for it in items if it not in kept_items]

    before_bill = serialize_model(bill)

    if paid_total <= Decimal("0.00"):
        for it in cancellable_items:
            it.is_deleted = True
            it.deleted_at = now
            it.deleted_by = actor.id
        if kept_items:
            await _recalculate_bill(db, bill)
        else:
            bill.status = "void"
            bill.subtotal = Decimal("0.00")
            bill.tax_total = Decimal("0.00")
            bill.discount_total = Decimal("0.00")
            bill.net_total = Decimal("0.00")
            bill.balance_due = Decimal("0.00")
        await write_audit(
            db,
            user_id=actor.id,
            user_role=actor.role,
            action="update",
            entity_type="bill",
            entity_id=bill.id,
            before=before_bill,
            after={**serialize_model(bill), "reason": reason},
            ip_address=ip_address,
        )
        await db.flush()
        return {
            "bill_status": bill.status,
            "refund_amount": Decimal("0.00"),
            "refund_status": None,
            "refund_percent": 0,
            "credit_note_number": None,
            "discounts_cancelled": len(pending_discounts),
        }

    # 4. Payments exist -> compute refund from admin cancellation policy
    refund_pct, _policy = await _compute_cancellation_refund_percent(
        db, scheduled_dt=scheduled_dt, now=now
    )
    kept_total = sum((_q2(it.line_total) for it in kept_items), Decimal("0.00"))
    remaining_to_refund = _q2(
        max(Decimal("0.00"), paid_total - kept_total) * Decimal(refund_pct) / Decimal("100")
    )

    refund_total_created = Decimal("0.00")
    refund_statuses: list[str] = []
    for pay in payments:
        if remaining_to_refund <= Decimal("0.00"):
            break
        alloc = min(_q2(pay.amount), remaining_to_refund)
        if alloc <= Decimal("0.00"):
            continue
        is_cash = pay.channel == "counter" and pay.payment_mode == "cash"
        r_status = "pending_cash_refund" if is_cash else "pending"
        refund_req = RefundRequest(
            bill_id=bill.id,
            payment_id=pay.id,
            amount=alloc,
            reason=f"Visit cancellation ({refund_pct}% policy): {reason}"[:500],
            status=r_status,
            processed_by=actor.id,
            processed_at=now,
        )
        db.add(refund_req)
        await db.flush()
        await write_audit(
            db,
            user_id=actor.id,
            user_role=actor.role,
            action="create",
            entity_type="refund_request",
            entity_id=refund_req.id,
            after=serialize_model(refund_req),
            ip_address=ip_address,
        )
        refund_total_created = _q2(refund_total_created + alloc)
        remaining_to_refund = _q2(remaining_to_refund - alloc)
        refund_statuses.append(r_status)

    # 5. If an invoice already exists for THIS bill & visit, never edit it — create a credit note
    existing_invoice = (
        await db.execute(
            select(Invoice)
            .where(
                Invoice.bill_id == bill.id,
                Invoice.visit_id == visit_id,
                Invoice.invoice_type != "credit_note",
                Invoice.is_deleted.is_(False),
            )
            .order_by(Invoice.issued_at.desc())
        )
    ).scalars().first()
    credit_note_number: str | None = None
    if existing_invoice is not None:
        credit_amount = refund_total_created if refund_total_created > Decimal("0.00") else existing_invoice.net_total
        inv_no = await next_business_id(db, "INV")
        cn = Invoice(
            invoice_number=inv_no,
            bill_id=bill.id,
            visit_id=visit_id,
            patient_id=bill.patient_id,
            invoice_type="credit_note",
            parent_invoice_id=existing_invoice.id,
            subtotal=credit_amount,
            tax_total=Decimal("0.00"),
            discount_total=Decimal("0.00"),
            net_total=credit_amount,
            issued_by=actor.id,
            issued_at=now,
            is_finalized=True,
            notes=f"Cancellation credit note for {existing_invoice.invoice_number}: {reason}"[:500],
        )
        db.add(cn)
        await db.flush()
        credit_note_number = cn.invoice_number
        await write_audit(
            db,
            user_id=actor.id,
            user_role=actor.role,
            action="create",
            entity_type="invoice",
            entity_id=cn.id,
            after=serialize_model(cn),
            ip_address=ip_address,
        )

    if not kept_items and refund_total_created >= paid_total:
        bill.status = "cancelled_pending_refund"
    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action="update",
        entity_type="bill",
        entity_id=bill.id,
        before=before_bill,
        after={**serialize_model(bill), "reason": reason},
        ip_address=ip_address,
    )
    await db.flush()
    final_refund_status = (
        "pending_cash_refund"
        if "pending_cash_refund" in refund_statuses
        else ("pending" if refund_statuses else None)
    )
    return {
        "bill_status": bill.status,
        "refund_amount": refund_total_created,
        "refund_status": final_refund_status,
        "refund_percent": refund_pct,
        "credit_note_number": credit_note_number,
        "discounts_cancelled": len(pending_discounts),
    }
