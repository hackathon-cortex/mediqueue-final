"""Pydantic schemas for doctor scheduling, rosters, leaves, slots, and covering suggestions."""

import uuid
from datetime import date, datetime, time
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class DoctorProfileUpsert(BaseModel):
    """Create or update a doctor's scheduling profile."""

    specialty: str = Field(min_length=2, max_length=120)
    department: str = Field(default="General Medicine", max_length=100)
    consultation_fee: Decimal = Field(default=Decimal("500.00"), ge=0)
    slot_duration_minutes: int = Field(default=15, ge=5, le=120)
    duty_status: str = Field(default="on_duty", pattern="^(on_duty|off_duty|on_call)$")
    assignment_type: str = Field(default="opd", pattern="^(opd|icu|both)$")


class DoctorProfileRead(BaseModel):
    """Doctor scheduling profile schema."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    doctor_id: uuid.UUID
    full_name: str
    department: str
    specialty: str
    consultation_fee: Decimal
    slot_duration_minutes: int
    duty_status: str
    assignment_type: str


class DoctorRosterCreate(BaseModel):
    """Add a weekly roster entry for a doctor."""

    day_of_week: int = Field(ge=0, le=6)
    shift: str = Field(default="morning", pattern="^(morning|evening|night)$")
    start_time: time
    end_time: time
    assignment: str = Field(default="opd", pattern="^(opd|icu)$")
    is_on_call: bool = False


class DoctorRosterRead(BaseModel):
    """Doctor roster entry schema."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    doctor_id: uuid.UUID
    day_of_week: int
    shift: str
    start_time: time
    end_time: time
    assignment: str
    is_on_call: bool


class DoctorLeaveCreate(BaseModel):
    """Create a doctor leave window."""

    start_date: date
    end_date: date
    reason: str = Field(min_length=2, max_length=255)
    status: str = Field(default="approved", pattern="^(pending|approved|rejected)$")
    covering_doctor_id: uuid.UUID | None = None


class DoctorLeaveRead(BaseModel):
    """Doctor leave record schema."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    doctor_id: uuid.UUID
    start_date: date
    end_date: date
    reason: str
    status: str
    covering_doctor_id: uuid.UUID | None


class DutyStatusUpdate(BaseModel):
    """Update doctor duty status."""

    duty_status: str = Field(pattern="^(on_duty|off_duty|on_call)$")


class CoveringDoctorSuggestion(BaseModel):
    """Suggested covering doctor of the same specialty."""

    doctor_id: uuid.UUID
    full_name: str
    specialty: str
    department: str
    duty_status: str


class DutyStatusResponse(BaseModel):
    """Response after updating duty status, including covering suggestions if off duty."""

    profile: DoctorProfileRead
    covering_suggestions: list[CoveringDoctorSuggestion] = Field(default_factory=list)


class DoctorScheduleResponse(BaseModel):
    """Combined doctor schedule, rosters, and leaves."""

    profile: DoctorProfileRead
    rosters: list[DoctorRosterRead]
    leaves: list[DoctorLeaveRead]


class SlotRead(BaseModel):
    """Generated appointment slot schema."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    doctor_id: uuid.UUID
    slot_date: date
    start_time: time
    end_time: time
    state: str
    held_until: datetime | None
    held_by_visit_id: uuid.UUID | None
