"""Beds, admissions, transfers, discharge, housekeeping tasks, and daily charge billing service."""

import math
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import serialize_model, write_audit
from app.core.deps import CurrentUser
from app.core.events import event_bus
from app.core.ids import next_business_id
from app.modules.appointments.service import get_visit_dto
from app.modules.beds.models import Admission, Bed, BedEvent, HospitalTask
from app.modules.beds.pdf import generate_discharge_summary_pdf
from app.modules.beds.schemas import (
    AdmissionCreate,
    BedCheckInRequest,
    BedCreate,
    BedMetricsResponse,
    BedRead,
    BedReserveRequest,
    BedStatusUpdateRequest,
    BedTransferRequest,
    DischargeRequest,
    TaskCreate,
    TaskStatusUpdate,
)
from app.modules.billing.service import add_charge, get_visit_billing_balance
from app.modules.patients.service import get_patient_dto

DEFAULT_BEDS: list[dict[str, Any]] = [
    {"bed_code": "GEN-101", "ward_name": "General Ward", "bed_type": "general", "floor_number": 1, "equipment": ["oxygen"], "daily_charge": Decimal("1200.00")},
    {"bed_code": "GEN-102", "ward_name": "General Ward", "bed_type": "general", "floor_number": 1, "equipment": ["oxygen"], "daily_charge": Decimal("1200.00")},
    {"bed_code": "SEMI-201", "ward_name": "Semi-Private Ward", "bed_type": "semi_private", "floor_number": 2, "equipment": ["oxygen", "suction"], "daily_charge": Decimal("2500.00")},
    {"bed_code": "PVT-301", "ward_name": "Private Suite", "bed_type": "private", "floor_number": 3, "equipment": ["oxygen", "monitor"], "daily_charge": Decimal("4500.00")},
    {"bed_code": "ICU-01", "ward_name": "Intensive Care Unit", "bed_type": "icu", "floor_number": 2, "equipment": ["monitor", "ventilator", "oxygen"], "daily_charge": Decimal("7500.00")},
    {"bed_code": "HDU-01", "ward_name": "High Dependency Unit", "bed_type": "hdu", "floor_number": 2, "equipment": ["monitor", "oxygen"], "daily_charge": Decimal("5000.00")},
    {"bed_code": "ISO-01", "ward_name": "Isolation Ward", "bed_type": "isolation", "floor_number": 4, "equipment": ["oxygen", "hepa"], "daily_charge": Decimal("4000.00")},
    {"bed_code": "ER-01", "ward_name": "Emergency Bay", "bed_type": "emergency", "floor_number": 0, "equipment": ["monitor", "oxygen", "defibrillator"], "daily_charge": Decimal("2000.00")},
]

ALLOWED_BED_TRANSITIONS: dict[str, set[str]] = {
    "available": {"reserved", "occupied", "maintenance"},
    "reserved": {"occupied", "available", "maintenance"},
    "occupied": {"pending_discharge", "cleaning"},
    "pending_discharge": {"cleaning"},
    "cleaning": {"available", "maintenance"},
    "maintenance": {"available", "cleaning"},
}


def _for_update(stmt: Any, db: AsyncSession) -> Any:
    """Apply SELECT ... FOR UPDATE row lock when running on PostgreSQL."""
    if db.bind is not None and db.bind.dialect.name == "postgresql":
        return stmt.with_for_update()
    return stmt


async def ensure_default_beds(db: AsyncSession) -> None:
    """Seed baseline ward beds if bed master is empty."""
    any_row = (await db.execute(select(Bed.id).limit(1))).first()
    if any_row is not None:
        return
    for spec in DEFAULT_BEDS:
        db.add(Bed(**spec, status="available"))
    await db.flush()


async def _publish_bed_board(db: AsyncSession) -> None:
    beds = (
        await db.execute(select(Bed).where(Bed.is_deleted.is_(False)).order_by(Bed.bed_code))
    ).scalars().all()
    payload = {
        "beds": [BedRead.model_validate(b).model_dump(mode="json") for b in beds],
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    await event_bus.publish("bed_board_updated", payload, ws_channel="ws:beds")


def _record_bed_event(
    db: AsyncSession,
    *,
    bed_id: uuid.UUID,
    from_status: str,
    to_status: str,
    patient_id: uuid.UUID | None = None,
    admission_id: uuid.UUID | None = None,
    actor_id: uuid.UUID | None = None,
    notes: str | None = None,
) -> None:
    db.add(
        BedEvent(
            bed_id=bed_id,
            from_status=from_status,
            to_status=to_status,
            patient_id=patient_id,
            admission_id=admission_id,
            actor_id=actor_id,
            notes=notes,
            event_at=datetime.now(timezone.utc),
        )
    )


async def _re_suggest_waiting_list(db: AsyncSession, freed_bed: Bed) -> None:
    """Notify bed managers with best matching waiting-list admission when a bed becomes available."""
    waiting = (
        await db.execute(
            select(Admission)
            .where(Admission.status == "waiting", Admission.is_deleted.is_(False))
            .order_by(Admission.created_at.asc())
        )
    ).scalars().all()
    bed_eq = set(freed_bed.equipment or [])
    for adm in waiting:
        req_eq = set(adm.required_equipment or [])
        if adm.requested_bed_type == freed_bed.bed_type and req_eq.issubset(bed_eq):
            await event_bus.publish(
                "bed_waiting_suggestion",
                {
                    "bed_id": str(freed_bed.id),
                    "bed_code": freed_bed.bed_code,
                    "admission_id": str(adm.id),
                    "admission_code": adm.admission_code,
                    "patient_id": str(adm.patient_id),
                },
            )
            break


async def list_beds(
    db: AsyncSession, *, bed_type: str | None = None, status_filter: str | None = None
) -> list[Bed]:
    """List hospital beds with optional type or status filter."""
    await ensure_default_beds(db)
    await db.commit()
    stmt = select(Bed).where(Bed.is_deleted.is_(False), Bed.is_active.is_(True))
    if bed_type:
        stmt = stmt.where(Bed.bed_type == bed_type)
    if status_filter:
        stmt = stmt.where(Bed.status == status_filter)
    return list((await db.execute(stmt.order_by(Bed.bed_code))).scalars().all())


async def create_bed(
    db: AsyncSession, *, payload: BedCreate, actor: CurrentUser, ip_address: str
) -> Bed:
    """Add a new bed to the bed master."""
    code = payload.bed_code.upper().strip()
    dup = (
        await db.execute(select(Bed).where(Bed.bed_code == code, Bed.is_deleted.is_(False)))
    ).scalar_one_or_none()
    if dup is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Bed code already exists")
    bed = Bed(
        bed_code=code,
        ward_name=payload.ward_name.strip(),
        bed_type=payload.bed_type,
        floor_number=payload.floor_number,
        equipment=payload.equipment,
        daily_charge=payload.daily_charge,
        status="available",
    )
    db.add(bed)
    await db.flush()
    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action="create",
        entity_type="bed",
        entity_id=bed.id,
        after=serialize_model(bed),
        ip_address=ip_address,
    )
    await db.commit()
    await db.refresh(bed)
    await _publish_bed_board(db)
    return bed


