"""Pharmacy service: FEFO batch deduction, safety checks, PO/GRN, returns, write-offs, ward doses."""

import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import and_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import serialize_model, write_audit
from app.core.deps import CurrentUser
from app.core.events import event_bus
from app.modules.appointments.service import get_visit_dto
from app.modules.billing.service import add_charge
from app.modules.patients.service import get_patient_dto
from app.modules.pharmacy.models import (
    DrugInteraction,
    MedicineMaster,
    PurchaseOrder,
    StockBatch,
    StockMovement,
    WardDoseLog,
    WardMedicationOrder,
)
from app.modules.pharmacy.schemas import (
    DispenseRequest,
    DispenseResult,
    MedicineCreate,
    MedicineRead,
    MedicineStockSummary,
    PurchaseOrderCreate,
    PurchaseOrderReceiveRequest,
    StockAdjustmentRequest,
    StockBatchRead,
    WalkInSaleRequest,
    WalkInSaleResponse,
    WardDoseLogCreate,
    WardMedicationOrderCreate,
)
from app.modules.prescriptions.schemas import PrescriptionRead
from app.modules.prescriptions.service import (
    apply_dispense_updates,
    get_prescription_dto,
    list_pending_prescriptions_dto,
    propose_substitute_on_item,
)

DEFAULT_INTERACTIONS: list[tuple[str, str, str, str]] = [
    ("warfarin", "aspirin", "severe", "Increased bleeding risk when combined"),
    ("sildenafil", "nitroglycerin", "severe", "Risk of life-threatening hypotension"),
    ("ibuprofen", "aspirin", "moderate", "Reduced antiplatelet effect and GI bleeding risk"),
    ("amoxicillin", "methotrexate", "moderate", "Reduced methotrexate clearance"),
]


async def ensure_default_interactions(db: AsyncSession) -> None:
    """Seed baseline drug interactions idempotently if table is empty."""
    any_row = (await db.execute(select(DrugInteraction.id).limit(1))).first()
    if any_row is not None:
        return
    for a, b, sev, desc in DEFAULT_INTERACTIONS:
        db.add(DrugInteraction(drug_a=a, drug_b=b, severity=sev, description=desc))
    await db.flush()


def has_blocking_safety_warnings(warnings: list[dict[str, Any]]) -> bool:
    """Return True if any warning represents a blocking clinical safety alert."""
    for warning in warnings:
        sev = str(warning.get("severity", "")).strip().lower()
        wtype = str(warning.get("type", "")).strip().lower()
        if sev in ("critical", "severe", "high"):
            return True
        if wtype in ("allergy", "dose"):
            return True
        if wtype == "interaction" and sev == "severe":
            return True
    return False


