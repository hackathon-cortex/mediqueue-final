"""Laboratory service layer: catalog, orders, sample barcode, raw entry, AI calc, verify & publish."""

import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import serialize_model, write_audit
from app.core.deps import CurrentUser
from app.core.events import event_bus
from app.core.ids import next_business_id
from app.modules.ai.lab_calc import default_lab_calculator
from app.modules.appointments.service import get_visit_dto
from app.modules.billing.service import add_charge
from app.modules.lab.barcode import generate_sample_barcode_pdf
from app.modules.lab.models import LabOrder, LabResult, LabTestCatalog
from app.modules.lab.schemas import (
    LabOrderCreate,
    LabOrderRead,
    LabResultRead,
    LabTestCatalogCreate,
    LabVerifyRequest,
)
from app.modules.patients.service import get_patient_dto

DERIVED_KEYS = {
    "egfr_ml_min",
    "ldl_mg_dl",
    "vldl_mg_dl",
    "anion_gap_meq_l",
    "corrected_calcium_mg_dl",
    "mcv_fl",
    "mch_pg",
    "mchc_g_dl",
}

DEFAULT_TESTS: list[dict[str, Any]] = [
    {
        "code": "LAB-RFT",
        "name": "Renal Function Test (Creatinine / eGFR)",
        "sample_type": "serum",
        "price": Decimal("450.00"),
        "formula_type": "egfr",
    },
    {
        "code": "LAB-LIPID",
        "name": "Lipid Profile (Friedewald LDL)",
        "sample_type": "serum",
        "price": Decimal("600.00"),
        "formula_type": "ldl_friedewald",
    },
    {
        "code": "LAB-ELEC",
        "name": "Serum Electrolytes (Anion Gap)",
        "sample_type": "serum",
        "price": Decimal("500.00"),
        "formula_type": "anion_gap",
    },
    {
        "code": "LAB-CBC",
        "name": "Complete Blood Count",
        "sample_type": "blood",
        "price": Decimal("350.00"),
        "formula_type": "cbc_indices",
    },
]


async def ensure_default_lab_catalog(db: AsyncSession) -> None:
    """Seed baseline lab test catalog entries if empty (REQUIRES CLINICAL SIGN-OFF)."""
    any_row = (await db.execute(select(LabTestCatalog.id).limit(1))).first()
    if any_row is not None:
        return
    for t in DEFAULT_TESTS:
        db.add(
            LabTestCatalog(
                code=t["code"],
                name=t["name"],
                sample_type=t["sample_type"],
                price=t["price"],
                formula_type=t["formula_type"],
                threshold_status="REQUIRES CLINICAL SIGN-OFF",
            )
        )
    await db.flush()


async def list_lab_catalog(db: AsyncSession) -> list[LabTestCatalog]:
    """List active lab tests with ranges and prices."""
    await ensure_default_lab_catalog(db)
    await db.commit()
    return list(
        (
            await db.execute(
                select(LabTestCatalog)
                .where(LabTestCatalog.is_deleted.is_(False), LabTestCatalog.is_active.is_(True))
                .order_by(LabTestCatalog.code)
            )
        )
        .scalars()
        .all()
    )


async def upsert_lab_test(
    db: AsyncSession,
    *,
    payload: LabTestCatalogCreate,
    actor: CurrentUser,
    ip_address: str,
) -> LabTestCatalog:
    """Create or update a lab test catalog item."""
    existing = (
        await db.execute(
            select(LabTestCatalog).where(
                LabTestCatalog.code == payload.code,
                LabTestCatalog.is_deleted.is_(False),
            )
        )
    ).scalar_one_or_none()
    if existing is None:
        item = LabTestCatalog(
            code=payload.code,
            name=payload.name,
            sample_type=payload.sample_type,
            price=payload.price,
            tax_percent=payload.tax_percent,
            ranges_json=payload.ranges_json,
            formula_type=payload.formula_type,
            threshold_status="REQUIRES CLINICAL SIGN-OFF",
        )
        db.add(item)
        await db.flush()
    else:
        item = existing
        item.name = payload.name
        item.sample_type = payload.sample_type
        item.price = payload.price
        item.tax_percent = payload.tax_percent
        item.ranges_json = payload.ranges_json
        item.formula_type = payload.formula_type
        await db.flush()

    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action="create" if existing is None else "update",
        entity_type="lab_test_catalog",
        entity_id=item.id,
        after=serialize_model(item),
        ip_address=ip_address,
    )
    await db.commit()
    await db.refresh(item)
    return item