async def suggest_best_fit_beds(
    db: AsyncSession, *, bed_type: str, required_equipment: list[str]
) -> list[Bed]:
    """Return available beds sorted by exact type & equipment match, lowest floor/charge fit first."""
    await ensure_default_beds(db)
    await db.commit()
    avail = (
        await db.execute(
            select(Bed).where(
                Bed.status == "available",
                Bed.is_deleted.is_(False),
                Bed.is_active.is_(True),
            )
        )
    ).scalars().all()
    req_set = {e.lower() for e in required_equipment}
    scored: list[tuple[int, int, Decimal, Bed]] = []
    for b in avail:
        b_eq = {str(e).lower() for e in (b.equipment or [])}
        if not req_set.issubset(b_eq):
            continue
        type_rank = 0 if b.bed_type == bed_type else 1
        extra_eq = len(b_eq - req_set)
        scored.append((type_rank, extra_eq, b.daily_charge, b))
    scored.sort(key=lambda item: (item[0], item[1], item[2], item[3].bed_code))
    return [item[3] for item in scored]


def _snapshot_bed_rate(adm: Admission, bed: Bed) -> tuple[Decimal, Decimal]:
    """Resolve bed daily (unit_price, tax_percent) from Admission.price_snapshot (fallback Bed.daily_charge)."""
    snap = adm.price_snapshot or {}
    rates = snap.get("bed_rates") or {}
    entry = rates.get(bed.bed_type)
    if entry is not None:
        return (
            Decimal(str(entry["unit_price"])).quantize(Decimal("0.01")),
            Decimal(str(entry.get("tax_percent", "0.00"))).quantize(Decimal("0.01")),
        )
    return Decimal(str(bed.daily_charge)).quantize(Decimal("0.01")), Decimal("0.00")


def _count_billable_days(start_dt: datetime, end_dt: datetime, policy: dict[str, Any]) -> int:
    """Count billable bed days using admin policy ('24h_block' with grace_hours or 'calendar_day')."""
    s = start_dt if start_dt.tzinfo else start_dt.replace(tzinfo=timezone.utc)
    e = end_dt if end_dt.tzinfo else end_dt.replace(tzinfo=timezone.utc)
    if e <= s:
        return 1
    mode = str(policy.get("counting_mode", "24h_block"))
    grace_hours = float(policy.get("grace_hours", 2))
    if mode == "calendar_day":
        return max(1, (e.date() - s.date()).days + 1)
    total_hours = (e - s).total_seconds() / 3600.0
    if total_hours <= 24.0 + grace_hours:
        return 1
    full_days = int(total_hours // 24.0)
    remainder_hours = total_hours - (full_days * 24.0)
    return max(1, full_days + (1 if remainder_hours > grace_hours else 0))


async def create_admission(
    db: AsyncSession, *, payload: AdmissionCreate, actor: CurrentUser, ip_address: str
) -> Admission:
    """Create admission request with admission-day bed-type price snapshot."""
    from app.modules.billing.service import get_bed_rate_snapshot

    await ensure_default_beds(db)
    visit = await get_visit_dto(db, payload.visit_id)
    patient = await get_patient_dto(db, visit.patient_id)
    adm_code = await next_business_id(db, "ADM")
    snap_date = datetime.now(timezone.utc).date()
    snapshot = await get_bed_rate_snapshot(db, on_date=snap_date)

    adm = Admission(
        admission_code=adm_code,
        patient_id=patient.id,
        patient_code=patient.patient_code,
        visit_id=visit.id,
        admitting_doctor_id=visit.doctor_id or actor.staff_id or actor.id,
        requested_bed_type=payload.requested_bed_type,
        required_equipment=payload.required_equipment,
        waiting_priority=payload.waiting_priority,
        status="waiting",
        diagnosis=payload.diagnosis,
        price_snapshot=snapshot,
        admitted_price_date=snap_date,
    )
    db.add(adm)
    await db.flush()
    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action="create",
        entity_type="admission",
        entity_id=adm.id,
        after=serialize_model(adm),
        ip_address=ip_address,
    )
    await db.commit()
    await db.refresh(adm)
    return adm


