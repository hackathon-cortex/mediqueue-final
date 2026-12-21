"""Appointments, visits, priority queue, and timeout expiration service."""

import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import serialize_model, write_audit
from app.core.db import utc_now
from app.core.deps import CurrentUser
from app.core.events import event_bus
from app.core.ids import next_business_id
from app.modules.appointments.models import Appointment, PatientReferral, QueueToken, Visit
from app.modules.appointments.schemas import (
    AppointmentBookingResponse,
    AppointmentBookRequest,
    AppointmentPaymentConfirmResult,
    AppointmentRead,
    CancellationPreviewResponse,
    CancellationSummaryResponse,
    CheckInResponse,
    QueueListResponse,
    QueueReturnRequest,
    QueueTokenRead,
    ReferralCreateRequest,
    ReferralRead,
    ReferralResponse,
    VisitRead,
)
from app.modules.appointments.wait_time import default_wait_estimator
from app.modules.patients.schemas import PatientTempCreateRequest
from app.modules.patients.service import (
    check_registration_active,
    create_temporary_patient_inline,
    get_patient_dto,
)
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


def _as_utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def _compute_effective_priority(
    token: QueueToken,
    *,
    now: datetime,
    aging_step: int,
    max_boost: int,
) -> tuple[int, int, bool, datetime]:
    started = _as_utc(token.wait_started_at or token.created_at)
    wait_mins = max(0, int((now - started).total_seconds() // 60))
    base_rank = token.priority_rank
    if base_rank == 0:
        return 0, wait_mins, False, started
    boost = min(max_boost, wait_mins // aging_step) if aging_step > 0 else 0
    effective_rank = max(1, base_rank - boost)
    return effective_rank, wait_mins, effective_rank < base_rank, started


async def _get_active_token_for_visit(
    db: AsyncSession, visit_id: uuid.UUID
) -> QueueToken | None:
    return (
        await db.execute(
            select(QueueToken)
            .where(
                QueueToken.visit_id == visit_id,
                QueueToken.status.in_(["waiting", "ready", "called"]),
                QueueToken.is_deleted.is_(False),
            )
            .order_by(QueueToken.created_at.desc())
        )
    ).scalars().first()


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
    priority_rank: int | None = None,
    wait_started_at: datetime | None = None,
    returned_reason: str | None = None,
    returned_from_doctor_id: uuid.UUID | None = None,
    referral_id: uuid.UUID | None = None,
) -> QueueToken:
    from app.modules.admin.service import get_queue_aging_config

    token_num = await _next_token_number(db, doctor_id, queue_date)
    rank = priority_rank if priority_rank is not None else compute_priority_rank(urgency, queue_type)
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
    aging_cfg = await get_queue_aging_config(db)
    est_wait = await default_wait_estimator.estimate_minutes(
        position_in_queue=ahead_count,
        avg_consult_minutes=aging_cfg["avg_consult_minutes"],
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
        wait_started_at=wait_started_at or visit.checked_in_at or utc_now(),
        returned_reason=returned_reason,
        returned_from_doctor_id=returned_from_doctor_id,
        referral_id=referral_id,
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
    is_emergency = payload.booking_mode == "emergency" or payload.urgency == "critical"
    is_walk_in = payload.booking_mode == "walk_in"

    if payload.patient_id is None:
        if actor.role == "patient":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Patients may only act on their own appointments",
            )
        if not is_emergency:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="patient_id is required for non-emergency bookings",
            )
        temp_patient = await create_temporary_patient_inline(
            db,
            payload=payload.quick_emergency_patient or PatientTempCreateRequest(),
            actor_id=actor.id,
            actor_role=actor.role,
            ip_address=ip_address,
        )
        patient_id = temp_patient.id
    else:
        patient_id = payload.patient_id
        _assert_patient_scope(patient_id, actor)
        await get_patient_dto(db, patient_id)
        if not is_emergency:
            is_temporary, is_expired = await check_registration_active(db, patient_id)
            if not is_temporary and is_expired:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Patient registration expired; renewal and reconfirmation required",
                )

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
        patient_id=patient_id,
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
            from app.modules.admin.service import get_slot_hold_minutes

            hold_minutes = await get_slot_hold_minutes(db)
            slot = await hold_slot(
                db,
                slot_id=payload.slot_id,
                visit_id=visit.id,
                hold_minutes=hold_minutes,
            )
            hold_expires_at = slot.held_until or (
                now + timedelta(minutes=hold_minutes)
            )
        scheduled_date = slot.slot_date
        scheduled_time = slot.start_time
        if payload.doctor_id is None:
            visit.doctor_id = slot.doctor_id
    elif not is_emergency and not is_walk_in:
        from app.modules.admin.service import get_slot_hold_minutes

        hold_minutes = await get_slot_hold_minutes(db)
        hold_expires_at = now + timedelta(minutes=hold_minutes)

    appointment = Appointment(
        visit_id=visit.id,
        patient_id=patient_id,
        doctor_id=visit.doctor_id,
        slot_id=payload.slot_id,
        scheduled_date=scheduled_date,
        scheduled_time=scheduled_time,
        status=appt_status,
        hold_expires_at=hold_expires_at,
        payment_verified=False,
    )
    db.add(appointment)
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Slot already has an active appointment",
        ) from exc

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