async def _hydrate_order(db: AsyncSession, order: LabOrder) -> LabOrderRead:
    res = (
        await db.execute(
            select(LabResult).where(
                LabResult.lab_order_id == order.id,
                LabResult.is_deleted.is_(False),
            )
        )
    ).scalar_one_or_none()
    dto = LabOrderRead.model_validate(order)
    if res is not None:
        dto.result = LabResultRead.model_validate(res)
    return dto


async def create_lab_order(
    db: AsyncSession,
    *,
    payload: LabOrderCreate,
    actor: CurrentUser,
    ip_address: str,
) -> LabOrderRead:
    """Doctor orders lab tests; generates LAB- ID and posts charges to Bill."""
    if actor.role != "doctor":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only doctors may order laboratory tests",
        )

    await ensure_default_lab_catalog(db)
    visit = await get_visit_dto(db, payload.visit_id)
    patient = await get_patient_dto(db, visit.patient_id)

    catalog_rows = (
        await db.execute(
            select(LabTestCatalog).where(
                LabTestCatalog.code.in_(payload.test_codes),
                LabTestCatalog.is_deleted.is_(False),
            )
        )
    ).scalars().all()
    if len(catalog_rows) != len(set(payload.test_codes)):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="One or more lab test codes are invalid",
        )

    order_code = await next_business_id(db, "LAB")
    order = LabOrder(
        order_code=order_code,
        patient_id=patient.id,
        patient_code=patient.patient_code,
        visit_id=visit.id,
        doctor_id=actor.staff_id or actor.id,
        priority=payload.priority,
        tests_json=[
            {"code": c.code, "name": c.name, "price": str(c.price)} for c in catalog_rows
        ],
        clinical_notes=payload.clinical_notes,
        status="ordered",
    )
    db.add(order)
    await db.flush()

    for c in catalog_rows:
        await add_charge(
            db,
            visit_id=visit.id,
            patient_id=patient.id,
            source="lab",
            description=f"{c.name} ({order_code})",
            unit_price=c.price,
            tax_percent=c.tax_percent,
            reference_id=str(order.id),
            actor_id=actor.id,
            actor_role=actor.role,
            ip_address=ip_address,
        )

    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action="create",
        entity_type="lab_order",
        entity_id=order.id,
        after=serialize_model(order),
        ip_address=ip_address,
    )
    await db.commit()
    await db.refresh(order)
    return await _hydrate_order(db, order)


async def list_lab_orders(
    db: AsyncSession,
    *,
    patient_id: uuid.UUID | None = None,
    visit_id: uuid.UUID | None = None,
    status_filter: str | None = None,
    actor: CurrentUser,
) -> list[LabOrderRead]:
    """List lab orders. Patients see ONLY their own PUBLISHED verified reports."""
    stmt = select(LabOrder).where(LabOrder.is_deleted.is_(False))
    if actor.role == "patient":
        if actor.patient_id is None:
            return []
        stmt = stmt.where(
            LabOrder.patient_id == actor.patient_id,
            LabOrder.status == "published",
        )
    if patient_id is not None:
        stmt = stmt.where(LabOrder.patient_id == patient_id)
    if visit_id is not None:
        stmt = stmt.where(LabOrder.visit_id == visit_id)
    if status_filter:
        stmt = stmt.where(LabOrder.status == status_filter)

    rows = (await db.execute(stmt.order_by(LabOrder.created_at.desc()).limit(100))).scalars().all()
    return [await _hydrate_order(db, o) for o in rows]