async def list_admissions(
    db: AsyncSession, *, status_filter: str | None = None
) -> list[Admission]:
    """List admissions optionally filtered by status."""
    stmt = select(Admission).where(Admission.is_deleted.is_(False))
    if status_filter:
        stmt = stmt.where(Admission.status == status_filter)
    return list((await db.execute(stmt.order_by(Admission.created_at.desc()).limit(100))).scalars().all())


async def reserve_bed(
    db: AsyncSession,
    *,
    bed_id: uuid.UUID,
    payload: BedReserveRequest,
    actor: CurrentUser,
    ip_address: str,
) -> Bed:
    """Reserve an available bed for a waiting admission."""
    bed = (
        await db.execute(
            _for_update(select(Bed).where(Bed.id == bed_id, Bed.is_deleted.is_(False)), db)
        )
    ).scalar_one_or_none()
    if bed is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Bed not found")
    if bed.status != "available":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"Bed is {bed.status}")

    adm = (
        await db.execute(
            _for_update(
                select(Admission).where(
                    Admission.id == payload.admission_id, Admission.is_deleted.is_(False)
                ),
                db,
            )
        )
    ).scalar_one_or_none()
    if adm is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Admission not found")
    if adm.status != "waiting":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Admission is {adm.status}; must be waiting to reserve a bed",
        )

    prev = bed.status
    bed.status = "reserved"
    bed.reserved_for_patient_id = adm.patient_id
    bed.current_admission_id = adm.id

    adm.status = "reserved"
    adm.bed_id = bed.id
    adm.reserved_at = datetime.now(timezone.utc)

    _record_bed_event(
        db,
        bed_id=bed.id,
        from_status=prev,
        to_status="reserved",
        patient_id=adm.patient_id,
        admission_id=adm.id,
        actor_id=actor.id,
        notes=f"Reserved for {adm.admission_code}",
    )
    try:
        await db.flush()
        await write_audit(
            db,
            user_id=actor.id,
            user_role=actor.role,
            action="update",
            entity_type="bed_reserve",
            entity_id=bed.id,
            after={"bed_code": bed.bed_code, "admission_code": adm.admission_code},
            ip_address=ip_address,
        )
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Bed already allocated to an active admission",
        ) from exc
    await db.refresh(bed)
    await _publish_bed_board(db)
    return bed


async def check_in_bed(
    db: AsyncSession,
    *,
    bed_id: uuid.UUID,
    payload: BedCheckInRequest,
    actor: CurrentUser,
    ip_address: str,
) -> Admission:
    """Check patient into a bed, link Patient ID and bedside monitor ID, and mark occupied."""
    bed = (
        await db.execute(
            _for_update(select(Bed).where(Bed.id == bed_id, Bed.is_deleted.is_(False)), db)
        )
    ).scalar_one_or_none()
    if bed is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Bed not found")
    adm = (
        await db.execute(
            _for_update(
                select(Admission).where(
                    Admission.id == payload.admission_id, Admission.is_deleted.is_(False)
                ),
                db,
            )
        )
    ).scalar_one_or_none()
    if adm is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Admission not found")
    if adm.status not in ("waiting", "reserved"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Admission is {adm.status}; cannot check in",
        )
    if adm.status == "reserved" and adm.bed_id not in (None, bed.id):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Admission is reserved for a different bed",
        )
    if bed.status not in ("available", "reserved"):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"Bed is {bed.status}")
    if bed.status == "reserved" and bed.reserved_for_patient_id not in (None, adm.patient_id):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Bed is reserved for another patient",
        )

    now = datetime.now(timezone.utc)
    prev = bed.status
    monitor = payload.monitor_id or f"MON-{bed.bed_code}"
    bed.status = "occupied"
    bed.current_patient_id = adm.patient_id
    bed.current_admission_id = adm.id
    bed.reserved_for_patient_id = None
    bed.monitor_id = monitor

    adm.status = "admitted"
    adm.bed_id = bed.id
    adm.monitor_id = monitor
    adm.checked_in_at = adm.checked_in_at or now
    adm.bed_segment_started_at = now
    adm.last_billed_date = now.date()

    if adm.price_snapshot is None:
        from app.modules.billing.service import get_bed_rate_snapshot

        adm.admitted_price_date = now.date()
        adm.price_snapshot = await get_bed_rate_snapshot(db, on_date=now.date())

    day1_rate, day1_tax = _snapshot_bed_rate(adm, bed)

    try:
        await db.flush()
        # Post Day 1 bed charge immediately upon check-in using admission-day snapshot
        await add_charge(
            db,
            visit_id=adm.visit_id,
            patient_id=adm.patient_id,
            source="bed",
            description=f"Bed Day Charge {bed.bed_code} ({bed.ward_name})",
            unit_price=day1_rate,
            tax_percent=day1_tax,
            reference_id=str(adm.id),
            actor_id=actor.id,
            actor_role=actor.role,
            ip_address=ip_address,
        )
        _record_bed_event(
            db,
            bed_id=bed.id,
            from_status=prev,
            to_status="occupied",
            patient_id=adm.patient_id,
            admission_id=adm.id,
            actor_id=actor.id,
            notes=f"Check-in {adm.admission_code} monitor={monitor}",
        )
        await write_audit(
            db,
            user_id=actor.id,
            user_role=actor.role,
            action="update",
            entity_type="bed_check_in",
            entity_id=adm.id,
            after=serialize_model(adm),
            ip_address=ip_address,
        )
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Bed already allocated to an active admission",
        ) from exc
    await db.refresh(adm)
    await _publish_bed_board(db)
    return adm


