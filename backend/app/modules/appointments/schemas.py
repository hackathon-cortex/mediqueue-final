"""Pydantic schemas for visits, appointments, check-in, and priority queue."""

import uuid
from datetime import date, datetime, time

from pydantic import BaseModel, ConfigDict, Field


class AppointmentBookRequest(BaseModel):
    """Book an appointment (online slot hold, walk-in, or emergency bypass)."""

    patient_id: uuid.UUID
    doctor_id: uuid.UUID | None = None
    slot_id: uuid.UUID | None = None
    scheduled_date: date | None = None
    booking_mode: str = Field(default="online", pattern="^(online|walk_in|emergency)$")
    queue_type: str = Field(default="fresh", pattern="^(fresh|report_review|walk_in|emergency)$")
    urgency: str = Field(default="routine", pattern="^(routine|urgent|critical)$")
    symptoms: list[str] = Field(default_factory=list)
    chief_complaint: str | None = Field(default=None, max_length=500)


class AppointmentCancelRequest(BaseModel):
    """Cancel an appointment."""

    reason: str = Field(default="Patient requested cancellation", min_length=2, max_length=255)


class VisitRead(BaseModel):
    """Visit record schema."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    visit_code: str
    patient_id: uuid.UUID
    doctor_id: uuid.UUID | None
    visit_type: str
    booking_mode: str
    urgency: str
    status: str
    symptoms: list[str]
    chief_complaint: str | None
    checked_in_at: datetime | None
    created_at: datetime


class AppointmentRead(BaseModel):
    """Appointment record schema."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    visit_id: uuid.UUID
    patient_id: uuid.UUID
    doctor_id: uuid.UUID | None
    slot_id: uuid.UUID | None
    scheduled_date: date
    scheduled_time: time | None
    status: str
    hold_expires_at: datetime | None
    payment_verified: bool
    refund_eligible: bool


class QueueTokenRead(BaseModel):
    """Priority queue token schema."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    token_number: int
    token_display: str
    visit_id: uuid.UUID
    patient_id: uuid.UUID
    doctor_id: uuid.UUID
    queue_date: date
    queue_type: str
    urgency: str
    priority_rank: int
    status: str
    estimated_wait_minutes: int
    position: int = 0


class AppointmentBookingResponse(BaseModel):
    """Composite response returned upon appointment booking."""

    visit: VisitRead
    appointment: AppointmentRead
    token: QueueTokenRead | None = None


class CheckInResponse(BaseModel):
    """Response after marking patient arrival at check-in."""

    visit: VisitRead
    token: QueueTokenRead | None = None
    nurse_station_notified: bool = True


class QueueListResponse(BaseModel):
    """Live ordered queue for a doctor."""

    doctor_id: uuid.UUID
    queue_date: date
    items: list[QueueTokenRead]
    wait_model_version: str