async def collect_sample(
    db: AsyncSession,
    *,
    order_id: uuid.UUID,
    sample_id: str | None,
    actor: CurrentUser,
    ip_address: str,
) -> LabOrderRead:
    """Record sample collection and assign unique Sample ID for barcode printing."""
    order = (
        await db.execute(
            select(LabOrder).where(LabOrder.id == order_id, LabOrder.is_deleted.is_(False))
        )
    ).scalar_one_or_none()
    if order is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Lab order not found")

    before = serialize_model(order)
    order.sample_id = sample_id or f"SMP-{order.order_code}"
    order.sample_collected_at = datetime.now(timezone.utc)
    order.sample_collected_by = actor.id
    order.status = "sample_collected"

    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action="update",
        entity_type="lab_sample",
        entity_id=order.id,
        before=before,
        after=serialize_model(order),
        ip_address=ip_address,
    )
    await db.commit()
    await db.refresh(order)
    return await _hydrate_order(db, order)


async def get_barcode_pdf(db: AsyncSession, *, order_id: uuid.UUID) -> tuple[str, bytes]:
    """Generate sample barcode PDF carrying Patient ID, Order ID, and Sample ID."""
    order = (
        await db.execute(
            select(LabOrder).where(LabOrder.id == order_id, LabOrder.is_deleted.is_(False))
        )
    ).scalar_one_or_none()
    if order is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Lab order not found")
    patient = await get_patient_dto(db, order.patient_id)
    smp = order.sample_id or f"SMP-{order.order_code}"
    pdf_bytes = generate_sample_barcode_pdf(
        patient_code=order.patient_code,
        patient_name=patient.full_name,
        order_code=order.order_code,
        sample_id=smp,
        priority=order.priority,
    )
    return order.order_code, pdf_bytes


async def enter_raw_results(
    db: AsyncSession,
    *,
    order_id: uuid.UUID,
    raw_values: dict[str, float],
    actor: CurrentUser,
    ip_address: str,
) -> LabOrderRead:
    """Enter raw laboratory values ONLY (derived values rejected so AI computes them)."""
    forbidden = sorted(set(raw_values.keys()) & DERIVED_KEYS)
    if forbidden:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Raw-values-only entry required; derived keys not permitted: {', '.join(forbidden)}",
        )

    order = (
        await db.execute(
            select(LabOrder).where(LabOrder.id == order_id, LabOrder.is_deleted.is_(False))
        )
    ).scalar_one_or_none()
    if order is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Lab order not found")

    now = datetime.now(timezone.utc)
    res = (
        await db.execute(
            select(LabResult).where(LabResult.lab_order_id == order.id, LabResult.is_deleted.is_(False))
        )
    ).scalar_one_or_none()

    if res is None:
        res = LabResult(
            lab_order_id=order.id,
            patient_id=order.patient_id,
            visit_id=order.visit_id,
            raw_values=raw_values,
            raw_entered_by=actor.id,
            raw_entered_at=now,
        )
        db.add(res)
    else:
        res.raw_values = raw_values
        res.raw_entered_by = actor.id
        res.raw_entered_at = now
        res.verification_status = "pending"
        res.final_values = None

    order.status = "raw_entered"
    await db.flush()
    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action="update",
        entity_type="lab_raw_results",
        entity_id=order.id,
        after={"raw_values": raw_values},
        ip_address=ip_address,
    )
    await db.commit()
    return await _hydrate_order(db, order)