async def _create_cleaning_task_for_bed(db: AsyncSession, bed: Bed, adm_id: uuid.UUID | None) -> None:
    priority = "urgent" if bed.bed_type in ("icu", "hdu", "emergency") else "normal"
    task = HospitalTask(
        task_type="cleaning",
        bed_id=bed.id,
        admission_id=adm_id,
        priority=priority,
        status="pending",
        destination_location=f"{bed.ward_name} / {bed.bed_code}",
        notes=f"Post-occupancy sanitization for {bed.bed_code}",
    )
    db.add(task)
    await db.flush()
    await event_bus.publish(
        "cleaning_transport_task",
        {
            "task_type": "cleaning",
            "bed_code": bed.bed_code,
            "priority": priority,
            "summary": f"Clean bed {bed.bed_code} ({bed.ward_name}) [{priority.upper()}]",
        },
    )


async def transfer_bed(
    db: AsyncSession,
    *,
    payload: BedTransferRequest,
    actor: CurrentUser,
    ip_address: str,
) -> Admission:
    """Transfer admitted patient to target bed, splitting bed charges by days stayed."""
    adm = (
        await db.execute(
            _for_update(
                select(Admission).where(
                    Admission.id == payload.admission_id, Admission.is_deleted.is_(False)
                ),
                db,
            )
        )
    ).scalar_one_or_none()
    if adm is None or adm.status != "admitted" or adm.bed_id is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Active admission with bed not found")

    old_bed = (
        await db.execute(
            _for_update(select(Bed).where(Bed.id == adm.bed_id, Bed.is_deleted.is_(False)), db)
        )
    ).scalar_one_or_none()
    new_bed = (
        await db.execute(
            _for_update(
                select(Bed).where(Bed.id == payload.target_bed_id, Bed.is_deleted.is_(False)),
                db,
            )
        )
    ).scalar_one_or_none()
    if old_bed is None or new_bed is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Source or target bed not found")
    if new_bed.status != "available":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"Target bed is {new_bed.status}")

    now = datetime.now(timezone.utc)
    seg_start = adm.bed_segment_started_at or adm.checked_in_at or now
    if seg_start.tzinfo is None:
        seg_start = seg_start.replace(tzinfo=timezone.utc)
    hours_stayed = max((now - seg_start).total_seconds() / 3600.0, 0.0)
    # Split pro-rata days: minimum 0.5 day adjustment or full difference if > 1 day stayed
    extra_days = max(0, math.floor(hours_stayed / 24.0))

    old_rate, old_tax = _snapshot_bed_rate(adm, old_bed)
    new_rate, new_tax = _snapshot_bed_rate(adm, new_bed)

    try:
        if extra_days > 0:
            await add_charge(
                db,
                visit_id=adm.visit_id,
                patient_id=adm.patient_id,
                source="bed",
                description=f"Transfer split charge {old_bed.bed_code} ({extra_days} day(s))",
                unit_price=old_rate,
                tax_percent=old_tax,
                quantity=Decimal(extra_days),
                reference_id=str(adm.id),
                actor_id=actor.id,
                actor_role=actor.role,
                ip_address=ip_address,
            )

        # Free old bed into cleaning + create housekeeping task
        old_bed.status = "cleaning"
        old_bed.current_patient_id = None
        old_bed.current_admission_id = None
        old_bed.monitor_id = None
        _record_bed_event(
            db,
            bed_id=old_bed.id,
            from_status="occupied",
            to_status="cleaning",
            patient_id=adm.patient_id,
            admission_id=adm.id,
            actor_id=actor.id,
            notes=f"Transferred out to {new_bed.bed_code}",
        )

        # Assign new bed and charge Day 1 of new ward rate
        new_monitor = payload.new_monitor_id or f"MON-{new_bed.bed_code}"
        new_bed.status = "occupied"
        new_bed.current_patient_id = adm.patient_id
        new_bed.current_admission_id = adm.id
        new_bed.monitor_id = new_monitor
        _record_bed_event(
            db,
            bed_id=new_bed.id,
            from_status="available",
            to_status="occupied",
            patient_id=adm.patient_id,
            admission_id=adm.id,
            actor_id=actor.id,
            notes=f"Transferred in from {old_bed.bed_code}",
        )

        hist = list(adm.transfer_history or [])
        hist.append(
            {
                "from_bed": old_bed.bed_code,
                "from_bed_type": old_bed.bed_type,
                "to_bed": new_bed.bed_code,
                "to_bed_type": new_bed.bed_type,
                "transferred_at": now.isoformat(),
                "reason": payload.reason,
            }
        )
        adm.transfer_history = hist
        adm.bed_id = new_bed.id
        adm.monitor_id = new_monitor
        adm.bed_segment_started_at = now
        adm.last_billed_date = now.date()

        await db.flush()
        await _create_cleaning_task_for_bed(db, old_bed, adm.id)
        await add_charge(
            db,
            visit_id=adm.visit_id,
            patient_id=adm.patient_id,
            source="bed",
            description=f"Transfer Ward Charge {new_bed.bed_code} ({new_bed.ward_name})",
            unit_price=new_rate,
            tax_percent=new_tax,
            reference_id=str(adm.id),
            actor_id=actor.id,
            actor_role=actor.role,
            ip_address=ip_address,
        )
        await write_audit(
            db,
            user_id=actor.id,
            user_role=actor.role,
            action="update",
            entity_type="bed_transfer",
            entity_id=adm.id,
            after={"from": old_bed.bed_code, "to": new_bed.bed_code},
            ip_address=ip_address,
        )
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Bed already allocated to an active admission",
        ) from exc
    await db.refresh(adm)
    await _publish_bed_board(db)
    return adm