async def confirm_appointment_payment(
    db: AsyncSession, *, visit_id: uuid.UUID
) -> AppointmentPaymentConfirmResult:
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
        return AppointmentPaymentConfirmResult(
            status="no_appointment",
            visit_id=visit_id,
        )

    visit = await db.get(Visit, visit_id)
    now = utc_now()
    is_expired = appt.status == "expired" or (
        appt.status == "held"
        and appt.hold_expires_at is not None
        and _as_utc(appt.hold_expires_at) < now
    )

    if is_expired:
        if appt.slot_id is not None:
            try:
                await confirm_slot_booking(db, slot_id=appt.slot_id, visit_id=visit_id)
            except HTTPException as exc:
                if exc.status_code == status.HTTP_409_CONFLICT:
                    appt.refund_eligible = True
                    if visit is not None:
                        visit.status = "refund_required"
                    await db.flush()
                    return AppointmentPaymentConfirmResult(
                        status="refund_required",
                        appointment_id=appt.id,
                        visit_id=visit_id,
                        slot_id=appt.slot_id,
                        reason="Slot expired and no longer available",
                    )
                raise

        appt.status = "confirmed"
        appt.payment_verified = True
        appt.hold_expires_at = None
        if visit is not None and visit.status in ("hold", "expired"):
            visit.status = "confirmed"
        await db.flush()
        return AppointmentPaymentConfirmResult(
            status="rebooked",
            appointment_id=appt.id,
            visit_id=visit_id,
            slot_id=appt.slot_id,
        )

    if appt.slot_id is not None:
        await confirm_slot_booking(db, slot_id=appt.slot_id, visit_id=visit_id)
    appt.status = "confirmed"
    appt.payment_verified = True
    appt.hold_expires_at = None
    if visit is not None and visit.status == "hold":
        visit.status = "confirmed"
    await db.flush()
    return AppointmentPaymentConfirmResult(
        status="confirmed",
        appointment_id=appt.id,
        visit_id=visit_id,
        slot_id=appt.slot_id,
    )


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


def _scheduled_datetime_utc(appt: Appointment) -> datetime:
    t = appt.scheduled_time or datetime.min.time()
    return datetime.combine(appt.scheduled_date, t, tzinfo=timezone.utc)


