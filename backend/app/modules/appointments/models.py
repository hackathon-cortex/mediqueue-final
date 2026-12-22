"""Appointments & Queue ORM models: Visit, Appointment, QueueToken."""

import uuid
from datetime import date, datetime, time
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Time,
    Uuid,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, BaseModelMixin, utc_now


class Visit(Base, BaseModelMixin):
    """Single clinical encounter (OPD, IPD, or Emergency)."""

    __tablename__ = "visits"
    __table_args__ = (
        Index(
            "ix_visits_active_patient_status",
            "patient_id",
            "status",
            sqlite_where=text("is_deleted = 0"),
            postgresql_where=text("is_deleted = false"),
        ),
    )

    visit_code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    patient_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("patients.id", name="fk_visits_patient_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    doctor_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("staff.id", name="fk_visits_doctor_id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    visit_type: Mapped[str] = mapped_column(String(24), nullable=False, default="OPD")
    booking_mode: Mapped[str] = mapped_column(String(24), nullable=False, default="online")
    urgency: Mapped[str] = mapped_column(String(24), nullable=False, default="routine", index=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="hold", index=True)
    symptoms: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    chief_complaint: Mapped[str | None] = mapped_column(String(500), nullable=True)

    checked_in_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    vitals_ready_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    consultation_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Appointment(Base, BaseModelMixin):
    """Scheduled or walk-in appointment tied to a Visit and optional AppointmentSlot."""

    __tablename__ = "appointments"
    __table_args__ = (
        Index(
            "uq_active_appointment_per_slot",
            "slot_id",
            unique=True,
            sqlite_where=text(
                "slot_id IS NOT NULL AND status IN ('held', 'confirmed', 'checked_in') AND is_deleted = 0"
            ),
            postgresql_where=text(
                "slot_id IS NOT NULL AND status IN ('held', 'confirmed', 'checked_in') AND is_deleted = false"
            ),
        ),
    )

    visit_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("visits.id", name="fk_appointments_visit_id", ondelete="RESTRICT"),
        unique=True,
        nullable=False,
    )
    patient_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("patients.id", name="fk_appointments_patient_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    doctor_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("staff.id", name="fk_appointments_doctor_id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    slot_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("appointment_slots.id", name="fk_appointments_slot_id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    scheduled_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    scheduled_time: Mapped[time | None] = mapped_column(Time, nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="held", index=True)
    hold_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    payment_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    cancellation_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    refund_eligible: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)


class QueueToken(Base, BaseModelMixin):
    """Doctor consultation queue token with priority ordering."""

    __tablename__ = "queue_tokens"
    __table_args__ = (
        Index(
            "ix_queue_tokens_active_doc_date_status",
            "doctor_id",
            "queue_date",
            "status",
            sqlite_where=text("is_deleted = 0"),
            postgresql_where=text("is_deleted = false"),
        ),
    )

    token_number: Mapped[int] = mapped_column(Integer, nullable=False)
    token_display: Mapped[str] = mapped_column(String(24), nullable=False, index=True)
    visit_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("visits.id", name="fk_queue_tokens_visit_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    patient_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("patients.id", name="fk_queue_tokens_patient_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    doctor_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("staff.id", name="fk_queue_tokens_doctor_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    queue_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    queue_type: Mapped[str] = mapped_column(String(32), nullable=False, default="fresh")
    urgency: Mapped[str] = mapped_column(String(24), nullable=False, default="routine")
    priority_rank: Mapped[int] = mapped_column(Integer, nullable=False, default=3, index=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="waiting", index=True)
    estimated_wait_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    wait_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    returned_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    returned_from_doctor_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("staff.id", name="fk_queue_tokens_returned_from_doctor_id", ondelete="RESTRICT"),
        nullable=True,
    )
    referral_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "patient_referrals.id",
            name="fk_queue_tokens_referral_id",
            ondelete="RESTRICT",
            use_alter=True,
        ),
        nullable=True,
        index=True,
    )


class PatientReferral(Base, BaseModelMixin):
    """Cross-doctor or cross-department patient referral on an active Visit."""

    __tablename__ = "patient_referrals"

    visit_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("visits.id", name="fk_patient_referrals_visit_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    patient_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("patients.id", name="fk_patient_referrals_patient_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    from_doctor_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("staff.id", name="fk_patient_referrals_from_doctor_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    to_doctor_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("staff.id", name="fk_patient_referrals_to_doctor_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    to_department: Mapped[str | None] = mapped_column(String(80), nullable=True)
    reason: Mapped[str] = mapped_column(String(500), nullable=False)
    urgency: Mapped[str] = mapped_column(String(24), nullable=False, default="routine")
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="active")
    new_token_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "queue_tokens.id",
            name="fk_patient_referrals_new_token_id",
            ondelete="RESTRICT",
            use_alter=True,
        ),
        nullable=True,
    )
    referred_by: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    referred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