async def calculate_ai_results(
    db: AsyncSession,
    *,
    order_id: uuid.UUID,
    actor: CurrentUser,
    ip_address: str,
) -> LabOrderRead:
    """Run deterministic AI calculation service on raw values; raise UNVERIFIED critical alerts."""
    order = (
        await db.execute(
            select(LabOrder).where(LabOrder.id == order_id, LabOrder.is_deleted.is_(False))
        )
    ).scalar_one_or_none()
    if order is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Lab order not found")

    res = (
        await db.execute(
            select(LabResult).where(LabResult.lab_order_id == order.id, LabResult.is_deleted.is_(False))
        )
    ).scalar_one_or_none()
    if res is None or not res.raw_values:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Raw values must be entered before AI calculation",
        )

    patient = await get_patient_dto(db, order.patient_id)
    test_codes = [str(t.get("code")) for t in order.tests_json]
    custom_ranges: dict[str, dict[str, float]] = {}
    catalog_rows = (
        await db.execute(
            select(LabTestCatalog).where(LabTestCatalog.code.in_(test_codes))
        )
    ).scalars().all()
    for cat in catalog_rows:
        custom_ranges.update(cat.ranges_json)

    calc = default_lab_calculator.calculate(
        raw_values=res.raw_values,
        age=patient.age,
        gender=patient.gender,
        custom_ranges=custom_ranges,
    )
    res.ai_outputs = calc.derived_values
    res.ai_flags = calc.flags
    res.ai_model_version = calc.model_version
    res.ai_calculated_at = datetime.now(timezone.utc)
    res.has_critical_unverified = len(calc.critical_flags) > 0
    res.critical_flags = calc.critical_flags
    order.status = "ai_calculated"

    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action="update",
        entity_type="lab_ai_calculation",
        entity_id=order.id,
        after={
            "model_version": calc.model_version,
            "derived_values": calc.derived_values,
            "critical_flags": calc.critical_flags,
        },
        ip_address=ip_address,
    )
    await db.commit()

    if res.has_critical_unverified:
        await event_bus.publish(
            "critical_lab_or_radiology",
            {
                "entity": f"LAB {order.order_code} [UNVERIFIED]",
                "summary": f"UNVERIFIED critical value: {', '.join(calc.critical_flags)}",
                "order_id": str(order.id),
                "visit_id": str(order.visit_id),
                "patient_id": str(order.patient_id),
                "unverified": True,
            },
        )

    return await _hydrate_order(db, order)


async def verify_lab_results(
    db: AsyncSession,
    *,
    order_id: uuid.UUID,
    payload: LabVerifyRequest,
    actor: CurrentUser,
    ip_address: str,
) -> LabOrderRead:
    """Lab doctor verifies, edits, approves, or rejects results."""
    if actor.role not in ("lab_doctor", "admin"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only a lab doctor may verify laboratory results",
        )

    order = (
        await db.execute(
            select(LabOrder).where(LabOrder.id == order_id, LabOrder.is_deleted.is_(False))
        )
    ).scalar_one_or_none()
    if order is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Lab order not found")

    res = (
        await db.execute(
            select(LabResult).where(LabResult.lab_order_id == order.id, LabResult.is_deleted.is_(False))
        )
    ).scalar_one_or_none()
    if res is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No lab results to verify")

    now = datetime.now(timezone.utc)
    before = serialize_model(res)

    if payload.action == "reject":
        if not (payload.rejection_reason and payload.rejection_reason.strip()):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Rejection reason is required",
            )
        res.verification_status = "rejected"
        res.verified_by = actor.id
        res.verified_at = now
        res.rejection_reason = payload.rejection_reason
        res.rejection_action = payload.rejection_action or "reenter"
        res.final_values = None
        order.status = "ordered" if res.rejection_action == "recollect" else "sample_collected"
    else:
        combined = {**res.raw_values, **res.ai_outputs}
        if payload.action == "edit_approve" and payload.edited_values:
            combined.update(payload.edited_values)
            res.verification_status = "edited_approved"
        else:
            res.verification_status = "approved"
        res.final_values = combined
        res.verified_by = actor.id
        res.verified_at = now
        res.has_critical_unverified = False
        order.status = "verified"

    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action="update",
        entity_type="lab_verification",
        entity_id=order.id,
        before=before,
        after=serialize_model(res),
        ip_address=ip_address,
    )
    await db.commit()
    return await _hydrate_order(db, order)