async def update_bed_status(
    db: AsyncSession,
    *,
    bed_id: uuid.UUID,
    payload: BedStatusUpdateRequest,
    actor: CurrentUser,
    ip_address: str,
) -> Bed:
    """Enforce bed status state machine; cleaning -> available requires nurse/manager verification."""
    bed = (
        await db.execute(
            _for_update(select(Bed).where(Bed.id == bed_id, Bed.is_deleted.is_(False)), db)
        )
    ).scalar_one_or_none()
    if bed is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Bed not found")
    if bed.current_admission_id is not None:
        await db.execute(
            _for_update(
                select(Admission).where(
                    Admission.id == bed.current_admission_id, Admission.is_deleted.is_(False)
                ),
                db,
            )
        )

    if payload.status != bed.status and payload.status not in ALLOWED_BED_TRANSITIONS.get(bed.status, set()):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Invalid bed transition {bed.status} -> {payload.status}",
        )

    if bed.status == "cleaning" and payload.status == "available":
        if actor.role not in ("opd_nurse", "icu_nurse", "bed_manager", "admin"):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only a nurse or bed manager can verify cleaning and mark bed available",
            )
        if not payload.verify_cleaning:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Nurse cleaning verification (verify_cleaning=true) is required",
            )
        pending_tasks = (
            await db.execute(
                select(HospitalTask).where(
                    HospitalTask.bed_id == bed.id,
                    HospitalTask.task_type == "cleaning",
                    HospitalTask.status.in_(["pending", "in_progress"]),
                    HospitalTask.is_deleted.is_(False),
                )
            )
        ).scalars().all()
        if pending_tasks:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Housekeeping cleaning task must be marked done before nurse verification",
            )
        done_tasks = (
            await db.execute(
                select(HospitalTask).where(
                    HospitalTask.bed_id == bed.id,
                    HospitalTask.task_type == "cleaning",
                    HospitalTask.status == "done",
                    HospitalTask.is_deleted.is_(False),
                )
            )
        ).scalars().all()
        now = datetime.now(timezone.utc)
        for t in done_tasks:
            t.status = "verified"
            t.verified_by = actor.id
            t.verified_at = now

    prev = bed.status
    bed.status = payload.status
    if payload.status == "available":
        bed.current_patient_id = None
        bed.current_admission_id = None
        bed.reserved_for_patient_id = None
        bed.monitor_id = None

    _record_bed_event(
        db,
        bed_id=bed.id,
        from_status=prev,
        to_status=payload.status,
        actor_id=actor.id,
        notes=payload.notes,
    )
    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action="update",
        entity_type="bed_status",
        entity_id=bed.id,
        before={"status": prev},
        after={"status": payload.status},
        ip_address=ip_address,
    )
    await db.commit()
    await db.refresh(bed)
    if bed.status == "available":
        await _re_suggest_waiting_list(db, bed)
    await _publish_bed_board(db)
    return bed


async def discharge_admission(
    db: AsyncSession,
    *,
    admission_id: uuid.UUID,
    payload: DischargeRequest,
    actor: CurrentUser,
    ip_address: str,
) -> Admission:
    """Discharge inpatient after billing clearance, move bed to cleaning, and emit cleaning task."""
    adm = (
        await db.execute(
            _for_update(
                select(Admission).where(
                    Admission.id == admission_id, Admission.is_deleted.is_(False)
                ),
                db,
            )
        )
    ).scalar_one_or_none()
    if adm is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Admission not found")
    if adm.status == "discharged":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Admission is already discharged",
        )

    if not payload.skip_billing_clearance:
        balance = await get_visit_billing_balance(db, visit_id=adm.visit_id)
        if balance > Decimal("0.00"):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Billing clearance required before discharge (balance INR {balance})",
            )

    now = datetime.now(timezone.utc)
    adm.status = "discharged"
    adm.discharged_at = now
    adm.discharge_summary = payload.discharge_summary
    adm.follow_up_instructions = payload.follow_up_instructions

    # Issue single idempotent final IPD invoice on discharge (after clearance)
    from app.modules.billing.service import generate_ipd_final_invoice_inline

    await db.flush()
    await generate_ipd_final_invoice_inline(
        db,
        visit_id=adm.visit_id,
        notes=f"Final IPD invoice on discharge ({adm.admission_code})",
        actor=actor,
        ip_address=ip_address,
    )

    if adm.bed_id is not None:
        bed = (
            await db.execute(
                _for_update(select(Bed).where(Bed.id == adm.bed_id, Bed.is_deleted.is_(False)), db)
            )
        ).scalar_one_or_none()
        if bed is not None:
            prev = bed.status
            bed.status = "cleaning"
            bed.current_patient_id = None
            bed.current_admission_id = None
            bed.monitor_id = None
            _record_bed_event(
                db,
                bed_id=bed.id,
                from_status=prev,
                to_status="cleaning",
                patient_id=adm.patient_id,
                admission_id=adm.id,
                actor_id=actor.id,
                notes=f"Discharged {adm.admission_code}",
            )
            await _create_cleaning_task_for_bed(db, bed, adm.id)

    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action="update",
        entity_type="admission_discharge",
        entity_id=adm.id,
        after=serialize_model(adm),
        ip_address=ip_address,
    )
    await db.commit()
    await db.refresh(adm)
    await _publish_bed_board(db)
    return adm


