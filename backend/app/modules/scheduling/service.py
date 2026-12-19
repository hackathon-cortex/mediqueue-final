"""Scheduling service layer: profiles, rosters, leaves, slot generation, covering suggestions."""

import uuid
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import serialize_model, write_audit
from app.core.deps import CurrentUser
from app.core.events import event_bus
from app.modules.scheduling.models import (
    AppointmentSlot,
    DoctorLeave,
    DoctorProfile,
    DoctorRoster,
)
from app.modules.scheduling.schemas import (
    CoveringDoctorSuggestion,
    DoctorLeaveCreate,
    DoctorProfileRead,
    DoctorProfileUpsert,
    DoctorRosterCreate,
    DoctorRosterRead,
    DoctorScheduleResponse,
    DutyStatusResponse,
    SlotRead,
)
from app.modules.staff.service import get_staff_dto, list_doctors_dto


def _for_update(stmt: Any, db: AsyncSession) -> Any:
    """Apply row-level FOR UPDATE locking when running on PostgreSQL."""
    bind = db.get_bind()
    if bind is not None and bind.dialect.name == "postgresql":
        return stmt.with_for_update()
    return stmt


async def ensure_doctor_profile(db: AsyncSession, doctor_id: uuid.UUID) -> DoctorProfile:
    """Fetch existing DoctorProfile or auto-initialize from staff master if role is doctor."""
    profile = (
        await db.execute(
            select(DoctorProfile).where(
                DoctorProfile.doctor_id == doctor_id,
                DoctorProfile.is_deleted.is_(False),
            )
        )
    ).scalar_one_or_none()
    if profile is not None:
        return profile

    staff = await get_staff_dto(db, doctor_id)
    if staff.role_name != "doctor":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Staff member is not a doctor",
        )

    profile = DoctorProfile(
        doctor_id=staff.id,
        full_name=staff.full_name,
        department=staff.department,
        specialty=staff.specialization or staff.department,
        consultation_fee=Decimal("500.00"),
        slot_duration_minutes=15,
        duty_status="on_duty" if staff.status == "active" else "off_duty",
        assignment_type="opd",
    )
    db.add(profile)
    await db.flush()
    return profile


async def upsert_doctor_profile(
    db: AsyncSession,
    *,
    doctor_id: uuid.UUID,
    payload: DoctorProfileUpsert,
    actor: CurrentUser,
    ip_address: str,
) -> DoctorProfile:
    """Create or update a doctor's scheduling profile."""
    profile = await ensure_doctor_profile(db, doctor_id)
    before = serialize_model(profile)
    profile.specialty = payload.specialty
    profile.department = payload.department
    profile.consultation_fee = payload.consultation_fee
    profile.slot_duration_minutes = payload.slot_duration_minutes
    profile.duty_status = payload.duty_status
    profile.assignment_type = payload.assignment_type
    await db.flush()

    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action="update",
        entity_type="doctor_profile",
        entity_id=profile.id,
        before=before,
        after=serialize_model(profile),
        ip_address=ip_address,
    )
    await db.commit()
    await db.refresh(profile)
    return profile


async def add_doctor_roster(
    db: AsyncSession,
    *,
    doctor_id: uuid.UUID,
    payload: DoctorRosterCreate,
    actor: CurrentUser,
    ip_address: str,
) -> DoctorRoster:
    """Create a weekly roster entry for a doctor."""
    await ensure_doctor_profile(db, doctor_id)
    if payload.end_time <= payload.start_time:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="end_time must be after start_time",
        )

    roster = DoctorRoster(
        doctor_id=doctor_id,
        day_of_week=payload.day_of_week,
        shift=payload.shift,
        start_time=payload.start_time,
        end_time=payload.end_time,
        assignment=payload.assignment,
        is_on_call=payload.is_on_call,
    )
    db.add(roster)
    await db.flush()

    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action="create",
        entity_type="doctor_roster",
        entity_id=roster.id,
        after=serialize_model(roster),
        ip_address=ip_address,
    )
    await db.commit()
    await db.refresh(roster)
    return roster


