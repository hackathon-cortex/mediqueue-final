"""Clinical service layer: vitals critical alerts, consultations, visit summary."""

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
from app.modules.appointments.service import (
    complete_visit_consultation,
    get_visit_dto,
    mark_visit_vitals_ready,
)
from app.modules.billing.service import (
    ensure_consult_charge_for_visit,
    get_visit_bill_summary,
)
from app.modules.clinical.models import Consultation, ReportReview, VitalRecord, VitalThresholdConfig
from app.modules.clinical.schemas import (
    ConsultationCreate,
    ConsultationRead,
    VisitSummaryResponse,
    VitalCreate,
    VitalRead,
)
from app.modules.patients.service import get_patient_dto
from app.modules.scheduling.service import ensure_doctor_profile


async def get_vital_thresholds(db: AsyncSession) -> VitalThresholdConfig:
    """Fetch active vital critical thresholds or create default (REQUIRES CLINICAL SIGN-OFF)."""
    cfg = (
        await db.execute(
            select(VitalThresholdConfig).where(
                VitalThresholdConfig.name == "default_opd_vitals",
                VitalThresholdConfig.is_deleted.is_(False),
            )
        )
    ).scalar_one_or_none()
    if cfg is None:
        cfg = VitalThresholdConfig(
            name="default_opd_vitals",
            sign_off_status="REQUIRES CLINICAL SIGN-OFF",
        )
        db.add(cfg)
        await db.flush()
    return cfg


def evaluate_vital_critical_flags(v: VitalCreate, cfg: VitalThresholdConfig) -> list[str]:
    """Compare vitals against configurable critical thresholds."""
    flags: list[str] = []
    if v.bp_systolic < cfg.bp_systolic_min or v.bp_systolic > cfg.bp_systolic_max:
        flags.append(f"BP systolic critical ({v.bp_systolic} mmHg)")
    if v.bp_diastolic > cfg.bp_diastolic_max:
        flags.append(f"BP diastolic critical ({v.bp_diastolic} mmHg)")
    if v.pulse_bpm < cfg.pulse_min or v.pulse_bpm > cfg.pulse_max:
        flags.append(f"Pulse critical ({v.pulse_bpm} bpm)")
    if v.temperature_c < cfg.temp_c_min or v.temperature_c > cfg.temp_c_max:
        flags.append(f"Temperature critical ({v.temperature_c} C)")
    if v.spo2_pct < cfg.spo2_min:
        flags.append(f"SpO2 critical ({v.spo2_pct}%)")
    return flags


async def record_vitals(
    db: AsyncSession,
    *,
    visit_id: uuid.UUID,
    payload: VitalCreate,
    actor: CurrentUser,
    ip_address: str,
) -> VitalRecord:
    """Record vitals (nurses only), trigger critical alerts, and update queue priority."""
    if actor.role not in ("opd_nurse", "icu_nurse"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only nurses may record patient vitals",
        )

    visit = await get_visit_dto(db, visit_id)
    cfg = await get_vital_thresholds(db)
    flags = evaluate_vital_critical_flags(payload, cfg)
    is_critical = len(flags) > 0

    record = VitalRecord(
        patient_id=visit.patient_id,
        visit_id=visit.id,
        bp_systolic=payload.bp_systolic,
        bp_diastolic=payload.bp_diastolic,
        pulse_bpm=payload.pulse_bpm,
        temperature_c=payload.temperature_c,
        spo2_pct=payload.spo2_pct,
        weight_kg=payload.weight_kg,
        notes=payload.notes,
        recorded_by=actor.id,
        recorded_at=datetime.now(timezone.utc),
        is_critical=is_critical,
        critical_flags=flags,
        threshold_status=cfg.sign_off_status,
    )
    db.add(record)
    await db.flush()

    await mark_visit_vitals_ready(db, visit_id=visit.id, is_critical=is_critical)

    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action="create",
        entity_type="vital_record",
        entity_id=record.id,
        after=serialize_model(record),
        ip_address=ip_address,
    )
    await db.commit()
    await db.refresh(record)

    await event_bus.publish(
        "patient_ready_after_vitals",
        {
            "visit_id": str(visit.id),
            "patient_id": str(visit.patient_id),
            "doctor_id": str(visit.doctor_id) if visit.doctor_id else None,
            "is_critical": is_critical,
            "critical_flags": flags,
        },
        ws_channel="ws:queue",
    )
    if is_critical:
        await event_bus.publish(
            "critical_vitals_alert",
            {
                "visit_id": str(visit.id),
                "patient_id": str(visit.patient_id),
                "doctor_id": str(visit.doctor_id) if visit.doctor_id else None,
                "critical_flags": flags,
            },
        )
    return record


async def list_visit_vitals(
    db: AsyncSession,
    *,
    visit_id: uuid.UUID,
    actor: CurrentUser,
    ip_address: str,
) -> list[VitalRecord]:
    """Read vitals for a visit with patient self-scope check and clinical-read audit."""
    visit = await get_visit_dto(db, visit_id)
    if actor.role == "patient" and actor.patient_id != visit.patient_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")

    rows = list(
        (
            await db.execute(
                select(VitalRecord)
                .where(VitalRecord.visit_id == visit.id, VitalRecord.is_deleted.is_(False))
                .order_by(VitalRecord.recorded_at.desc())
            )
        ).scalars().all()
    )
    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action="read",
        entity_type="vital_record",
        entity_id=visit.id,
        ip_address=ip_address,
    )
    await db.commit()
    return rows


