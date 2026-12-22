"""Patient ORM models: Patient, PatientRegistration, PatientAlias, PatientMerge."""

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import JSON, Boolean, Date, DateTime, Integer, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, BaseModelMixin


class Patient(Base, BaseModelMixin):
    """Registered patient (permanent PAT- or temporary TMP-) with registration validity & medical background."""

    __tablename__ = "patients"

    patient_code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False, index=True)
    phone: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    family_suffix: Mapped[str | None] = mapped_column(String(8), nullable=True, default=None)
    family_code: Mapped[str | None] = mapped_column(String(48), nullable=True, default=None, index=True)

    is_temporary: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, index=True)
    merged_into_patient_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), nullable=True, index=True
    )

    registration_number: Mapped[str | None] = mapped_column(
        String(32), unique=True, nullable=True, index=True
    )
    registration_issued_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    registration_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_reconfirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True, index=True)

    full_name: Mapped[str] = mapped_column(String(160), nullable=False, index=True)
    age: Mapped[int | None] = mapped_column(Integer, nullable=True)
    date_of_birth: Mapped[date | None] = mapped_column(Date, nullable=True)
    gender: Mapped[str] = mapped_column(String(24), nullable=False, default="other")
    address: Mapped[str | None] = mapped_column(String(500), nullable=True)
    blood_group: Mapped[str | None] = mapped_column(String(12), nullable=True)
    emergency_contact: Mapped[str | None] = mapped_column(String(160), nullable=True)

    allergies: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    chronic_conditions: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    current_medicines: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    background_notes: Mapped[str | None] = mapped_column(String(1000), nullable=True)


class PatientRegistration(Base, BaseModelMixin):
    """Audit trail of issued and renewed REG- registration certificates."""

    __tablename__ = "patient_registrations"

    patient_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, index=True)
    registration_number: Mapped[str] = mapped_column(String(32), unique=True, nullable=False, index=True)
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="active", index=True)
    reconfirmed_fields: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    issued_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    # Legacy nullable column preserved from migration 0017 (not dropped to preserve DB compatibility).
    renewed_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    notes: Mapped[str | None] = mapped_column(String(500), nullable=True)


class PatientAlias(Base, BaseModelMixin):
    """Searchable alias identifier (legacy PAT-, merged TMP-, external IDs) linked to a canonical patient."""

    __tablename__ = "patient_aliases"

    patient_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, index=True)
    alias_code: Mapped[str] = mapped_column(String(48), unique=True, nullable=False, index=True)
    alias_type: Mapped[str] = mapped_column(String(24), nullable=False, default="legacy_pat")
    # Legacy nullable columns preserved from migration 0017 (not dropped to preserve DB compatibility).
    source_patient_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    merged_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    merged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    notes: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)


class PatientMerge(Base, BaseModelMixin):
    """Immutable record of merging a temporary emergency patient into a canonical permanent patient."""

    __tablename__ = "patient_merges"

    source_patient_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, index=True)
    target_patient_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, index=True)
    source_code: Mapped[str] = mapped_column(String(32), nullable=False)
    target_code: Mapped[str] = mapped_column(String(32), nullable=False)
    reason: Mapped[str] = mapped_column(String(500), nullable=False)
    merged_by: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    merged_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    relinked_counts: Mapped[dict[str, int]] = mapped_column(JSON, nullable=False, default=dict)