async def run_safety_checks(
    db: AsyncSession,
    *,
    patient_allergies: list[dict[str, Any]],
    current_medicines: list[dict[str, Any]],
    items: list[dict[str, Any]],
    extra_existing_meds: list[str] | None = None,
) -> list[dict[str, Any]]:
    """Run allergy, drug-drug interaction, duplicate, and max daily dose safety checks."""
    await ensure_default_interactions(db)
    warnings: list[dict[str, Any]] = []

    allergy_terms = {
        str(a.get("substance", "")).strip().lower()
        for a in patient_allergies
        if a.get("substance")
    }
    existing_meds = {
        str(m.get("name", "")).strip().lower()
        for m in current_medicines
        if m.get("name")
    }
    if extra_existing_meds:
        existing_meds |= {
            str(name).strip().lower()
            for name in extra_existing_meds
            if str(name).strip()
        }

    med_rows = (
        await db.execute(select(MedicineMaster).where(MedicineMaster.is_deleted.is_(False)))
    ).scalars().all()
    med_by_id = {m.id: m for m in med_rows}
    med_by_name = {m.name.lower(): m for m in med_rows}

    interactions = (
        await db.execute(select(DrugInteraction).where(DrugInteraction.is_deleted.is_(False)))
    ).scalars().all()

    prescribed_names: list[str] = []
    seen_generics: set[str] = set()

    for item in items:
        med_name = str(item.get("medicine_name", "")).strip()
        med_lower = med_name.lower()
        med = med_by_id.get(item.get("medicine_id")) or med_by_name.get(med_lower)
        generic = (
            str(item.get("generic_name") or (med.generic_name if med else med_name))
            .strip()
            .lower()
        )

        # 1. Allergy check
        tags = {t.lower() for t in (med.allergen_tags if med else [])} | {med_lower, generic}
        matched_allergies = sorted(t for t in allergy_terms if any(t in tag or tag in t for tag in tags))
        if matched_allergies:
            warnings.append(
                {
                    "type": "allergy",
                    "severity": "critical",
                    "medicine": med_name,
                    "detail": f"Patient allergic to {', '.join(matched_allergies)}",
                }
            )

        # 2. Duplicate check
        if generic in seen_generics or generic in existing_meds or med_lower in existing_meds:
            warnings.append(
                {
                    "type": "duplicate",
                    "severity": "warning",
                    "medicine": med_name,
                    "detail": f"Duplicate therapy detected for {generic}",
                }
            )
        seen_generics.add(generic)

        # 3. Dose sanity check
        daily_mg = item.get("daily_dose_mg")
        max_mg = med.max_daily_dose_mg if med else None
        if daily_mg is not None and max_mg is not None and int(daily_mg) > int(max_mg):
            warnings.append(
                {
                    "type": "dose",
                    "severity": "high",
                    "medicine": med_name,
                    "detail": f"Daily dose {daily_mg}mg exceeds max {max_mg}mg",
                }
            )

        prescribed_names.append(generic)
        if med_lower != generic:
            prescribed_names.append(med_lower)

    # 4. Drug-drug interaction check
    all_active = set(prescribed_names) | existing_meds
    for inter in interactions:
        da = inter.drug_a.lower()
        db_drug = inter.drug_b.lower()
        if any(da in x for x in all_active) and any(db_drug in x for x in all_active):
            warnings.append(
                {
                    "type": "interaction",
                    "severity": inter.severity,
                    "medicine": f"{inter.drug_a} + {inter.drug_b}",
                    "detail": inter.description,
                }
            )

    return warnings


async def upsert_medicine(
    db: AsyncSession,
    *,
    payload: MedicineCreate,
    actor: CurrentUser,
    ip_address: str,
) -> MedicineMaster:
    """Create or update a medicine in the pharmacy catalog."""
    existing = (
        await db.execute(
            select(MedicineMaster).where(
                MedicineMaster.code == payload.code,
                MedicineMaster.is_deleted.is_(False),
            )
        )
    ).scalar_one_or_none()
    if existing is None:
        med = MedicineMaster(
            code=payload.code,
            name=payload.name,
            generic_name=payload.generic_name,
            category=payload.category,
            unit_price=payload.unit_price,
            tax_percent=payload.tax_percent,
            reorder_level=payload.reorder_level,
            max_daily_dose_mg=payload.max_daily_dose_mg,
            allergen_tags=payload.allergen_tags,
        )
        db.add(med)
        await db.flush()
    else:
        med = existing
        med.name = payload.name
        med.generic_name = payload.generic_name
        med.category = payload.category
        med.unit_price = payload.unit_price
        med.tax_percent = payload.tax_percent
        med.reorder_level = payload.reorder_level
        med.max_daily_dose_mg = payload.max_daily_dose_mg
        med.allergen_tags = payload.allergen_tags
        await db.flush()

    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action="create" if existing is None else "update",
        entity_type="medicine",
        entity_id=med.id,
        after=serialize_model(med),
        ip_address=ip_address,
    )
    await db.commit()
    await db.refresh(med)
    return med


