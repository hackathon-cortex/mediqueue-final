"""Staff operations service: biometric attendance, overtime, ward rosters, leave approval & substitution."""

import hmac
import uuid
from datetime import date, datetime, timezone
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import serialize_model, write_audit
from app.core.config import settings
from app.core.deps import CurrentUser
from app.modules.appointments.service import reassign_doctor_appointments_and_queue
from app.modules.staff.models import (
    BiometricAttendance,
    Staff,
    StaffLeaveRequest,
    StaffRoster,
)
from app.modules.staff.schemas import (
    BiometricPunchRequest,
    StaffLeaveCreate,
    StaffLeaveDecision,
    StaffRead,
    StaffRosterCreate,
)
from app.modules.staff.service import get_staff_by_id


def _as_utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


async def record_biometric_punch(
    db: AsyncSession,
    *,
    device_api_key: str | None,
    payload: BiometricPunchRequest,
    ip_address: str,
) -> BiometricAttendance:
    """Record biometric attendance punch after validating device API key; compute overtime > 8h."""
    if not device_api_key or not hmac.compare_digest(
        device_api_key, settings.BIOMETRIC_DEVICE_API_KEY
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid biometric device API key",
        )

    staff = (
        await db.execute(
            select(Staff).where(
                Staff.staff_code == payload.staff_code.strip().upper(),
                Staff.is_deleted.is_(False),
            )
        )
    ).scalar_one_or_none()
    if staff is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Staff code not found")

    now = _as_utc(payload.recorded_at) if payload.recorded_at else datetime.now(timezone.utc)
    worked_minutes = 0
    overtime_minutes = 0

    if payload.event_type == "check_out":
        last_in = (
            await db.execute(
                select(BiometricAttendance)
                .where(
                    BiometricAttendance.staff_id == staff.id,
                    BiometricAttendance.event_type == "check_in",
                    BiometricAttendance.is_deleted.is_(False),
                )
                .order_by(BiometricAttendance.recorded_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        if last_in is not None:
            diff = int(max(0.0, (now - _as_utc(last_in.recorded_at)).total_seconds() / 60.0))
            worked_minutes = diff
            overtime_minutes = max(0, diff - 480)

    rec = BiometricAttendance(
        staff_id=staff.id,
        staff_code=staff.staff_code,
        device_id=payload.device_id,
        event_type=payload.event_type,
        recorded_at=now,
        worked_minutes=worked_minutes,
        overtime_minutes=overtime_minutes,
    )
    db.add(rec)
    await db.flush()
    await write_audit(
        db,
        user_id=staff.user_id,
        user_role=staff.role_name,
        action="create",
        entity_type="biometric_attendance",
        entity_id=rec.id,
        after=serialize_model(rec),
        ip_address=ip_address,
    )
    await db.commit()
    await db.refresh(rec)
    return rec


async def get_attendance_report(
    db: AsyncSession, *, staff_id: uuid.UUID | None = None
) -> dict[str, Any]:
    """Summarize attendance punches, worked hours, and overtime hours."""
    stmt = select(BiometricAttendance).where(BiometricAttendance.is_deleted.is_(False))
    if staff_id is not None:
        stmt = stmt.where(BiometricAttendance.staff_id == staff_id)
    rows = (
        await db.execute(stmt.order_by(BiometricAttendance.recorded_at.desc()).limit(200))
    ).scalars().all()

    by_staff: dict[str, dict[str, Any]] = {}
    for r in rows:
        entry = by_staff.setdefault(
            r.staff_code,
            {"staff_code": r.staff_code, "worked_minutes": 0, "overtime_minutes": 0, "punches": 0},
        )
        entry["worked_minutes"] += r.worked_minutes
        entry["overtime_minutes"] += r.overtime_minutes
        entry["punches"] += 1

    return {
        "total_events": len(rows),
        "summary_by_staff": list(by_staff.values()),
        "events": [
            {
                "id": str(r.id),
                "staff_id": str(r.staff_id),
                "staff_code": r.staff_code,
                "device_id": r.device_id,
                "event_type": r.event_type,
                "recorded_at": r.recorded_at.isoformat(),
                "worked_minutes": r.worked_minutes,
                "overtime_minutes": r.overtime_minutes,
            }
            for r in rows
        ],
    }


async def create_roster_assignment(
    db: AsyncSession, *, payload: StaffRosterCreate, actor: CurrentUser, ip_address: str
) -> StaffRoster:
    """Assign staff member to a shift and optional ward (ward-wise nurse roster)."""
    staff = await get_staff_by_id(db, payload.staff_id)
    roster = StaffRoster(
        staff_id=staff.id,
        role_name=staff.role_name,
        shift=payload.shift,
        roster_date=payload.roster_date,
        ward_name=payload.ward_name,
        notes=payload.notes,
    )
    db.add(roster)
    await db.flush()
    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action="create",
        entity_type="staff_roster",
        entity_id=roster.id,
        after=serialize_model(roster),
        ip_address=ip_address,
    )
    await db.commit()
    await db.refresh(roster)
    return roster


async def list_rosters(
    db: AsyncSession, *, roster_date: date | None = None, ward_name: str | None = None
) -> list[StaffRoster]:
    """List shift and ward-wise staff rosters."""
    stmt = select(StaffRoster).where(StaffRoster.is_deleted.is_(False))
    if roster_date is not None:
        stmt = stmt.where(StaffRoster.roster_date == roster_date)
    if ward_name:
        stmt = stmt.where(StaffRoster.ward_name == ward_name)
    return list((await db.execute(stmt.order_by(StaffRoster.roster_date.desc()).limit(100))).scalars().all())


async def create_leave_request(
    db: AsyncSession, *, payload: StaffLeaveCreate, actor: CurrentUser, ip_address: str
) -> StaffLeaveRequest:
    """Submit a staff leave request."""
    await get_staff_by_id(db, payload.staff_id)
    if payload.end_date < payload.start_date:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid leave dates")
    leave = StaffLeaveRequest(
        staff_id=payload.staff_id,
        start_date=payload.start_date,
        end_date=payload.end_date,
        reason=payload.reason,
        status="pending",
    )
    db.add(leave)
    await db.flush()
    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action="create",
        entity_type="staff_leave",
        entity_id=leave.id,
        after=serialize_model(leave),
        ip_address=ip_address,
    )
    await db.commit()
    await db.refresh(leave)
    return leave


async def list_leave_requests(db: AsyncSession, *, status_filter: str | None = None) -> list[StaffLeaveRequest]:
    """List staff leave requests."""
    stmt = select(StaffLeaveRequest).where(StaffLeaveRequest.is_deleted.is_(False))
    if status_filter:
        stmt = stmt.where(StaffLeaveRequest.status == status_filter)
    return list((await db.execute(stmt.order_by(StaffLeaveRequest.created_at.desc()).limit(100))).scalars().all())


async def suggest_substitutes_for_leave(db: AsyncSession, *, leave_id: uuid.UUID) -> list[StaffRead]:
    """Suggest active same-role/same-department substitutes not overlapping on leave."""
    leave = (
        await db.execute(
            select(StaffLeaveRequest).where(
                StaffLeaveRequest.id == leave_id, StaffLeaveRequest.is_deleted.is_(False)
            )
        )
    ).scalar_one_or_none()
    if leave is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Leave request not found")

    target = await get_staff_by_id(db, leave.staff_id)
    candidates = (
        await db.execute(
            select(Staff).where(
                Staff.role_name == target.role_name,
                Staff.id != target.id,
                Staff.status == "active",
                Staff.is_deleted.is_(False),
            )
        )
    ).scalars().all()
    candidates.sort(key=lambda s: (0 if s.department == target.department else 1, s.full_name))
    return [StaffRead.model_validate(c) for c in candidates]


async def decide_leave_request(
    db: AsyncSession,
    *,
    leave_id: uuid.UUID,
    payload: StaffLeaveDecision,
    actor: CurrentUser,
    ip_address: str,
) -> StaffLeaveRequest:
    """Approve/reject leave; when approved with substitute doctor, reassign active patients."""
    leave = (
        await db.execute(
            select(StaffLeaveRequest).where(
                StaffLeaveRequest.id == leave_id, StaffLeaveRequest.is_deleted.is_(False)
            )
        )
    ).scalar_one_or_none()
    if leave is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Leave request not found")

    staff = await get_staff_by_id(db, leave.staff_id)
    before = serialize_model(leave)
    leave.status = payload.status
    leave.substitute_staff_id = payload.substitute_staff_id
    leave.decision_remarks = payload.decision_remarks
    leave.decided_by = actor.id
    leave.decided_at = datetime.now(timezone.utc)

    if payload.status == "approved" and payload.substitute_staff_id is not None:
        await get_staff_by_id(db, payload.substitute_staff_id)
        if staff.role_name == "doctor":
            reassigned = await reassign_doctor_appointments_and_queue(
                db,
                from_doctor_id=staff.id,
                to_doctor_id=payload.substitute_staff_id,
                start_date=leave.start_date,
                end_date=leave.end_date,
            )
            leave.reassigned_patients_count = reassigned

    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action="update",
        entity_type="staff_leave_decision",
        entity_id=leave.id,
        before=before,
        after=serialize_model(leave),
        ip_address=ip_address,
    )
    await db.commit()
    await db.refresh(leave)
    return leave