async def get_discharge_pdf(db: AsyncSession, *, admission_id: uuid.UUID) -> tuple[str, bytes]:
    """Generate Discharge Summary PDF for an admission."""
    adm = (
        await db.execute(
            select(Admission).where(Admission.id == admission_id, Admission.is_deleted.is_(False))
        )
    ).scalar_one_or_none()
    if adm is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Admission not found")
    patient = await get_patient_dto(db, adm.patient_id)
    pdf_bytes = generate_discharge_summary_pdf(
        admission_code=adm.admission_code,
        patient_code=adm.patient_code,
        patient_name=patient.full_name,
        diagnosis=adm.diagnosis or "Inpatient Stay",
        discharge_summary=adm.discharge_summary or "Discharged in stable condition.",
        follow_up_instructions=adm.follow_up_instructions or "Review in OPD.",
        admitted_at=adm.checked_in_at.isoformat() if adm.checked_in_at else "-",
        discharged_at=adm.discharged_at.isoformat() if adm.discharged_at else "Pending",
    )
    return adm.admission_code, pdf_bytes


async def create_hospital_task(
    db: AsyncSession, *, payload: TaskCreate, actor: CurrentUser, ip_address: str
) -> HospitalTask:
    """Create a housekeeping cleaning or porter transport task."""
    task = HospitalTask(
        task_type=payload.task_type,
        bed_id=payload.bed_id,
        admission_id=payload.admission_id,
        patient_id=payload.patient_id,
        priority=payload.priority,
        status="pending",
        source_location=payload.source_location,
        destination_location=payload.destination_location,
        notes=payload.notes,
    )
    db.add(task)
    await db.flush()
    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action="create",
        entity_type="hospital_task",
        entity_id=task.id,
        after=serialize_model(task),
        ip_address=ip_address,
    )
    await db.commit()
    await db.refresh(task)
    await event_bus.publish(
        "cleaning_transport_task",
        {
            "task_type": task.task_type,
            "priority": task.priority,
            "summary": f"{task.task_type.title()} task: {task.destination_location or ''} ({task.priority})",
        },
    )
    return task


async def list_hospital_tasks(
    db: AsyncSession, *, task_type: str | None = None, status_filter: str | None = None
) -> list[HospitalTask]:
    """List housekeeping and porter tasks ordered with stat/urgent priority first."""
    stmt = select(HospitalTask).where(HospitalTask.is_deleted.is_(False))
    if task_type:
        stmt = stmt.where(HospitalTask.task_type == task_type)
    if status_filter:
        stmt = stmt.where(HospitalTask.status == status_filter)
    return list((await db.execute(stmt.order_by(HospitalTask.created_at.desc()).limit(100))).scalars().all())


async def update_hospital_task_status(
    db: AsyncSession,
    *,
    task_id: uuid.UUID,
    payload: TaskStatusUpdate,
    actor: CurrentUser,
    ip_address: str,
) -> HospitalTask:
    """Update task status (done by housekeeping/porter, verified by nurse/bed manager)."""
    task = (
        await db.execute(
            select(HospitalTask).where(HospitalTask.id == task_id, HospitalTask.is_deleted.is_(False))
        )
    ).scalar_one_or_none()
    if task is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")
    if payload.status == "verified" and actor.role not in (
        "opd_nurse",
        "icu_nurse",
        "bed_manager",
        "admin",
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only nurses or bed managers can verify completed tasks",
        )
    now = datetime.now(timezone.utc)
    task.status = payload.status
    if payload.status == "done":
        task.completed_by = actor.id
        task.completed_at = now
    elif payload.status == "verified":
        task.verified_by = actor.id
        task.verified_at = now

    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action="update",
        entity_type="hospital_task",
        entity_id=task.id,
        after={"status": task.status},
        ip_address=ip_address,
    )
    await db.commit()
    await db.refresh(task)
    return task


async def bill_daily_bed_charges(db: AsyncSession, *, target_date: date | None = None) -> int:
    """Daily Celery job: bill daily_charge once per calendar day for active admissions."""
    bill_date = target_date or datetime.now(timezone.utc).date()
    active_adms = (
        await db.execute(
            select(Admission).where(
                Admission.status == "admitted",
                Admission.bed_id.is_not(None),
                Admission.is_deleted.is_(False),
            )
        )
    ).scalars().all()

    charged = 0
    for adm in active_adms:
        if adm.last_billed_date is not None and adm.last_billed_date >= bill_date:
            continue
        bed = await db.get(Bed, adm.bed_id)
        if bed is None:
            continue
        daily_rate, daily_tax = _snapshot_bed_rate(adm, bed)
        await add_charge(
            db,
            visit_id=adm.visit_id,
            patient_id=adm.patient_id,
            source="bed",
            description=f"Daily Bed Charge {bed.bed_code} ({bill_date.isoformat()})",
            unit_price=daily_rate,
            tax_percent=daily_tax,
            reference_id=str(adm.id),
            actor_role="system",
            ip_address="celery",
        )
        adm.last_billed_date = bill_date
        charged += 1
    await db.commit()
    return charged