async def publish_lab_report(
    db: AsyncSession,
    *,
    order_id: uuid.UUID,
    actor: CurrentUser,
    ip_address: str,
) -> LabOrderRead:
    """Publish verified legal report and emit report_published event."""
    if actor.role not in ("lab_doctor", "admin"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only a lab doctor may publish laboratory reports",
        )

    order = (
        await db.execute(
            select(LabOrder).where(LabOrder.id == order_id, LabOrder.is_deleted.is_(False))
        )
    ).scalar_one_or_none()
    if order is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Lab order not found")

    res = (
        await db.execute(
            select(LabResult).where(LabResult.lab_order_id == order.id, LabResult.is_deleted.is_(False))
        )
    ).scalar_one_or_none()
    if res is None or res.verification_status not in ("approved", "edited_approved"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only verified results can be published",
        )

    now = datetime.now(timezone.utc)
    res.published_at = now
    res.published_by = actor.id
    order.status = "published"

    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action="update",
        entity_type="lab_publish",
        entity_id=order.id,
        after={"published_at": now.isoformat(), "final_values": res.final_values},
        ip_address=ip_address,
    )
    await db.commit()

    patient = await get_patient_dto(db, order.patient_id)
    await event_bus.publish(
        "report_published",
        {
            "report_type": "lab",
            "report_id": str(order.id),
            "order_code": order.order_code,
            "patient_id": str(order.patient_id),
            "phone": patient.phone,
            "visit_id": str(order.visit_id),
            "doctor_id": str(order.doctor_id),
            "is_critical": len(res.critical_flags) > 0,
            "critical_flags": res.critical_flags,
        },
    )
    return await _hydrate_order(db, order)


async def list_patient_lab_reports_summary(
    db: AsyncSession, patient_id: uuid.UUID
) -> list[dict[str, Any]]:
    """Cross-module service returning ONLY published lab reports for patient history."""
    rows = (
        await db.execute(
            select(LabOrder)
            .where(
                LabOrder.patient_id == patient_id,
                LabOrder.status == "published",
                LabOrder.is_deleted.is_(False),
            )
            .order_by(LabOrder.created_at.desc())
            .limit(50)
        )
    ).scalars().all()
    out: list[dict[str, Any]] = []
    for o in rows:
        dto = await _hydrate_order(db, o)
        out.append(dto.model_dump(mode="json"))
    return out


async def relink_patient_records(
    db: AsyncSession,
    *,
    source_patient_id: uuid.UUID,
    target_patient_id: uuid.UUID,
    target_patient_code: str,
) -> dict[str, int]:
    """Relink lab orders and lab results during temporary patient merge."""
    orders = (
        await db.execute(select(LabOrder).where(LabOrder.patient_id == source_patient_id))
    ).scalars().all()
    for row in orders:
        row.patient_id = target_patient_id
        row.patient_code = target_patient_code

    results = (
        await db.execute(select(LabResult).where(LabResult.patient_id == source_patient_id))
    ).scalars().all()
    for row in results:
        row.patient_id = target_patient_id

    await db.flush()
    return {"lab_orders": len(orders), "lab_results": len(results)}


async def cancel_visit_lab_orders(
    db: AsyncSession,
    *,
    visit_id: uuid.UUID,
    reason: str,
    actor: CurrentUser,
    ip_address: str,
) -> dict[str, list[dict[str, str]]]:
    """Cancel unstarted lab orders for a specific visit (no commit). Keep collected samples."""
    orders = (
        await db.execute(
            select(LabOrder).where(
                LabOrder.visit_id == visit_id,
                LabOrder.is_deleted.is_(False),
            )
        )
    ).scalars().all()
    cancelled: list[dict[str, str]] = []
    not_cancelled: list[dict[str, str]] = []
    now = datetime.now(timezone.utc)
    for order in orders:
        if order.status == "cancelled":
            continue
        if order.status == "ordered" and order.sample_collected_at is None:
            before = serialize_model(order)
            order.status = "cancelled"
            order.is_deleted = True
            order.deleted_at = now
            order.deleted_by = actor.id
            await write_audit(
                db,
                user_id=actor.id,
                user_role=actor.role,
                action="delete",
                entity_type="lab_order",
                entity_id=order.id,
                before=before,
                after={**serialize_model(order), "reason": reason},
                ip_address=ip_address,
            )
            cancelled.append(
                {
                    "type": "lab",
                    "id": str(order.id),
                    "code": order.order_code,
                    "reason": "cancelled_before_sample_collection",
                }
            )
        else:
            not_cancelled.append(
                {
                    "type": "lab",
                    "id": str(order.id),
                    "code": order.order_code,
                    "reason": f"Lab order already in status '{order.status}'",
                }
            )
    await db.flush()
    return {"cancelled": cancelled, "not_cancelled": not_cancelled}
