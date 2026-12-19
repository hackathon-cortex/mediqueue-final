"""Pydantic schemas for visits, appointments, check-in, and priority queue."""

import uuid
from datetime import date, datetime, time
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.modules.patients.schemas import PatientTempCreateRequest


class AppointmentBookRequest(BaseModel):
    """Book an appointment (online slot hold, walk-in, or emergency bypass)."""

    patient_id: uuid.UUID | None = None
    quick_emergency_patient: PatientTempCreateRequest | None = None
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
    wait_started_at: datetime | None = None
    wait_minutes: int = 0
    effective_priority_rank: int | None = None
    starvation_boosted: bool = False
    returned_reason: str | None = None
    returned_from_doctor_id: uuid.UUID | None = None
    referral_id: uuid.UUID | None = None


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


class QueueReturnRequest(BaseModel):
    """Return a wrongly assigned queue token for reassignment or transfer."""

    reason: str = Field(min_length=3, max_length=500)
    target_doctor_id: uuid.UUID | None = None
    target_department: str | None = None


class ReferralCreateRequest(BaseModel):
    """Refer an active visit to another doctor/department."""

    to_doctor_id: uuid.UUID
    reason: str = Field(min_length=3, max_length=500)
    urgency: str = Field(default="routine", pattern="^(routine|urgent|critical)$")
    to_department: str | None = None


class ReferralRead(BaseModel):
    """Patient referral record schema."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    visit_id: uuid.UUID
    patient_id: uuid.UUID
    from_doctor_id: uuid.UUID | None
    to_doctor_id: uuid.UUID
    to_department: str | None
    reason: str
    urgency: str
    status: str
    new_token_id: uuid.UUID | None
    referred_by: uuid.UUID | None
    referred_at: datetime


class ReferralResponse(BaseModel):
    """Composite response returned upon referring a patient."""

    referral: ReferralRead
    token: QueueTokenRead


class AppointmentPaymentConfirmResult(BaseModel):
    """Result of payment confirmation including late-payment rebook or refund signal."""

    status: Literal["confirmed", "rebooked", "refund_required", "no_appointment"]
    appointment_id: uuid.UUID | None = None
    visit_id: uuid.UUID
    slot_id: uuid.UUID | None = None
    reason: str | None = None