async def suggest_covering_doctors(
    db: AsyncSession,
    *,
    doctor_id: uuid.UUID,
    target_date: date | None = None,
) -> list[CoveringDoctorSuggestion]:
    """Suggest active on-duty or on-call doctors matching the target doctor's specialty."""
    target_profile = await ensure_doctor_profile(db, doctor_id)
    check_date = target_date or datetime.now(timezone.utc).date()

    candidate_staff = await list_doctors_dto(db, specialization=target_profile.specialty)
    if not candidate_staff:
        candidate_staff = await list_doctors_dto(db, department=target_profile.department)

    suggestions: list[CoveringDoctorSuggestion] = []
    for doc in candidate_staff:
        if doc.id == doctor_id:
            continue
        prof = await ensure_doctor_profile(db, doc.id)
        if prof.duty_status == "off_duty":
            continue

        on_leave = (
            await db.execute(
                select(DoctorLeave).where(
                    DoctorLeave.doctor_id == doc.id,
                    DoctorLeave.status == "approved",
                    DoctorLeave.is_deleted.is_(False),
                    DoctorLeave.start_date <= check_date,
                    DoctorLeave.end_date >= check_date,
                )
            )
        ).scalar_one_or_none()
        if on_leave is not None:
            continue

        suggestions.append(
            CoveringDoctorSuggestion(
                doctor_id=doc.id,
                full_name=prof.full_name,
                specialty=prof.specialty,
                department=prof.department,
                duty_status=prof.duty_status,
            )
        )
    return suggestions


async def create_doctor_leave(
    db: AsyncSession,
    *,
    doctor_id: uuid.UUID,
    payload: DoctorLeaveCreate,
    actor: CurrentUser,
    ip_address: str,
) -> DoctorLeave:
    """Record a leave window; when approved, block free slots and auto-suggest covering doctor."""
    await ensure_doctor_profile(db, doctor_id)
    if payload.end_date < payload.start_date:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="end_date must not precede start_date",
        )

    covering_id = payload.covering_doctor_id
    if covering_id is None:
        suggestions = await suggest_covering_doctors(
            db, doctor_id=doctor_id, target_date=payload.start_date
        )
        if suggestions:
            covering_id = suggestions[0].doctor_id

    leave = DoctorLeave(
        doctor_id=doctor_id,
        start_date=payload.start_date,
        end_date=payload.end_date,
        reason=payload.reason,
        status=payload.status,
        covering_doctor_id=covering_id,
    )
    db.add(leave)
    await db.flush()

    if payload.status == "approved":
        slots = (
            await db.execute(
                select(AppointmentSlot).where(
                    AppointmentSlot.doctor_id == doctor_id,
                    AppointmentSlot.slot_date >= payload.start_date,
                    AppointmentSlot.slot_date <= payload.end_date,
                    AppointmentSlot.state == "free",
                    AppointmentSlot.is_deleted.is_(False),
                )
            )
        ).scalars().all()
        for slot in slots:
            slot.state = "blocked"

    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action="create",
        entity_type="doctor_leave",
        entity_id=leave.id,
        after=serialize_model(leave),
        ip_address=ip_address,
    )
    await db.commit()
    await db.refresh(leave)
    return leave


async def update_duty_status(
    db: AsyncSession,
    *,
    doctor_id: uuid.UUID,
    duty_status: str,
    actor: CurrentUser,
    ip_address: str,
) -> DutyStatusResponse:
    """Update doctor duty status; block today's free slots & suggest cover if off_duty."""
    profile = await ensure_doctor_profile(db, doctor_id)
    before = serialize_model(profile)
    profile.duty_status = duty_status
    await db.flush()

    suggestions: list[CoveringDoctorSuggestion] = []
    if duty_status == "off_duty":
        today = datetime.now(timezone.utc).date()
        free_slots = (
            await db.execute(
                select(AppointmentSlot).where(
                    AppointmentSlot.doctor_id == doctor_id,
                    AppointmentSlot.slot_date >= today,
                    AppointmentSlot.state == "free",
                    AppointmentSlot.is_deleted.is_(False),
                )
            )
        ).scalars().all()
        for slot in free_slots:
            slot.state = "blocked"
        suggestions = await suggest_covering_doctors(db, doctor_id=doctor_id, target_date=today)

    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action="update",
        entity_type="doctor_duty_status",
        entity_id=profile.id,
        before=before,
        after=serialize_model(profile),
        ip_address=ip_address,
    )
    await db.commit()
    await db.refresh(profile)
    return DutyStatusResponse(
        profile=DoctorProfileRead.model_validate(profile),
        covering_suggestions=suggestions,
    )


async def get_doctor_schedule(db: AsyncSession, doctor_id: uuid.UUID) -> DoctorScheduleResponse:
    """Return doctor profile, weekly rosters, and leaves."""
    profile = await ensure_doctor_profile(db, doctor_id)
    rosters = (
        await db.execute(
            select(DoctorRoster)
            .where(DoctorRoster.doctor_id == doctor_id, DoctorRoster.is_deleted.is_(False))
            .order_by(DoctorRoster.day_of_week, DoctorRoster.start_time)
        )
    ).scalars().all()
    leaves = (
        await db.execute(
            select(DoctorLeave)
            .where(DoctorLeave.doctor_id == doctor_id, DoctorLeave.is_deleted.is_(False))
            .order_by(DoctorLeave.start_date.desc())
        )
    ).scalars().all()
    await db.commit()
    return DoctorScheduleResponse(
        profile=DoctorProfileRead.model_validate(profile),
        rosters=[DoctorRosterRead.model_validate(r) for r in rosters],
        leaves=leaves,
    )


