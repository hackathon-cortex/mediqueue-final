"""Radiology service layer: modalities, slots, arrival safety checks, S3/local images, AI measurements, verify & publish."""

import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import serialize_model, write_audit
from app.core.config import settings
from app.core.deps import CurrentUser
from app.core.events import event_bus
from app.core.ids import next_business_id
from app.core.storage import get_storage_service
from app.modules.ai.radiology_assist import default_radiology_assist
from app.modules.appointments.service import get_visit_dto
from app.modules.billing.service import add_charge
from app.modules.patients.service import get_patient_dto
from app.modules.radiology.models import RadiologyModality, RadiologyOrder, RadiologyReport
from app.modules.radiology.schemas import (
    ArrivalCheckRequest,
    ModalityCreate,
    ModalitySlotRead,
    RadiologyDraftRequest,
    RadiologyOrderCreate,
    RadiologyOrderRead,
    RadiologyReportRead,
    RadiologyScheduleRequest,
    RadiologyVerifyRequest,
)

DEFAULT_MODALITIES: list[dict[str, Any]] = [
    {
        "code": "XRAY",
        "name": "Digital X-Ray",
        "room_name": "X-Ray Room 1",
        "slot_duration_minutes": 20,
        "price": Decimal("500.00"),
    },
    {
        "code": "USG",
        "name": "Ultrasound / Sonography",
        "room_name": "USG Suite 1",
        "slot_duration_minutes": 30,
        "price": Decimal("900.00"),
    },
    {
        "code": "CT",
        "name": "128-Slice CT Scan",
        "room_name": "CT Console",
        "slot_duration_minutes": 30,
        "price": Decimal("2800.00"),
    },
    {
        "code": "MRI",
        "name": "1.5T MRI Scanner",
        "room_name": "MRI Bay",
        "slot_duration_minutes": 45,
        "price": Decimal("5500.00"),
    },
]


async def ensure_default_modalities(db: AsyncSession) -> None:
    """Seed baseline imaging modalities if empty."""
    any_row = (await db.execute(select(RadiologyModality.id).limit(1))).first()
    if any_row is not None:
        return
    for item in DEFAULT_MODALITIES:
        db.add(RadiologyModality(**item))
    await db.flush()


async def list_modalities(db: AsyncSession) -> list[RadiologyModality]:
    """List active radiology modalities."""
    await ensure_default_modalities(db)
    await db.commit()
    return list(
        (
            await db.execute(
                select(RadiologyModality)
                .where(RadiologyModality.is_deleted.is_(False), RadiologyModality.is_active.is_(True))
                .order_by(RadiologyModality.code)
            )
        )
        .scalars()
        .all()
    )


async def upsert_modality(
    db: AsyncSession,
    *,
    payload: ModalityCreate,
    actor: CurrentUser,
    ip_address: str,
) -> RadiologyModality:
    """Create or update an imaging modality definition."""
    code_up = payload.code.upper().strip()
    existing = (
        await db.execute(
            select(RadiologyModality).where(
                RadiologyModality.code == code_up,
                RadiologyModality.is_deleted.is_(False),
            )
        )
    ).scalar_one_or_none()
    if existing is None:
        mod = RadiologyModality(
            code=code_up,
            name=payload.name,
            room_name=payload.room_name,
            slot_duration_minutes=payload.slot_duration_minutes,
            price=payload.price,
            tax_percent=payload.tax_percent,
        )
        db.add(mod)
        await db.flush()
    else:
        mod = existing
        mod.name = payload.name
        mod.room_name = payload.room_name
        mod.slot_duration_minutes = payload.slot_duration_minutes
        mod.price = payload.price
        mod.tax_percent = payload.tax_percent
        await db.flush()

    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action="create" if existing is None else "update",
        entity_type="radiology_modality",
        entity_id=mod.id,
        after=serialize_model(mod),
        ip_address=ip_address,
    )
    await db.commit()
    await db.refresh(mod)
    return mod


