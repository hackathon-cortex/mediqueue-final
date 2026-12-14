"""Pydantic schemas for staff master CRUD."""

import uuid
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class StaffCreate(BaseModel):
    """Create a staff member and optionally provision a login account."""

    full_name: str = Field(min_length=2, max_length=160)
    role_name: str = Field(min_length=2, max_length=64)
    department: str = Field(default="General", max_length=100)
    specialization: str | None = Field(default=None, max_length=120)
    registration_number: str | None = Field(default=None, max_length=100)
    phone: str = Field(min_length=6, max_length=32)
    email: EmailStr | None = None
    joining_date: date | None = None
    status: str = Field(default="active", pattern="^(active|inactive|on_leave)$")
    username: str | None = Field(default=None, max_length=120)
    password: str | None = Field(default=None, min_length=6, max_length=128)
    admin_level: str | None = Field(default=None, max_length=64)


class StaffUpdate(BaseModel):
    """Update mutable fields on a staff record."""

    full_name: str | None = Field(default=None, min_length=2, max_length=160)
    role_name: str | None = Field(default=None, min_length=2, max_length=64)
    department: str | None = Field(default=None, max_length=100)
    specialization: str | None = Field(default=None, max_length=120)
    registration_number: str | None = Field(default=None, max_length=100)
    phone: str | None = Field(default=None, min_length=6, max_length=32)
    email: EmailStr | None = None
    joining_date: date | None = None
    status: str | None = Field(default=None, pattern="^(active|inactive|on_leave)$")


class StaffRead(BaseModel):
    """Public representation of a staff record."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    staff_code: str
    user_id: uuid.UUID | None
    full_name: str
    role_name: str
    department: str
    specialization: str | None
    registration_number: str | None
    phone: str
    email: str | None
    joining_date: date | None
    status: str
    created_at: datetime
    updated_at: datetime


class BiometricPunchRequest(BaseModel):
    """Biometric device check-in or check-out event."""

    staff_code: str = Field(min_length=2, max_length=32)
    event_type: str = Field(pattern="^(check_in|check_out)$")
    device_id: str = Field(default="BIO-GATE-1", max_length=64)
    recorded_at: datetime | None = None


class BiometricAttendanceRead(BaseModel):
    """Attendance record DTO."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    staff_id: uuid.UUID
    staff_code: str
    device_id: str
    event_type: str
    recorded_at: datetime
    worked_minutes: int
    overtime_minutes: int


class StaffRosterCreate(BaseModel):
    """Assign staff shift and ward."""

    staff_id: uuid.UUID
    shift: str = Field(pattern="^(morning|evening|night)$")
    roster_date: date
    ward_name: str | None = Field(default=None, max_length=64)
    notes: str | None = Field(default=None, max_length=300)


class StaffRosterRead(BaseModel):
    """Roster assignment DTO."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    staff_id: uuid.UUID
    role_name: str
    shift: str
    roster_date: date
    ward_name: str | None
    notes: str | None


class StaffLeaveCreate(BaseModel):
    """Submit a staff leave request."""

    staff_id: uuid.UUID
    start_date: date
    end_date: date
    reason: str = Field(min_length=3, max_length=400)


class StaffLeaveDecision(BaseModel):
    """Approve or reject leave; optional substitute reassigns patients."""

    status: str = Field(pattern="^(approved|rejected)$")
    substitute_staff_id: uuid.UUID | None = None
    decision_remarks: str | None = Field(default=None, max_length=300)


class StaffLeaveRead(BaseModel):
    """Staff leave DTO."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    staff_id: uuid.UUID
    start_date: date
    end_date: date
    reason: str
    status: str
    substitute_staff_id: uuid.UUID | None
    reassigned_patients_count: int
    decision_remarks: str | None
    decided_by: uuid.UUID | None
    decided_at: datetime | None
