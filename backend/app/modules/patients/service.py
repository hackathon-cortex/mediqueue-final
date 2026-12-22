"""Patients service layer: registration, renewals, aliases, temporary emergency merges, search, and history."""

import calendar
import hashlib
import re
import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import serialize_model, write_audit
from app.core.db import IST, utc_now
from app.core.deps import CurrentUser
from app.core.ids import next_daily_business_id
from app.modules.auth.service import (
    check_phone_available,
    link_user_patient_id,
    send_otp,
    update_user_phone,
    verify_otp_challenge,
    verify_phone_token,
)
from app.modules.patients.models import (
    Patient,
    PatientAlias,
    PatientMerge,
    PatientRegistration,
    PatientReportedUpdate,
)
from app.modules.patients.schemas import (
    PatientAliasCreate,
    PatientClaimRequest,
    PatientCreate,
    PatientHistoryResponse,
    PatientMergeRequest,
    PatientRead,
    PatientRenewalRequest,
    PatientReportedUpdateDecisionRequest,
    PatientSummary,
    PatientTempCreateRequest,
    PatientUpdate,
)

_MINIMISED_PATIENT_ROLES = frozenset(
    {
        "lab_staff",
        "lab_doctor",
        "radiology_staff",
        "radiologist",
        "billing",
        "bed_manager",
        "pharmacist",
    }
)


def should_minimise_patient(actor: CurrentUser) -> bool:
    """Return True when actor belongs to a non-clinical support role needing PatientSummary."""
    return (
        actor.role in _MINIMISED_PATIENT_ROLES
        and not actor.has_permission("clinical:read")
        and not actor.has_permission("patients:write")
    )


def normalize_phone(phone: str) -> str:
    """Normalize phone number while preserving leading + if supplied."""
    cleaned = re.sub(r"[\s\-()]", "", phone.strip())
    if not cleaned:
        return phone.strip()
    if cleaned.startswith("+"):
        return cleaned
    if len(cleaned) == 10 and cleaned.isdigit():
        return f"+91{cleaned}"
    return cleaned


def _add_months(dt: datetime, months: int) -> datetime:
    """Add calendar months to dt, clamping day-of-month to target month length."""
    total_months = (dt.year * 12 + (dt.month - 1)) + months
    year, month_idx = divmod(total_months, 12)
    month = month_idx + 1
    last_day = calendar.monthrange(year, month)[1]
    day = min(dt.day, last_day)
    return dt.replace(year=year, month=month, day=day)


