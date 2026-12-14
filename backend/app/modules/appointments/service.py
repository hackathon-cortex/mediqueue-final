"""Appointments, visits, priority queue, and timeout expiration service."""

import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import serialize_model, write_audit
from app.core.config import settings
from app.core.deps import CurrentUser
from app.core.events import event_bus
from app.core.ids import next_business_id
from app.modules.appointments.models import Appointment, QueueToken, Visit
from app.modules.appointments.schemas import (
    AppointmentBookingResponse,
    AppointmentBookRequest,
    AppointmentRead,
    CheckInResponse,
    QueueListResponse,
    QueueTokenRead,
    VisitRead,
)
from app.modules.appointments.wait_time import default_wait_time_estimator
from app.modules.patients.service import get_patient_dto
from app.modules.scheduling.service import (
    confirm_slot_booking,
    ensure_doctor_profile,
    hold_slot,
    release_expired_slot_holds,
    release_slot,
)


def compute_priority_rank(urgency: str, queue_type: str) -> int:
    """Order queue strictly: critical (0) > report_review (1) > urgent (2) > fresh/walk_in (3)."""
    if urgency == "critical" or queue_type == "emergency":
        return 0
    if queue_type == "report_review":
        return 1
    if urgency == "urgent":
        return 2
    return 3


def _assert_patient_scope(patient_id: uuid.UUID, actor: CurrentUser) -> None:
    if actor.role == "patient" and actor.patient_id != patient_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Patients may only act on their own appointments",
        )


async def _next_token_number(db: AsyncSession, doctor_id: uuid.UUID, queue_date: date) -> int:
    stmt = (
        select(func.coalesce(func.max(QueueToken.token_number), 0))
        .where(
            QueueToken.doctor_id == doctor_id,
            QueueToken.queue_date == queue_date,
            QueueToken.is_deleted.is_(False),
        )
    )
    current = int((await db.execute(stmt)).scalar_one())
    return current + 1


async def _create_queue_token(
    db: AsyncSession,
    *,
    visit: Visit,
    doctor_id: uuid.UUID,
    queue_date: date,
    queue_type: str,
    urgency: str,
    initial_status: str = "waiting",
) -> QueueToken:
    token_num = await _next_token_number(db, doctor_id, queue_date)
    rank = compute_priority_rank(urgency, queue_type)
    ahead_count = int(
        (
            await db.execute(
                select(func.count())
                .select_from(QueueToken)
                .where(
                    QueueToken.doctor_id == doctor_id,
                    QueueToken.queue_date == queue_date,
                    QueueToken.status.in_(["waiting", "ready", "called"]),
                    QueueToken.priority_rank <= rank,
                    QueueToken.is_deleted.is_(False),
                )
            )
        ).scalar_one()
    )
    est_wait = await default_wait_time_estimator.estimate_wait_minutes(
        position_in_queue=ahead_count
    )
    token = QueueToken(
        token_number=token_num,
        token_display=f"T-{token_num:03d}",
        visit_id=visit.id,
        patient_id=visit.patient_id,
        doctor_id=doctor_id,
        queue_date=queue_date,
        queue_type=queue_type,
        urgency=urgency,
        priority_rank=rank,
        status=initial_status,
        estimated_wait_minutes=est_wait,
    )
    db.add(token)
    await db.flush()
    return token


async def _publish_queue_snapshot(db: AsyncSession, doctor_id: uuid.UUID, queue_date: date) -> None:
    queue_data = await get_doctor_queue(db, doctor_id=doctor_id, queue_date=queue_date)
    await event_bus.publish(
        "queue_updated",
        queue_data.model_dump(mode="json"),
        ws_channel="ws:queue",
    )


