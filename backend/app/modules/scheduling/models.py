"""Scheduling ORM models."""

import uuid
from datetime import date, datetime, time
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Time,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, BaseModelMixin


class DoctorProfile(Base, BaseModelMixin):
    """Scheduling profile for a doctor (keyed by doctor_id = Staff.id)."""

    __tablename__ = "doctor_profiles"

    doctor_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("staff.id", name="fk_doctor_profiles_doctor_id", ondelete="RESTRICT"),
        unique=True,
        nullable=False,
    )
    full_name: Mapped[str] = mapped_column(String(160), nullable=False)
    department: Mapped[str] = mapped_column(String(100), nullable=False, default="General Medicine")
    specialty: Mapped[str] = mapped_column(String(120), nullable=False, default="Internal Medicine", index=True)
    consultation_fee: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False, default=Decimal("500.00"))
    slot_duration_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=15)
    duty_status: Mapped[str] = mapped_column(String(24), nullable=False, default="on_duty", index=True)
    assignment_type: Mapped[str] = mapped_column(String(24), nullable=False, default="opd")


class DoctorRoster(Base, BaseModelMixin):
    """Weekly shift roster for a doctor (OPD, ICU, or on-call)."""

    __tablename__ = "doctor_rosters"

    doctor_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("staff.id", name="fk_doctor_rosters_doctor_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    day_of_week: Mapped[int] = mapped_column(Integer, nullable=False)  # 0=Mon..6=Sun
    shift: Mapped[str] = mapped_column(String(24), nullable=False, default="morning")
    start_time: Mapped[time] = mapped_column(Time, nullable=False)
    end_time: Mapped[time] = mapped_column(Time, nullable=False)
    assignment: Mapped[str] = mapped_column(String(24), nullable=False, default="opd")
    is_on_call: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class DoctorLeave(Base, BaseModelMixin):
    """Doctor leave window and assigned covering doctor."""

    __tablename__ = "doctor_leaves"

    doctor_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("staff.id", name="fk_doctor_leaves_doctor_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    start_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    end_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    reason: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="approved")
    covering_doctor_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("staff.id", name="fk_doctor_leaves_covering_doctor_id", ondelete="RESTRICT"),
        nullable=True,
    )


class AppointmentSlot(Base, BaseModelMixin):
    """Generated appointment time slot for a doctor and date."""

    __tablename__ = "appointment_slots"
    __table_args__ = (
        UniqueConstraint("doctor_id", "slot_date", "start_time", name="uq_doctor_date_slot"),
    )

    doctor_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("staff.id", name="fk_appointment_slots_doctor_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    slot_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    start_time: Mapped[time] = mapped_column(Time, nullable=False)
    end_time: Mapped[time] = mapped_column(Time, nullable=False)
    state: Mapped[str] = mapped_column(String(24), nullable=False, default="free", index=True)
    held_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    held_by_visit_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "visits.id",
            name="fk_appointment_slots_held_by_visit_id",
            ondelete="RESTRICT",
            use_alter=True,
        ),
        nullable=True,
        index=True,
    )
