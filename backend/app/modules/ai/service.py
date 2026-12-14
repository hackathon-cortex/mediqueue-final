"""AI service layer: triage suggestions, doctor matching, and human confirm/override."""

import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import serialize_model, write_audit
from app.core.deps import CurrentUser
from app.modules.ai.models import TriageAssessment
from app.modules.ai.schemas import TriageOverrideRequest, TriageRequest
from app.modules.ai.triage import default_triage_engine
from app.modules.appointments.schemas import AppointmentBookRequest
from app.modules.appointments.service import book_appointment
from app.modules.patients.service import get_patient_dto
from app.modules.scheduling.service import ensure_doctor_profile
from app.modules.staff.service import list_doctors_dto


async def run_triage(
    db: AsyncSession,
    *,
    payload: TriageRequest,
    actor: CurrentUser,
    ip_address: str,
) -> TriageAssessment:
    """Run AI triage (decision-support only) and persist inputs, model_version, and suggestions."""
    if actor.role == "patient" and actor.patient_id != payload.patient_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")

    patient = await get_patient_dto(db, payload.patient_id)
    eff_age = payload.age if payload.age is not None else patient.age

    result = await default_triage_engine.assess(
        symptoms=payload.symptoms,
        free_text=payload.free_text,
        age=eff_age,
        bp_systolic=payload.vitals.bp_systolic if payload.vitals else None,
        pulse_bpm=payload.vitals.pulse_bpm if payload.vitals else None,
        spo2_pct=payload.vitals.spo2_pct if payload.vitals else None,
        temperature_c=payload.vitals.temperature_c if payload.vitals else None,
    )

    matching_docs = await list_doctors_dto(db, specialization=result.specialty)
    if not matching_docs:
        matching_docs = await list_doctors_dto(db)

    suggested_doctors: list[dict[str, Any]] = []
    for doc in matching_docs[:5]:
        prof = await ensure_doctor_profile(db, doc.id)
        if prof.duty_status != "off_duty":
            suggested_doctors.append(
                {
                    "doctor_id": str(doc.id),
                    "full_name": prof.full_name,
                    "specialty": prof.specialty,
                    "department": prof.department,
                    "duty_status": prof.duty_status,
                }
            )

    assessment = TriageAssessment(
        patient_id=payload.patient_id,
        visit_id=payload.visit_id,
        inputs_json=payload.model_dump(mode="json"),
        model_version=result.model_version,
        suggested_urgency=result.urgency,
        suggested_specialty=result.specialty,
        suggested_doctors=suggested_doctors,
        matched_rules=result.matched_rules,
        human_decision="pending",
        final_urgency=result.urgency,
        final_specialty=result.specialty,
    )
    db.add(assessment)
    await db.flush()

    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action="create",
        entity_type="triage_assessment",
        entity_id=assessment.id,
        after=serialize_model(assessment),
        ip_address=ip_address,
    )
    await db.commit()
    await db.refresh(assessment)
    return assessment


async def decide_triage(
    db: AsyncSession,
    *,
    triage_id: uuid.UUID,
    payload: TriageOverrideRequest,
    actor: CurrentUser,
    ip_address: str,
) -> TriageAssessment:
    """Human confirms or overrides AI triage; critical confirmation can trigger emergency path."""
    assessment = (
        await db.execute(
            select(TriageAssessment).where(
                TriageAssessment.id == triage_id,
                TriageAssessment.is_deleted.is_(False),
            )
        )
    ).scalar_one_or_none()
    if assessment is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Triage record not found")

    if payload.action == "override" and not (payload.reason and payload.reason.strip()):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Mandatory reason required when overriding AI triage",
        )

    before = serialize_model(assessment)
    now = datetime.now(timezone.utc)
    assessment.human_decision = "overridden" if payload.action == "override" else "confirmed"
    if payload.action == "override":
        if payload.final_urgency:
            assessment.final_urgency = payload.final_urgency
        if payload.final_specialty:
            assessment.final_specialty = payload.final_specialty
    assessment.override_reason = payload.reason
    assessment.decided_by = actor.id
    assessment.decided_at = now

    if assessment.final_urgency == "critical" and payload.trigger_emergency:
        booking = await book_appointment(
            db,
            payload=AppointmentBookRequest(
                patient_id=assessment.patient_id,
                doctor_id=payload.doctor_id,
                booking_mode="emergency",
                queue_type="emergency",
                urgency="critical",
                symptoms=list(assessment.inputs_json.get("symptoms", [])),
                chief_complaint=assessment.inputs_json.get("free_text"),
            ),
            actor=actor,
            ip_address=ip_address,
        )
        assessment.visit_id = booking.visit.id
        assessment.emergency_triggered = True

    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action="update",
        entity_type="triage_assessment",
        entity_id=assessment.id,
        before=before,
        after=serialize_model(assessment),
        ip_address=ip_address,
    )
    await db.commit()
    await db.refresh(assessment)
    return assessment
