"""Versioned prescriptions service layer."""

import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import serialize_model, write_audit
from app.core.db import utc_now
from app.core.deps import CurrentUser
from app.core.ids import next_business_id
from app.modules.appointments.service import get_visit_dto
from app.modules.patients.service import get_patient_dto
from app.modules.prescriptions.models import Prescription, PrescriptionItem
from app.modules.prescriptions.schemas import (
    PrescriptionCreate,
    PrescriptionItemCreate,
    PrescriptionItemRead,
    PrescriptionRead,
    PrescriptionReviseRequest,
    SafetyOverrideRequest,
)


async def _hydrate_prescription(db: AsyncSession, rx: Prescription) -> PrescriptionRead:
    items = (
        await db.execute(
            select(PrescriptionItem)
            .where(
                PrescriptionItem.prescription_id == rx.id,
                PrescriptionItem.is_deleted.is_(False),
            )
            .order_by(PrescriptionItem.created_at)
        )
    ).scalars().all()
    dto = PrescriptionRead.model_validate(rx)
    dto.items = [PrescriptionItemRead.model_validate(i) for i in items]
    return dto


async def _get_active_patient_med_names(
    db: AsyncSession,
    *,
    patient_id: uuid.UUID,
    exclude_prescription_id: uuid.UUID | None = None,
) -> list[str]:
    """Collect active medicine and generic names from the patient's non-superseded prescriptions."""
    stmt = (
        select(PrescriptionItem.medicine_name, PrescriptionItem.generic_name)
        .join(Prescription, Prescription.id == PrescriptionItem.prescription_id)
        .where(
            Prescription.patient_id == patient_id,
            Prescription.is_deleted.is_(False),
            PrescriptionItem.is_deleted.is_(False),
            Prescription.status.notin_(["superseded", "cancelled"]),
        )
    )
    if exclude_prescription_id is not None:
        stmt = stmt.where(Prescription.id != exclude_prescription_id)

    rows = (await db.execute(stmt)).all()
    names: list[str] = []
    for med_name, generic_name in rows:
        if med_name:
            names.append(med_name)
        if generic_name:
            names.append(generic_name)
    return names


async def _evaluate_rx_safety(
    db: AsyncSession,
    *,
    patient_id: uuid.UUID,
    patient_allergies: list[dict[str, Any]],
    current_medicines: list[dict[str, Any]],
    items: list[PrescriptionItemCreate],
    exclude_prescription_id: uuid.UUID | None = None,
) -> tuple[list[dict[str, Any]], bool]:
    """Run pharmacy safety checks including active prescriptions and compute blocking status."""
    from app.modules.pharmacy.service import has_blocking_safety_warnings, run_safety_checks

    extra_existing_meds = await _get_active_patient_med_names(
        db,
        patient_id=patient_id,
        exclude_prescription_id=exclude_prescription_id,
    )
    warnings = await run_safety_checks(
        db,
        patient_allergies=patient_allergies,
        current_medicines=current_medicines,
        items=[it.model_dump() for it in items],
        extra_existing_meds=extra_existing_meds,
    )
    return warnings, has_blocking_safety_warnings(warnings)


def _add_prescription_items(
    db: AsyncSession,
    *,
    prescription_id: uuid.UUID,
    items: list[PrescriptionItemCreate],
) -> None:
    """Attach PrescriptionItem ORM rows for a prescription."""
    for it in items:
        db.add(
            PrescriptionItem(
                prescription_id=prescription_id,
                medicine_id=it.medicine_id,
                medicine_name=it.medicine_name,
                generic_name=it.generic_name,
                dose=it.dose,
                daily_dose_mg=it.daily_dose_mg,
                frequency=it.frequency,
                duration_days=it.duration_days,
                quantity_prescribed=it.quantity_prescribed,
            )
        )