async def list_modality_slots(
    db: AsyncSession,
    *,
    modality_code: str,
    slot_date: date,
) -> list[ModalitySlotRead]:
    """Generate machine slots for a given modality and date with booked status."""
    await ensure_default_modalities(db)
    code_up = modality_code.upper().strip()
    mod = (
        await db.execute(
            select(RadiologyModality).where(
                RadiologyModality.code == code_up,
                RadiologyModality.is_deleted.is_(False),
            )
        )
    ).scalar_one_or_none()
    if mod is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Modality not found")

    booked_orders = (
        await db.execute(
            select(RadiologyOrder).where(
                RadiologyOrder.modality_code == code_up,
                RadiologyOrder.scheduled_date == slot_date,
                RadiologyOrder.is_deleted.is_(False),
            )
        )
    ).scalars().all()
    booked_map = {o.slot_time: o.order_code for o in booked_orders if o.slot_time}

    slots: list[ModalitySlotRead] = []
    cur = datetime(slot_date.year, slot_date.month, slot_date.day, 9, 0)
    end = datetime(slot_date.year, slot_date.month, slot_date.day, 17, 30)
    step = timedelta(minutes=mod.slot_duration_minutes)
    while cur <= end:
        label = cur.strftime("%H:%M")
        order_code = booked_map.get(label)
        slots.append(
            ModalitySlotRead(
                modality_code=code_up,
                slot_date=slot_date,
                slot_time=label,
                status="booked" if order_code else "free",
                order_code=order_code,
            )
        )
        cur += step
    return slots


async def _hydrate_order(db: AsyncSession, order: RadiologyOrder) -> RadiologyOrderRead:
    rep = (
        await db.execute(
            select(RadiologyReport).where(
                RadiologyReport.radiology_order_id == order.id,
                RadiologyReport.is_deleted.is_(False),
            )
        )
    ).scalar_one_or_none()
    dto = RadiologyOrderRead.model_validate(order)
    if rep is not None:
        dto.report = RadiologyReportRead.model_validate(rep)
    return dto


async def create_radiology_order(
    db: AsyncSession,
    *,
    payload: RadiologyOrderCreate,
    actor: CurrentUser,
    ip_address: str,
) -> RadiologyOrderRead:
    """Doctor orders an imaging study (generates RAD- ID and posts fee to Bill)."""
    if actor.role != "doctor":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only doctors may order radiology studies",
        )

    await ensure_default_modalities(db)
    code_up = payload.modality_code.upper().strip()
    mod = (
        await db.execute(
            select(RadiologyModality).where(
                RadiologyModality.code == code_up,
                RadiologyModality.is_deleted.is_(False),
            )
        )
    ).scalar_one_or_none()
    if mod is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid radiology modality")

    visit = await get_visit_dto(db, payload.visit_id)
    patient = await get_patient_dto(db, visit.patient_id)
    order_code = await next_business_id(db, "RAD")

    order = RadiologyOrder(
        order_code=order_code,
        patient_id=patient.id,
        patient_code=patient.patient_code,
        visit_id=visit.id,
        doctor_id=actor.staff_id or actor.id,
        modality_code=code_up,
        study_name=payload.study_name,
        priority=payload.priority,
        clinical_notes=payload.clinical_notes,
        status="ordered",
    )
    db.add(order)
    await db.flush()

    await add_charge(
        db,
        visit_id=visit.id,
        patient_id=patient.id,
        source="radiology",
        description=f"{code_up} {payload.study_name} ({order_code})",
        unit_price=mod.price,
        tax_percent=mod.tax_percent,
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
        entity_type="radiology_order",
        entity_id=order.id,
        after=serialize_model(order),
        ip_address=ip_address,
    )
    await db.commit()
    await db.refresh(order)
    return await _hydrate_order(db, order)