async def preview_visit_cancellation(
    db: AsyncSession,
    *,
    visit_id: uuid.UUID,
    actor: CurrentUser,
) -> CancellationPreviewResponse:
    """Return read-only refund preview and eligibility strictly for one visit_id."""
    from app.modules.billing.service import preview_visit_cancellation as billing_preview

    visit = await db.get(Visit, visit_id)
    if visit is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Visit not found")
    _assert_patient_scope(visit.patient_id, actor)

    appt = (
        await db.execute(
            select(Appointment)
            .where(Appointment.visit_id == visit_id)
            .order_by(Appointment.created_at.desc())
        )
    ).scalars().first()
    if appt is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Appointment not found")

    can_cancel = True
    block_reason: str | None = None
    if appt.status in ("cancelled", "completed") or appt.is_deleted:
        can_cancel = False
        block_reason = f"Appointment is already '{appt.status}'"
    elif actor.role == "patient" and (
        appt.status in ("checked_in", "in_consultation")
        or visit.status in ("checked_in", "in_consultation", "completed")
    ):
        can_cancel = False
        block_reason = "Only staff can cancel after check-in or consultation start"

    b_prev = await billing_preview(
        db,
        visit_id=visit_id,
        scheduled_dt=_scheduled_datetime_utc(appt),
    )
    return CancellationPreviewResponse(
        visit_id=visit.id,
        visit_code=visit.visit_code,
        appointment_id=appt.id,
        appointment_status=appt.status,
        bill_status=b_prev["bill_status"],
        paid_total=b_prev["paid_total"],
        refund_percent=b_prev["refund_percent"],
        refund_amount=b_prev["refund_amount"],
        refund_cutoff_hours=b_prev["refund_cutoff_hours"],
        policy_status=b_prev["policy_status"],
        can_cancel=can_cancel,
        block_reason=block_reason,
    )