async def create_prescription(
    db: AsyncSession,
    *,
    payload: PrescriptionCreate,
    actor: CurrentUser,
    ip_address: str,
) -> PrescriptionRead:
    """Create a versioned prescription (doctors only) and run pharmacy safety checks."""
    if actor.role != "doctor":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only doctors may prescribe",
        )

    visit = await get_visit_dto(db, payload.visit_id)
    patient = await get_patient_dto(db, visit.patient_id)

    warnings, has_blocking = await _evaluate_rx_safety(
        db,
        patient_id=patient.id,
        patient_allergies=patient.allergies,
        current_medicines=patient.current_medicines,
        items=payload.items,
    )

    rx_code = await next_business_id(db, "RX")
    rx = Prescription(
        prescription_code=rx_code,
        patient_id=patient.id,
        patient_code=patient.patient_code,
        visit_id=visit.id,
        version=1,
        doctor_id=actor.staff_id or actor.id,
        status="pending",
        notes=payload.notes,
        qr_payload=f"{rx_code}|{patient.patient_code}",
        safety_warnings=warnings,
        has_blocking_alert=has_blocking,
    )
    db.add(rx)
    await db.flush()

    _add_prescription_items(db, prescription_id=rx.id, items=payload.items)
    await db.flush()

    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action="create",
        entity_type="prescription",
        entity_id=rx.id,
        after=serialize_model(rx),
        ip_address=ip_address,
    )
    await db.commit()
    await db.refresh(rx)
    return await _hydrate_prescription(db, rx)


async def revise_prescription(
    db: AsyncSession,
    *,
    prescription_id: uuid.UUID,
    payload: PrescriptionReviseRequest,
    actor: CurrentUser,
    ip_address: str,
) -> PrescriptionRead:
    """Create a revised prescription version and mark the prior version superseded."""
    if actor.role != "doctor":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only doctors may revise prescriptions",
        )

    old_rx = (
        await db.execute(
            select(Prescription).where(
                Prescription.id == prescription_id,
                Prescription.is_deleted.is_(False),
            )
        )
    ).scalar_one_or_none()
    if old_rx is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Prescription not found")

    before = serialize_model(old_rx)
    old_rx.status = "superseded"

    patient = await get_patient_dto(db, old_rx.patient_id)
    warnings, has_blocking = await _evaluate_rx_safety(
        db,
        patient_id=patient.id,
        patient_allergies=patient.allergies,
        current_medicines=patient.current_medicines,
        items=payload.items,
        exclude_prescription_id=old_rx.id,
    )

    new_code = await next_business_id(db, "RX")
    new_rx = Prescription(
        prescription_code=new_code,
        patient_id=old_rx.patient_id,
        patient_code=old_rx.patient_code,
        visit_id=old_rx.visit_id,
        version=old_rx.version + 1,
        parent_prescription_id=old_rx.id,
        doctor_id=actor.staff_id or actor.id,
        status="pending",
        notes=payload.notes,
        qr_payload=f"{new_code}|{old_rx.patient_code}",
        safety_warnings=warnings,
        has_blocking_alert=has_blocking,
    )
    db.add(new_rx)
    await db.flush()

    _add_prescription_items(db, prescription_id=new_rx.id, items=payload.items)
    await db.flush()

    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action="update",
        entity_type="prescription_revision",
        entity_id=new_rx.id,
        before=before,
        after=serialize_model(new_rx),
        ip_address=ip_address,
    )
    await db.commit()
    await db.refresh(new_rx)
    return await _hydrate_prescription(db, new_rx)


async def list_prescriptions(
    db: AsyncSession,
    *,
    patient_id: uuid.UUID | None = None,
    visit_id: uuid.UUID | None = None,
    prescription_code: str | None = None,
    actor: CurrentUser,
) -> list[PrescriptionRead]:
    """List prescriptions; patients see only their own prescriptions."""
    stmt = select(Prescription).where(Prescription.is_deleted.is_(False))
    if actor.role == "patient":
        if actor.patient_id is None:
            return []
        stmt = stmt.where(Prescription.patient_id == actor.patient_id)
    if patient_id is not None:
        stmt = stmt.where(Prescription.patient_id == patient_id)
    if visit_id is not None:
        stmt = stmt.where(Prescription.visit_id == visit_id)
    if prescription_code:
        stmt = stmt.where(Prescription.prescription_code == prescription_code.strip().upper())

    rows = (await db.execute(stmt.order_by(Prescription.created_at.desc()).limit(100))).scalars().all()
    return [await _hydrate_prescription(db, rx) for rx in rows]