async def get_inventory_stock(db: AsyncSession, *, q: str | None = None) -> list[MedicineStockSummary]:
    """Return medicines with active batches, low-stock flags, and near-expiry alerts."""
    stmt = select(MedicineMaster).where(
        MedicineMaster.is_deleted.is_(False),
        MedicineMaster.is_active.is_(True),
    )
    if q:
        term = f"%{q.strip()}%"
        stmt = stmt.where(
            MedicineMaster.name.ilike(term)
            | MedicineMaster.generic_name.ilike(term)
            | MedicineMaster.code.ilike(term)
        )
    meds = (await db.execute(stmt.order_by(MedicineMaster.name))).scalars().all()
    today = datetime.now(timezone.utc).date()
    near_cutoff = today + timedelta(days=30)

    summaries: list[MedicineStockSummary] = []
    for med in meds:
        batches = (
            await db.execute(
                select(StockBatch)
                .where(
                    StockBatch.medicine_id == med.id,
                    StockBatch.is_deleted.is_(False),
                    StockBatch.quantity_available > 0,
                )
                .order_by(StockBatch.expiry_date.asc())
            )
        ).scalars().all()
        total_avail = sum(b.quantity_available for b in batches)
        near = [b for b in batches if b.expiry_date <= near_cutoff]
        summaries.append(
            MedicineStockSummary(
                medicine=MedicineRead.model_validate(med),
                total_available=total_avail,
                low_stock=total_avail <= med.reorder_level,
                near_expiry_batches=[StockBatchRead.model_validate(b) for b in near],
                batches=[StockBatchRead.model_validate(b) for b in batches],
            )
        )
    return summaries


async def list_purchase_orders(db: AsyncSession) -> list[PurchaseOrder]:
    """List purchase orders ordered newest first."""
    return list(
        (
            await db.execute(
                select(PurchaseOrder)
                .where(PurchaseOrder.is_deleted.is_(False))
                .order_by(PurchaseOrder.created_at.desc())
                .limit(50)
            )
        )
        .scalars()
        .all()
    )


async def create_purchase_order(
    db: AsyncSession,
    *,
    payload: PurchaseOrderCreate,
    actor: CurrentUser,
    ip_address: str,
) -> PurchaseOrder:
    """Create a pharmacy purchase order."""
    po_num = f"PO-{uuid.uuid4().hex[:8].upper()}"
    po = PurchaseOrder(
        po_number=po_num,
        supplier_name=payload.supplier_name,
        status="ordered",
        items_json=[item.model_dump(mode="json") for item in payload.items],
        ordered_by=actor.id,
    )
    db.add(po)
    await db.flush()
    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action="create",
        entity_type="purchase_order",
        entity_id=po.id,
        after=serialize_model(po),
        ip_address=ip_address,
    )
    await db.commit()
    await db.refresh(po)
    return po


async def receive_purchase_order(
    db: AsyncSession,
    *,
    po_id: uuid.UUID,
    payload: PurchaseOrderReceiveRequest,
    actor: CurrentUser,
    ip_address: str,
) -> PurchaseOrder:
    """Receive goods against a PO and create stock batches with GRN movements."""
    po = (
        await db.execute(
            select(PurchaseOrder).where(
                PurchaseOrder.id == po_id,
                PurchaseOrder.is_deleted.is_(False),
            )
        )
    ).scalar_one_or_none()
    if po is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Purchase order not found")

    for line in payload.items:
        batch = StockBatch(
            medicine_id=line.medicine_id,
            batch_number=line.batch_number,
            expiry_date=line.expiry_date,
            quantity_available=line.quantity,
            cost_price=line.cost_price,
            supplier_name=po.supplier_name,
        )
        db.add(batch)
        await db.flush()
        db.add(
            StockMovement(
                medicine_id=line.medicine_id,
                batch_id=batch.id,
                movement_type="grn",
                quantity_delta=line.quantity,
                reason=f"GRN {po.po_number}",
                performed_by=actor.id,
            )
        )

    po.status = "received"
    po.received_at = datetime.now(timezone.utc)
    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action="update",
        entity_type="purchase_order",
        entity_id=po.id,
        after=serialize_model(po),
        ip_address=ip_address,
    )
    await db.commit()
    await db.refresh(po)
    return po