async def cancel_appointment(
    db: AsyncSession,
    *,
    appointment_id: uuid.UUID,
    reason: str,
    actor: CurrentUser,
    ip_address: str,
) -> CancellationSummaryResponse:
    """Atomically cancel an appointment, visit, slot, tokens, orders, admission, billing, and reminders."""
    from app.modules.beds.service import cancel_visit_admission
    from app.modules.billing.service import cancel_visit_billing
    from app.modules.lab.service import cancel_visit_lab_orders
    from app.modules.notifications.service import cancel_visit_reminders
    from app.modules.patients.service import get_patient_dto
    from app.modules.prescriptions.service import cancel_visit_prescriptions
    from app.modules.radiology.service import cancel_visit_radiology_orders

    appt = (
        await db.execute(select(Appointment).where(Appointment.id == appointment_id))
    ).scalar_one_or_none()
    if appt is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Appointment not found")

    _assert_patient_scope(appt.patient_id, actor)

    if appt.status in ("cancelled", "completed") or appt.is_deleted:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot cancel appointment in status '{appt.status}'",
        )

    visit = await db.get(Visit, appt.visit_id)
    if actor.role == "patient" and (
        appt.status in ("checked_in", "in_consultation")
        or (visit is not None and visit.status in ("checked_in", "in_consultation", "completed"))
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only staff may cancel an appointment after check-in or consultation start",
        )

    now = datetime.now(timezone.utc)
    scheduled_dt = _scheduled_datetime_utc(appt)
    visit_code = visit.visit_code if visit is not None else ""
    slot_released = False

    try:
        before_appt = serialize_model(appt)

        # 1. Release slot (scheduling.release_slot publishes ws:slots slot_released)
        if appt.slot_id is not None:
            await release_slot(db, slot_id=appt.slot_id)
            slot_released = True

        # 2. Cancel unstarted clinical orders strictly for THIS visit_id
        lab_res = await cancel_visit_lab_orders(
            db, visit_id=appt.visit_id, reason=reason, actor=actor, ip_address=ip_address
        )
        rad_res = await cancel_visit_radiology_orders(
            db, visit_id=appt.visit_id, reason=reason, actor=actor, ip_address=ip_address
        )
        rx_res = await cancel_visit_prescriptions(
            db, visit_id=appt.visit_id, reason=reason, actor=actor, ip_address=ip_address
        )
        orders_cancelled = (
            lab_res["cancelled"] + rad_res["cancelled"] + rx_res["cancelled"]
        )
        orders_not_cancelled = (
            lab_res["not_cancelled"] + rad_res["not_cancelled"] + rx_res["not_cancelled"]
        )
        kept_refs = {item["id"] for item in orders_not_cancelled} | {
            item["code"] for item in orders_not_cancelled
        }

        # 3. Release any waiting/reserved admission strictly for THIS visit_id
        adm_res = await cancel_visit_admission(
            db, visit_id=appt.visit_id, reason=reason, actor=actor, ip_address=ip_address
        )

        # 4. Billing cascade strictly for THIS visit_id (void unpaid / refund / credit note / cancel discounts)
        bill_res = await cancel_visit_billing(
            db,
            visit_id=appt.visit_id,
            reason=reason,
            scheduled_dt=scheduled_dt,
            kept_order_refs=kept_refs,
            actor=actor,
            ip_address=ip_address,
        )

        # 5. Cancel queued reminders strictly for THIS visit_id
        reminders_cancelled = await cancel_visit_reminders(
            db, visit_id=appt.visit_id, actor=actor, ip_address=ip_address
        )

        # 6. Soft-delete appointment, visit, and waiting/ready queue tokens
        appt.status = "cancelled"
        appt.cancellation_reason = reason
        appt.refund_eligible = bool(bill_res["refund_amount"] > 0)
        appt.is_deleted = True
        appt.deleted_at = now
        appt.deleted_by = actor.id

        if visit is not None:
            before_visit = serialize_model(visit)
            visit.status = "cancelled"
            visit.cancelled_at = now
            visit.is_deleted = True
            visit.deleted_at = now
            visit.deleted_by = actor.id
            await write_audit(
                db,
                user_id=actor.id,
                user_role=actor.role,
                action="delete",
                entity_type="visit",
                entity_id=visit.id,
                before=before_visit,
                after={**serialize_model(visit), "reason": reason},
                ip_address=ip_address,
            )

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
            t.is_deleted = True
            t.deleted_at = now
            t.deleted_by = actor.id

        await write_audit(
            db,
            user_id=actor.id,
            user_role=actor.role,
            action="delete",
            entity_type="appointment",
            entity_id=appt.id,
            before=before_appt,
            after=serialize_model(appt),
            ip_address=ip_address,
        )

        await db.commit()
    except HTTPException:
        await db.rollback()
        raise
    except Exception:
        await db.rollback()
        raise

    # Post-commit broadcasts & notifications
    if appt.doctor_id is not None:
        await _publish_queue_snapshot(db, appt.doctor_id, appt.scheduled_date)

    if adm_res["released"]:
        await event_bus.publish(
            "admission_reservation_released",
            {
                "visit_id": str(appt.visit_id),
                "visit_code": visit_code,
                "released_beds": ", ".join(adm_res["released_beds"]) or "waiting list",
            },
            ws_channel="ws:beds",
        )

    try:
        patient = await get_patient_dto(db, appt.patient_id)
        await event_bus.publish(
            "appointment_cancelled",
            {
                "visit_id": str(appt.visit_id),
                "visit_code": visit_code,
                "patient_id": str(appt.patient_id),
                "phone": patient.phone,
                "refund_amount": str(bill_res["refund_amount"]),
                "refund_status": bill_res["refund_status"] or "none",
            },
        )
    except Exception:
        pass

    return CancellationSummaryResponse(
        appointment_id=appt.id,
        visit_id=appt.visit_id,
        visit_code=visit_code,
        status="cancelled",
        appointment_status="cancelled",
        slot_released=slot_released,
        bill_status=bill_res["bill_status"],
        refund_amount=bill_res["refund_amount"],
        refund_status=bill_res["refund_status"],
        refund_percent=bill_res["refund_percent"],
        credit_note_number=bill_res["credit_note_number"],
        discounts_cancelled=bill_res["discounts_cancelled"],
        admission_released=bool(adm_res["released"]),
        released_beds=adm_res["released_beds"],
        orders_cancelled=orders_cancelled,
        orders_not_cancelled=orders_not_cancelled,
        reminders_cancelled=reminders_cancelled,
    )