def _ensure_aware(dt: datetime) -> datetime:
    """Ensure a datetime loaded from SQLite or Postgres is timezone-aware UTC."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def _compute_registration_status(patient: Patient) -> str:
    """Compute live registration status: temporary, expired, or active."""
    if patient.is_temporary:
        return "temporary"
    if patient.registration_expires_at is None:
        return "expired"
    if _ensure_aware(patient.registration_expires_at) <= utc_now():
        return "expired"
    return "active"


async def to_patient_read(db: AsyncSession, patient: Patient) -> PatientRead:
    """Convert a Patient ORM row into a PatientRead DTO hydrated with aliases and status."""
    alias_rows = (
        await db.execute(
            select(PatientAlias.alias_code)
            .where(
                PatientAlias.patient_id == patient.id,
                PatientAlias.is_deleted.is_(False),
            )
            .order_by(PatientAlias.created_at.asc())
        )
    ).scalars().all()
    dto = PatientRead.model_validate(patient)
    dto.registration_status = _compute_registration_status(patient)
    dto.aliases = list(alias_rows)
    return dto


async def to_patient_read_list(db: AsyncSession, patients: list[Patient]) -> list[PatientRead]:
    """Batch-convert Patient ORM rows into PatientRead DTOs with a single alias query."""
    if not patients:
        return []
    patient_ids = [p.id for p in patients]
    alias_rows = (
        await db.execute(
            select(PatientAlias.patient_id, PatientAlias.alias_code)
            .where(
                PatientAlias.patient_id.in_(patient_ids),
                PatientAlias.is_deleted.is_(False),
            )
            .order_by(PatientAlias.created_at.asc())
        )
    ).all()
    aliases_by_pid: dict[uuid.UUID, list[str]] = {}
    for pid, code in alias_rows:
        aliases_by_pid.setdefault(pid, []).append(code)

    result: list[PatientRead] = []
    for p in patients:
        dto = PatientRead.model_validate(p)
        dto.registration_status = _compute_registration_status(p)
        dto.aliases = aliases_by_pid.get(p.id, [])
        result.append(dto)
    return result


async def to_patient_for_actor(
    db: AsyncSession,
    patient: Patient,
    actor: CurrentUser,
) -> PatientRead | PatientSummary:
    """Return PatientRead for clinical/front-desk/own patient, or PatientSummary for support roles."""
    full_dto = await to_patient_read(db, patient)
    if should_minimise_patient(actor):
        return PatientSummary.model_validate(full_dto.model_dump())
    return full_dto


async def to_patient_list_for_actor(
    db: AsyncSession,
    patients: list[Patient],
    actor: CurrentUser,
) -> list[PatientRead | PatientSummary]:
    """Batch-convert patients with role-appropriate field minimisation."""
    full_dtos = await to_patient_read_list(db, patients)
    if should_minimise_patient(actor):
        return [PatientSummary.model_validate(d.model_dump()) for d in full_dtos]
    return list(full_dtos)


def _assert_patient_access(patient: Patient, actor: CurrentUser) -> None:
    """Ensure patient role users can access only their own record."""
    if actor.role == "patient":
        is_owner = (actor.patient_id is not None and patient.id == actor.patient_id) or (
            patient.user_id is not None and patient.user_id == actor.id
        )
        if not is_owner:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Patients may only access their own records",
            )


async def _create_patient_record(
    db: AsyncSession,
    *,
    payload: PatientCreate,
    user_id: uuid.UUID | None = None,
    actor_id: uuid.UUID | None = None,
) -> Patient:
    """Create and flush a Patient ORM row with daily PAT-/TMP- ID and REG- certificate."""
    norm_phone = normalize_phone(payload.phone) if payload.phone and payload.phone.strip() else None

    if payload.is_temporary:
        patient_code = await next_daily_business_id(db, "TMP")
        patient = Patient(
            patient_code=patient_code,
            phone=norm_phone,
            family_suffix=None,
            family_code=None,
            is_temporary=True,
            registration_number=None,
            registration_issued_at=None,
            registration_expires_at=None,
            last_reconfirmed_at=None,
            user_id=user_id,
            full_name=payload.full_name,
            age=payload.age,
            date_of_birth=payload.date_of_birth,
            gender=payload.gender,
            address=payload.address,
            blood_group=payload.blood_group,
            emergency_contact=payload.emergency_contact,
            allergies=[a.model_dump() for a in payload.allergies],
            chronic_conditions=payload.chronic_conditions,
            current_medicines=[m.model_dump() for m in payload.current_medicines],
            background_notes=payload.background_notes,
        )
        db.add(patient)
        await db.flush()
        return patient

    from app.modules.admin.service import get_registration_validity_months

    patient_code = await next_daily_business_id(db, "PAT")
    registration_number = await next_daily_business_id(db, "REG")
    validity_months = await get_registration_validity_months(db)

    now_utc = utc_now()
    issued_ist = now_utc.astimezone(IST)
    expires_at = _add_months(issued_ist, validity_months).astimezone(timezone.utc)

    allergies_dump = [a.model_dump() for a in payload.allergies]
    medicines_dump = [m.model_dump() for m in payload.current_medicines]

    patient = Patient(
        patient_code=patient_code,
        phone=norm_phone,
        family_suffix=None,
        family_code=None,
        is_temporary=False,
        registration_number=registration_number,
        registration_issued_at=now_utc,
        registration_expires_at=expires_at,
        last_reconfirmed_at=now_utc,
        user_id=user_id,
        full_name=payload.full_name,
        age=payload.age,
        date_of_birth=payload.date_of_birth,
        gender=payload.gender,
        address=payload.address,
        blood_group=payload.blood_group,
        emergency_contact=payload.emergency_contact,
        allergies=allergies_dump,
        chronic_conditions=payload.chronic_conditions,
        current_medicines=medicines_dump,
        background_notes=payload.background_notes,
    )
    db.add(patient)
    await db.flush()

    reg_row = PatientRegistration(
        patient_id=patient.id,
        registration_number=registration_number,
        issued_at=now_utc,
        expires_at=expires_at,
        status="active",
        reconfirmed_fields={
            "phone": norm_phone,
            "address": payload.address,
            "allergies": allergies_dump,
            "chronic_conditions": payload.chronic_conditions,
            "current_medicines": medicines_dump,
        },
        issued_by=actor_id or user_id,
    )
    db.add(reg_row)
    await db.flush()
    return patient


async def register_patient_for_signup(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    full_name: str,
    phone: str,
    age: int | None,
    gender: str,
    ip_address: str,
) -> tuple[uuid.UUID, str, str]:
    """Create and audit a patient record during self-service signup without committing."""
    payload = PatientCreate(
        full_name=full_name,
        phone=phone,
        age=age,
        gender=gender,
    )
    patient = await _create_patient_record(db, payload=payload, user_id=user_id, actor_id=user_id)
    await write_audit(
        db,
        user_id=user_id,
        user_role="patient",
        action="create",
        entity_type="patient",
        entity_id=patient.id,
        after=serialize_model(patient),
        ip_address=ip_address,
    )
    return patient.id, patient.patient_code, patient.phone or ""


async def register_patient(
    db: AsyncSession,
    *,
    payload: PatientCreate,
    actor: CurrentUser,
    ip_address: str,
) -> Patient:
    """Register a patient with daily PAT- ID and REG- validity certificate."""
    patient = await _create_patient_record(db, payload=payload, actor_id=actor.id)

    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action="create",
        entity_type="patient",
        entity_id=patient.id,
        after=serialize_model(patient),
        ip_address=ip_address,
    )
    await db.commit()
    await db.refresh(patient)
    return patient


async def create_temporary_patient_inline(
    db: AsyncSession,
    *,
    payload: PatientTempCreateRequest,
    actor_id: uuid.UUID,
    actor_role: str,
    ip_address: str,
) -> Patient:
    """Create and flush a temporary TMP- emergency patient record without committing."""
    patient_code = await next_daily_business_id(db, "TMP")
    norm_phone = normalize_phone(payload.phone) if payload.phone and payload.phone.strip() else None
    patient = Patient(
        patient_code=patient_code,
        phone=norm_phone,
        family_suffix=None,
        family_code=None,
        is_temporary=True,
        registration_number=None,
        registration_issued_at=None,
        registration_expires_at=None,
        last_reconfirmed_at=None,
        full_name=payload.full_name.strip(),
        age=payload.age,
        gender=payload.gender,
        emergency_contact=payload.emergency_contact,
        background_notes=payload.background_notes,
    )
    db.add(patient)
    await db.flush()
    await write_audit(
        db,
        user_id=actor_id,
        user_role=actor_role,
        action="create",
        entity_type="patient",
        entity_id=patient.id,
        after=serialize_model(patient),
        ip_address=ip_address,
    )
    return patient


async def create_temporary_patient(
    db: AsyncSession,
    *,
    payload: PatientTempCreateRequest,
    actor: CurrentUser,
    ip_address: str,
) -> Patient:
    """Register and commit a temporary unknown/emergency patient record (TMP-)."""
    patient = await create_temporary_patient_inline(
        db,
        payload=payload,
        actor_id=actor.id,
        actor_role=actor.role,
        ip_address=ip_address,
    )
    await db.commit()
    await db.refresh(patient)
    return patient


async def check_registration_active(db: AsyncSession, patient_id: uuid.UUID) -> tuple[bool, bool]:
    """Return (is_temporary, is_expired) for an active patient; raises 404 if missing."""
    patient = (
        await db.execute(
            select(Patient).where(
                Patient.id == patient_id,
                Patient.is_deleted.is_(False),
                Patient.merged_into_patient_id.is_(None),
            )
        )
    ).scalar_one_or_none()
    if patient is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Patient not found")
    if patient.is_temporary:
        return (True, False)
    if patient.registration_expires_at is None:
        return (False, True)
    return (False, _ensure_aware(patient.registration_expires_at) <= utc_now())


async def renew_patient_registration(
    db: AsyncSession,
    *,
    patient_id: uuid.UUID,
    payload: PatientRenewalRequest,
    actor: CurrentUser,
    ip_address: str,
) -> Patient:
    """Reconfirm phone, address, and clinical background, and issue a new REG- registration."""
    from app.modules.admin.service import get_registration_validity_months

    patient = await get_patient_by_id(
        db,
        patient_id=patient_id,
        actor=actor,
        ip_address=ip_address,
        audit_read=False,
    )
    if patient.is_temporary:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Temporary emergency patients cannot be renewed; merge into a permanent record instead",
        )

    before = serialize_model(patient)
    now_utc = utc_now()

    prior_regs = (
        await db.execute(
            select(PatientRegistration).where(
                PatientRegistration.patient_id == patient.id,
                PatientRegistration.status == "active",
                PatientRegistration.is_deleted.is_(False),
            )
        )
    ).scalars().all()
    for prior in prior_regs:
        prior.status = "expired" if _ensure_aware(prior.expires_at) <= now_utc else "renewed"

    norm_phone = normalize_phone(payload.phone)
    allergies_dump = [a.model_dump() for a in payload.allergies]
    medicines_dump = [m.model_dump() for m in payload.current_medicines]

    patient.phone = norm_phone
    if payload.address is not None:
        patient.address = payload.address
    patient.allergies = allergies_dump
    patient.chronic_conditions = payload.chronic_conditions
    patient.current_medicines = medicines_dump

    validity_months = await get_registration_validity_months(db)
    new_reg_number = await next_daily_business_id(db, "REG")
    expires_at = _add_months(now_utc.astimezone(IST), validity_months).astimezone(timezone.utc)

    patient.registration_number = new_reg_number
    patient.registration_issued_at = now_utc
    patient.registration_expires_at = expires_at
    patient.last_reconfirmed_at = now_utc

    reconfirmed_fields = {
        "phone": norm_phone,
        "address": patient.address,
        "allergies": allergies_dump,
        "chronic_conditions": payload.chronic_conditions,
        "current_medicines": medicines_dump,
    }
    reg_row = PatientRegistration(
        patient_id=patient.id,
        registration_number=new_reg_number,
        issued_at=now_utc,
        expires_at=expires_at,
        status="active",
        reconfirmed_fields=reconfirmed_fields,
        issued_by=actor.id,
        notes=payload.notes,
    )
    db.add(reg_row)
    await db.flush()

    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action="renew",
        entity_type="patient",
        entity_id=patient.id,
        before=before,
        after=serialize_model(patient),
        ip_address=ip_address,
    )
    await db.commit()
    await db.refresh(patient)
    return patient


async def add_patient_alias(
    db: AsyncSession,
    *,
    patient_id: uuid.UUID,
    payload: PatientAliasCreate,
    actor: CurrentUser,
    ip_address: str,
) -> PatientAlias:
    """Attach an alias code (e.g. legacy PAT-000001) to a patient without moving medical history."""
    patient = await get_patient_by_id(
        db,
        patient_id=patient_id,
        actor=actor,
        ip_address=ip_address,
        audit_read=False,
    )
    alias_code = payload.alias_code.strip()

    existing = (
        await db.execute(
            select(PatientAlias).where(
                func.lower(PatientAlias.alias_code) == alias_code.lower(),
                PatientAlias.is_deleted.is_(False),
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Alias '{alias_code}' is already linked to a patient",
        )

    alias = PatientAlias(
        patient_id=patient.id,
        alias_code=alias_code,
        alias_type=payload.alias_type,
        notes=payload.notes,
        created_by=actor.id,
    )
    db.add(alias)
    await db.flush()

    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action="create",
        entity_type="patient_alias",
        entity_id=alias.id,
        after=serialize_model(alias),
        ip_address=ip_address,
    )
    await db.commit()
    await db.refresh(alias)
    return alias


async def merge_temporary_patient(
    db: AsyncSession,
    *,
    payload: PatientMergeRequest,
    actor: CurrentUser,
    ip_address: str,
) -> PatientMerge:
    """Merge a temporary TMP- patient into a canonical patient, relinking all clinical & billing records."""
    if payload.source_patient_id == payload.target_patient_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot merge a patient into itself",
        )

    source = (
        await db.execute(select(Patient).where(Patient.id == payload.source_patient_id))
    ).scalar_one_or_none()
    if source is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Source patient not found")
    if source.merged_into_patient_id is not None or source.is_deleted:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Source patient has already been merged or deleted",
        )
    if not source.is_temporary:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only temporary emergency patients may be merged",
        )

    target = (
        await db.execute(
            select(Patient).where(
                Patient.id == payload.target_patient_id,
                Patient.is_deleted.is_(False),
                Patient.merged_into_patient_id.is_(None),
            )
        )
    ).scalar_one_or_none()
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Target patient not found")

    from app.modules.appointments.service import relink_patient_records as relink_appointments
    from app.modules.beds.service import relink_patient_records as relink_beds
    from app.modules.billing.service import relink_patient_records as relink_billing
    from app.modules.clinical.service import relink_patient_records as relink_clinical
    from app.modules.icu.service import relink_patient_records as relink_icu
    from app.modules.lab.service import relink_patient_records as relink_lab
    from app.modules.prescriptions.service import relink_patient_records as relink_prescriptions
    from app.modules.radiology.service import relink_patient_records as relink_radiology

    relinked_counts: dict[str, int] = {}
    relink_kwargs = {
        "source_patient_id": source.id,
        "target_patient_id": target.id,
        "target_patient_code": target.patient_code,
    }
    for relink_fn in (
        relink_appointments,
        relink_clinical,
        relink_prescriptions,
        relink_lab,
        relink_radiology,
        relink_beds,
        relink_icu,
        relink_billing,
    ):
        relinked_counts.update(await relink_fn(db, **relink_kwargs))

    try:
        from app.modules.auth.service import relink_patient_records as relink_auth

        relinked_counts.update(await relink_auth(db, **relink_kwargs))
    except ImportError:
        pass

    # Re-point any aliases attached to source onto target, and record source.patient_code as alias
    source_aliases = (
        await db.execute(
            select(PatientAlias).where(
                PatientAlias.patient_id == source.id,
                PatientAlias.is_deleted.is_(False),
            )
        )
    ).scalars().all()
    for al in source_aliases:
        al.patient_id = target.id

    existing_source_alias = (
        await db.execute(
            select(PatientAlias).where(
                func.lower(PatientAlias.alias_code) == source.patient_code.lower(),
                PatientAlias.is_deleted.is_(False),
            )
        )
    ).scalar_one_or_none()
    if existing_source_alias is None:
        db.add(
            PatientAlias(
                patient_id=target.id,
                alias_code=source.patient_code,
                alias_type="temporary",
                notes=f"Merged temporary patient {source.patient_code}: {payload.reason}",
                created_by=actor.id,
            )
        )

    now_utc = utc_now()
    source.merged_into_patient_id = target.id
    source.is_deleted = True
    source.deleted_at = now_utc
    source.deleted_by = actor.id

    merge_record = PatientMerge(
        source_patient_id=source.id,
        target_patient_id=target.id,
        source_code=source.patient_code,
        target_code=target.patient_code,
        reason=payload.reason,
        merged_by=actor.id,
        merged_at=now_utc,
        relinked_counts=relinked_counts,
    )
    db.add(merge_record)
    await db.flush()

    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action="merge",
        entity_type="patient_merge",
        entity_id=merge_record.id,
        before={"source_patient_id": str(source.id), "source_code": source.patient_code},
        after={
            "target_patient_id": str(target.id),
            "target_code": target.patient_code,
            "reason": payload.reason,
            "relinked_counts": relinked_counts,
        },
        ip_address=ip_address,
    )
    await db.commit()
    await db.refresh(merge_record)
    return merge_record


async def search_patients(
    db: AsyncSession,
    *,
    phone: str | None = None,
    patient_code: str | None = None,
    name: str | None = None,
    q: str | None = None,
    limit: int = 25,
    offset: int = 0,
    actor: CurrentUser,
    ip_address: str = "unknown",
) -> tuple[list[Patient], int]:
    """Search canonical patients by phone, patient_code, registration_number, name, or alias."""
    raw_terms = {
        k: v.strip()
        for k, v in (("q", q), ("phone", phone), ("patient_code", patient_code), ("name", name))
        if v is not None and v.strip()
    }
    if actor.role != "patient" and (not raw_terms or not any(len(v) >= 3 for v in raw_terms.values())):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="At least one search filter (q, phone, patient_code, or name) with >= 3 characters is required",
        )

    stmt = select(Patient).where(
        Patient.is_deleted.is_(False),
        Patient.merged_into_patient_id.is_(None),
    )

    if actor.role == "patient":
        if actor.patient_id is not None:
            stmt = stmt.where(or_(Patient.id == actor.patient_id, Patient.user_id == actor.id))
        else:
            stmt = stmt.where(Patient.user_id == actor.id)

    if phone:
        norm = normalize_phone(phone)
        stmt = stmt.where(or_(Patient.phone == norm, Patient.phone.ilike(f"%{phone.strip()}%")))
    if patient_code:
        code_term = patient_code.strip()
        stmt = stmt.where(
            or_(
                Patient.patient_code.ilike(f"%{code_term}%"),
                Patient.registration_number.ilike(f"%{code_term}%"),
                Patient.id.in_(
                    select(PatientAlias.patient_id).where(
                        PatientAlias.is_deleted.is_(False),
                        PatientAlias.alias_code.ilike(f"%{code_term}%"),
                    )
                ),
            )
        )
    if name:
        stmt = stmt.where(Patient.full_name.ilike(f"%{name.strip()}%"))
    if q:
        term = q.strip()
        norm_q = normalize_phone(term)
        stmt = stmt.where(
            or_(
                Patient.phone == norm_q,
                Patient.phone.ilike(f"%{term}%"),
                Patient.patient_code.ilike(f"%{term}%"),
                Patient.registration_number.ilike(f"%{term}%"),
                Patient.full_name.ilike(f"%{term}%"),
                Patient.id.in_(
                    select(PatientAlias.patient_id).where(
                        PatientAlias.is_deleted.is_(False),
                        PatientAlias.alias_code.ilike(f"%{term}%"),
                    )
                ),
            )
        )

    total_count = int((await db.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one() or 0)
    rows = list(
        (await db.execute(stmt.order_by(Patient.patient_code).offset(offset).limit(limit)))
        .scalars()
        .all()
    )
    canonical_query = "&".join(f"{k}={raw_terms[k]}" for k in sorted(raw_terms))
    query_hash = hashlib.sha256(canonical_query.encode("utf-8")).hexdigest()[:16]
    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action="search",
        entity_type="patient",
        entity_id=None,
        after={
            "query_hash": query_hash,
            "terms": raw_terms,
            "limit": limit,
            "offset": offset,
            "result_count": len(rows),
            "total_count": total_count,
        },
        ip_address=ip_address,
    )
    await db.commit()
    return rows, total_count


async def list_canonical_patient_phones(db: AsyncSession) -> set[str]:
    """Return normalized phone numbers for all active canonical patients (used by demo seed)."""
    rows = (
        await db.execute(
            select(Patient.phone).where(
                Patient.is_deleted.is_(False),
                Patient.merged_into_patient_id.is_(None),
                Patient.phone.is_not(None),
            )
        )
    ).scalars().all()
    return {p for p in rows if p}


async def get_patient_by_id(
    db: AsyncSession,
    *,
    patient_id: uuid.UUID,
    actor: CurrentUser,
    ip_address: str,
    audit_read: bool = True,
) -> Patient:
    """Fetch a single patient enforcing own-record access for patient role."""
    patient = (
        await db.execute(
            select(Patient).where(
                Patient.id == patient_id,
                Patient.is_deleted.is_(False),
                Patient.merged_into_patient_id.is_(None),
            )
        )
    ).scalar_one_or_none()
    if patient is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Patient not found")

    _assert_patient_access(patient, actor)

    if audit_read:
        await write_audit(
            db,
            user_id=actor.id,
            user_role=actor.role,
            action="read",
            entity_type="patient",
            entity_id=patient.id,
            ip_address=ip_address,
        )
        await db.commit()

    return patient


async def get_patient_dto(db: AsyncSession, patient_id: uuid.UUID) -> PatientRead:
    """Cross-module service function returning a PatientRead DTO without exposing ORM models."""
    patient = (
        await db.execute(
            select(Patient).where(
                Patient.id == patient_id,
                Patient.is_deleted.is_(False),
                Patient.merged_into_patient_id.is_(None),
            )
        )
    ).scalar_one_or_none()
    if patient is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Patient not found")
    return await to_patient_read(db, patient)


_PATIENT_DIRECT_FIELDS = {"address", "emergency_contact", "blood_group", "preferred_language"}
_PATIENT_CLINICAL_REPORT_FIELDS = {"allergies", "chronic_conditions", "current_medicines"}


async def update_patient(
    db: AsyncSession,
    *,
    patient_id: uuid.UUID,
    payload: PatientUpdate,
    actor: CurrentUser,
    ip_address: str,
) -> Patient:
    """Update patient demographics/clinical fields (patients stage clinical edits for clinician approval)."""
    patient = await get_patient_by_id(
        db,
        patient_id=patient_id,
        actor=actor,
        ip_address=ip_address,
        audit_read=False,
    )
    before = serialize_model(patient)
    updates = payload.model_dump(exclude_unset=True)

    if actor.role == "patient":
        disallowed = sorted(
            set(updates.keys()) - _PATIENT_DIRECT_FIELDS - _PATIENT_CLINICAL_REPORT_FIELDS
        )
        if disallowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=(
                    f"Patients cannot directly modify {', '.join(disallowed)}. "
                    "Use the verified phone-change endpoint for phone updates."
                ),
            )
        clinical_staged = {
            k: updates.pop(k) for k in list(updates.keys()) if k in _PATIENT_CLINICAL_REPORT_FIELDS
        }
        if clinical_staged:
            staged = PatientReportedUpdate(
                patient_id=patient.id,
                submitted_by=actor.id,
                payload_json=clinical_staged,
                status="pending",
            )
            db.add(staged)
            await db.flush()
            await write_audit(
                db,
                user_id=actor.id,
                user_role=actor.role,
                action="patient_reported_update_submitted",
                entity_type="patient_reported_update",
                entity_id=staged.id,
                after={"patient_id": str(patient.id), "fields": sorted(clinical_staged.keys())},
                ip_address=ip_address,
            )

        if updates:
            for field, value in updates.items():
                setattr(patient, field, value)
            await db.flush()
            await write_audit(
                db,
                user_id=actor.id,
                user_role=actor.role,
                action="update",
                entity_type="patient",
                entity_id=patient.id,
                before=before,
                after=serialize_model(patient),
                ip_address=ip_address,
            )
        await db.commit()
        await db.refresh(patient)
        return patient

    if "phone" in updates and updates["phone"] is not None:
        updates["phone"] = normalize_phone(updates["phone"])
    for field, value in updates.items():
        setattr(patient, field, value)

    await db.flush()
    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action="update",
        entity_type="patient",
        entity_id=patient.id,
        before=before,
        after=serialize_model(patient),
        ip_address=ip_address,
    )
    await db.commit()
    await db.refresh(patient)
    return patient


async def list_reported_updates(
    db: AsyncSession,
    *,
    actor: CurrentUser,
    patient_id: uuid.UUID | None = None,
    status_filter: str | None = None,
) -> list[PatientReportedUpdate]:
    """List patient-reported clinical updates (patients see only their own)."""
    stmt = select(PatientReportedUpdate).where(PatientReportedUpdate.is_deleted.is_(False))
    if actor.role == "patient":
        if patient_id is not None and patient_id != actor.patient_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Patients may only view their own reported updates",
            )
        if actor.patient_id is None:
            return []
        stmt = stmt.where(PatientReportedUpdate.patient_id == actor.patient_id)
    elif patient_id is not None:
        stmt = stmt.where(PatientReportedUpdate.patient_id == patient_id)

    if status_filter:
        stmt = stmt.where(PatientReportedUpdate.status == status_filter)
    stmt = stmt.order_by(PatientReportedUpdate.created_at.desc())
    return list((await db.execute(stmt)).scalars().all())


async def decide_reported_update(
    db: AsyncSession,
    *,
    update_id: uuid.UUID,
    payload: PatientReportedUpdateDecisionRequest,
    actor: CurrentUser,
    ip_address: str,
) -> PatientReportedUpdate:
    """Clinician accept or reject a staged patient-reported clinical update."""
    update_row = (
        await db.execute(
            select(PatientReportedUpdate).where(
                PatientReportedUpdate.id == update_id,
                PatientReportedUpdate.is_deleted.is_(False),
            )
        )
    ).scalar_one_or_none()
    if update_row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Reported update not found")
    if update_row.status != "pending":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Reported update already {update_row.status}",
        )

    patient = (
        await db.execute(
            select(Patient).where(
                Patient.id == update_row.patient_id,
                Patient.is_deleted.is_(False),
            )
        )
    ).scalar_one_or_none()
    if patient is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Patient not found")

    now_utc = utc_now()
    if payload.decision == "accepted":
        pat_before = serialize_model(patient)
        for field in _PATIENT_CLINICAL_REPORT_FIELDS:
            if field in update_row.payload_json:
                setattr(patient, field, update_row.payload_json[field])
        await db.flush()
        await write_audit(
            db,
            user_id=actor.id,
            user_role=actor.role,
            action="update",
            entity_type="patient",
            entity_id=patient.id,
            before=pat_before,
            after=serialize_model(patient),
            ip_address=ip_address,
        )

    update_row.status = payload.decision
    update_row.reviewed_by = actor.id
    update_row.reviewed_at = now_utc
    update_row.review_notes = payload.review_notes
    await db.flush()

    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action=f"patient_reported_update_{payload.decision}",
        entity_type="patient_reported_update",
        entity_id=update_row.id,
        after={
            "patient_id": str(patient.id),
            "status": update_row.status,
            "review_notes": payload.review_notes,
        },
        ip_address=ip_address,
    )
    await db.commit()
    await db.refresh(update_row)
    return update_row


async def request_phone_change(
    db: AsyncSession,
    *,
    patient_id: uuid.UUID,
    new_phone: str,
    actor: CurrentUser,
    ip_address: str,
):
    """Step 1 of two-step phone change: check uniqueness and send OTP to the new number."""
    patient = await get_patient_by_id(
        db,
        patient_id=patient_id,
        actor=actor,
        ip_address=ip_address,
        audit_read=False,
    )
    norm_new = await check_phone_available(
        db,
        phone=new_phone,
        exclude_user_id=patient.user_id,
    )
    return await send_otp(db, phone=norm_new, ip_address=ip_address)


async def confirm_phone_change(
    db: AsyncSession,
    *,
    patient_id: uuid.UUID,
    new_phone: str,
    otp: str,
    actor: CurrentUser,
    ip_address: str,
) -> Patient:
    """Step 2 of two-step phone change: verify OTP on new number and update Patient + UserAccount atomically."""
    patient = await get_patient_by_id(
        db,
        patient_id=patient_id,
        actor=actor,
        ip_address=ip_address,
        audit_read=False,
    )
    norm_new = normalize_phone(new_phone)
    await check_phone_available(db, phone=norm_new, exclude_user_id=patient.user_id)
    await verify_otp_challenge(
        db,
        phone=norm_new,
        otp=otp,
        ip_address=ip_address,
        issue_tokens_if_user_exists=False,
    )

    before = serialize_model(patient)
    patient.phone = norm_new
    if patient.user_id is not None:
        await update_user_phone(db, user_id=patient.user_id, new_phone=norm_new)

    await db.flush()
    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action="phone_changed",
        entity_type="patient",
        entity_id=patient.id,
        before={"phone": before.get("phone")},
        after={"phone": norm_new},
        ip_address=ip_address,
    )
    await db.commit()
    await db.refresh(patient)
    return patient


async def claim_patient_record(
    db: AsyncSession,
    *,
    payload: PatientClaimRequest,
    actor: CurrentUser,
    ip_address: str,
) -> Patient:
    """Link an authenticated patient user account to an existing PAT- record after OTP verification."""
    code = payload.patient_code.strip().upper()
    patient = (
        await db.execute(
            select(Patient).where(
                func.upper(Patient.patient_code) == code,
                Patient.is_deleted.is_(False),
                Patient.merged_into_patient_id.is_(None),
            )
        )
    ).scalar_one_or_none()
    if patient is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Patient record not found")
    if not patient.phone:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Patient record has no registered phone number to verify",
        )
    if patient.user_id is not None and patient.user_id != actor.id:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Patient record is already linked to another user account",
        )

    norm_phone = await verify_phone_token(
        db,
        verification_token=payload.verification_token,
        phone=patient.phone,
    )
    await link_user_patient_id(
        db,
        norm_phone,
        patient.id,
        verified_claim=True,
        user_id=actor.id,
    )
    patient.user_id = actor.id
    await db.flush()
    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action="patient_claimed",
        entity_type="patient",
        entity_id=patient.id,
        after={"patient_code": patient.patient_code, "user_id": str(actor.id)},
        ip_address=ip_address,
    )
    await db.commit()
    await db.refresh(patient)
    return patient


async def get_patient_history(
    db: AsyncSession,
    *,
    patient_id: uuid.UUID,
    actor: CurrentUser,
    ip_address: str,
) -> PatientHistoryResponse:
    """Aggregate patient demographics, visits, vitals, prescriptions, and reports with audit."""
    patient = await get_patient_by_id(
        db,
        patient_id=patient_id,
        actor=actor,
        ip_address=ip_address,
        audit_read=False,
    )

    visits: list[dict[str, Any]] = []
    vitals: list[dict[str, Any]] = []
    try:
        from app.modules.appointments.service import list_patient_visits_summary

        visits = await list_patient_visits_summary(db, patient.id)
    except ImportError:
        visits = []

    try:
        from app.modules.clinical.service import list_patient_vitals_summary

        vitals = await list_patient_vitals_summary(db, patient.id)
    except ImportError:
        vitals = []

    prescriptions: list[dict[str, Any]] = []
    try:
        from app.modules.prescriptions.service import list_patient_prescriptions_summary

        prescriptions = await list_patient_prescriptions_summary(db, patient.id)
    except ImportError:
        prescriptions = []

    lab_reports: list[dict[str, Any]] = []
    try:
        from app.modules.lab.service import list_patient_lab_reports_summary

        lab_reports = await list_patient_lab_reports_summary(db, patient.id)
    except ImportError:
        lab_reports = []

    radiology_reports: list[dict[str, Any]] = []
    try:
        from app.modules.radiology.service import list_patient_radiology_reports_summary

        radiology_reports = await list_patient_radiology_reports_summary(db, patient.id)
    except ImportError:
        radiology_reports = []

    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action="read",
        entity_type="patient_history",
        entity_id=patient.id,
        ip_address=ip_address,
    )
    await db.commit()

    return PatientHistoryResponse(
        patient=await to_patient_read(db, patient),
        visits=visits,
        vitals=vitals,
        prescriptions=prescriptions,
        lab_reports=lab_reports,
        radiology_reports=radiology_reports,
    )