async def _deduct_fefo(
    db: AsyncSession,
    *,
    medicine_id: uuid.UUID,
    requested_qty: int,
    movement_type: str,
    actor_id: uuid.UUID,
    prescription_id: uuid.UUID | None = None,
    visit_id: uuid.UUID | None = None,
    patient_id: uuid.UUID | None = None,
    allow_partial: bool = True,
) -> tuple[int, list[dict[str, Any]], list[str]]:
    """Transactionally deduct stock FEFO using FOR UPDATE (Postgres) + atomic conditional UPDATE."""
    today = datetime.now(timezone.utc).date()
    stmt = (
        select(StockBatch)
        .where(
            StockBatch.medicine_id == medicine_id,
            StockBatch.is_deleted.is_(False),
            StockBatch.quantity_available > 0,
            StockBatch.expiry_date >= today,
        )
        .order_by(StockBatch.expiry_date.asc(), StockBatch.created_at.asc())
    )
    if db.bind is not None and db.bind.dialect.name == "postgresql":
        stmt = stmt.with_for_update()

    batches = list((await db.execute(stmt)).scalars().all())
    remaining = requested_qty
    deducted_records: list[dict[str, Any]] = []

    for batch in batches:
        if remaining <= 0:
            break
        available = batch.quantity_available
        for _attempt in range(5):
            if remaining <= 0 or available <= 0:
                break
            take = min(remaining, available)

            # Atomic conditional decrement ensures stock never becomes negative under concurrency
            upd = (
                update(StockBatch)
                .where(
                    and_(
                        StockBatch.id == batch.id,
                        StockBatch.quantity_available >= take,
                    )
                )
                .values(quantity_available=StockBatch.quantity_available - take)
                .execution_options(synchronize_session=False)
            )
            res = await db.execute(upd)
            if res.rowcount == 1:
                db.expire(batch, ["quantity_available"])
                remaining -= take
                db.add(
                    StockMovement(
                        medicine_id=medicine_id,
                        batch_id=batch.id,
                        movement_type=movement_type,
                        quantity_delta=-take,
                        prescription_id=prescription_id,
                        visit_id=visit_id,
                        patient_id=patient_id,
                        performed_by=actor_id,
                    )
                )
                deducted_records.append(
                    {
                        "medicine_id": str(medicine_id),
                        "batch_id": str(batch.id),
                        "batch_number": batch.batch_number,
                        "expiry_date": batch.expiry_date.isoformat(),
                        "quantity": take,
                    }
                )
                break

            # Contention: re-query remaining quantity_available rather than skipping if stock remains
            refreshed = (
                await db.execute(
                    select(StockBatch.quantity_available).where(
                        StockBatch.id == batch.id,
                        StockBatch.is_deleted.is_(False),
                    )
                )
            ).scalar_one_or_none()
            available = refreshed if refreshed is not None else 0

    dispensed_total = requested_qty - remaining
    if not allow_partial and dispensed_total < requested_qty:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Insufficient unexpired stock for requested quantity",
        )

    alerts: list[str] = []
    med = await db.get(MedicineMaster, medicine_id)
    if med is not None:
        total_left = sum(
            b.quantity_available
            for b in (
                await db.execute(
                    select(StockBatch).where(
                        StockBatch.medicine_id == medicine_id,
                        StockBatch.is_deleted.is_(False),
                        StockBatch.quantity_available > 0,
                    )
                )
            )
            .scalars()
            .all()
        )
        if total_left <= med.reorder_level:
            alert_msg = f"Low stock: {med.name} ({total_left} left <= reorder {med.reorder_level})"
            alerts.append(alert_msg)
            await event_bus.publish(
                "low_stock_near_expiry",
                {"summary": alert_msg, "medicine_id": str(med.id)},
            )

    return dispensed_total, deducted_records, alerts


async def get_pharmacy_worklist(
    db: AsyncSession,
    *,
    q: str | None = None,
) -> list[PrescriptionRead]:
    """Return pending/partially dispensed prescriptions searchable by Rx ID, Patient ID, or QR."""
    return await list_pending_prescriptions_dto(db, q=q)