async def get_or_generate_slots(
    db: AsyncSession,
    *,
    doctor_id: uuid.UUID,
    slot_date: date,
) -> list[AppointmentSlot]:
    """Return slots for a doctor on a given date, generating from OPD rosters if absent."""
    profile = await ensure_doctor_profile(db, doctor_id)

    on_leave = (
        await db.execute(
            select(DoctorLeave).where(
                DoctorLeave.doctor_id == doctor_id,
                DoctorLeave.status == "approved",
                DoctorLeave.is_deleted.is_(False),
                DoctorLeave.start_date <= slot_date,
                DoctorLeave.end_date >= slot_date,
            )
        )
    ).scalar_one_or_none()
    is_blocked = profile.duty_status == "off_duty" or on_leave is not None

    existing = (
        await db.execute(
            select(AppointmentSlot)
            .where(
                AppointmentSlot.doctor_id == doctor_id,
                AppointmentSlot.slot_date == slot_date,
                AppointmentSlot.is_deleted.is_(False),
            )
            .order_by(AppointmentSlot.start_time)
        )
    ).scalars().all()

    if existing:
        now = datetime.now(timezone.utc)
        released_slots: list[AppointmentSlot] = []
        for s in existing:
            if s.state == "held" and s.held_until is not None:
                held_until = s.held_until if s.held_until.tzinfo else s.held_until.replace(tzinfo=timezone.utc)
                if held_until <= now:
                    s.state = "free"
                    s.held_until = None
                    s.held_by_visit_id = None
                    released_slots.append(s)
        await db.commit()
        for s in released_slots:
            await event_bus.publish(
                "slot_released",
                SlotRead.model_validate(s).model_dump(mode="json"),
                ws_channel="ws:slots",
            )
        return list(existing)

    rosters = (
        await db.execute(
            select(DoctorRoster).where(
                DoctorRoster.doctor_id == doctor_id,
                DoctorRoster.day_of_week == slot_date.weekday(),
                DoctorRoster.assignment == "opd",
                DoctorRoster.is_deleted.is_(False),
            )
        )
    ).scalars().all()

    if not rosters:
        # Default fallback OPD window (09:00-13:00) only if no rosters configured at all
        any_roster = (
            await db.execute(
                select(DoctorRoster.id).where(
                    DoctorRoster.doctor_id == doctor_id,
                    DoctorRoster.is_deleted.is_(False),
                )
            )
        ).first()
        if any_roster is not None:
            await db.commit()
            return []
        windows = [(time(9, 0), time(13, 0))]
    else:
        windows = [(r.start_time, r.end_time) for r in rosters]

    step = timedelta(minutes=profile.slot_duration_minutes)
    created_slots: list[AppointmentSlot] = []
    for start_t, end_t in windows:
        cursor = datetime.combine(slot_date, start_t, tzinfo=timezone.utc)
        limit_dt = datetime.combine(slot_date, end_t, tzinfo=timezone.utc)
        while cursor + step <= limit_dt:
            nxt = cursor + step
            slot = AppointmentSlot(
                doctor_id=doctor_id,
                slot_date=slot_date,
                start_time=cursor.time(),
                end_time=nxt.time(),
                state="blocked" if is_blocked else "free",
            )
            db.add(slot)
            created_slots.append(slot)
            cursor = nxt

    await db.commit()
    for s in created_slots:
        await db.refresh(s)
    return created_slots


async def hold_slot(
    db: AsyncSession,
    *,
    slot_id: uuid.UUID,
    visit_id: uuid.UUID,
    hold_minutes: int | None = None,
) -> SlotRead:
    """Cross-module service: place a timed hold on a free slot."""
    if hold_minutes is None:
        from app.modules.admin.service import get_slot_hold_minutes

        hold_minutes = await get_slot_hold_minutes(db)

    stmt = _for_update(
        select(AppointmentSlot).where(
            AppointmentSlot.id == slot_id,
            AppointmentSlot.is_deleted.is_(False),
        ),
        db,
    )
    slot = (await db.execute(stmt)).scalar_one_or_none()
    if slot is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Slot not found")

    now = datetime.now(timezone.utc)
    if slot.state == "held" and slot.held_until is not None:
        held_until = (
            slot.held_until
            if slot.held_until.tzinfo
            else slot.held_until.replace(tzinfo=timezone.utc)
        )
        if held_until <= now:
            slot.state = "free"
            slot.held_until = None
            slot.held_by_visit_id = None

    if slot.state != "free":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Slot is not available (current state: {slot.state})",
        )

    slot.state = "held"
    slot.held_until = now + timedelta(minutes=hold_minutes)
    slot.held_by_visit_id = visit_id
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Slot is no longer available",
        ) from exc

    slot_dto = SlotRead.model_validate(slot)
    await event_bus.publish(
        "slot_held",
        slot_dto.model_dump(mode="json"),
        ws_channel="ws:slots",
    )
    return slot_dto


