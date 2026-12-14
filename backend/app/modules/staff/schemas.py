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