async def book_appointment(
    db: AsyncSession,
    *,
    payload: AppointmentBookRequest,
    actor: CurrentUser,
    ip_address: str,
) -> AppointmentBookingResponse:
    """Create a Visit and Appointment (10-min slot hold, walk-in, or emergency bypass)."""
    _assert_patient_scope(payload.patient_id, actor)
    await get_patient_dto(db, payload.patient_id)

    is_emergency = payload.booking_mode == "emergency" or payload.urgency == "critical"
    is_walk_in = payload.booking_mode == "walk_in"

    if payload.doctor_id is not None:
        await ensure_doctor_profile(db, payload.doctor_id)
    elif not is_emergency:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="doctor_id is required for non-emergency bookings",
        )

    visit_code = await next_business_id(db, "VIS")
    today = datetime.now(timezone.utc).date()
    scheduled_date = payload.scheduled_date or today
    now = datetime.now(timezone.utc)

    visit_status = "emergency_er" if is_emergency else ("confirmed" if is_walk_in else "hold")
    visit = Visit(
        visit_code=visit_code,
        patient_id=payload.patient_id,
        doctor_id=payload.doctor_id,
        visit_type="EMERGENCY" if is_emergency else "OPD",
        booking_mode=payload.booking_mode,
        urgency="critical" if is_emergency else payload.urgency,
        status=visit_status,
        symptoms=payload.symptoms,
        chief_complaint=payload.chief_complaint,
    )
    db.add(visit)
    await db.flush()

    scheduled_time = None
    hold_expires_at = None
    appt_status = "confirmed" if (is_emergency or is_walk_in) else "held"

    if payload.slot_id is not None:
        if is_emergency or is_walk_in:
            slot = await confirm_slot_booking(db, slot_id=payload.slot_id, visit_id=visit.id)
        else:
            slot = await hold_slot(
                db,
                slot_id=payload.slot_id,
                visit_id=visit.id,
                hold_minutes=settings.SLOT_HOLD_MINUTES,
            )
            hold_expires_at = slot.held_until or (
                now + timedelta(minutes=settings.SLOT_HOLD_MINUTES)
            )
        scheduled_date = slot.slot_date
        scheduled_time = slot.start_time
        if payload.doctor_id is None:
            visit.doctor_id = slot.doctor_id
    elif not is_emergency and not is_walk_in:
        hold_expires_at = now + timedelta(minutes=settings.SLOT_HOLD_MINUTES)

    appointment = Appointment(
        visit_id=visit.id,
        patient_id=payload.patient_id,
        doctor_id=visit.doctor_id,
        slot_id=payload.slot_id,
        scheduled_date=scheduled_date,
        scheduled_time=scheduled_time,
        status=appt_status,
        hold_expires_at=hold_expires_at,
        payment_verified=False,
    )
    db.add(appointment)
    await db.flush()

    token: QueueToken | None = None
    if (is_emergency or is_walk_in) and visit.doctor_id is not None:
        q_type = "emergency" if is_emergency else payload.queue_type
        if is_walk_in and payload.queue_type == "fresh":
            q_type = "walk_in"
        token = await _create_queue_token(
            db,
            visit=visit,
            doctor_id=visit.doctor_id,
            queue_date=scheduled_date,
            queue_type=q_type,
            urgency=visit.urgency,
            initial_status="ready" if is_emergency else "waiting",
        )

    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action="create",
        entity_type="appointment",
        entity_id=appointment.id,
        after={"visit": serialize_model(visit), "appointment": serialize_model(appointment)},
        ip_address=ip_address,
    )
    await db.commit()
    await db.refresh(visit)
    await db.refresh(appointment)

    if is_emergency:
        await event_bus.publish(
            "emergency_bypass",
            {
                "visit_id": str(visit.id),
                "visit_code": visit.visit_code,
                "patient_id": str(visit.patient_id),
                "doctor_id": str(visit.doctor_id) if visit.doctor_id else None,
            },
            ws_channel="ws:queue",
        )
    elif token is not None and visit.doctor_id is not None:
        await _publish_queue_snapshot(db, visit.doctor_id, scheduled_date)

    return AppointmentBookingResponse(
        visit=VisitRead.model_validate(visit),
        appointment=AppointmentRead.model_validate(appointment),
        token=QueueTokenRead.model_validate(token) if token else None,
    )


async def confirm_appointment_payment(db: AsyncSession, *, visit_id: uuid.UUID) -> Appointment | None:
    """Cross-module service called after verified payment to confirm slot and appointment."""
    appt = (
        await db.execute(
            select(Appointment).where(
                Appointment.visit_id == visit_id,
                Appointment.is_deleted.is_(False),
            )
        )
    ).scalar_one_or_none()
    if appt is None:
        return None
    visit = await db.get(Visit, visit_id)
    if appt.slot_id is not None:
        await confirm_slot_booking(db, slot_id=appt.slot_id, visit_id=visit_id)
    appt.status = "confirmed"
    appt.payment_verified = True
    appt.hold_expires_at = None
    if visit is not None and visit.status == "hold":
        visit.status = "confirmed"
    await db.flush()
    return appt