async def get_bed_metrics(db: AsyncSession) -> BedMetricsResponse:
    """Compute occupancy rate, average LOS, discharge turnover, and cleaning turnaround minutes."""
    await ensure_default_beds(db)
    beds = (await db.execute(select(Bed).where(Bed.is_deleted.is_(False)))).scalars().all()
    total = len(beds)
    avail = sum(1 for b in beds if b.status == "available")
    occ = sum(1 for b in beds if b.status == "occupied")
    clean = sum(1 for b in beds if b.status == "cleaning")
    occ_pct = round((occ / total) * 100.0, 1) if total > 0 else 0.0

    discharged = (
        await db.execute(
            select(Admission).where(Admission.status == "discharged", Admission.is_deleted.is_(False))
        )
    ).scalars().all()
    los_days: list[float] = []
    for a in discharged:
        if a.checked_in_at and a.discharged_at:
            ci = a.checked_in_at if a.checked_in_at.tzinfo else a.checked_in_at.replace(tzinfo=timezone.utc)
            dc = a.discharged_at if a.discharged_at.tzinfo else a.discharged_at.replace(tzinfo=timezone.utc)
            los_days.append(max((dc - ci).total_seconds() / 86400.0, 0.1))
    avg_los = round(sum(los_days) / len(los_days), 2) if los_days else 0.0

    clean_tasks = (
        await db.execute(
            select(HospitalTask).where(
                HospitalTask.task_type == "cleaning",
                HospitalTask.completed_at.is_not(None),
                HospitalTask.is_deleted.is_(False),
            )
        )
    ).scalars().all()
    turn_mins: list[float] = []
    for t in clean_tasks:
        if t.completed_at and t.created_at:
            c0 = t.created_at if t.created_at.tzinfo else t.created_at.replace(tzinfo=timezone.utc)
            c1 = t.completed_at if t.completed_at.tzinfo else t.completed_at.replace(tzinfo=timezone.utc)
            turn_mins.append(max((c1 - c0).total_seconds() / 60.0, 0.0))
    avg_clean = round(sum(turn_mins) / len(turn_mins), 1) if turn_mins else 0.0

    return BedMetricsResponse(
        total_beds=total,
        available_beds=avail,
        occupied_beds=occ,
        cleaning_beds=clean,
        occupancy_rate_pct=occ_pct,
        average_los_days=avg_los,
        total_discharges=len(discharged),
        avg_cleaning_turnaround_minutes=avg_clean,
    )


async def get_active_admission_by_bed(db: AsyncSession, bed_id: uuid.UUID) -> dict[str, Any] | None:
    """Cross-module helper used by ICU to resolve Patient ID / Visit ID / Monitor ID from a bed."""
    bed = (
        await db.execute(select(Bed).where(Bed.id == bed_id, Bed.is_deleted.is_(False)))
    ).scalar_one_or_none()
    if bed is None or bed.current_admission_id is None:
        return None
    adm = await db.get(Admission, bed.current_admission_id)
    if adm is None:
        return None
    return {
        "bed_id": str(bed.id),
        "bed_code": bed.bed_code,
        "ward_name": bed.ward_name,
        "admission_id": str(adm.id),
        "admission_code": adm.admission_code,
        "patient_id": str(adm.patient_id),
        "patient_code": adm.patient_code,
        "visit_id": str(adm.visit_id),
        "monitor_id": bed.monitor_id or adm.monitor_id,
    }


async def cancel_visit_admission(
    db: AsyncSession,
    *,
    visit_id: uuid.UUID,
    reason: str,
    actor: CurrentUser,
    ip_address: str,
) -> dict[str, Any]:
    """Cancel waiting/reserved admission for a specific visit and release reserved bed (no commit)."""
    admissions = (
        await db.execute(
            select(Admission).where(
                Admission.visit_id == visit_id,
                Admission.is_deleted.is_(False),
                Admission.status.in_(["waiting", "reserved"]),
            )
        )
    ).scalars().all()
    if not admissions:
        return {"released": False, "released_beds": [], "admission_codes": []}

    now = datetime.now(timezone.utc)
    released_beds: list[str] = []
    admission_codes: list[str] = []
    for adm in admissions:
        before_adm = serialize_model(adm)
        adm.status = "cancelled"
        adm.is_deleted = True
        adm.deleted_at = now
        adm.deleted_by = actor.id
        admission_codes.append(adm.admission_code)
        if adm.bed_id is not None:
            bed = await db.get(Bed, adm.bed_id)
            if bed is not None and bed.status == "reserved":
                from_status = bed.status
                bed.status = "available"
                bed.reserved_for_patient_id = None
                bed.current_admission_id = None
                db.add(
                    BedEvent(
                        bed_id=bed.id,
                        from_status=from_status,
                        to_status="available",
                        patient_id=adm.patient_id,
                        admission_id=adm.id,
                        actor_id=actor.id,
                        notes=f"Released on visit cancellation: {reason}",
                        event_at=now,
                    )
                )
                released_beds.append(bed.bed_code)
        await write_audit(
            db,
            user_id=actor.id,
            user_role=actor.role,
            action="delete",
            entity_type="admission",
            entity_id=adm.id,
            before=before_adm,
            after={**serialize_model(adm), "reason": reason},
            ip_address=ip_address,
        )
    await db.flush()
    return {
        "released": True,
        "released_beds": released_beds,
        "admission_codes": admission_codes,
    }


async def get_admission_status_for_visit(db: AsyncSession, visit_id: uuid.UUID) -> str | None:
    """Cross-module helper: return latest admission status for a visit, or None if OPD."""
    adm = (
        await db.execute(
            select(Admission)
            .where(Admission.visit_id == visit_id, Admission.is_deleted.is_(False))
            .order_by(Admission.created_at.desc())
        )
    ).scalars().first()
    return adm.status if adm is not None else None


