"""Patients service layer: registration, search, self-access checks, and history aggregation."""

import re
import uuid
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import serialize_model, write_audit
from app.core.deps import CurrentUser
from app.core.ids import next_business_id
from app.modules.auth.service import link_user_patient_id
from app.modules.patients.models import Patient
from app.modules.patients.schemas import (
    PatientCreate,
    PatientHistoryResponse,
    PatientRead,
    PatientUpdate,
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
) -> Patient:
    """Create and flush a Patient ORM row with sequential PAT- ID and phone suffix."""
    norm_phone = normalize_phone(payload.phone)

    count_stmt = select(func.count()).select_from(Patient).where(Patient.phone == norm_phone)
    existing_count = int((await db.execute(count_stmt)).scalar_one())

    suffix = payload.family_suffix.strip() if payload.family_suffix else f"{existing_count + 1:02d}"
    family_code = f"{norm_phone}-{suffix}"

    dup = (
        await db.execute(select(Patient).where(Patient.family_code == family_code))
    ).scalar_one_or_none()
    if dup is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Family suffix '{suffix}' already exists for this phone number",
        )

    patient_code = await next_business_id(db, "PAT")
    patient = Patient(
        patient_code=patient_code,
        phone=norm_phone,
        family_suffix=suffix,
        family_code=family_code,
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
    patient = await _create_patient_record(db, payload=payload, user_id=user_id)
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
    return patient.id, patient.patient_code, patient.phone


async def register_patient(
    db: AsyncSession,
    *,
    payload: PatientCreate,
    actor: CurrentUser,
    ip_address: str,
) -> Patient:
    """Register a patient with sequential PAT- ID and phone-based family suffix."""
    patient = await _create_patient_record(db, payload=payload)

    linked_user_id = await link_user_patient_id(db, patient.phone, patient.id)
    if linked_user_id is not None:
        patient.user_id = linked_user_id
        await db.flush()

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


async def search_patients(
    db: AsyncSession,
    *,
    phone: str | None = None,
    patient_code: str | None = None,
    name: str | None = None,
    q: str | None = None,
    actor: CurrentUser,
) -> list[Patient]:
    """Search patients by phone, patient_code, or name. Patients see only their own data."""
    stmt = select(Patient).where(Patient.is_deleted.is_(False))

    if actor.role == "patient":
        if actor.patient_id is not None:
            stmt = stmt.where(or_(Patient.id == actor.patient_id, Patient.user_id == actor.id))
        else:
            stmt = stmt.where(Patient.user_id == actor.id)

    if phone:
        norm = normalize_phone(phone)
        stmt = stmt.where(or_(Patient.phone == norm, Patient.phone.ilike(f"%{phone.strip()}%")))
    if patient_code:
        stmt = stmt.where(Patient.patient_code.ilike(f"%{patient_code.strip()}%"))
    if name:
        stmt = stmt.where(Patient.full_name.ilike(f"%{name.strip()}%"))
    if q:
        term = q.strip()
        stmt = stmt.where(
            or_(
                Patient.phone.ilike(f"%{term}%"),
                Patient.patient_code.ilike(f"%{term}%"),
                Patient.family_code.ilike(f"%{term}%"),
                Patient.full_name.ilike(f"%{term}%"),
            )
        )

    stmt = stmt.order_by(Patient.patient_code)
    return list((await db.execute(stmt)).scalars().all())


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
            select(Patient).where(Patient.id == patient_id, Patient.is_deleted.is_(False))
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
            select(Patient).where(Patient.id == patient_id, Patient.is_deleted.is_(False))
        )
    ).scalar_one_or_none()
    if patient is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Patient not found")
    return PatientRead.model_validate(patient)


async def update_patient(
    db: AsyncSession,
    *,
    patient_id: uuid.UUID,
    payload: PatientUpdate,
    actor: CurrentUser,
    ip_address: str,
) -> Patient:
    """Update patient demographics, allergies, chronic conditions, or medicines."""
    patient = await get_patient_by_id(
        db,
        patient_id=patient_id,
        actor=actor,
        ip_address=ip_address,
        audit_read=False,
    )
    before = serialize_model(patient)

    updates = payload.model_dump(exclude_unset=True)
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
        patient=PatientRead.model_validate(patient),
        visits=visits,
        vitals=vitals,
        prescriptions=prescriptions,
        lab_reports=lab_reports,
        radiology_reports=radiology_reports,
    )