async def approve_substitute(
    db: AsyncSession,
    *,
    prescription_id: uuid.UUID,
    item_id: uuid.UUID,
    actor: CurrentUser,
    ip_address: str,
) -> PrescriptionRead:
    """Doctor approves a pharmacist-proposed medicine substitute."""
    if actor.role != "doctor":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only doctors may approve medicine substitutes",
        )
    rx = (
        await db.execute(
            select(Prescription).where(
                Prescription.id == prescription_id,
                Prescription.is_deleted.is_(False),
            )
        )
    ).scalar_one_or_none()
    if rx is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Prescription not found")

    item = (
        await db.execute(
            select(PrescriptionItem).where(
                PrescriptionItem.id == item_id,
                PrescriptionItem.prescription_id == rx.id,
                PrescriptionItem.is_deleted.is_(False),
            )
        )
    ).scalar_one_or_none()
    if item is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Prescription item not found")

    if not item.substitute_proposed:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No substitute proposed on this item",
        )

    item.substitute_approved_by = actor.id
    item.medicine_name = item.substitute_proposed
    item.medicine_id = None
    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action="update",
        entity_type="prescription_substitute_approval",
        entity_id=item.id,
        after=serialize_model(item),
        ip_address=ip_address,
    )
    await db.commit()
    return await _hydrate_prescription(db, rx)


async def override_prescription_safety(
    db: AsyncSession,
    *,
    prescription_id: uuid.UUID,
    payload: SafetyOverrideRequest,
    actor: CurrentUser,
    ip_address: str,
) -> PrescriptionRead:
    """Doctor overrides blocking safety warnings on a prescription with a documented reason."""
    if actor.role != "doctor":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only doctors may override prescription safety alerts",
        )

    rx = (
        await db.execute(
            select(Prescription).where(
                Prescription.id == prescription_id,
                Prescription.is_deleted.is_(False),
            )
        )
    ).scalar_one_or_none()
    if rx is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Prescription not found")
    if rx.status == "superseded":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot override safety alerts on a superseded prescription",
        )

    reason = payload.reason.strip()
    if len(reason) < 3:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Override reason must be at least 3 characters",
        )

    before = serialize_model(rx)
    rx.safety_override_by = actor.id
    rx.safety_override_at = utc_now()
    rx.safety_override_reason = reason
    await db.flush()

    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action="update",
        entity_type="prescription_safety_override",
        entity_id=rx.id,
        before=before,
        after=serialize_model(rx),
        ip_address=ip_address,
    )
    await db.commit()
    await db.refresh(rx)
    return await _hydrate_prescription(db, rx)


async def get_prescription_dto(db: AsyncSession, prescription_id: uuid.UUID) -> PrescriptionRead:
    """Cross-module service: return hydrated PrescriptionRead DTO."""
    rx = (
        await db.execute(
            select(Prescription).where(
                Prescription.id == prescription_id,
                Prescription.is_deleted.is_(False),
            )
        )
    ).scalar_one_or_none()
    if rx is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Prescription not found")
    return await _hydrate_prescription(db, rx)


async def list_pending_prescriptions_dto(
    db: AsyncSession, *, q: str | None = None
) -> list[PrescriptionRead]:
    """Cross-module service consumed by pharmacy worklist."""
    stmt = select(Prescription).where(
        Prescription.is_deleted.is_(False),
        Prescription.status.in_(["pending", "partially_dispensed"]),
    )
    if q:
        term = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                Prescription.prescription_code.ilike(term),
                Prescription.patient_code.ilike(term),
                Prescription.qr_payload.ilike(term),
            )
        )
    rows = (await db.execute(stmt.order_by(Prescription.created_at.asc()))).scalars().all()
    return [await _hydrate_prescription(db, rx) for rx in rows]


async def propose_substitute_on_item(
    db: AsyncSession,
    *,
    prescription_id: uuid.UUID,
    item_id: uuid.UUID,
    substitute_name: str,
) -> None:
    """Cross-module service: pharmacist proposes substitute requiring doctor approval."""
    item = (
        await db.execute(
            select(PrescriptionItem).where(
                PrescriptionItem.id == item_id,
                PrescriptionItem.prescription_id == prescription_id,
                PrescriptionItem.is_deleted.is_(False),
            )
        )
    ).scalar_one_or_none()
    if item is not None:
        item.substitute_proposed = substitute_name
        item.substitute_approved_by = None
        await db.flush()