async def fail_appointment_payment(db: AsyncSession, *, visit_id: uuid.UUID) -> Appointment | None:
    """Cross-module service called when online payment fails/times out to release held slot."""
    appt = (
        await db.execute(
            select(Appointment).where(
                Appointment.visit_id == visit_id,
                Appointment.is_deleted.is_(False),
            )
        )
    ).scalar_one_or_none()
    if appt is None:
        return None
    if appt.slot_id is not None and appt.status == "held":
        await release_slot(db, slot_id=appt.slot_id)
    if appt.status == "held":
        appt.status = "expired"
    visit = await db.get(Visit, visit_id)
    if visit is not None and visit.status == "hold":
        visit.status = "expired"
    await db.flush()
    return appt


async def cancel_appointment(
    db: AsyncSession,
    *,
    appointment_id: uuid.UUID,
    reason: str,
    actor: CurrentUser,
    ip_address: str,
) -> Appointment:
    """Cancel an appointment, release its slot, and evaluate refund eligibility."""
    appt = (
        await db.execute(
            select(Appointment).where(
                Appointment.id == appointment_id,
                Appointment.is_deleted.is_(False),
            )
        )
    ).scalar_one_or_none()
    if appt is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Appointment not found")

    _assert_patient_scope(appt.patient_id, actor)

    if appt.status in ("cancelled", "completed"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot cancel appointment in status '{appt.status}'",
        )

    before = serialize_model(appt)
    now = datetime.now(timezone.utc)

    if appt.slot_id is not None:
        await release_slot(db, slot_id=appt.slot_id)

    appt.status = "cancelled"
    appt.cancellation_reason = reason
    appt.refund_eligible = bool(appt.payment_verified and appt.scheduled_date >= now.date())

    visit = await db.get(Visit, appt.visit_id)
    if visit is not None:
        visit.status = "cancelled"
        visit.cancelled_at = now

    tokens = (
        await db.execute(
            select(QueueToken).where(
                QueueToken.visit_id == appt.visit_id,
                QueueToken.is_deleted.is_(False),
                QueueToken.status.in_(["waiting", "ready"]),
            )
        )
    ).scalars().all()
    for t in tokens:
        t.status = "cancelled"

    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action="update",
        entity_type="appointment",
        entity_id=appt.id,
        before=before,
        after=serialize_model(appt),
        ip_address=ip_address,
    )
    await db.commit()
    await db.refresh(appt)

    if appt.doctor_id is not None:
        await _publish_queue_snapshot(db, appt.doctor_id, appt.scheduled_date)

    return appt


async def check_in_visit(
    db: AsyncSession,
    *,
    visit_id: uuid.UUID,
    actor: CurrentUser,
    ip_address: str,
) -> CheckInResponse:
    """Mark patient arrival, create queue token if missing, and notify nurse station."""
    visit = (
        await db.execute(select(Visit).where(Visit.id == visit_id, Visit.is_deleted.is_(False)))
    ).scalar_one_or_none()
    if visit is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Visit not found")

    before = serialize_model(visit)
    now = datetime.now(timezone.utc)
    visit.status = "checked_in"
    visit.checked_in_at = now

    appt = (
        await db.execute(
            select(Appointment).where(
                Appointment.visit_id == visit.id,
                Appointment.is_deleted.is_(False),
            )
        )
    ).scalar_one_or_none()
    if appt is not None:
        if appt.status == "expired":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Held slot expired before confirmation",
            )
        appt.status = "checked_in"
        if appt.slot_id is not None:
            await confirm_slot_booking(db, slot_id=appt.slot_id, visit_id=visit.id)

    token = (
        await db.execute(
            select(QueueToken).where(
                QueueToken.visit_id == visit.id,
                QueueToken.is_deleted.is_(False),
            )
        )
    ).scalar_one_or_none()

    if token is None and visit.doctor_id is not None:
        q_date = appt.scheduled_date if appt is not None else now.date()
        q_type = "emergency" if visit.urgency == "critical" else (
            "walk_in" if visit.booking_mode == "walk_in" else "fresh"
        )
        token = await _create_queue_token(
            db,
            visit=visit,
            doctor_id=visit.doctor_id,
            queue_date=q_date,
            queue_type=q_type,
            urgency=visit.urgency,
            initial_status="waiting",
        )

    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action="update",
        entity_type="visit_check_in",
        entity_id=visit.id,
        before=before,
        after=serialize_model(visit),
        ip_address=ip_address,
    )
    await db.commit()
    await db.refresh(visit)

    await event_bus.publish(
        "patient_checked_in",
        {"visit_id": str(visit.id), "visit_code": visit.visit_code, "patient_id": str(visit.patient_id)},
        ws_channel="ws:queue",
    )
    if visit.doctor_id is not None:
        await _publish_queue_snapshot(db, visit.doctor_id, token.queue_date if token else now.date())

    return CheckInResponse(
        visit=VisitRead.model_validate(visit),
        token=QueueTokenRead.model_validate(token) if token else None,
        nurse_station_notified=True,
    )