async def cancel_visit(
    db: AsyncSession,
    *,
    visit_id: uuid.UUID,
    reason: str,
    actor: CurrentUser,
    ip_address: str,
) -> CancellationSummaryResponse:
    """Cancel a visit by resolving its latest appointment (including soft-deleted for 409 idempotency)."""
    appt = (
        await db.execute(
            select(Appointment)
            .where(Appointment.visit_id == visit_id)
            .order_by(Appointment.created_at.desc())
        )
    ).scalars().first()
    if appt is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Appointment not found")
    return await cancel_appointment(
        db,
        appointment_id=appt.id,
        reason=reason,
        actor=actor,
        ip_address=ip_address,
    )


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

    if visit.visit_type != "EMERGENCY" and visit.urgency != "critical":
        is_temporary, is_expired = await check_registration_active(db, visit.patient_id)
        if not is_temporary and is_expired:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Patient registration expired; renewal and reconfirmation required",
            )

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

    token = await _get_active_token_for_visit(db, visit.id)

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
    """Return live priority-ordered queue for a doctor with starvation prevention and wait-time estimates."""
    from app.modules.admin.service import get_queue_aging_config

    target_date = queue_date or utc_now().date()
    now = utc_now()
    aging_cfg = await get_queue_aging_config(db)
    aging_step = aging_cfg["aging_step_minutes"]
    max_boost = aging_cfg["max_boost"]
    avg_consult_minutes = aging_cfg["avg_consult_minutes"]

    stmt = select(QueueToken).where(
        QueueToken.doctor_id == doctor_id,
        QueueToken.queue_date == target_date,
        QueueToken.status.in_(["waiting", "ready", "called"]),
        QueueToken.is_deleted.is_(False),
    )
    rows = list((await db.execute(stmt)).scalars().all())

    scored: list[tuple[tuple[int, int, datetime, int], QueueToken, int, int, bool]] = []
    for tok in rows:
        eff_rank, wait_mins, boosted, started = _compute_effective_priority(
            tok,
            now=now,
            aging_step=aging_step,
            max_boost=max_boost,
        )
        sort_key = (0 if tok.status == "called" else 1, eff_rank, started, tok.token_number)
        scored.append((sort_key, tok, eff_rank, wait_mins, boosted))

    scored.sort(key=lambda entry: entry[0])

    items: list[QueueTokenRead] = []
    for idx, (_, token, eff_rank, wait_mins, boosted) in enumerate(scored):
        est = await default_wait_estimator.estimate_minutes(
            position_in_queue=idx,
            avg_consult_minutes=avg_consult_minutes,
        )
        dto = QueueTokenRead.model_validate(token)
        dto.position = idx + 1
        dto.estimated_wait_minutes = est
        dto.wait_started_at = token.wait_started_at or token.created_at
        dto.wait_minutes = wait_mins
        dto.effective_priority_rank = eff_rank
        dto.starvation_boosted = boosted
        items.append(dto)

    return QueueListResponse(
        doctor_id=doctor_id,
        queue_date=target_date,
        items=items,
        wait_model_version=default_wait_estimator.model_version,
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
    from app.modules.admin.service import get_queue_aging_config

    target_date = queue_date or utc_now().date()
    now = utc_now()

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

    waiting_rows = list(
        (
            await db.execute(
                select(QueueToken).where(
                    QueueToken.doctor_id == doctor_id,
                    QueueToken.queue_date == target_date,
                    QueueToken.status.in_(["ready", "waiting"]),
                    QueueToken.is_deleted.is_(False),
                )
            )
        ).scalars().all()
    )

    if not waiting_rows:
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No waiting patients in queue",
        )

    aging_cfg = await get_queue_aging_config(db)
    aging_step = aging_cfg["aging_step_minutes"]
    max_boost = aging_cfg["max_boost"]

    scored: list[tuple[tuple[int, datetime, int], QueueToken, int, int, bool]] = []
    for tok in waiting_rows:
        eff_rank, wait_mins, boosted, started = _compute_effective_priority(
            tok,
            now=now,
            aging_step=aging_step,
            max_boost=max_boost,
        )
        scored.append(((eff_rank, started, tok.token_number), tok, eff_rank, wait_mins, boosted))

    scored.sort(key=lambda entry: entry[0])
    _, next_token, eff_rank, wait_mins, boosted = scored[0]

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
    dto.wait_started_at = next_token.wait_started_at or next_token.created_at
    dto.wait_minutes = wait_mins
    dto.effective_priority_rank = eff_rank
    dto.starvation_boosted = boosted
    return dto