async def apply_dispense_updates(
    db: AsyncSession,
    *,
    prescription_id: uuid.UUID,
    updates: dict[uuid.UUID, tuple[int, bool]],
) -> str:
    """Cross-module service updating dispensed quantities and prescription status."""
    is_pg = db.bind is not None and db.bind.dialect.name == "postgresql"
    rx_stmt = select(Prescription).where(
        Prescription.id == prescription_id,
        Prescription.is_deleted.is_(False),
    )
    if is_pg:
        rx_stmt = rx_stmt.with_for_update()
    rx = (await db.execute(rx_stmt)).scalar_one_or_none()
    if rx is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Prescription not found")

    items_stmt = select(PrescriptionItem).where(
        PrescriptionItem.prescription_id == rx.id,
        PrescriptionItem.is_deleted.is_(False),
    )
    if is_pg:
        items_stmt = items_stmt.with_for_update()
    items = (await db.execute(items_stmt)).scalars().all()

    for it in items:
        if it.id in updates:
            qty_added, outside = updates[it.id]
            if it.quantity_dispensed + qty_added > it.quantity_prescribed:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Cannot dispense more than prescribed quantity",
                )
            it.quantity_dispensed += qty_added
            if outside:
                it.outside_purchase = True

    all_done = all(
        (it.quantity_dispensed >= it.quantity_prescribed or it.outside_purchase) for it in items
    )
    any_done = any((it.quantity_dispensed > 0 or it.outside_purchase) for it in items)

    if all_done:
        rx.status = "fully_dispensed"
    elif any_done:
        rx.status = "partially_dispensed"
    await db.flush()
    return rx.status


async def list_patient_prescriptions_summary(
    db: AsyncSession, patient_id: uuid.UUID
) -> list[dict[str, Any]]:
    """Cross-module service consumed by patients.get_patient_history."""
    rows = (
        await db.execute(
            select(Prescription)
            .where(Prescription.patient_id == patient_id, Prescription.is_deleted.is_(False))
            .order_by(Prescription.created_at.desc())
            .limit(50)
        )
    ).scalars().all()
    res: list[dict[str, Any]] = []
    for rx in rows:
        dto = await _hydrate_prescription(db, rx)
        res.append(dto.model_dump(mode="json"))
    return res


async def relink_patient_records(
    db: AsyncSession,
    *,
    source_patient_id: uuid.UUID,
    target_patient_id: uuid.UUID,
    target_patient_code: str,
) -> dict[str, int]:
    """Relink prescriptions during temporary patient merge."""
    rows = (
        await db.execute(select(Prescription).where(Prescription.patient_id == source_patient_id))
    ).scalars().all()
    for row in rows:
        row.patient_id = target_patient_id
        row.patient_code = target_patient_code
        row.qr_payload = f"{row.prescription_code}|{target_patient_code}"

    await db.flush()
    return {"prescriptions": len(rows)}


async def cancel_visit_prescriptions(
    db: AsyncSession,
    *,
    visit_id: uuid.UUID,
    reason: str,
    actor: CurrentUser,
    ip_address: str,
) -> dict[str, list[dict[str, str]]]:
    """Cancel undispensed prescriptions for a specific visit (no commit). Keep dispensed items."""
    prescriptions = (
        await db.execute(
            select(Prescription).where(
                Prescription.visit_id == visit_id,
                Prescription.is_deleted.is_(False),
            )
        )
    ).scalars().all()
    cancelled: list[dict[str, str]] = []
    not_cancelled: list[dict[str, str]] = []
    now = datetime.now(timezone.utc)
    for rx in prescriptions:
        if rx.status == "cancelled":
            continue
        items = (
            await db.execute(
                select(PrescriptionItem).where(
                    PrescriptionItem.prescription_id == rx.id,
                    PrescriptionItem.is_deleted.is_(False),
                )
            )
        ).scalars().all()
        any_dispensed = any(it.quantity_dispensed > 0 for it in items)
        if rx.status == "pending" and not any_dispensed:
            before = serialize_model(rx)
            rx.status = "cancelled"
            rx.is_deleted = True
            rx.deleted_at = now
            rx.deleted_by = actor.id
            await write_audit(
                db,
                user_id=actor.id,
                user_role=actor.role,
                action="delete",
                entity_type="prescription",
                entity_id=rx.id,
                before=before,
                after={**serialize_model(rx), "reason": reason},
                ip_address=ip_address,
            )
            cancelled.append(
                {
                    "type": "prescription",
                    "id": str(rx.id),
                    "code": rx.prescription_code,
                    "reason": "cancelled_before_dispensing",
                }
            )
        else:
            not_cancelled.append(
                {
                    "type": "prescription",
                    "id": str(rx.id),
                    "code": rx.prescription_code,
                    "reason": f"Prescription already in status '{rx.status}' or dispensed",
                }
            )
    await db.flush()
    return {"cancelled": cancelled, "not_cancelled": not_cancelled}