async def list_radiology_orders(
    db: AsyncSession,
    *,
    patient_id: uuid.UUID | None = None,
    visit_id: uuid.UUID | None = None,
    status_filter: str | None = None,
    actor: CurrentUser,
) -> list[RadiologyOrderRead]:
    """List radiology orders. Patients see ONLY published verified reports."""
    stmt = select(RadiologyOrder).where(RadiologyOrder.is_deleted.is_(False))
    if actor.role == "patient":
        if actor.patient_id is None:
            return []
        stmt = stmt.where(
            RadiologyOrder.patient_id == actor.patient_id,
            RadiologyOrder.status == "published",
        )
    if patient_id is not None:
        stmt = stmt.where(RadiologyOrder.patient_id == patient_id)
    if visit_id is not None:
        stmt = stmt.where(RadiologyOrder.visit_id == visit_id)
    if status_filter:
        stmt = stmt.where(RadiologyOrder.status == status_filter)

    rows = (
        await db.execute(stmt.order_by(RadiologyOrder.created_at.desc()).limit(100))
    ).scalars().all()
    return [await _hydrate_order(db, r) for r in rows]


async def schedule_radiology_order(
    db: AsyncSession,
    *,
    order_id: uuid.UUID,
    payload: RadiologyScheduleRequest,
    actor: CurrentUser,
    ip_address: str,
) -> RadiologyOrderRead:
    """Book a machine slot for a radiology order."""
    order = (
        await db.execute(
            select(RadiologyOrder).where(
                RadiologyOrder.id == order_id, RadiologyOrder.is_deleted.is_(False)
            )
        )
    ).scalar_one_or_none()
    if order is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Radiology order not found")

    conflict = (
        await db.execute(
            select(RadiologyOrder).where(
                RadiologyOrder.modality_code == order.modality_code,
                RadiologyOrder.scheduled_date == payload.scheduled_date,
                RadiologyOrder.slot_time == payload.slot_time,
                RadiologyOrder.id != order.id,
                RadiologyOrder.is_deleted.is_(False),
            )
        )
    ).scalar_one_or_none()
    if conflict is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Modality slot already booked",
        )

    before = serialize_model(order)
    order.scheduled_date = payload.scheduled_date
    order.slot_time = payload.slot_time
    order.status = "scheduled"

    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action="update",
        entity_type="radiology_schedule",
        entity_id=order.id,
        before=before,
        after=serialize_model(order),
        ip_address=ip_address,
    )
    await db.commit()
    return await _hydrate_order(db, order)


async def record_arrival_check(
    db: AsyncSession,
    *,
    order_id: uuid.UUID,
    payload: ArrivalCheckRequest,
    actor: CurrentUser,
    ip_address: str,
) -> RadiologyOrderRead:
    """Validate mandatory identity, contrast allergy, and pregnancy screening checklist."""
    if not (payload.identity_verified and payload.allergy_checked and payload.pregnancy_screened):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Identity, allergy, and pregnancy checks are mandatory before scan",
        )
    if payload.contrast_required and payload.has_contrast_allergy:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Contrast contraindicated due to recorded contrast allergy; consult ordering doctor",
        )

    order = (
        await db.execute(
            select(RadiologyOrder).where(
                RadiologyOrder.id == order_id, RadiologyOrder.is_deleted.is_(False)
            )
        )
    ).scalar_one_or_none()
    if order is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Radiology order not found")

    order.arrival_checks = payload.model_dump()
    order.arrived_at = datetime.now(timezone.utc)
    order.status = "arrived"

    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action="update",
        entity_type="radiology_arrival",
        entity_id=order.id,
        after=order.arrival_checks,
        ip_address=ip_address,
    )
    await db.commit()
    return await _hydrate_order(db, order)


async def complete_scan(
    db: AsyncSession,
    *,
    order_id: uuid.UUID,
    actor: CurrentUser,
    ip_address: str,
) -> RadiologyOrderRead:
    """Mark imaging scan completed and generate Accession ID."""
    order = (
        await db.execute(
            select(RadiologyOrder).where(
                RadiologyOrder.id == order_id, RadiologyOrder.is_deleted.is_(False)
            )
        )
    ).scalar_one_or_none()
    if order is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Radiology order not found")
    if not order.arrival_checks.get("identity_verified"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Arrival safety checklist must be completed before scanning",
        )

    order.accession_id = order.accession_id or f"ACC-{order.order_code}"
    order.scanned_at = datetime.now(timezone.utc)
    order.scanned_by = actor.id
    order.status = "scanned"

    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action="update",
        entity_type="radiology_scan",
        entity_id=order.id,
        after={"accession_id": order.accession_id},
        ip_address=ip_address,
    )
    await db.commit()
    return await _hydrate_order(db, order)