async def get_doctor_queue(
    db: AsyncSession,
    *,
    doctor_id: uuid.UUID,
    queue_date: date | None = None,
) -> QueueListResponse:
    """Return live priority-ordered queue for a doctor with wait-time estimates."""
    target_date = queue_date or datetime.now(timezone.utc).date()
    stmt = (
        select(QueueToken)
        .where(
            QueueToken.doctor_id == doctor_id,
            QueueToken.queue_date == target_date,
            QueueToken.status.in_(["waiting", "ready", "called"]),
            QueueToken.is_deleted.is_(False),
        )
        .order_by(QueueToken.priority_rank.asc(), QueueToken.token_number.asc())
    )
    rows = list((await db.execute(stmt)).scalars().all())

    items: list[QueueTokenRead] = []
    for idx, token in enumerate(rows):
        est = await default_wait_time_estimator.estimate_wait_minutes(position_in_queue=idx)
        dto = QueueTokenRead.model_validate(token)
        dto.position = idx + 1
        dto.estimated_wait_minutes = est
        items.append(dto)

    return QueueListResponse(
        doctor_id=doctor_id,
        queue_date=target_date,
        items=items,
        wait_model_version=default_wait_time_estimator.model_version,
    )


async def call_next_patient(
    db: AsyncSession,
    *,
    doctor_id: uuid.UUID,
    queue_date: date | None = None,
    actor: CurrentUser,
    ip_address: str,
) -> QueueTokenRead:
    """Complete current active token if any and call the highest-priority waiting patient."""
    target_date = queue_date or datetime.now(timezone.utc).date()
    now = datetime.now(timezone.utc)

    active_tokens = (
        await db.execute(
            select(QueueToken).where(
                QueueToken.doctor_id == doctor_id,
                QueueToken.queue_date == target_date,
                QueueToken.status == "called",
                QueueToken.is_deleted.is_(False),
            )
        )
    ).scalars().all()
    for active in active_tokens:
        active.status = "completed"
        prev_visit = await db.get(Visit, active.visit_id)
        if prev_visit is not None and prev_visit.status == "in_consultation":
            prev_visit.status = "completed"
            prev_visit.completed_at = now

    next_token = (
        await db.execute(
            select(QueueToken)
            .where(
                QueueToken.doctor_id == doctor_id,
                QueueToken.queue_date == target_date,
                QueueToken.status.in_(["ready", "waiting"]),
                QueueToken.is_deleted.is_(False),
            )
            .order_by(QueueToken.priority_rank.asc(), QueueToken.token_number.asc())
            .limit(1)
        )
    ).scalar_one_or_none()

    if next_token is None:
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No waiting patients in queue",
        )

    before = serialize_model(next_token)
    next_token.status = "called"
    visit = await db.get(Visit, next_token.visit_id)
    if visit is not None:
        visit.status = "in_consultation"
        visit.consultation_started_at = now

    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action="update",
        entity_type="queue_token",
        entity_id=next_token.id,
        before=before,
        after=serialize_model(next_token),
        ip_address=ip_address,
    )
    await db.commit()
    await db.refresh(next_token)

    await _publish_queue_snapshot(db, doctor_id, target_date)

    dto = QueueTokenRead.model_validate(next_token)
    dto.position = 1
    dto.estimated_wait_minutes = 0
    return dto


async def promote_visit_in_queue(
    db: AsyncSession,
    *,
    visit_id: uuid.UUID,
    urgency: str | None = None,
    queue_type: str | None = None,
) -> QueueToken | None:
    """Cross-module service: update queue priority when vitals are critical or report returns."""
    token = (
        await db.execute(
            select(QueueToken).where(
                QueueToken.visit_id == visit_id,
                QueueToken.is_deleted.is_(False),
            )
        )
    ).scalar_one_or_none()
    if token is None:
        return None
    if urgency:
        token.urgency = urgency
    if queue_type:
        token.queue_type = queue_type
    token.priority_rank = compute_priority_rank(token.urgency, token.queue_type)
    if token.status == "completed" and queue_type == "report_review":
        token.status = "ready"
    await db.flush()
    await _publish_queue_snapshot(db, token.doctor_id, token.queue_date)
    return token