async def create_consultation(
    db: AsyncSession,
    *,
    payload: ConsultationCreate,
    actor: CurrentUser,
    ip_address: str,
) -> Consultation:
    """Save doctor consultation (doctors only), multi-orders, and post consult fee to bill."""
    if actor.role != "doctor":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only doctors may record consultations",
        )

    visit = await get_visit_dto(db, payload.visit_id)
    doctor_id = actor.staff_id or visit.doctor_id
    if doctor_id is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Doctor profile required for consultation",
        )

    consult_fee = Decimal("500.00")
    try:
        prof = await ensure_doctor_profile(db, doctor_id)
        consult_fee = prof.consultation_fee
    except HTTPException:
        pass

    consult = Consultation(
        patient_id=visit.patient_id,
        visit_id=visit.id,
        doctor_id=doctor_id,
        diagnosis=payload.diagnosis,
        clinical_notes=payload.clinical_notes,
        orders_summary=payload.orders.model_dump(mode="json"),
        follow_up_date=payload.follow_up_date,
        disposition=payload.disposition,
    )
    db.add(consult)
    await db.flush()

    await ensure_consult_charge_for_visit(
        db,
        visit_id=visit.id,
        patient_id=visit.patient_id,
        description=f"Doctor Consultation ({visit.visit_code})",
        unit_price=consult_fee,
        actor_id=actor.id,
        actor_role=actor.role,
        ip_address=ip_address,
    )
    await complete_visit_consultation(db, visit_id=visit.id, disposition=payload.disposition)

    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action="create",
        entity_type="consultation",
        entity_id=consult.id,
        after=serialize_model(consult),
        ip_address=ip_address,
    )
    await db.commit()
    await db.refresh(consult)

    await event_bus.publish(
        "consultation_completed",
        {
            "consultation_id": str(consult.id),
            "visit_id": str(visit.id),
            "patient_id": str(visit.patient_id),
            "doctor_id": str(doctor_id),
            "disposition": payload.disposition,
            "follow_up_date": str(payload.follow_up_date) if payload.follow_up_date else None,
        },
    )
    return consult


async def get_visit_summary(
    db: AsyncSession,
    *,
    visit_id: uuid.UUID,
    actor: CurrentUser,
    ip_address: str,
) -> VisitSummaryResponse:
    """Aggregate visit, patient, vitals, consultations, and bill with clinical-read audit."""
    visit = await get_visit_dto(db, visit_id)
    if actor.role == "patient" and actor.patient_id != visit.patient_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")

    patient = await get_patient_dto(db, visit.patient_id)
    vitals = (
        await db.execute(
            select(VitalRecord)
            .where(VitalRecord.visit_id == visit.id, VitalRecord.is_deleted.is_(False))
            .order_by(VitalRecord.recorded_at.desc())
        )
    ).scalars().all()
    consults = (
        await db.execute(
            select(Consultation)
            .where(Consultation.visit_id == visit.id, Consultation.is_deleted.is_(False))
            .order_by(Consultation.created_at.desc())
        )
    ).scalars().all()
    bill_summary = await get_visit_bill_summary(db, visit.id)

    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action="read",
        entity_type="visit_summary",
        entity_id=visit.id,
        ip_address=ip_address,
    )
    await db.commit()

    return VisitSummaryResponse(
        visit=visit.model_dump(mode="json"),
        patient=patient.model_dump(mode="json"),
        vitals=[VitalRead.model_validate(v) for v in vitals],
        consultations=[ConsultationRead.model_validate(c) for c in consults],
        bill=bill_summary,
    )


async def list_patient_vitals_summary(db: AsyncSession, patient_id: uuid.UUID) -> list[dict[str, Any]]:
    """Cross-module service returning patient vitals for history aggregate."""
    rows = (
        await db.execute(
            select(VitalRecord)
            .where(VitalRecord.patient_id == patient_id, VitalRecord.is_deleted.is_(False))
            .order_by(VitalRecord.recorded_at.desc())
            .limit(50)
        )
    ).scalars().all()
    return [VitalRead.model_validate(v).model_dump(mode="json") for v in rows]


async def relink_patient_records(
    db: AsyncSession,
    *,
    source_patient_id: uuid.UUID,
    target_patient_id: uuid.UUID,
    target_patient_code: str,
) -> dict[str, int]:
    """Relink vitals, consultations, and report reviews during temporary patient merge."""
    del target_patient_code
    vitals = (
        await db.execute(select(VitalRecord).where(VitalRecord.patient_id == source_patient_id))
    ).scalars().all()
    for row in vitals:
        row.patient_id = target_patient_id

    consults = (
        await db.execute(select(Consultation).where(Consultation.patient_id == source_patient_id))
    ).scalars().all()
    for row in consults:
        row.patient_id = target_patient_id

    reviews = (
        await db.execute(select(ReportReview).where(ReportReview.patient_id == source_patient_id))
    ).scalars().all()
    for row in reviews:
        row.patient_id = target_patient_id

    await db.flush()
    return {
        "vitals": len(vitals),
        "consultations": len(consults),
        "report_reviews": len(reviews),
    }