def _detect_allowed_imaging_type(content_bytes: bytes) -> tuple[str, str]:
    """Sniff magic bytes (ignoring client Content-Type/extension) and return (ext, mime)."""
    if len(content_bytes) >= 132 and content_bytes[128:132] == b"DICM":
        return (".dcm", "application/dicom")
    if content_bytes.startswith(b"\xff\xd8\xff"):
        return (".jpg", "image/jpeg")
    if content_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
        return (".png", "image/png")
    if content_bytes.startswith(b"%PDF-"):
        return (".pdf", "application/pdf")
    raise HTTPException(
        status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
        detail="Unsupported imaging format; allowed magic bytes: DICOM, JPEG, PNG, PDF",
    )


async def upload_radiology_image(
    db: AsyncSession,
    *,
    order_id: uuid.UUID,
    filename: str,
    content_type: str,
    content_bytes: bytes,
    actor: CurrentUser,
    ip_address: str,
) -> RadiologyOrderRead:
    """Store validated image reference in S3/local storage when FEATURE_RADIOLOGY_IMAGE_UPLOAD is enabled."""
    if not settings.FEATURE_RADIOLOGY_IMAGE_UPLOAD:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Radiology image upload is disabled by configuration flag",
        )

    max_bytes = max(1024, int(settings.MAX_UPLOAD_BYTES))
    if len(content_bytes) > max_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"Uploaded file exceeds maximum allowed size ({max_bytes} bytes)",
        )

    ext, detected_mime = _detect_allowed_imaging_type(content_bytes)

    order = (
        await db.execute(
            select(RadiologyOrder).where(
                RadiologyOrder.id == order_id, RadiologyOrder.is_deleted.is_(False)
            )
        )
    ).scalar_one_or_none()
    if order is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Radiology order not found")

    key = f"radiology/{order.order_code}/{uuid.uuid4().hex}{ext}"
    display_name = Path(filename or "").name.strip()[:120] or f"study{ext}"
    uri = get_storage_service().save_bytes(key, content_bytes, content_type=detected_mime)
    refs = list(order.image_refs or [])
    refs.append(
        {
            "filename": display_name,
            "content_type": detected_mime,
            "size_bytes": len(content_bytes),
            "uri": uri,
            "uploaded_at": datetime.now(timezone.utc).isoformat(),
            "uploaded_by": str(actor.id),
        }
    )
    order.image_refs = refs

    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action="update",
        entity_type="radiology_image_upload",
        entity_id=order.id,
        after={"uri": uri, "filename": display_name, "content_type": detected_mime},
        ip_address=ip_address,
    )
    await db.commit()
    return await _hydrate_order(db, order)