async def mark_visit_vitals_ready(
    db: AsyncSession,
    *,
    visit_id: uuid.UUID,
    is_critical: bool,
) -> None:
    """Cross-module service called by Clinical when nurse saves vitals."""
    visit = await db.get(Visit, visit_id)
    if visit is None:
        return
    now = datetime.now(timezone.utc)
    visit.vitals_ready_at = now
    if visit.status in ("hold", "confirmed", "checked_in"):
        visit.status = "vitals_ready"
    if is_critical:
        visit.urgency = "critical"

    token = (
        await db.execute(
            select(QueueToken).where(
                QueueToken.visit_id == visit_id,
                QueueToken.is_deleted.is_(False),
            )
        )
    ).scalar_one_or_none()
    if token is not None:
        token.status = "ready"
        if is_critical:
            token.urgency = "critical"
            token.priority_rank = compute_priority_rank("critical", token.queue_type)
        await db.flush()
        await _publish_queue_snapshot(db, token.doctor_id, token.queue_date)
    else:
        await db.flush()


async def complete_visit_consultation(
    db: AsyncSession,
    *,
    visit_id: uuid.UUID,
    disposition: str = "completed",
) -> None:
    """Cross-module service called by Clinical when doctor finishes consultation."""
    visit = await db.get(Visit, visit_id)
    if visit is None:
        return
    now = datetime.now(timezone.utc)
    visit.status = "completed" if disposition != "admit" else "admitted"
    visit.completed_at = now

    token = (
        await db.execute(
            select(QueueToken).where(
                QueueToken.visit_id == visit_id,
                QueueToken.is_deleted.is_(False),
            )
        )
    ).scalar_one_or_none()
    if token is not None and token.status in ("waiting", "ready", "called"):
        token.status = "completed"
        await db.flush()
        await _publish_queue_snapshot(db, token.doctor_id, token.queue_date)
    else:
        await db.flush()


async def expire_held_appointments(db: AsyncSession) -> int:
    """Release expired 10-minute slot holds and mark held appointments/visits as expired."""
    released_visit_ids = await release_expired_slot_holds(db)

    now = datetime.now(timezone.utc)
    held_appts = (
        await db.execute(
            select(Appointment).where(
                Appointment.status == "held",
                Appointment.is_deleted.is_(False),
            )
        )
    ).scalars().all()

    expired_count = 0
    for appt in held_appts:
        hold_exp = appt.hold_expires_at
        is_past = False
        if hold_exp is not None:
            aware = hold_exp if hold_exp.tzinfo else hold_exp.replace(tzinfo=timezone.utc)
            is_past = aware <= now
        if appt.visit_id in released_visit_ids or is_past:
            appt.status = "expired"
            visit = await db.get(Visit, appt.visit_id)
            if visit is not None and visit.status == "hold":
                visit.status = "expired"
            expired_count += 1

    await db.commit()
    return expired_count


async def list_visits(
    db: AsyncSession,
    *,
    visit_code: str | None = None,
    patient_id: uuid.UUID | None = None,
    status_filter: str | None = None,
    actor: CurrentUser,
) -> list[Visit]:
    """List visits with optional filters; patients see only their own visits."""
    stmt = select(Visit).where(Visit.is_deleted.is_(False))
    if actor.role == "patient":
        if actor.patient_id is None:
            return []
        stmt = stmt.where(Visit.patient_id == actor.patient_id)
    if visit_code:
        stmt = stmt.where(Visit.visit_code == visit_code.strip().upper())
    if patient_id is not None:
        stmt = stmt.where(Visit.patient_id == patient_id)
    if status_filter:
        stmt = stmt.where(Visit.status == status_filter)
    stmt = stmt.order_by(Visit.created_at.desc()).limit(100)
    return list((await db.execute(stmt)).scalars().all())


async def get_visit_dto(db: AsyncSession, visit_id: uuid.UUID) -> VisitRead:
    """Cross-module service: fetch a VisitRead DTO."""
    visit = (
        await db.execute(select(Visit).where(Visit.id == visit_id, Visit.is_deleted.is_(False)))
    ).scalar_one_or_none()
    if visit is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Visit not found")
    return VisitRead.model_validate(visit)


async def list_patient_visits_summary(db: AsyncSession, patient_id: uuid.UUID) -> list[dict[str, Any]]:
    """Cross-module service consumed by patients.get_patient_history."""
    rows = (
        await db.execute(
            select(Visit)
            .where(Visit.patient_id == patient_id, Visit.is_deleted.is_(False))
            .order_by(Visit.created_at.desc())
        )
    ).scalars().all()
    return [VisitRead.model_validate(v).model_dump(mode="json") for v in rows]


