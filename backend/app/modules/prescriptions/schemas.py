"""Pydantic schemas for prescriptions and safety warnings."""

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class PrescriptionItemCreate(BaseModel):
    """Medicine line item in a new or revised prescription."""

    medicine_id: uuid.UUID | None = None
    medicine_name: str = Field(min_length=2, max_length=200)
    generic_name: str | None = Field(default=None, max_length=200)
    dose: str = Field(min_length=1, max_length=80)
    daily_dose_mg: int | None = Field(default=None, ge=0)
    frequency: str = Field(min_length=1, max_length=80)
    duration_days: int = Field(default=5, ge=1, le=365)
    quantity_prescribed: int = Field(ge=1, le=1000)


class PrescriptionCreate(BaseModel):
    """Create a versioned prescription."""

    visit_id: uuid.UUID
    notes: str | None = Field(default=None, max_length=1000)
    items: list[PrescriptionItemCreate] = Field(min_length=1)


class PrescriptionReviseRequest(BaseModel):
    """Create a new version of an existing prescription."""

    notes: str | None = Field(default=None, max_length=1000)
    items: list[PrescriptionItemCreate] = Field(min_length=1)


class SafetyOverrideRequest(BaseModel):
    """Doctor override for blocking prescription safety warnings."""

    reason: str = Field(min_length=3, max_length=500)


class PrescriptionItemRead(BaseModel):
    """Prescription line item DTO."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    prescription_id: uuid.UUID
    medicine_id: uuid.UUID | None
    medicine_name: str
    generic_name: str | None
    dose: str
    daily_dose_mg: int | None
    frequency: str
    duration_days: int
    quantity_prescribed: int
    quantity_dispensed: int
    substitute_proposed: str | None
    substitute_approved_by: uuid.UUID | None
    outside_purchase: bool


class PrescriptionRead(BaseModel):
    """Prescription DTO with line items and safety check warnings."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    prescription_code: str
    patient_id: uuid.UUID
    patient_code: str
    visit_id: uuid.UUID
    version: int
    parent_prescription_id: uuid.UUID | None
    doctor_id: uuid.UUID
    status: str
    notes: str | None
    qr_payload: str
    safety_warnings: list[dict[str, Any]]
    has_blocking_alert: bool = False
    safety_override_by: uuid.UUID | None = None
    safety_override_at: datetime | None = None
    safety_override_reason: str | None = None
    created_at: datetime
    items: list[PrescriptionItemRead] = Field(default_factory=list)