async def confirm_slot_booking(
    db: AsyncSession,
    *,
    slot_id: uuid.UUID,
    visit_id: uuid.UUID,
) -> SlotRead:
    """Cross-module service: mark a held or free slot as booked for a visit."""
    stmt = _for_update(
        select(AppointmentSlot).where(
            AppointmentSlot.id == slot_id,
            AppointmentSlot.is_deleted.is_(False),
        ),
        db,
    )
    slot = (await db.execute(stmt)).scalar_one_or_none()
    if slot is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Slot not found")

    if slot.state == "booked" and slot.held_by_visit_id != visit_id:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Slot already booked")
    if slot.state == "held" and slot.held_by_visit_id != visit_id:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Slot is currently held by another visit",
        )
    if slot.state == "blocked":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Slot is blocked")

    slot.state = "booked"
    slot.held_until = None
    slot.held_by_visit_id = visit_id
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Slot booking conflict",
        ) from exc

    slot_dto = SlotRead.model_validate(slot)
    await event_bus.publish(
        "slot_booked",
        slot_dto.model_dump(mode="json"),
        ws_channel="ws:slots",
    )
    return slot_dto


async def release_slot(db: AsyncSession, *, slot_id: uuid.UUID) -> None:
    """Cross-module service: release a held or booked slot back to free."""
    stmt = _for_update(
        select(AppointmentSlot).where(
            AppointmentSlot.id == slot_id,
            AppointmentSlot.is_deleted.is_(False),
        ),
        db,
    )
    slot = (await db.execute(stmt)).scalar_one_or_none()
    if slot is not None and slot.state in ("held", "booked"):
        slot.state = "free"
        slot.held_until = None
        slot.held_by_visit_id = None
        await db.flush()
        await event_bus.publish(
            "slot_released",
            SlotRead.model_validate(slot).model_dump(mode="json"),
            ws_channel="ws:slots",
        )


release_slot_hold = release_slot


async def release_expired_slot_holds(db: AsyncSession) -> list[uuid.UUID]:
    """Release all slots whose hold window has expired and return released visit IDs."""
    now = datetime.now(timezone.utc)
    stmt = _for_update(
        select(AppointmentSlot).where(
            AppointmentSlot.state == "held",
            AppointmentSlot.is_deleted.is_(False),
        ),
        db,
    )
    held_slots = (await db.execute(stmt)).scalars().all()

    released_visit_ids: list[uuid.UUID] = []
    released_slots: list[AppointmentSlot] = []
    for slot in held_slots:
        if slot.held_until is None:
            continue
        held_until = (
            slot.held_until
            if slot.held_until.tzinfo
            else slot.held_until.replace(tzinfo=timezone.utc)
        )
        if held_until <= now:
            if slot.held_by_visit_id is not None:
                released_visit_ids.append(slot.held_by_visit_id)
            slot.state = "free"
            slot.held_until = None
            slot.held_by_visit_id = None
            released_slots.append(slot)
    await db.flush()
    for slot in released_slots:
        await event_bus.publish(
            "slot_released",
            SlotRead.model_validate(slot).model_dump(mode="json"),
            ws_channel="ws:slots",
        )
    return released_visit_ids


async def get_doctor_schedule_status(
    db: AsyncSession, *, doctor_id: uuid.UUID, ref_date: date | None = None
) -> dict[str, Any]:
    """Cross-module helper: return doctor's duty_status and next active roster date."""
    prof = await ensure_doctor_profile(db, doctor_id)
    base_date = ref_date or datetime.now(timezone.utc).date()
    rosters = (
        await db.execute(
            select(DoctorRoster).where(
                DoctorRoster.doctor_id == doctor_id,
                DoctorRoster.is_deleted.is_(False),
            )
        )
    ).scalars().all()
    active_days = {r.day_of_week for r in rosters}
    next_day = base_date + timedelta(days=1)
    for offset in range(1, 8):
        cand = base_date + timedelta(days=offset)
        if not active_days or cand.weekday() in active_days:
            next_day = cand
            break
    return {
        "doctor_id": doctor_id,
        "duty_status": prof.duty_status,
        "next_on_duty_date": next_day,
    }