async def dispense_prescription(
    db: AsyncSession,
    *,
    prescription_id: uuid.UUID,
    payload: DispenseRequest,
    actor: CurrentUser,
    ip_address: str,
) -> DispenseResult:
    """Dispense prescription lines FEFO inside one transaction and post charges to Bill."""
    rx = await get_prescription_dto(db, prescription_id)
    is_dispensing_any = any(
        not line.propose_substitute and not line.mark_outside_purchase
        for line in payload.lines
    )
    has_blocking = rx.has_blocking_alert or has_blocking_safety_warnings(rx.safety_warnings)
    has_valid_override = (
        rx.safety_override_by is not None
        and bool((rx.safety_override_reason or "").strip())
    )
    if is_dispensing_any and has_blocking and not has_valid_override:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Dispensing blocked: severe allergy, interaction, or dose alert requires doctor override with reason",
        )

    item_map = {it.id: it for it in rx.items}

    all_batches: list[dict[str, Any]] = []
    all_alerts: list[str] = []
    billed_total = Decimal("0.00")
    dispensed_updates: dict[uuid.UUID, tuple[int, bool]] = {}

    for line in payload.lines:
        item = item_map.get(line.item_id)
        if item is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Prescription item {line.item_id} not found",
            )

        if line.propose_substitute:
            await propose_substitute_on_item(
                db,
                prescription_id=rx.id,
                item_id=item.id,
                substitute_name=line.propose_substitute,
            )
            continue

        if item.substitute_proposed and item.substitute_approved_by is None and not line.mark_outside_purchase:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Substitute requires doctor approval before dispensing",
            )

        if line.mark_outside_purchase:
            dispensed_updates[item.id] = (0, True)
            continue

        target_qty = line.quantity or max(0, item.quantity_prescribed - item.quantity_dispensed)
        if target_qty <= 0:
            continue

        med = None
        if item.medicine_id is not None:
            med = await db.get(MedicineMaster, item.medicine_id)
        if med is None:
            med = (
                await db.execute(
                    select(MedicineMaster).where(
                        MedicineMaster.name.ilike(item.medicine_name),
                        MedicineMaster.is_deleted.is_(False),
                    )
                )
            ).scalar_one_or_none()

        if med is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Medicine '{item.medicine_name}' not found in pharmacy catalog",
            )

        dispensed_qty, batches, alerts = await _deduct_fefo(
            db,
            medicine_id=med.id,
            requested_qty=target_qty,
            movement_type="dispense",
            actor_id=actor.id,
            prescription_id=rx.id,
            visit_id=rx.visit_id,
            patient_id=rx.patient_id,
            allow_partial=True,
        )
        all_batches.extend(batches)
        all_alerts.extend(alerts)
        if dispensed_qty > 0:
            dispensed_updates[item.id] = (dispensed_qty, False)
            line_price = med.unit_price
            tax_mult = Decimal("1.00") + (med.tax_percent / Decimal("100.00"))
            billed_total += (line_price * Decimal(dispensed_qty) * tax_mult).quantize(Decimal("0.01"))
            await add_charge(
                db,
                visit_id=rx.visit_id,
                patient_id=rx.patient_id,
                source="pharmacy",
                description=f"{med.name} x{dispensed_qty}",
                unit_price=med.unit_price,
                quantity=Decimal(dispensed_qty),
                tax_percent=med.tax_percent,
                discount_allowed=False,
                is_implant=(med.category == "implant"),
                reference_id=str(rx.id),
                actor_id=actor.id,
                actor_role=actor.role,
                ip_address=ip_address,
            )

    new_status = await apply_dispense_updates(
        db, prescription_id=rx.id, updates=dispensed_updates
    )
    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action="update",
        entity_type="prescription_dispense",
        entity_id=rx.id,
        after={
            "status": new_status,
            "batches": all_batches,
            "billed_amount": str(billed_total),
        },
        ip_address=ip_address,
    )
    await db.commit()

    return DispenseResult(
        prescription_id=rx.id,
        prescription_status=new_status,
        batches_deducted=all_batches,
        billed_amount=billed_total,
        alerts=all_alerts,
    )