async def return_wrong_assignment(
    db: AsyncSession,
    *,
    token_id: uuid.UUID,
    payload: QueueReturnRequest,
    actor: CurrentUser,
    ip_address: str,
) -> QueueTokenRead:
    """Return a wrongly assigned patient token without charging a second consultation."""
    token = (
        await db.execute(
            select(QueueToken).where(
                QueueToken.id == token_id,
                QueueToken.is_deleted.is_(False),
            )
        )
    ).scalar_one_or_none()
    if token is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Queue token not found")
    if token.status not in ("waiting", "ready", "called"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot return queue token in status '{token.status}'",
        )

    visit = (
        await db.execute(
            select(Visit).where(Visit.id == token.visit_id, Visit.is_deleted.is_(False))
        )
    ).scalar_one_or_none()
    if visit is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Visit not found")

    before = serialize_model(token)
    old_doctor_id = token.doctor_id
    old_status = token.status
    preserved_wait_started_at = token.wait_started_at or token.created_at

    token.status = "returned"
    token.returned_reason = payload.reason
    token.returned_from_doctor_id = old_doctor_id

    result_token: QueueToken = token
    if payload.target_doctor_id is not None:
        await ensure_doctor_profile(db, payload.target_doctor_id)
        visit.doctor_id = payload.target_doctor_id
        new_status = "waiting" if old_status == "waiting" else "ready"
        if visit.status == "in_consultation":
            visit.status = "vitals_ready" if new_status == "ready" else "checked_in"
        result_token = await _create_queue_token(
            db,
            visit=visit,
            doctor_id=payload.target_doctor_id,
            queue_date=token.queue_date,
            queue_type=token.queue_type,
            urgency=token.urgency,
            initial_status=new_status,
            priority_rank=token.priority_rank,
            wait_started_at=preserved_wait_started_at,
            returned_reason=payload.reason,
            returned_from_doctor_id=old_doctor_id,
        )
    else:
        visit.status = "awaiting_reassignment"

    after_data = serialize_model(token)
    if payload.target_department:
        after_data["target_department"] = payload.target_department
    if payload.target_doctor_id is not None:
        after_data["new_token_id"] = str(result_token.id)

    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action="update",
        entity_type="queue_token",
        entity_id=token.id,
        before=before,
        after=after_data,
        ip_address=ip_address,
    )
    await db.commit()
    await db.refresh(result_token)

    await _publish_queue_snapshot(db, old_doctor_id, token.queue_date)
    if payload.target_doctor_id is not None and payload.target_doctor_id != old_doctor_id:
        await _publish_queue_snapshot(db, payload.target_doctor_id, token.queue_date)

    return QueueTokenRead.model_validate(result_token)


async def refer_patient(
    db: AsyncSession,
    *,
    visit_id: uuid.UUID,
    payload: ReferralCreateRequest,
    actor: CurrentUser,
    ip_address: str,
) -> ReferralResponse:
    """Refer an active visit to another doctor/department, preserving visit_id and issuing a new token."""
    visit = (
        await db.execute(select(Visit).where(Visit.id == visit_id, Visit.is_deleted.is_(False)))
    ).scalar_one_or_none()
    if visit is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Visit not found")

    target_profile = await ensure_doctor_profile(db, payload.to_doctor_id)
    active_token = await _get_active_token_for_visit(db, visit.id)

    from_doctor_id = (
        (active_token.doctor_id if active_token is not None else visit.doctor_id)
        or actor.staff_id
        or actor.id
    )
    q_date = active_token.queue_date if active_token is not None else utc_now().date()

    if active_token is not None:
        active_token.status = "referred"

    referral = PatientReferral(
        visit_id=visit.id,
        patient_id=visit.patient_id,
        from_doctor_id=from_doctor_id,
        to_doctor_id=payload.to_doctor_id,
        to_department=payload.to_department or target_profile.department,
        reason=payload.reason,
        urgency=payload.urgency,
        status="active",
        referred_by=actor.id,
        referred_at=utc_now(),
    )
    db.add(referral)
    await db.flush()

    visit.doctor_id = payload.to_doctor_id
    if visit.status == "in_consultation":
        visit.status = "vitals_ready"

    new_token = await _create_queue_token(
        db,
        visit=visit,
        doctor_id=payload.to_doctor_id,
        queue_date=q_date,
        queue_type="referral",
        urgency=payload.urgency,
        initial_status="ready",
        priority_rank=compute_priority_rank(payload.urgency, "referral"),
        referral_id=referral.id,
    )
    referral.new_token_id = new_token.id
    await db.flush()

    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action="create",
        entity_type="patient_referral",
        entity_id=referral.id,
        after=serialize_model(referral),
        ip_address=ip_address,
    )
    await db.commit()
    await db.refresh(referral)
    await db.refresh(new_token)

    if from_doctor_id != payload.to_doctor_id:
        await _publish_queue_snapshot(db, from_doctor_id, q_date)
    await _publish_queue_snapshot(db, payload.to_doctor_id, q_date)

    return ReferralResponse(
        referral=ReferralRead.model_validate(referral),
        token=QueueTokenRead.model_validate(new_token),
    )


