"""Appointments & Queue ORM models: Visit, Appointment, QueueToken."""

import uuid
from datetime import date, datetime, time
from typing import Any

from sqlalchemy import JSON, Boolean, Date, DateTime, Integer, String, Time, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, BaseModelMixin


class Visit(Base, BaseModelMixin):
    """Single clinical encounter (OPD, IPD, or Emergency)."""

    __tablename__ = "visits"

    visit_code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False, index=True)
    patient_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, index=True)
    doctor_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True, index=True)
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

    visit_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), unique=True, nullable=False, index=True)
    patient_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, index=True)
    doctor_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True, index=True)
    slot_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True, index=True)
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

    token_number: Mapped[int] = mapped_column(Integer, nullable=False)
    token_display: Mapped[str] = mapped_column(String(24), nullable=False, index=True)
    visit_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, index=True)
    patient_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, index=True)
    doctor_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, index=True)
    queue_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    queue_type: Mapped[str] = mapped_column(String(32), nullable=False, default="fresh")
    urgency: Mapped[str] = mapped_column(String(24), nullable=False, default="routine")
    priority_rank: Mapped[int] = mapped_column(Integer, nullable=False, default=3, index=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="waiting", index=True)
    estimated_wait_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