async def schedule_auto_follow_up(
    db: AsyncSession,
    *,
    patient_id: uuid.UUID,
    doctor_id: uuid.UUID,
    follow_up_date: date,
    urgency: str = "routine",
    reason: str = "Report review follow-up",
) -> dict[str, Any]:
    """Cross-module helper: create an automatic confirmed follow-up visit/appointment per Section 9."""
    from app.modules.scheduling.service import get_or_generate_slots

    slots = await get_or_generate_slots(db, doctor_id=doctor_id, slot_date=follow_up_date)
    free_slot = next((s for s in slots if s.state == "free"), None)

    visit_code = await next_business_id(db, "VIS")
    visit = Visit(
        visit_code=visit_code,
        patient_id=patient_id,
        doctor_id=doctor_id,
        visit_type="OPD",
        booking_mode="follow_up",
        urgency=urgency,
        status="confirmed",
        symptoms=[],
        chief_complaint=reason,
    )
    db.add(visit)
    await db.flush()

    if free_slot is not None:
        await confirm_slot_booking(db, slot_id=free_slot.id, visit_id=visit.id)

    appt = Appointment(
        visit_id=visit.id,
        patient_id=patient_id,
        doctor_id=doctor_id,
        slot_id=free_slot.id if free_slot else None,
        scheduled_date=follow_up_date,
        scheduled_time=free_slot.start_time if free_slot else None,
        status="confirmed",
        payment_verified=True,
        metadata_json={"auto_review_follow_up": True, "reason": reason},
    )
    db.add(appt)
    await db.flush()
    return {
        "visit_id": str(visit.id),
        "visit_code": visit.visit_code,
        "scheduled_date": follow_up_date.isoformat(),
        "slot_time": free_slot.start_time.isoformat() if free_slot else None,
    }


async def reassign_doctor_appointments_and_queue(
    db: AsyncSession,
    *,
    from_doctor_id: uuid.UUID,
    to_doctor_id: uuid.UUID,
    start_date: date,
    end_date: date,
) -> int:
    """Cross-module service: reassign active appointments, visits, and queue tokens to substitute doctor."""
    appts = (
        await db.execute(
            select(Appointment).where(
                Appointment.doctor_id == from_doctor_id,
                Appointment.scheduled_date >= start_date,
                Appointment.scheduled_date <= end_date,
                Appointment.status.in_(["held", "confirmed", "checked_in"]),
                Appointment.is_deleted.is_(False),
            )
        )
    ).scalars().all()
    count = 0
    for appt in appts:
        appt.doctor_id = to_doctor_id
        visit = await db.get(Visit, appt.visit_id)
        if visit is not None:
            visit.doctor_id = to_doctor_id
        tokens = (
            await db.execute(
                select(QueueToken).where(
                    QueueToken.visit_id == appt.visit_id,
                    QueueToken.status.in_(["waiting", "ready"]),
                    QueueToken.is_deleted.is_(False),
                )
            )
        ).scalars().all()
        for tok in tokens:
            tok.doctor_id = to_doctor_id
        count += 1
    await db.flush()
    return count


async def get_opd_flow_summary(db: AsyncSession) -> dict[str, Any]:
    """Cross-module service returning live visit state counts and longest wait for admin overview."""
    now = datetime.now(timezone.utc)
    today = now.date()
    visits = (
        await db.execute(select(Visit).where(Visit.is_deleted.is_(False)).limit(500))
    ).scalars().all()
    states: dict[str, int] = {}
    for v in visits:
        states[v.status] = states.get(v.status, 0) + 1

    waiting_tokens = (
        await db.execute(
            select(QueueToken).where(
                QueueToken.queue_date == today,
                QueueToken.status.in_(["waiting", "ready"]),
                QueueToken.is_deleted.is_(False),
            )
        )
    ).scalars().all()
    longest_wait = 0
    for tok in waiting_tokens:
        created = tok.created_at if tok.created_at.tzinfo else tok.created_at.replace(tzinfo=timezone.utc)
        mins = int(max(0.0, (now - created).total_seconds() / 60.0))
        if mins > longest_wait:
            longest_wait = mins

    return {
        "total_visits": len(visits),
        "by_state": states,
        "waiting_queue_count": len(waiting_tokens),
        "longest_wait_minutes": longest_wait,
    }