async def promote_visit_in_queue(
    db: AsyncSession,
    *,
    visit_id: uuid.UUID,
    urgency: str | None = None,
    queue_type: str | None = None,
) -> QueueToken | None:
    """Cross-module service: update queue priority when vitals are critical or report returns."""
    token = await _get_active_token_for_visit(db, visit_id)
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

    token = await _get_active_token_for_visit(db, visit_id)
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

    token = await _get_active_token_for_visit(db, visit_id)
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


async def enrich_visits(db: AsyncSession, visits: list[Visit]) -> list[VisitRead]:
    """Attach appointment ID, slot date/time, and hold expiry to VisitRead items."""
    if not visits:
        return []
    visit_ids = [v.id for v in visits]
    appts = (
        await db.execute(
            select(Appointment).where(
                Appointment.visit_id.in_(visit_ids),
                Appointment.is_deleted.is_(False),
            )
        )
    ).scalars().all()
    appt_by_visit = {a.visit_id: a for a in appts}
    result: list[VisitRead] = []
    for v in visits:
        base = VisitRead.model_validate(v)
        appt = appt_by_visit.get(v.id)
        if appt is not None:
            base.appointment_id = appt.id
            base.scheduled_date = appt.scheduled_date
            base.scheduled_time = appt.scheduled_time
            base.hold_expires_at = appt.hold_expires_at
        result.append(base)
    return result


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
        started = _as_utc(tok.wait_started_at or tok.created_at)
        mins = int(max(0.0, (now - started).total_seconds() / 60.0))
        if mins > longest_wait:
            longest_wait = mins

    return {
        "total_visits": len(visits),
        "by_state": states,
        "waiting_queue_count": len(waiting_tokens),
        "longest_wait_minutes": longest_wait,
    }


async def relink_patient_records(
    db: AsyncSession,
    *,
    source_patient_id: uuid.UUID,
    target_patient_id: uuid.UUID,
    target_patient_code: str,
) -> dict[str, int]:
    """Relink visits, appointments, queue tokens, and referrals during temporary patient merge."""
    del target_patient_code
    visits = (
        await db.execute(select(Visit).where(Visit.patient_id == source_patient_id))
    ).scalars().all()
    for row in visits:
        row.patient_id = target_patient_id

    appts = (
        await db.execute(select(Appointment).where(Appointment.patient_id == source_patient_id))
    ).scalars().all()
    for row in appts:
        row.patient_id = target_patient_id

    tokens = (
        await db.execute(select(QueueToken).where(QueueToken.patient_id == source_patient_id))
    ).scalars().all()
    for row in tokens:
        row.patient_id = target_patient_id

    referrals = (
        await db.execute(
            select(PatientReferral).where(PatientReferral.patient_id == source_patient_id)
        )
    ).scalars().all()
    for row in referrals:
        row.patient_id = target_patient_id

    await db.flush()
    return {
        "visits": len(visits),
        "appointments": len(appts),
        "queue_tokens": len(tokens),
        "referrals": len(referrals),
    }