async def draft_radiology_report(
    db: AsyncSession,
    *,
    order_id: uuid.UUID,
    payload: RadiologyDraftRequest,
    actor: CurrentUser,
    ip_address: str,
) -> RadiologyOrderRead:
    """Save report draft with AI measurement assist; emit urgent alert if flagged."""
    order = (
        await db.execute(
            select(RadiologyOrder).where(
                RadiologyOrder.id == order_id, RadiologyOrder.is_deleted.is_(False)
            )
        )
    ).scalar_one_or_none()
    if order is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Radiology order not found")

    ai_res = default_radiology_assist.measure(
        modality=order.modality_code,
        study_name=order.study_name,
        notes=payload.draft_text,
    )
    now = datetime.now(timezone.utc)
    is_urgent = payload.urgent_finding or ai_res.urgent_suspected

    rep = (
        await db.execute(
            select(RadiologyReport).where(
                RadiologyReport.radiology_order_id == order.id,
                RadiologyReport.is_deleted.is_(False),
            )
        )
    ).scalar_one_or_none()
    if rep is None:
        rep = RadiologyReport(
            radiology_order_id=order.id,
            patient_id=order.patient_id,
            visit_id=order.visit_id,
            draft_text=payload.draft_text,
            drafted_by=actor.id,
            drafted_at=now,
            ai_measurements=ai_res.measurements,
            ai_summary=ai_res.summary_suggestion,
            ai_model_version=ai_res.model_version,
            ai_generated_at=now,
            urgent_finding=is_urgent,
            urgent_notes=payload.urgent_notes,
        )
        db.add(rep)
    else:
        rep.draft_text = payload.draft_text
        rep.drafted_by = actor.id
        rep.drafted_at = now
        rep.ai_measurements = ai_res.measurements
        rep.ai_summary = ai_res.summary_suggestion
        rep.ai_model_version = ai_res.model_version
        rep.ai_generated_at = now
        rep.urgent_finding = is_urgent
        rep.urgent_notes = payload.urgent_notes
        rep.verification_status = "pending"
        rep.final_report_text = None

    order.status = "drafted"
    await db.flush()
    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action="update",
        entity_type="radiology_draft",
        entity_id=order.id,
        after={
            "model_version": ai_res.model_version,
            "urgent_finding": is_urgent,
            "measurements": ai_res.measurements,
        },
        ip_address=ip_address,
    )
    await db.commit()

    if is_urgent:
        await event_bus.publish(
            "critical_lab_or_radiology",
            {
                "entity": f"RAD {order.order_code} [UNVERIFIED URGENT]",
                "summary": payload.urgent_notes or f"Urgent imaging finding suspected on {order.study_name}",
                "order_id": str(order.id),
                "visit_id": str(order.visit_id),
                "patient_id": str(order.patient_id),
                "unverified": True,
            },
        )

    return await _hydrate_order(db, order)


async def verify_radiology_report(
    db: AsyncSession,
    *,
    order_id: uuid.UUID,
    payload: RadiologyVerifyRequest,
    actor: CurrentUser,
    ip_address: str,
) -> RadiologyOrderRead:
    """Radiologist verifies, edits & approves, or rejects a draft imaging report."""
    if actor.role not in ("radiologist", "admin"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only a radiologist may verify imaging reports",
        )

    order = (
        await db.execute(
            select(RadiologyOrder).where(
                RadiologyOrder.id == order_id, RadiologyOrder.is_deleted.is_(False)
            )
        )
    ).scalar_one_or_none()
    if order is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Radiology order not found")

    rep = (
        await db.execute(
            select(RadiologyReport).where(
                RadiologyReport.radiology_order_id == order.id,
                RadiologyReport.is_deleted.is_(False),
            )
        )
    ).scalar_one_or_none()
    if rep is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No draft report to verify")

    now = datetime.now(timezone.utc)
    before = serialize_model(rep)
    if payload.action == "reject":
        if not (payload.rejection_reason and payload.rejection_reason.strip()):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Rejection reason required")
        rep.verification_status = "rejected"
        rep.verified_by = actor.id
        rep.verified_at = now
        rep.rejection_reason = payload.rejection_reason
        rep.final_report_text = None
        order.status = "scanned"
    else:
        final_txt = (
            payload.edited_report_text
            if payload.action == "edit_approve" and payload.edited_report_text
            else rep.draft_text
        )
        rep.verification_status = "edited_approved" if payload.action == "edit_approve" else "approved"
        rep.final_report_text = final_txt
        rep.verified_by = actor.id
        rep.verified_at = now
        order.status = "verified"

    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action="update",
        entity_type="radiology_verification",
        entity_id=order.id,
        before=before,
        after=serialize_model(rep),
        ip_address=ip_address,
    )
    await db.commit()
    return await _hydrate_order(db, order)


