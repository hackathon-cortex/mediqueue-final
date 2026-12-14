"""Pydantic schemas for laboratory catalog, orders, raw entry, AI calculation, and verification."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class LabTestCatalogCreate(BaseModel):
    """Create or update a lab test catalog entry."""

    code: str = Field(min_length=2, max_length=48)
    name: str = Field(min_length=2, max_length=200)
    sample_type: str = Field(default="blood", max_length=64)
    price: Decimal = Field(default=Decimal("300.00"), ge=0)
    tax_percent: Decimal = Field(default=Decimal("0.00"), ge=0, le=100)
    ranges_json: dict[str, dict[str, float]] = Field(default_factory=dict)
    formula_type: str = Field(default="none", max_length=64)


class LabTestCatalogRead(BaseModel):
    """Lab test catalog DTO."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    code: str
    name: str
    sample_type: str
    price: Decimal
    tax_percent: Decimal
    ranges_json: dict[str, dict[str, float]]
    formula_type: str
    threshold_status: str
    is_active: bool


class LabOrderCreate(BaseModel):
    """Doctor creates a lab order."""

    visit_id: uuid.UUID
    priority: str = Field(default="routine", pattern="^(routine|urgent|STAT)$")
    test_codes: list[str] = Field(min_length=1)
    clinical_notes: str | None = Field(default=None, max_length=500)


class SampleCollectRequest(BaseModel):
    """Record sample collection."""

    sample_id: str | None = Field(default=None, max_length=64)
    notes: str | None = Field(default=None, max_length=255)


class RawLabValuesRequest(BaseModel):
    """Raw values only entered by technician/doctor (no derived calculations)."""

    raw_values: dict[str, float] = Field(min_length=1)


class AiLabCalculateRequest(BaseModel):
    """Trigger deterministic AI lab calculation for an order."""

    lab_order_id: uuid.UUID


class LabVerifyRequest(BaseModel):
    """Lab doctor verifies, edits, approves, or rejects a lab result."""

    action: str = Field(pattern="^(approve|edit_approve|reject)$")
    edited_values: dict[str, Any] | None = None
    rejection_reason: str | None = Field(default=None, max_length=500)
    rejection_action: str | None = Field(default=None, pattern="^(reenter|recollect)$")


class LabResultRead(BaseModel):
    """Lab result record storing raw, AI, and final verified values separately."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    lab_order_id: uuid.UUID
    patient_id: uuid.UUID
    visit_id: uuid.UUID
    raw_values: dict[str, float]
    raw_entered_by: uuid.UUID | None
    raw_entered_at: datetime | None
    ai_outputs: dict[str, Any]
    ai_flags: list[dict[str, Any]]
    ai_model_version: str | None
    ai_calculated_at: datetime | None
    has_critical_unverified: bool
    critical_flags: list[str]
    final_values: dict[str, Any] | None
    verification_status: str
    verified_by: uuid.UUID | None
    verified_at: datetime | None
    rejection_reason: str | None
    rejection_action: str | None
    published_at: datetime | None
    published_by: uuid.UUID | None


class LabOrderRead(BaseModel):
    """Lab order DTO with nested result summary."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    order_code: str
    patient_id: uuid.UUID
    patient_code: str
    visit_id: uuid.UUID
    doctor_id: uuid.UUID
    priority: str
    tests_json: list[dict[str, Any]]
    clinical_notes: str | None
    status: str
    sample_id: str | None
    sample_collected_at: datetime | None
    created_at: datetime
    result: LabResultRead | None = None