async def adjust_stock(
    db: AsyncSession,
    *,
    movement_type: str,
    payload: StockAdjustmentRequest,
    actor: CurrentUser,
    ip_address: str,
) -> StockBatch:
    """Handle pharmacy return (+qty) or write-off (-qty) with mandatory reason."""
    stmt = select(StockBatch).where(
        StockBatch.id == payload.batch_id,
        StockBatch.is_deleted.is_(False),
    )
    if db.bind is not None and db.bind.dialect.name == "postgresql":
        stmt = stmt.with_for_update()
    batch = (await db.execute(stmt)).scalar_one_or_none()
    if batch is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Batch not found")

    before = serialize_model(batch)
    delta = payload.quantity if movement_type == "return" else -payload.quantity
    if delta < 0:
        needed = abs(delta)
        upd = (
            update(StockBatch)
            .where(
                and_(
                    StockBatch.id == batch.id,
                    StockBatch.quantity_available >= needed,
                )
            )
            .values(quantity_available=StockBatch.quantity_available - needed)
            .execution_options(synchronize_session=False)
        )
        res = await db.execute(upd)
        if res.rowcount != 1:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Write-off quantity exceeds available batch stock",
            )
    else:
        upd = (
            update(StockBatch)
            .where(StockBatch.id == batch.id)
            .values(quantity_available=StockBatch.quantity_available + delta)
            .execution_options(synchronize_session=False)
        )
        await db.execute(upd)

    await db.refresh(batch)
    db.add(
        StockMovement(
            medicine_id=batch.medicine_id,
            batch_id=batch.id,
            movement_type=movement_type,
            quantity_delta=delta,
            reason=payload.reason,
            performed_by=actor.id,
        )
    )
    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action="update",
        entity_type=f"stock_{movement_type}",
        entity_id=batch.id,
        before=before,
        after=serialize_model(batch),
        ip_address=ip_address,
    )
    await db.commit()
    await db.refresh(batch)
    return batch


async def walk_in_sale(
    db: AsyncSession,
    *,
    payload: WalkInSaleRequest,
    actor: CurrentUser,
    ip_address: str,
) -> WalkInSaleResponse:
    """Process a walk-in OTC sale without a prescription."""
    total = Decimal("0.00")
    all_batches: list[dict[str, Any]] = []

    for line in payload.items:
        med = await db.get(MedicineMaster, line.medicine_id)
        if med is None or med.is_deleted:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Medicine not found")
        qty, batches, _alerts = await _deduct_fefo(
            db,
            medicine_id=med.id,
            requested_qty=line.quantity,
            movement_type="walk_in_sale",
            actor_id=actor.id,
            patient_id=payload.patient_id,
            allow_partial=False,
        )
        all_batches.extend(batches)
        tax_mult = Decimal("1.00") + (med.tax_percent / Decimal("100.00"))
        total += (med.unit_price * Decimal(qty) * tax_mult).quantize(Decimal("0.01"))

    sale_ref = f"OTC-{uuid.uuid4().hex[:8].upper()}"
    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action="create",
        entity_type="walk_in_sale",
        entity_id=sale_ref,
        after={"total": str(total), "batches": all_batches, "mode": payload.payment_mode},
        ip_address=ip_address,
    )
    await db.commit()
    return WalkInSaleResponse(
        sale_reference=sale_ref,
        total_amount=total,
        batches_deducted=all_batches,
    )