async def list_open_admissions_snapshots(db: AsyncSession) -> list[dict[str, Any]]:
    """Cross-module helper returning active admissions with their price_snapshot metadata."""
    rows = (
        await db.execute(
            select(Admission).where(
                Admission.status.in_(["waiting", "reserved", "admitted"]),
                Admission.is_deleted.is_(False),
            )
        )
    ).scalars().all()
    return [
        {
            "id": str(a.id),
            "admission_code": a.admission_code,
            "admitted_price_date": a.admitted_price_date.isoformat() if a.admitted_price_date else None,
            "price_snapshot": a.price_snapshot,
        }
        for a in rows
    ]


async def get_admission_billing_preview(
    db: AsyncSession, *, admission_id: uuid.UUID
) -> dict[str, Any]:
    """Read-only IPD/ICU running statement with bed-stay segments (NOT an invoice)."""
    from app.modules.admin.service import get_bed_stay_billing_policy
    from app.modules.billing.service import get_visit_bill_summary

    adm = (
        await db.execute(
            select(Admission).where(Admission.id == admission_id, Admission.is_deleted.is_(False))
        )
    ).scalar_one_or_none()
    if adm is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Admission not found")

    policy = await get_bed_stay_billing_policy(db)
    end_dt = adm.discharged_at or datetime.now(timezone.utc)
    start_dt = adm.checked_in_at or adm.created_at
    segments: list[dict[str, Any]] = []
    total_days = 0
    expected_bed_total = Decimal("0.00")

    snap_rates = (adm.price_snapshot or {}).get("bed_rates") or {}
    history = list(adm.transfer_history or [])
    seg_start = start_dt
    for entry in history:
        t_at_raw = entry.get("transferred_at")
        t_at = datetime.fromisoformat(t_at_raw) if isinstance(t_at_raw, str) else end_dt
        bt = str(entry.get("from_bed_type") or adm.requested_bed_type)
        rate_info = snap_rates.get(bt) or {}
        rate = Decimal(str(rate_info.get("unit_price", "0.00"))).quantize(Decimal("0.01"))
        days = _count_billable_days(seg_start, t_at, policy)
        seg_amt = (rate * Decimal(days)).quantize(Decimal("0.01"))
        segments.append(
            {
                "bed_code": entry.get("from_bed"),
                "bed_type": bt,
                "from": seg_start.isoformat(),
                "to": t_at.isoformat(),
                "billable_days": days,
                "unit_price": str(rate),
                "amount": str(seg_amt),
            }
        )
        total_days += days
        expected_bed_total += seg_amt
        seg_start = t_at

    if adm.bed_id is not None:
        curr_bed = await db.get(Bed, adm.bed_id)
        if curr_bed is not None:
            rate, _tax = _snapshot_bed_rate(adm, curr_bed)
            days = _count_billable_days(seg_start, end_dt, policy)
            seg_amt = (rate * Decimal(days)).quantize(Decimal("0.01"))
            segments.append(
                {
                    "bed_code": curr_bed.bed_code,
                    "bed_type": curr_bed.bed_type,
                    "from": seg_start.isoformat(),
                    "to": end_dt.isoformat(),
                    "billable_days": days,
                    "unit_price": str(rate),
                    "amount": str(seg_amt),
                }
            )
            total_days += days
            expected_bed_total += seg_amt

    bill_summary = await get_visit_bill_summary(db, adm.visit_id)
    return {
        "admission_id": adm.id,
        "admission_code": adm.admission_code,
        "visit_id": adm.visit_id,
        "status": adm.status,
        "admitted_price_date": adm.admitted_price_date,
        "counting_mode": policy["counting_mode"],
        "grace_hours": policy["grace_hours"],
        "policy_status": "REQUIRES HOSPITAL DECISION",
        "bed_segments": segments,
        "total_bed_days": total_days,
        "expected_bed_total": expected_bed_total.quantize(Decimal("0.01")),
        "bill_status": bill_summary.get("status") if bill_summary else None,
        "bill_net_total": Decimal(str(bill_summary.get("net_total", "0.00")))
        if bill_summary
        else Decimal("0.00"),
        "paid_total": Decimal(str(bill_summary.get("paid_total", "0.00")))
        if bill_summary
        else Decimal("0.00"),
        "balance_due": Decimal(str(bill_summary.get("balance_due", "0.00")))
        if bill_summary
        else Decimal("0.00"),
    }


async def relink_patient_records(
    db: AsyncSession,
    *,
    source_patient_id: uuid.UUID,
    target_patient_id: uuid.UUID,
    target_patient_code: str,
) -> dict[str, int]:
    """Relink admissions, bed occupancy/reservations, bed events, and hospital tasks during merge."""
    admissions = (
        await db.execute(select(Admission).where(Admission.patient_id == source_patient_id))
    ).scalars().all()
    for row in admissions:
        row.patient_id = target_patient_id
        row.patient_code = target_patient_code

    beds_updated = 0
    beds = (await db.execute(select(Bed))).scalars().all()
    for bed in beds:
        changed = False
        if bed.current_patient_id == source_patient_id:
            bed.current_patient_id = target_patient_id
            changed = True
        if bed.reserved_for_patient_id == source_patient_id:
            bed.reserved_for_patient_id = target_patient_id
            changed = True
        if changed:
            beds_updated += 1

    events = (
        await db.execute(select(BedEvent).where(BedEvent.patient_id == source_patient_id))
    ).scalars().all()
    for row in events:
        row.patient_id = target_patient_id

    tasks = (
        await db.execute(select(HospitalTask).where(HospitalTask.patient_id == source_patient_id))
    ).scalars().all()
    for row in tasks:
        row.patient_id = target_patient_id

    await db.flush()
    return {
        "admissions": len(admissions),
        "beds": beds_updated,
        "bed_events": len(events),
        "hospital_tasks": len(tasks),
    }