async def publish_radiology_report(
    db: AsyncSession,
    *,
    order_id: uuid.UUID,
    actor: CurrentUser,
    ip_address: str,
) -> RadiologyOrderRead:
    """Publish verified radiology report and emit report_published event."""
    if actor.role not in ("radiologist", "admin"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only a radiologist may publish imaging reports",
        )

    order = (
        await db.execute(
            select(RadiologyOrder).where(
                RadiologyOrder.id == order_id, RadiologyOrder.is_deleted.is_(False)
            )
        )
    ).scalar_one_or_none()
    if order is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Radiology order not found")

    rep = (
        await db.execute(
            select(RadiologyReport).where(
                RadiologyReport.radiology_order_id == order.id,
                RadiologyReport.is_deleted.is_(False),
            )
        )
    ).scalar_one_or_none()
    if rep is None or rep.verification_status not in ("approved", "edited_approved"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only verified radiology reports can be published",
        )

    now = datetime.now(timezone.utc)
    rep.published_at = now
    rep.published_by = actor.id
    order.status = "published"

    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action="update",
        entity_type="radiology_publish",
        entity_id=order.id,
        after={"published_at": now.isoformat(), "accession_id": order.accession_id},
        ip_address=ip_address,
    )
    await db.commit()

    patient = await get_patient_dto(db, order.patient_id)
    await event_bus.publish(
        "report_published",
        {
            "report_type": "radiology",
            "report_id": str(order.id),
            "order_code": order.order_code,
            "accession_id": order.accession_id,
            "patient_id": str(order.patient_id),
            "phone": patient.phone,
            "visit_id": str(order.visit_id),
            "doctor_id": str(order.doctor_id),
            "is_critical": rep.urgent_finding,
            "critical_flags": [rep.urgent_notes] if rep.urgent_finding and rep.urgent_notes else [],
        },
    )
    return await _hydrate_order(db, order)


async def list_patient_radiology_reports_summary(
    db: AsyncSession, patient_id: uuid.UUID
) -> list[dict[str, Any]]:
    """Cross-module service returning ONLY published radiology reports for patient history."""
    rows = (
        await db.execute(
            select(RadiologyOrder)
            .where(
                RadiologyOrder.patient_id == patient_id,
                RadiologyOrder.status == "published",
                RadiologyOrder.is_deleted.is_(False),
            )
            .order_by(RadiologyOrder.created_at.desc())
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
    """Relink radiology orders and reports during temporary patient merge."""
    orders = (
        await db.execute(
            select(RadiologyOrder).where(RadiologyOrder.patient_id == source_patient_id)
        )
    ).scalars().all()
    for row in orders:
        row.patient_id = target_patient_id
        row.patient_code = target_patient_code

    reports = (
        await db.execute(
            select(RadiologyReport).where(RadiologyReport.patient_id == source_patient_id)
        )
    ).scalars().all()
    for row in reports:
        row.patient_id = target_patient_id

    await db.flush()
    return {"radiology_orders": len(orders), "radiology_reports": len(reports)}


async def cancel_visit_radiology_orders(
    db: AsyncSession,
    *,
    visit_id: uuid.UUID,
    reason: str,
    actor: CurrentUser,
    ip_address: str,
) -> dict[str, list[dict[str, str]]]:
    """Cancel unstarted radiology orders for a specific visit (no commit). Keep scanned studies."""
    orders = (
        await db.execute(
            select(RadiologyOrder).where(
                RadiologyOrder.visit_id == visit_id,
                RadiologyOrder.is_deleted.is_(False),
            )
        )
    ).scalars().all()
    cancelled: list[dict[str, str]] = []
    not_cancelled: list[dict[str, str]] = []
    now = datetime.now(timezone.utc)
    for order in orders:
        if order.status == "cancelled":
            continue
        if order.status in ("ordered", "scheduled") and order.scanned_at is None:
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
                entity_type="radiology_order",
                entity_id=order.id,
                before=before,
                after={**serialize_model(order), "reason": reason},
                ip_address=ip_address,
            )
            cancelled.append(
                {
                    "type": "radiology",
                    "id": str(order.id),
                    "code": order.order_code,
                    "reason": "cancelled_before_scan",
                }
            )
        else:
            not_cancelled.append(
                {
                    "type": "radiology",
                    "id": str(order.id),
                    "code": order.order_code,
                    "reason": f"Radiology order already in status '{order.status}'",
                }
            )
    await db.flush()
    return {"cancelled": cancelled, "not_cancelled": not_cancelled}