async def create_ward_medication_order(
    db: AsyncSession,
    *,
    payload: WardMedicationOrderCreate,
    actor: CurrentUser,
    ip_address: str,
) -> WardMedicationOrder:
    """Doctor creates an inpatient ward/ICU medication order."""
    if actor.role != "doctor":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only doctors may order ward medications",
        )
    visit = await get_visit_dto(db, payload.visit_id)
    med = await db.get(MedicineMaster, payload.medicine_id)
    if med is None or med.is_deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Medicine not found")

    order = WardMedicationOrder(
        patient_id=visit.patient_id,
        visit_id=visit.id,
        bed_id=payload.bed_id,
        medicine_id=med.id,
        medicine_name=med.name,
        dose=payload.dose,
        frequency=payload.frequency,
        ordered_by=actor.id,
    )
    db.add(order)
    await db.flush()
    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action="create",
        entity_type="ward_medication_order",
        entity_id=order.id,
        after=serialize_model(order),
        ip_address=ip_address,
    )
    await db.commit()
    await db.refresh(order)
    return order


async def log_ward_dose(
    db: AsyncSession,
    *,
    order_id: uuid.UUID,
    payload: WardDoseLogCreate,
    actor: CurrentUser,
    ip_address: str,
) -> WardDoseLog:
    """Nurse logs a medication dose given; deducts FEFO stock and posts charge to Bill."""
    order = (
        await db.execute(
            select(WardMedicationOrder).where(
                WardMedicationOrder.id == order_id,
                WardMedicationOrder.is_deleted.is_(False),
            )
        )
    ).scalar_one_or_none()
    if order is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Ward order not found")
    if order.status != "active":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Ward medication order is not active",
        )

    med = await db.get(MedicineMaster, order.medicine_id)
    if med is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Medicine not found")

    patient = await get_patient_dto(db, order.patient_id)
    scanned_pat = payload.scanned_patient_code.strip().upper()
    valid_patient_codes = {patient.patient_code.strip().upper()} | {
        alias.strip().upper() for alias in patient.aliases if alias
    }
    if scanned_pat not in valid_patient_codes:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Patient scan verification failed",
        )

    today = datetime.now(timezone.utc).date()
    active_batch_numbers = {
        bn.strip().upper()
        for bn in (
            await db.execute(
                select(StockBatch.batch_number).where(
                    StockBatch.medicine_id == med.id,
                    StockBatch.is_deleted.is_(False),
                    StockBatch.quantity_available > 0,
                    StockBatch.expiry_date >= today,
                )
            )
        )
        .scalars()
        .all()
        if bn
    }
    scanned_med = payload.scanned_medicine_code.strip().upper()
    valid_med_codes = {med.code.strip().upper()} | active_batch_numbers
    if scanned_med not in valid_med_codes:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Medicine scan verification failed",
        )

    await _deduct_fefo(
        db,
        medicine_id=med.id,
        requested_qty=payload.quantity,
        movement_type="ward_dose",
        actor_id=actor.id,
        visit_id=order.visit_id,
        patient_id=order.patient_id,
        allow_partial=False,
    )

    await add_charge(
        db,
        visit_id=order.visit_id,
        patient_id=order.patient_id,
        source="pharmacy",
        description=f"Ward Dose: {med.name} x{payload.quantity}",
        unit_price=med.unit_price,
        quantity=Decimal(payload.quantity),
        tax_percent=med.tax_percent,
        discount_allowed=False,
        is_implant=(med.category == "implant"),
        reference_id=str(order.id),
        actor_id=actor.id,
        actor_role=actor.role,
        ip_address=ip_address,
    )

    dose_log = WardDoseLog(
        ward_order_id=order.id,
        patient_id=order.patient_id,
        visit_id=order.visit_id,
        medicine_id=med.id,
        quantity=payload.quantity,
        administered_by=actor.id,
        administered_at=datetime.now(timezone.utc),
        notes=payload.notes,
        scanned_patient_code=scanned_pat,
        scanned_medicine_code=scanned_med,
        scan_verified=True,
    )
    db.add(dose_log)
    await db.flush()
    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action="create",
        entity_type="ward_dose_log",
        entity_id=dose_log.id,
        after=serialize_model(dose_log),
        ip_address=ip_address,
    )
    await db.commit()
    await db.refresh(dose_log)
    return dose_log
