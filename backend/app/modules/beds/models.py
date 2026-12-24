"""Beds, Admissions, Bed Events, and Housekeeping/Porter Task ORM models."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    Uuid,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, BaseModelMixin, ClinicalRecordMixin


class Bed(Base, BaseModelMixin):
    """Hospital inpatient bed with ward type, equipment capabilities, rate, and state machine."""

    __tablename__ = "beds"

    bed_code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    ward_name: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    bed_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    floor_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    equipment: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    daily_charge: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False, default=Decimal("1500.00"))
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="available", index=True)
    current_patient_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("patients.id", name="fk_beds_current_patient_id", ondelete="RESTRICT"),
        nullable=True,
    )
    current_admission_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "admissions.id",
            name="fk_beds_current_admission_id",
            ondelete="RESTRICT",
            use_alter=True,
        ),
        nullable=True,
    )
    reserved_for_patient_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("patients.id", name="fk_beds_reserved_for_patient_id", ondelete="RESTRICT"),
        nullable=True,
    )
    monitor_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class BedEvent(Base, BaseModelMixin):
    """Immutable log of bed state transitions and telemetry."""

    __tablename__ = "bed_events"

    bed_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("beds.id", name="fk_bed_events_bed_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    from_status: Mapped[str] = mapped_column(String(32), nullable=False)
    to_status: Mapped[str] = mapped_column(String(32), nullable=False)
    patient_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("patients.id", name="fk_bed_events_patient_id", ondelete="RESTRICT"),
        nullable=True,
    )
    admission_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("admissions.id", name="fk_bed_events_admission_id", ondelete="RESTRICT"),
        nullable=True,
    )
    actor_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("user_accounts.id", name="fk_bed_events_actor_id", ondelete="RESTRICT"),
        nullable=True,
    )
    notes: Mapped[str | None] = mapped_column(String(300), nullable=True)
    event_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class Admission(Base, BaseModelMixin, ClinicalRecordMixin):
    """Inpatient admission linked to Patient ID, Visit ID, Bed, Monitor, and stay billing."""

    __tablename__ = "admissions"
    __table_args__ = (
        Index(
            "uq_active_admission_per_bed",
            "bed_id",
            unique=True,
            sqlite_where=text(
                "bed_id IS NOT NULL AND status IN ('reserved', 'admitted') AND is_deleted = 0"
            ),
            postgresql_where=text(
                "bed_id IS NOT NULL AND status IN ('reserved', 'admitted') AND is_deleted = false"
            ),
        ),
    )

    admission_code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    patient_code: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    admitting_doctor_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, index=True)
    requested_bed_type: Mapped[str] = mapped_column(String(32), nullable=False, default="general")
    required_equipment: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    waiting_priority: Mapped[str] = mapped_column(String(24), nullable=False, default="normal")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="waiting", index=True)

    bed_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("beds.id", name="fk_admissions_bed_id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    monitor_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    reserved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    checked_in_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    bed_segment_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    discharged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_billed_date: Mapped[date | None] = mapped_column(Date, nullable=True)

    diagnosis: Mapped[str | None] = mapped_column(String(500), nullable=True)
    discharge_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    follow_up_instructions: Mapped[str | None] = mapped_column(Text, nullable=True)
    transfer_history: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    price_snapshot: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    admitted_price_date: Mapped[date | None] = mapped_column(Date, nullable=True)


class HospitalTask(Base, BaseModelMixin):
    """Housekeeping bed cleaning and porter patient transport tasks."""

    __tablename__ = "hospital_tasks"

    task_type: Mapped[str] = mapped_column(String(24), nullable=False, index=True)
    bed_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("beds.id", name="fk_hospital_tasks_bed_id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    admission_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("admissions.id", name="fk_hospital_tasks_admission_id", ondelete="RESTRICT"),
        nullable=True,
    )
    patient_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("patients.id", name="fk_hospital_tasks_patient_id", ondelete="RESTRICT"),
        nullable=True,
    )
    priority: Mapped[str] = mapped_column(String(24), nullable=False, default="normal")
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="pending", index=True)
    source_location: Mapped[str | None] = mapped_column(String(120), nullable=True)
    destination_location: Mapped[str | None] = mapped_column(String(120), nullable=True)
    notes: Mapped[str | None] = mapped_column(String(400), nullable=True)
    completed_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    verified_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
